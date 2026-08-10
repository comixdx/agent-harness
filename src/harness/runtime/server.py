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
    {"type": "reset"}
    {"type": "add_model", "id": "local/my-ollama", "model": "llama3.1:8b",
     "base_url": "http://localhost:11434/v1", ...ModelCaps fields}
    {"type": "azure_login"}
    {"type": "azure_list_deployments", "endpoint": "https://my-resource.openai.azure.com",
     "api_version": "2024-10-21"}
    {"type": "aws_sso_login", "start_url": "https://my-org.awsapps.com/start", "region": "us-east-1"}
    {"type": "aws_list_accounts", "start_url": "...", "region": "..."}
    {"type": "aws_list_roles", "start_url": "...", "region": "...", "account_id": "..."}
    {"type": "aws_list_models", "region": "...",
     "start_url"/"account_id"/"role_name": "..." (omit all three to use boto3's default credential chain)}

  server -> client
    {"type": "ready", "roles": {...}, "models": {...}}
    {"type": "reset_ok"}
    {"type": "text_delta", "text": "..."}
    {"type": "thinking_delta", "text": "..."}
    {"type": "tool_call", "id", "name", "arguments", "recovered"}
    {"type": "tool_result", "call_id", "content", "is_error"}
    {"type": "usage", "input_tokens", "output_tokens", "cost_usd"}
    {"type": "turn_done"}
    {"type": "error", "message": "..."}
    {"type": "azure_login_ok", "account": "alex@example.com"}
    {"type": "azure_deployments", "deployments": ["gpt-4o", ...]}
    {"type": "aws_sso_verification", "verification_uri", "user_code"}  -- open/show this, then wait
    {"type": "aws_sso_login_ok"}
    {"type": "aws_accounts", "accounts": [{"account_id", "account_name"}, ...]}
    {"type": "aws_roles", "roles": ["RoleName", ...]}
    {"type": "aws_models", "models": [{"model_id", "model_name"}, ...]}
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import orjson
from pydantic import ValidationError

from ..ir import Message, TextBlock, ThinkingBlock, Usage
from ..models.capabilities import ModelCaps
from ..models.gateway import Gateway
from ..prompts import DEFAULT_SYSTEM as SYSTEM
from ..tools import builtin  # noqa: F401  (registers tools on import)
from ..tools.registry import registry

MAX_TURNS = 12


@dataclass
class Session:
    """One conversation. `run_turn` is the whole agent loop as an async
    generator of wire-protocol event dicts; `handle_client_message` maps a
    parsed client message onto it."""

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
            except Exception as exc:  # noqa: BLE001 -- a mid-stream failure (auth, network,
                # or an incomplete provider/shim feature, e.g. the GBNF grammar
                # converter's limited schema support) must surface as a chat
                # error, not silently kill the whole WS connection and leave
                # the client's "sending" spinner stuck forever.
                yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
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

    def reset(self) -> dict[str, Any]:
        """Drop conversation history so the next `chat` starts a fresh session."""
        self.messages.clear()
        return {"type": "reset_ok"}

    def add_model(self, msg: dict[str, Any]) -> dict[str, Any]:
        """Register a model the user configured from the UI (e.g. a local
        Ollama tag) and persist it so it's there on the next launch."""
        fields = {k: v for k, v in msg.items() if k != "type"}
        caps = ModelCaps(**fields)
        self.gateway.add_model(caps)
        return self.hello()

    async def azure_login(self) -> dict[str, Any]:
        """Interactively sign in to Entra ID (opens a browser). Failures here
        are user-facing (declined consent, timeout, no network) rather than
        programming errors, so they're reported as an error event, not raised."""
        from ..models.adapters import azure_openai

        try:
            account = await azure_openai.sign_in()
        except Exception as exc:  # noqa: BLE001 -- any failure just becomes an error event
            return {"type": "error", "message": f"Azure sign-in failed: {exc}"}
        return {"type": "azure_login_ok", "account": account}

    async def azure_list_deployments(self, msg: dict[str, Any]) -> dict[str, Any]:
        from ..models.adapters import azure_openai

        try:
            deployments = await azure_openai.list_deployments(
                msg["endpoint"], msg.get("api_version", azure_openai.DEFAULT_API_VERSION)
            )
        except Exception as exc:  # noqa: BLE001 -- network/auth failures, not bugs
            return {"type": "error", "message": f"Could not list Azure deployments: {exc}"}
        return {"type": "azure_deployments", "deployments": deployments}

    async def aws_sso_login(self, msg: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """Device-authorization sign-in: yields the verification code/URL
        first so the UI can show it immediately, then blocks (via a background
        thread) until the user confirms in their browser or the code expires."""
        from ..models.adapters import aws_sso

        start_url, region = msg["start_url"], msg["region"]
        try:
            auth = await aws_sso.start_device_authorization(start_url, region)
        except Exception as exc:  # noqa: BLE001 -- user-facing failure, not a bug
            yield {"type": "error", "message": f"AWS SSO sign-in failed: {exc}"}
            return

        yield {
            "type": "aws_sso_verification",
            "verification_uri": auth.verification_uri_complete,
            "user_code": auth.user_code,
        }

        import webbrowser

        try:
            webbrowser.open(auth.verification_uri_complete)
        except Exception:  # noqa: BLE001, S110 -- the UI still shows the link either way
            pass

        try:
            await aws_sso.poll_for_token(auth, region, start_url)
        except Exception as exc:  # noqa: BLE001
            yield {"type": "error", "message": f"AWS SSO sign-in failed: {exc}"}
            return
        yield {"type": "aws_sso_login_ok"}

    async def aws_list_accounts(self, msg: dict[str, Any]) -> dict[str, Any]:
        from ..models.adapters import aws_sso

        try:
            accounts = await aws_sso.list_accounts(msg["start_url"], msg["region"])
        except Exception as exc:  # noqa: BLE001
            return {"type": "error", "message": f"Could not list AWS accounts: {exc}"}
        return {"type": "aws_accounts", "accounts": accounts}

    async def aws_list_roles(self, msg: dict[str, Any]) -> dict[str, Any]:
        from ..models.adapters import aws_sso

        try:
            roles = await aws_sso.list_account_roles(msg["start_url"], msg["region"], msg["account_id"])
        except Exception as exc:  # noqa: BLE001
            return {"type": "error", "message": f"Could not list AWS roles: {exc}"}
        return {"type": "aws_roles", "roles": roles}

    async def aws_list_models(self, msg: dict[str, Any]) -> dict[str, Any]:
        """Lists Bedrock foundation models in `region`. With `start_url` given,
        mints SSO role credentials first; otherwise falls back to boto3's
        normal default credential chain."""
        from ..models.adapters import aws_sso, bedrock

        region = msg["region"]
        creds = None
        if msg.get("start_url"):
            try:
                creds = await aws_sso.get_role_credentials(
                    msg["start_url"], region, msg["account_id"], msg["role_name"]
                )
            except Exception as exc:  # noqa: BLE001
                return {"type": "error", "message": f"Could not get AWS role credentials: {exc}"}
        try:
            models = await bedrock.list_foundation_models(region, creds)
        except Exception as exc:  # noqa: BLE001
            return {"type": "error", "message": f"Could not list Bedrock models: {exc}"}
        return {"type": "aws_models", "models": models}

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
                    "api_key_env": caps.api_key_env,
                }
                for mid, caps in self.gateway.registry.models.items()
            },
        }

    async def handle_client_message(self, msg: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        kind = msg.get("type")
        try:
            if kind == "hello":
                yield self.hello()
            elif kind == "reset":
                yield self.reset()
            elif kind == "chat":
                async for event in self.run_turn(msg["text"], msg.get("model", "plan")):
                    yield event
            elif kind == "add_model":
                yield self.add_model(msg)
            elif kind == "azure_login":
                yield await self.azure_login()
            elif kind == "azure_list_deployments":
                yield await self.azure_list_deployments(msg)
            elif kind == "aws_sso_login":
                async for event in self.aws_sso_login(msg):
                    yield event
            elif kind == "aws_list_accounts":
                yield await self.aws_list_accounts(msg)
            elif kind == "aws_list_roles":
                yield await self.aws_list_roles(msg)
            elif kind == "aws_list_models":
                yield await self.aws_list_models(msg)
            else:
                yield {"type": "error", "message": f"unknown message type {kind!r}"}
        except (KeyError, ValueError, OSError, ValidationError) as exc:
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
