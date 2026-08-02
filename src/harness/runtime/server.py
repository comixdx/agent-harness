"""WebSocket server exposing the agent loop to a UI client.

One connection = one `Session` = one conversation. This is the same turn
loop as `cli.py`'s `run()` -- resolve a role, stream a completion, invoke any
tool calls, repeat until the model stops calling tools -- except every step
is emitted as a JSON event instead of printed to a Rich console, so any
client (the Electron app under `apps/desktop`, a browser, a test) can drive
it identically. No persistence yet: a session lives only as long as its
connection, matching the rest of the project (`runtime/state.py`, the
event-sourced log, is still unimplemented).

Wire protocol (JSON objects, one per WebSocket text frame):

  client -> server
    {"type": "hello"}
    {"type": "chat", "text": "...", "model": "plan"}
    {"type": "list_dir", "path": "."}
    {"type": "read_file", "path": "src/harness/cli.py"}

  server -> client
    {"type": "ready", "roles": {...}, "models": {...}}
    {"type": "text_delta", "text": "..."}
    {"type": "thinking_delta", "text": "..."}
    {"type": "tool_call", "id", "name", "arguments", "recovered"}
    {"type": "tool_result", "call_id", "content", "is_error"}
    {"type": "usage", "input_tokens", "output_tokens", "cost_usd"}
    {"type": "turn_done"}
    {"type": "error", "message": "..."}
    {"type": "dir_listing", "path", "entries": [{"name", "path", "is_dir"}]}
    {"type": "file_content", "path", "content", "truncated"}
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import orjson

from ..ir import Message, TextBlock, ThinkingBlock, Usage
from ..models.base import AdapterError
from ..models.gateway import Gateway
from ..prompts import DEFAULT_SYSTEM as SYSTEM
from ..tools import builtin  # noqa: F401  (registers tools on import)
from ..tools.builtin.fs import WORKSPACE
from ..tools.registry import registry

MAX_TURNS = 12
MAX_PREVIEW_BYTES = 200_000

# Noise no one wants in a file-browser tree.
_SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".ruff_cache", "graphify-out",
}


def _safe_path(rel: str) -> Path:
    path = (WORKSPACE / rel).resolve()
    if not path.is_relative_to(WORKSPACE.resolve()):
        raise ValueError(f"path escapes workspace: {rel}")
    return path


@dataclass
class Session:
    """One conversation. `run_turn` is the whole agent loop as an async
    generator of wire-protocol event dicts; `handle_client_message` maps a
    parsed client message onto it (or onto the file-browser handlers)."""

    gateway: Gateway
    messages: list[Message] = field(default_factory=list)

    async def run_turn(self, text: str, model: str) -> AsyncIterator[dict[str, Any]]:
        self.messages.append(Message.text("user", text))

        for _ in range(MAX_TURNS):
            caps = self.gateway.resolve(model)
            strategy = self.gateway.strategy(caps)
            tools = registry.specs(phase="act")

            text_buf: list[str] = []
            think_buf: list[str] = []
            calls: list[Any] = []
            usage = Usage()
            try:
                async for delta in self.gateway.stream(
                    model, self.messages, tools, system=SYSTEM
                ):
                    if delta.kind == "text" and delta.text:
                        text_buf.append(delta.text)
                        yield {"type": "text_delta", "text": delta.text}
                    elif delta.kind == "thinking" and delta.text:
                        think_buf.append(delta.text)
                        yield {"type": "thinking_delta", "text": delta.text}
                    elif delta.kind == "tool_call" and delta.tool_call:
                        calls.append(delta.tool_call)
                        yield {
                            "type": "tool_call",
                            "id": delta.tool_call.id,
                            "name": delta.tool_call.name,
                            "arguments": delta.tool_call.arguments,
                            "recovered": delta.tool_call.recovered,
                        }
                    elif delta.kind == "usage" and delta.usage:
                        usage = delta.usage
            except AdapterError as exc:
                yield {"type": "error", "message": str(exc)}
                return

            content: list[Any] = []
            if think_buf:
                content.append(ThinkingBlock(text="".join(think_buf)))
            if text_buf:
                content.append(TextBlock(text="".join(text_buf)))
            content.extend(calls)
            message = Message(role="assistant", content=content)
            # Native adapters already emit typed ToolCallBlocks; every other
            # rung only recovers calls by parsing the accumulated text (see
            # models/shim -- this mirrors what Gateway.complete() does).
            if not caps.native_tools:
                message = strategy.parse(message)
            self.messages.append(message)
            self.gateway.ledger.record(caps.id, usage)
            yield {
                "type": "usage",
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cost_usd": usage.cost_usd,
            }

            if not message.tool_calls:
                yield {"type": "turn_done"}
                return

            results = []
            for call in message.tool_calls:
                result = await registry.invoke(call.id, call.name, call.arguments)
                results.append(result)
                yield {
                    "type": "tool_result",
                    "call_id": result.call_id,
                    "content": result.content,
                    "is_error": result.is_error,
                }
            self.messages.append(Message.tool_results(results))

        yield {"type": "turn_done", "stop_reason": "max_turns"}

    def hello(self) -> dict[str, Any]:
        return {
            "type": "ready",
            "roles": dict(self.gateway.roles),
            "models": {
                mid: {
                    "provider": caps.provider,
                    "local": caps.local,
                    "context_window": caps.context_window,
                    "native_tools": caps.native_tools,
                }
                for mid, caps in self.gateway.registry.models.items()
            },
        }

    def list_dir(self, rel: str) -> dict[str, Any]:
        path = _safe_path(rel)
        entries = []
        for child in sorted(path.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
            if child.name in _SKIP_DIRS:
                continue
            entries.append(
                {
                    "name": child.name,
                    "path": str(child.relative_to(WORKSPACE)).replace("\\", "/"),
                    "is_dir": child.is_dir(),
                }
            )
        return {"type": "dir_listing", "path": rel, "entries": entries}

    def read_file(self, rel: str) -> dict[str, Any]:
        path = _safe_path(rel)
        raw = path.read_bytes()
        truncated = len(raw) > MAX_PREVIEW_BYTES
        raw = raw[:MAX_PREVIEW_BYTES]
        if b"\x00" in raw:
            return {"type": "file_content", "path": rel, "content": "(binary file)", "truncated": False}
        return {
            "type": "file_content",
            "path": rel,
            "content": raw.decode("utf-8", errors="replace"),
            "truncated": truncated,
        }

    async def handle_client_message(self, msg: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        kind = msg.get("type")
        try:
            if kind == "hello":
                yield self.hello()
            elif kind == "chat":
                async for event in self.run_turn(msg["text"], msg.get("model", "plan")):
                    yield event
            elif kind == "list_dir":
                yield self.list_dir(msg.get("path", "."))
            elif kind == "read_file":
                yield self.read_file(msg["path"])
            else:
                yield {"type": "error", "message": f"unknown message type {kind!r}"}
        except (KeyError, ValueError, OSError) as exc:
            yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}


async def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    import websockets

    gateway = Gateway()

    async def handler(websocket: Any) -> None:
        session = Session(gateway=gateway)
        async for raw in websocket:
            msg = orjson.loads(raw)
            async for event in session.handle_client_message(msg):
                await websocket.send(orjson.dumps(event).decode())

    async with websockets.serve(handler, host, port):
        print(f"harness-serve: listening on ws://{host}:{port}", flush=True)
        await asyncio.Future()  # run forever


def main() -> None:
    parser = argparse.ArgumentParser(prog="harness-serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    asyncio.run(serve(args.host, args.port))


if __name__ == "__main__":
    main()
