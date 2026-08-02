"""The tool-call shim ladder.

This is the whole "any LLM" promise. Selection depends only on ModelCaps:

    native tool calling  ->  the provider does the work
    grammar              ->  constrained decoding guarantees parseable output
    structured output    ->  JSON mode, still needs a tolerant parser
    nothing              ->  ReAct text protocol + parser + one repair retry

Every strategy implements the same contract:

    request_kwargs(tools)   extra params to merge into the provider request
    system_suffix(tools)    text appended to the system prompt (may be "")
    parse(message)          pull ToolCallBlocks out of an assistant Message
    repair(message, err)    a user-role nudge to retry with, or None to give up
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Protocol

from ...ir import Message, TextBlock, ToolCallBlock, ToolSpec
from ..capabilities import ModelCaps


class ToolCallStrategy(Protocol):
    name: str

    def request_kwargs(self, tools: list[ToolSpec]) -> dict[str, Any]: ...
    def system_suffix(self, tools: list[ToolSpec]) -> str: ...
    def parse(self, message: Message) -> Message: ...
    def repair(self, message: Message, error: str) -> Message | None: ...


def select_strategy(caps: ModelCaps) -> ToolCallStrategy:
    """The only place model capabilities turn into behaviour."""
    if caps.native_tools:
        return NativeStrategy()
    if caps.grammar:
        return GrammarStrategy(caps.grammar)
    if caps.structured_output:
        return StructuredStrategy()
    return ReActStrategy()


# --------------------------------------------------------------------------- #
# Rung 1: native
# --------------------------------------------------------------------------- #


class NativeStrategy:
    name = "native"

    def request_kwargs(self, tools: list[ToolSpec]) -> dict[str, Any]:
        # Nothing to add: the gateway passes tools to the adapter positionally
        # when caps.native_tools is set. Returning them here too would collide.
        return {}

    def system_suffix(self, tools: list[ToolSpec]) -> str:
        return ""

    def parse(self, message: Message) -> Message:
        return message  # the adapter already emitted ToolCallBlocks

    def repair(self, message: Message, error: str) -> Message | None:
        return Message.text("user", f"That tool call was rejected: {error}. Retry it.")


# --------------------------------------------------------------------------- #
# Rung 2: grammar-constrained decoding
# --------------------------------------------------------------------------- #


class GrammarStrategy:
    """Constrained decoding. The model *cannot* emit malformed output, which is
    what makes an 8B model usable in an agent loop at all.

    TODO(milestone-1): build a per-tool oneOf schema so argument names and types
    are constrained too, not just the envelope.
    """

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.name = f"grammar:{kind}"

    def _schema(self, tools: list[ToolSpec]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": [t.name for t in tools]},
                "arguments": {"type": "object"},
            },
            "required": ["tool", "arguments"],
            "additionalProperties": False,
        }

    def request_kwargs(self, tools: list[ToolSpec]) -> dict[str, Any]:
        schema = self._schema(tools)
        if self.kind == "gbnf":
            return {"extra_body": {"grammar": json_schema_to_gbnf(schema)}}
        if self.kind == "guided_json":
            return {"extra_body": {"guided_json": schema}}
        if self.kind == "ollama_format":
            return {"extra_body": {"format": schema}}
        if self.kind == "outlines":
            return {"extra_body": {"schema": schema}}
        raise ValueError(f"unknown grammar kind {self.kind!r}")

    def system_suffix(self, tools: list[ToolSpec]) -> str:
        return _render_tool_manual(tools) + (
            "\n\nRespond with a single JSON object: "
            '{"tool": "<name>", "arguments": {...}}. Nothing else.'
        )

    def parse(self, message: Message) -> Message:
        return _parse_json_call(message)

    def repair(self, message: Message, error: str) -> Message | None:
        return Message.text("user", f"Invalid call ({error}). Emit one JSON object only.")


def json_schema_to_gbnf(schema: dict[str, Any]) -> str:
    """Compile a JSON Schema subset to llama.cpp GBNF.

    STUB. Milestone 1 ships the object/string/number/enum/array subset, which
    covers every tool schema pydantic generates for the builtin tools.
    """
    raise NotImplementedError("json_schema_to_gbnf: implement object/string/enum subset")


# --------------------------------------------------------------------------- #
# Rung 3: JSON mode
# --------------------------------------------------------------------------- #


class StructuredStrategy:
    name = "structured"

    def request_kwargs(self, tools: list[ToolSpec]) -> dict[str, Any]:
        return {"response_format": {"type": "json_object"}}

    def system_suffix(self, tools: list[ToolSpec]) -> str:
        return _render_tool_manual(tools) + (
            '\n\nReply with JSON: {"tool": "<name>", "arguments": {...}}. '
            'To finish instead, reply {"tool": "final", "arguments": {"answer": "..."}}.'
        )

    def parse(self, message: Message) -> Message:
        return _parse_json_call(message)

    def repair(self, message: Message, error: str) -> Message | None:
        return Message.text("user", f"Malformed JSON ({error}). Reply with valid JSON only.")


# --------------------------------------------------------------------------- #
# Rung 4: ReAct text protocol
# --------------------------------------------------------------------------- #

_REACT_RE = re.compile(
    r"Action:\s*(?P<tool>[\w.\-]+)\s*\n\s*Action Input:\s*(?P<args>\{.*?\})",
    re.DOTALL | re.IGNORECASE,
)


class ReActStrategy:
    """Last resort for models with no structured output at all. Tolerant on
    purpose: strips code fences, accepts trailing prose, recovers braces."""

    name = "react"

    def request_kwargs(self, tools: list[ToolSpec]) -> dict[str, Any]:
        return {"stop": ["\nObservation:"]}

    def system_suffix(self, tools: list[ToolSpec]) -> str:
        return _render_tool_manual(tools) + (
            "\n\nWork in this format, one step per reply:\n"
            "Thought: <reasoning>\n"
            "Action: <tool name>\n"
            'Action Input: {"arg": "value"}\n\n'
            "When you have the answer, reply with 'Final Answer: <answer>' instead."
        )

    def parse(self, message: Message) -> Message:
        text = message.flat_text()
        match = _REACT_RE.search(text)
        if not match:
            return message
        try:
            args = json.loads(_strip_fences(match.group("args")))
        except json.JSONDecodeError:
            return message
        call = ToolCallBlock(
            id=f"call_{uuid.uuid4().hex[:12]}",
            name=match.group("tool"),
            arguments=args,
            recovered=True,
        )
        preamble = text[: match.start()].strip()
        content: list[Any] = [TextBlock(text=preamble)] if preamble else []
        return Message(role="assistant", content=[*content, call])

    def repair(self, message: Message, error: str) -> Message | None:
        return Message.text(
            "user",
            f"I could not parse that ({error}). Reply with exactly:\n"
            'Action: <tool>\nAction Input: {"arg": "value"}',
        )


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def _render_tool_manual(tools: list[ToolSpec]) -> str:
    """Compact tool docs for models that cannot take a tools array.

    Deliberately terse: on a 32k local model the tool manual competes with the
    retrieved code for context, and verbose schemas measurably hurt selection.
    """
    lines = ["Available tools:"]
    for tool in tools:
        props = tool.parameters.get("properties", {})
        required = set(tool.parameters.get("required", []))
        args = ", ".join(
            f"{name}: {spec.get('type', 'any')}" + ("" if name in required else "?")
            for name, spec in props.items()
        )
        lines.append(f"- {tool.name}({args}) -- {tool.description}")
    return "\n".join(lines)


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n", "", text)
        text = re.sub(r"\n```$", "", text)
    return text.strip()


def _parse_json_call(message: Message) -> Message:
    raw = _strip_fences(message.flat_text())
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            return message
        try:
            payload = json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            return message
    if not isinstance(payload, dict) or "tool" not in payload:
        return message
    call = ToolCallBlock(
        id=f"call_{uuid.uuid4().hex[:12]}",
        name=str(payload["tool"]),
        arguments=payload.get("arguments") or {},
        recovered=True,
    )
    return Message(role="assistant", content=[call])
