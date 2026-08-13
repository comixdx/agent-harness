"""OpenAI-compatible adapter.

One adapter, most of the ecosystem: llama.cpp server, vLLM, LM Studio, Ollama's
/v1 shim, OpenRouter, DeepSeek, Together, and OpenAI itself. Local servers are
inconsistent about optional fields, so every read is defensive.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import httpx
import orjson

from ...ir import Delta, Message, TextBlock, ToolCallBlock, ToolResultBlock, ToolSpec, Usage
from ..base import AdapterError
from ..capabilities import ModelCaps

_STOP_MAP = {
    "stop": "end_turn",
    "length": "max_tokens",
    "tool_calls": "tool_call",
    "function_call": "tool_call",
    "content_filter": "error",
}


class OpenAICompatAdapter:
    def __init__(self, caps: ModelCaps, client: httpx.AsyncClient | None = None) -> None:
        self.caps = caps
        key = os.environ.get(caps.api_key_env or "", "") or "not-needed"
        self._client = client or httpx.AsyncClient(
            base_url=(caps.base_url or "https://api.openai.com/v1").rstrip("/"),
            headers={"Authorization": f"Bearer {key}"},
            timeout=httpx.Timeout(600.0, connect=10.0),
        )

    # -- encoding ---------------------------------------------------------- #

    def _encode_messages(self, messages: list[Message], system: str | None) -> list[dict]:
        out: list[dict[str, Any]] = []
        if system:
            out.append({"role": "system", "content": system})
        for msg in messages:
            if msg.role == "tool":
                for block in msg.content:
                    if isinstance(block, ToolResultBlock):
                        out.append(
                            {
                                "role": "tool",
                                "tool_call_id": block.call_id,
                                "content": block.content,
                            }
                        )
                continue

            text = "".join(b.text for b in msg.content if isinstance(b, TextBlock))
            calls = [b for b in msg.content if isinstance(b, ToolCallBlock)]
            # Empty string, not None: Ollama rejects a null content field on
            # tool-call turns ("invalid message content type: <nil>").
            entry: dict[str, Any] = {"role": msg.role, "content": text}
            if calls:
                entry["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.name,
                            "arguments": orjson.dumps(c.arguments).decode(),
                        },
                    }
                    for c in calls
                ]
            out.append(entry)
        return out

    @staticmethod
    def _encode_tools(tools: list[ToolSpec]) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]

    # -- streaming --------------------------------------------------------- #

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        *,
        system: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Delta]:
        body: dict[str, Any] = {
            "model": self.caps.model,
            "messages": self._encode_messages(messages, system),
            "max_tokens": max_tokens or self.caps.max_output,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if temperature is not None:
            body["temperature"] = temperature

        # The shim hands us either ToolSpecs (native rung) or provider params
        # (grammar/structured rungs). Both arrive through kwargs.
        spec_tools = kwargs.pop("tools", None) or tools
        if spec_tools and self.caps.native_tools:
            body["tools"] = self._encode_tools(spec_tools)
            if self.caps.parallel_tool_calls:
                body["parallel_tool_calls"] = True
        body.update(kwargs.pop("extra_body", {}))
        body.update({k: v for k, v in kwargs.items() if v is not None})

        # id -> partial call, since arguments arrive as string fragments
        pending: dict[int, dict[str, Any]] = {}

        try:
            async with self._client.stream("POST", "/chat/completions", json=body) as resp:
                if resp.status_code >= 400:
                    detail = (await resp.aread()).decode()[:500]
                    raise AdapterError(
                        f"{self.caps.id}: HTTP {resp.status_code}: {detail}",
                        status=resp.status_code,
                        retryable=resp.status_code in (408, 429, 500, 502, 503, 504),
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = orjson.loads(payload)
                    except orjson.JSONDecodeError:
                        continue

                    if usage := chunk.get("usage"):
                        yield Delta(kind="usage", usage=self._usage(usage))

                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}

                        if content := delta.get("content"):
                            yield Delta(kind="text", text=content)

                        # Separate reasoning channel -- field name varies by
                        # server: DeepSeek uses reasoning_content, Ollama uses
                        # reasoning.
                        if reasoning := (delta.get("reasoning_content") or delta.get("reasoning")):
                            yield Delta(kind="thinking", text=reasoning)

                        for tc in delta.get("tool_calls") or []:
                            idx = tc.get("index", 0)
                            slot = pending.setdefault(idx, {"id": "", "name": "", "args": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot["name"] = fn["name"]
                            if fn.get("arguments"):
                                slot["args"] += fn["arguments"]

                        if reason := choice.get("finish_reason"):
                            for slot in pending.values():
                                if call := _finalize(slot):
                                    yield Delta(kind="tool_call", tool_call=call)
                            pending.clear()
                            yield Delta(
                                kind="stop",
                                stop_reason=_STOP_MAP.get(reason, "end_turn"),  # type: ignore
                            )
        except httpx.HTTPError as exc:
            raise AdapterError(f"{self.caps.id}: {exc}", retryable=True) from exc

    def _usage(self, raw: dict) -> Usage:
        inp = raw.get("prompt_tokens", 0)
        out = raw.get("completion_tokens", 0)
        cached = (raw.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        return Usage(
            input_tokens=inp,
            output_tokens=out,
            cache_read_tokens=cached,
            cost_usd=self.caps.cost(inp, out),
        )

    # -- metadata ---------------------------------------------------------- #

    async def describe(self) -> ModelCaps:
        """Local servers report almost nothing here; treat failure as fine and
        keep the registry values."""
        try:
            resp = await self._client.get("/models")
            resp.raise_for_status()
            for entry in resp.json().get("data", []):
                if entry.get("id") == self.caps.model:
                    window = entry.get("context_length") or entry.get("max_model_len")
                    if window:
                        return self.caps.model_copy(update={"context_window": int(window)})
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        return self.caps

    async def aclose(self) -> None:
        await self._client.aclose()


def _finalize(slot: dict[str, Any]) -> ToolCallBlock | None:
    if not slot.get("name"):
        return None
    try:
        args = orjson.loads(slot["args"]) if slot["args"].strip() else {}
    except orjson.JSONDecodeError:
        # Native tool calling produced invalid JSON -- happens on quantized
        # local models. Surface it so the strategy's repair() can fire.
        args = {"__unparsed__": slot["args"]}
    return ToolCallBlock(id=slot.get("id") or f"call_{slot['name']}", name=slot["name"], arguments=args)
