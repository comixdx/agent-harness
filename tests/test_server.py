from pydantic import BaseModel

from harness.ir import Delta, Message, Usage
from harness.models.gateway import Gateway
from harness.runtime.server import Session
from harness.tools.registry import registry


class EchoArgs(BaseModel):
    value: str


registry.register("echo", "echo back a value", EchoArgs)(lambda args: f"echo: {args.value}")


async def test_text_only_turn_emits_deltas_then_usage_then_done():
    gateway = Gateway()

    async def fake_stream(role, messages, tools=None, **kw):
        yield Delta(kind="text", text="Hello")
        yield Delta(kind="text", text=" world")
        yield Delta(kind="usage", usage=Usage(input_tokens=5, output_tokens=2))
        yield Delta(kind="stop", stop_reason="end_turn")

    gateway.stream = fake_stream
    session = Session(gateway=gateway)

    events = [e async for e in session.run_turn("hi", "triage")]

    assert events == [
        {"type": "text_delta", "text": "Hello"},
        {"type": "text_delta", "text": " world"},
        {"type": "usage", "input_tokens": 5, "output_tokens": 2, "cost_usd": None},
        {"type": "turn_done"},
    ]
    assert len(session.messages) == 2
    assert session.messages[0].role == "user"
    assert session.messages[1].flat_text() == "Hello world"


async def test_tool_call_is_invoked_and_loop_continues():
    gateway = Gateway()
    call_count = 0

    async def fake_stream(role, messages, tools=None, **kw):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield Delta(
                kind="tool_call",
                tool_call=__import__("harness.ir", fromlist=["ToolCallBlock"]).ToolCallBlock(
                    id="c1", name="echo", arguments={"value": "hi"}
                ),
            )
            yield Delta(kind="stop", stop_reason="tool_call")
        else:
            yield Delta(kind="text", text="done")
            yield Delta(kind="stop", stop_reason="end_turn")

    gateway.stream = fake_stream
    session = Session(gateway=gateway)

    events = [e async for e in session.run_turn("hi", "triage")]

    tool_call_events = [e for e in events if e["type"] == "tool_call"]
    tool_result_events = [e for e in events if e["type"] == "tool_result"]
    assert tool_call_events == [
        {"id": "c1", "name": "echo", "arguments": {"value": "hi"}, "recovered": False, "type": "tool_call"}
    ]
    assert tool_result_events == [
        {"type": "tool_result", "call_id": "c1", "content": "echo: hi", "is_error": False}
    ]
    assert events[-1] == {"type": "turn_done"}
    assert call_count == 2


async def test_hello_lists_roles_and_models():
    session = Session(gateway=Gateway())
    reply = session.hello()
    assert reply["type"] == "ready"
    assert reply["roles"]["plan"] == "anthropic/opus-5"
    assert "anthropic/opus-5" in reply["models"]


async def test_reset_clears_conversation_history():
    session = Session(gateway=Gateway())
    session.messages.append(Message.text("user", "hi"))
    session.messages.append(Message.text("assistant", "hello"))

    events = [e async for e in session.handle_client_message({"type": "reset"})]

    assert events == [{"type": "reset_ok"}]
    assert session.messages == []


async def test_unknown_message_type_surfaces_as_error_event():
    session = Session(gateway=Gateway())
    events = [e async for e in session.handle_client_message({"type": "bogus"})]
    assert events == [{"type": "error", "message": "unknown message type 'bogus'"}]


async def test_add_model_registers_and_echoes_ready(tmp_path):
    session = Session(gateway=Gateway(user_models_path=tmp_path / "models.local.toml"))

    events = [
        e
        async for e in session.handle_client_message(
            {
                "type": "add_model",
                "id": "local/my-llama",
                "provider": "openai_compat",
                "model": "llama3.1:8b",
                "base_url": "http://localhost:11434/v1",
                "native_tools": True,
            }
        )
    ]

    assert len(events) == 1
    assert events[0]["type"] == "ready"
    assert "local/my-llama" in events[0]["models"]
    assert session.gateway.resolve("local/my-llama").model == "llama3.1:8b"


async def test_add_model_with_missing_fields_surfaces_as_error_event():
    session = Session(gateway=Gateway())
    events = [e async for e in session.handle_client_message({"type": "add_model", "id": "local/x"})]
    assert len(events) == 1
    assert events[0]["type"] == "error"
