from pydantic import BaseModel

from harness.ir import Delta, Usage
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


def test_list_dir_and_read_file(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_bytes(b"print('hi')\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr("harness.runtime.server.WORKSPACE", tmp_path)

    session = Session(gateway=Gateway())
    listing = session.list_dir(".")
    names = {e["name"] for e in listing["entries"]}
    assert names == {"a.py", "sub"}

    content = session.read_file("a.py")
    assert content == {"type": "file_content", "path": "a.py", "content": "print('hi')\n", "truncated": False}


async def test_read_file_escape_surfaces_as_error_event():
    session = Session(gateway=Gateway())
    events = [e async for e in session.handle_client_message(
        {"type": "read_file", "path": "../../etc/passwd"}
    )]
    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert "escapes workspace" in events[0]["message"]
