"""AWS Bedrock adapter via the Converse/ConverseStream API.

Converse is Bedrock's own model-agnostic wire format -- the same request/
response shape works across Anthropic, Amazon, Meta, Mistral, etc. model
families hosted there, so unlike a raw InvokeModel integration this adapter
doesn't need per-model-family branching.

boto3 is synchronous; `stream()` bridges its blocking EventStream iterator to
an async generator with a background thread feeding an asyncio.Queue -- the
standard pattern for wrapping a sync SDK for asyncio callers.

Credentials come from `aws_sso` (a signed-in IAM Identity Center session) when
the model was registered with SSO fields, otherwise boto3's normal default
credential chain (env vars, ~/.aws/credentials, an instance role, etc.).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from typing import Any

import orjson

from ...ir import Delta, Message, TextBlock, ToolCallBlock, ToolResultBlock, ToolSpec, Usage
from ..base import AdapterError
from ..capabilities import ModelCaps
from . import aws_sso

_STOP_MAP = {
    "end_turn": "end_turn",
    "tool_use": "tool_call",
    "max_tokens": "max_tokens",
    "stop_sequence": "end_turn",
    "content_filtered": "error",
}


async def list_foundation_models(region: str, creds: Any | None = None) -> list[dict[str, str]]:
    """List Bedrock foundation models visible in this region. Returns the
    catalog regardless of per-model access grants -- Bedrock requires those
    be enabled separately in the console, and there's no API to check that in
    advance; an ungranted model just 403s when actually invoked."""
    import boto3

    def _list() -> list[dict[str, str]]:
        kwargs: dict[str, Any] = {"region_name": region}
        if creds is not None:
            kwargs.update(
                aws_access_key_id=creds.access_key_id,
                aws_secret_access_key=creds.secret_access_key,
                aws_session_token=creds.session_token,
            )
        client = boto3.client("bedrock", **kwargs)
        return [
            {"model_id": m["modelId"], "model_name": m.get("modelName", m["modelId"])}
            for m in client.list_foundation_models().get("modelSummaries", [])
        ]

    return await asyncio.to_thread(_list)


class BedrockAdapter:
    def __init__(self, caps: ModelCaps) -> None:
        self.caps = caps
        self._region = str(caps.extra.get("region") or "us-east-1")
        self._sso_start_url = str(caps.extra.get("sso_start_url") or "")
        self._sso_account_id = str(caps.extra.get("sso_account_id") or "")
        self._sso_role_name = str(caps.extra.get("sso_role_name") or "")

    async def _client(self) -> Any:
        import boto3

        if self._sso_start_url:
            creds = await aws_sso.get_role_credentials(
                self._sso_start_url, self._region, self._sso_account_id, self._sso_role_name
            )
            return boto3.client(
                "bedrock-runtime",
                region_name=self._region,
                aws_access_key_id=creds.access_key_id,
                aws_secret_access_key=creds.secret_access_key,
                aws_session_token=creds.session_token,
            )
        return boto3.client("bedrock-runtime", region_name=self._region)

    # -- encoding ---------------------------------------------------------- #

    @staticmethod
    def _encode_messages(messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "tool":
                content = [
                    {
                        "toolResult": {
                            "toolUseId": block.call_id,
                            "content": [{"text": block.content}],
                            "status": "error" if block.is_error else "success",
                        }
                    }
                    for block in msg.content
                    if isinstance(block, ToolResultBlock)
                ]
                if content:
                    out.append({"role": "user", "content": content})
                continue

            content: list[dict[str, Any]] = []
            for block in msg.content:
                if isinstance(block, TextBlock) and block.text:
                    content.append({"text": block.text})
                elif isinstance(block, ToolCallBlock):
                    content.append(
                        {"toolUse": {"toolUseId": block.id, "name": block.name, "input": block.arguments}}
                    )
            if content:
                out.append({"role": msg.role, "content": content})
        return out

    @staticmethod
    def _encode_tools(tools: list[ToolSpec]) -> dict[str, Any]:
        return {
            "tools": [
                {
                    "toolSpec": {
                        "name": t.name,
                        "description": t.description,
                        "inputSchema": {"json": t.parameters},
                    }
                }
                for t in tools
            ]
        }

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
        client = await self._client()

        request: dict[str, Any] = {
            "modelId": self.caps.model,
            "messages": self._encode_messages(messages),
            "inferenceConfig": {"maxTokens": max_tokens or self.caps.max_output},
        }
        if system:
            request["system"] = [{"text": system}]
        if temperature is not None:
            request["inferenceConfig"]["temperature"] = temperature
        spec_tools = kwargs.pop("tools", None) or tools
        if spec_tools and self.caps.native_tools:
            request["toolConfig"] = self._encode_tools(spec_tools)

        loop = asyncio.get_running_loop()
        events: asyncio.Queue = asyncio.Queue()

        def _produce() -> None:
            try:
                response = client.converse_stream(**request)
                for event in response["stream"]:
                    loop.call_soon_threadsafe(events.put_nowait, ("event", event))
            except Exception as exc:  # noqa: BLE001 -- re-raised as AdapterError on the async side
                loop.call_soon_threadsafe(events.put_nowait, ("error", exc))
            finally:
                loop.call_soon_threadsafe(events.put_nowait, ("done", None))

        threading.Thread(target=_produce, daemon=True).start()

        pending: dict[int, dict[str, Any]] = {}
        while True:
            kind, payload = await events.get()
            if kind == "done":
                return
            if kind == "error":
                raise AdapterError(f"{self.caps.id}: {payload}", retryable=True) from payload

            event = payload
            if "contentBlockStart" in event:
                start = event["contentBlockStart"]
                tool_use = (start.get("start") or {}).get("toolUse")
                if tool_use:
                    pending[start["contentBlockIndex"]] = {
                        "id": tool_use["toolUseId"],
                        "name": tool_use["name"],
                        "args": "",
                    }
            elif "contentBlockDelta" in event:
                delta_event = event["contentBlockDelta"]
                idx = delta_event["contentBlockIndex"]
                delta = delta_event.get("delta") or {}
                if "text" in delta:
                    yield Delta(kind="text", text=delta["text"])
                elif "toolUse" in delta and idx in pending:
                    pending[idx]["args"] += delta["toolUse"].get("input", "")
            elif "contentBlockStop" in event:
                idx = event["contentBlockStop"]["contentBlockIndex"]
                if idx in pending:
                    yield Delta(kind="tool_call", tool_call=_finalize(pending.pop(idx)))
            elif "metadata" in event:
                usage = (event["metadata"] or {}).get("usage") or {}
                if usage:
                    inp, out = usage.get("inputTokens", 0), usage.get("outputTokens", 0)
                    yield Delta(
                        kind="usage",
                        usage=Usage(input_tokens=inp, output_tokens=out, cost_usd=self.caps.cost(inp, out)),
                    )
            elif "messageStop" in event:
                reason = event["messageStop"].get("stopReason", "end_turn")
                yield Delta(kind="stop", stop_reason=_STOP_MAP.get(reason, "end_turn"))  # type: ignore[arg-type]

    async def describe(self) -> ModelCaps:
        return self.caps

    async def aclose(self) -> None:
        pass


def _finalize(slot: dict[str, Any]) -> ToolCallBlock:
    try:
        args = orjson.loads(slot["args"]) if slot["args"].strip() else {}
    except orjson.JSONDecodeError:
        args = {"__unparsed__": slot["args"]}
    return ToolCallBlock(id=slot["id"], name=slot["name"], arguments=args)
