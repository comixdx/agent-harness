"""Anthropic Messages API adapter.

Differences from the OpenAI shape that matter here:
  - `system` is a top-level parameter, not a message role
  - tool results are user-role content blocks, not a `tool` role
  - thinking blocks carry a signature that must be echoed back verbatim
  - streaming is typed events, not opaque chunks
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import httpx
import orjson

from ...ir import (
    Delta,
    Message,
    TextBlock,
    ThinkingBlock,
    ToolCallBlock,
    ToolResultBlock,
    ToolSpec,
    Usage,
)
from ..base import AdapterError
from ..capabilities import ModelCaps

API_VERSION = "2023-06-01"

_STOP_MAP = {
    "end_turn": "end_turn",
    "max_tokens": "max_tokens",
    "stop_sequence": "stop_sequence",
    "tool_use": "tool_call",
    "model_context_window_exceeded": "max_tokens",
}


class AnthropicAdapter:
    def __init__(self, caps: ModelCaps, client: httpx.AsyncClient | None = None) -> None:
        self.caps = caps
        self._client = client or httpx.AsyncClient(
            base_url=(caps.base_url or "https://api.anthropic.com").rstrip("/"),
            headers={
                "x-api-key": os.environ.get(caps.api_key_env or "ANTHROPIC_API_KEY", ""),
                "anthropic-version": API_VERSION,
                "content-type": "application/json",
            },
            timeout=httpx.Timeout(600.0, connect=10.0),
        )

    # -- encoding ---------------------------------------------------------- #

    def _encode_messages(self, messages: list[Message]) -> list[dict]:
        out: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                continue  # hoisted to the top-level `system` param
            role = "user" if msg.role in ("user", "tool") else "assistant"
            blocks: list[dict[str, Any]] = []
            for block in msg.content:
                if isinstance(block, TextBlock):
                    blocks.append({"type": "text", "text": block.text})
                elif isinstance(block, ThinkingBlock) and block.signature:
                    blocks.append(
                        {
                            "type": "thinking",
                            "thinking": block.text,
                            "signature": block.signature,
                        }
                    )
                elif isinstance(block, ToolCallBlock):
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": block.id,
                            "name": block.name,
                            "input": block.arguments,
                        }
                    )
                elif isinstance(block, ToolResultBlock):
                    blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.call_id,
                            "content": block.content,
                            "is_error": block.is_error,
                        }
                    )
            if blocks:
                # Merge consecutive same-role turns; the API rejects adjacent
                # user blocks split across messages in some orderings.
                if out and out[-1]["role"] == role:
                    out[-1]["content"].extend(blocks)
                else:
                    out.append({"role": role, "content": blocks})
        return out

    @staticmethod
    def _encode_tools(tools: list[ToolSpec]) -> list[dict]:
        return [
            {"name": t.name, "description": t.description, "input_schema": t.parameters}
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
            "messages": self._encode_messages(messages),
            "max_tokens": max_tokens or min(self.caps.max_output, 8192),
            "stream": True,
        }
        if system:
            body["system"] = system
        if temperature is not None:
            body["temperature"] = temperature

        spec_tools = kwargs.pop("tools", None) or tools
        if spec_tools:
            body["tools"] = self._encode_tools(spec_tools)
        body.update(kwargs.pop("extra_body", {}))

        blocks: dict[int, dict[str, Any]] = {}
        usage = Usage()

        try:
            async with self._client.stream("POST", "/v1/messages", json=body) as resp:
                if resp.status_code >= 400:
                    detail = (await resp.aread()).decode()[:500]
                    raise AdapterError(
                        f"{self.caps.id}: HTTP {resp.status_code}: {detail}",
                        status=resp.status_code,
                        retryable=resp.status_code in (408, 429, 500, 502, 503, 529),
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    try:
                        event = orjson.loads(line[6:])
                    except orjson.JSONDecodeError:
                        continue
                    etype = event.get("type")

                    if etype == "message_start":
                        raw = (event.get("message") or {}).get("usage") or {}
                        usage = Usage(
                            input_tokens=raw.get("input_tokens", 0),
                            cache_read_tokens=raw.get("cache_read_input_tokens", 0),
                            cache_write_tokens=raw.get("cache_creation_input_tokens", 0),
                        )

                    elif etype == "content_block_start":
                        blocks[event["index"]] = {
                            **(event.get("content_block") or {}),
                            "_partial": "",
                        }

                    elif etype == "content_block_delta":
                        delta = event.get("delta") or {}
                        dtype = delta.get("type")
                        if dtype == "text_delta":
                            yield Delta(kind="text", text=delta["text"])
                        elif dtype == "thinking_delta":
                            yield Delta(kind="thinking", text=delta["thinking"])
                        elif dtype == "signature_delta":
                            blocks[event["index"]]["signature"] = delta["signature"]
                        elif dtype == "input_json_delta":
                            blocks[event["index"]]["_partial"] += delta["partial_json"]

                    elif etype == "content_block_stop":
                        block = blocks.pop(event["index"], {})
                        if block.get("type") == "tool_use":
                            try:
                                args = orjson.loads(block["_partial"] or "{}")
                            except orjson.JSONDecodeError:
                                args = {"__unparsed__": block["_partial"]}
                            yield Delta(
                                kind="tool_call",
                                tool_call=ToolCallBlock(
                                    id=block["id"], name=block["name"], arguments=args
                                ),
                            )

                    elif etype == "message_delta":
                        out = (event.get("usage") or {}).get("output_tokens", 0)
                        usage.output_tokens += out
                        usage.cost_usd = self.caps.cost(usage.input_tokens, usage.output_tokens)
                        yield Delta(kind="usage", usage=usage)
                        if reason := (event.get("delta") or {}).get("stop_reason"):
                            yield Delta(
                                kind="stop",
                                stop_reason=_STOP_MAP.get(reason, "end_turn"),  # type: ignore
                            )

                    elif etype == "error":
                        raise AdapterError(
                            f"{self.caps.id}: {(event.get('error') or {}).get('message')}",
                            retryable=True,
                        )
        except httpx.HTTPError as exc:
            raise AdapterError(f"{self.caps.id}: {exc}", retryable=True) from exc

    # -- metadata ---------------------------------------------------------- #

    async def describe(self) -> ModelCaps:
        """The Models API reports max_input_tokens, max_tokens and a
        capabilities object per model -- prefer it over the TOML defaults."""
        try:
            resp = await self._client.get(f"/v1/models/{self.caps.model}")
            resp.raise_for_status()
            data = resp.json()
            update: dict[str, Any] = {}
            if window := data.get("max_input_tokens"):
                update["context_window"] = int(window)
            if out := data.get("max_tokens"):
                update["max_output"] = int(out)
            if caps := data.get("capabilities"):
                update["vision"] = bool(caps.get("vision", self.caps.vision))
                update["thinking"] = bool(caps.get("thinking", self.caps.thinking))
            return self.caps.model_copy(update=update) if update else self.caps
        except (httpx.HTTPError, ValueError, KeyError):
            return self.caps

    async def aclose(self) -> None:
        await self._client.aclose()
