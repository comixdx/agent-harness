import pytest

from harness.ir import Message, ToolCallBlock, ToolResultBlock
from harness.models.adapters.bedrock import BedrockAdapter, _finalize, list_foundation_models
from harness.models.base import AdapterError
from harness.models.capabilities import ModelCaps


class _FakeBedrockRuntimeClient:
    def __init__(self, events=None, raises: Exception | None = None):
        self._events = events or []
        self._raises = raises
        self.last_request: dict | None = None

    def converse_stream(self, **request):
        self.last_request = request
        if self._raises:
            raise self._raises
        return {"stream": iter(self._events)}


def _caps(**overrides) -> ModelCaps:
    fields = {
        "id": "bedrock/claude",
        "provider": "bedrock",
        "model": "anthropic.claude-3-5-sonnet-20241022-v2:0",
        "context_window": 200_000,
        "native_tools": True,
        "extra": {"region": "us-east-1"},
        **overrides,
    }
    return ModelCaps(**fields)


def _wire(adapter: BedrockAdapter, fake_client: _FakeBedrockRuntimeClient) -> None:
    async def _client() -> _FakeBedrockRuntimeClient:
        return fake_client

    adapter._client = _client  # instance attribute shadows the bound method -- no self needed


def test_encode_messages_handles_text_tool_call_and_tool_result():
    adapter = BedrockAdapter(_caps())
    messages = [
        Message.text("user", "hi"),
        Message(role="assistant", content=[ToolCallBlock(id="t1", name="echo", arguments={"value": "hi"})]),
        Message.tool_results([ToolResultBlock(call_id="t1", content="echo: hi", is_error=False)]),
    ]

    encoded = adapter._encode_messages(messages)

    assert encoded[0] == {"role": "user", "content": [{"text": "hi"}]}
    assert encoded[1] == {
        "role": "assistant",
        "content": [{"toolUse": {"toolUseId": "t1", "name": "echo", "input": {"value": "hi"}}}],
    }
    assert encoded[2] == {
        "role": "user",
        "content": [{"toolResult": {"toolUseId": "t1", "content": [{"text": "echo: hi"}], "status": "success"}}],
    }


def test_encode_tools_produces_tool_spec_shape():
    from harness.ir import ToolSpec

    tools = [ToolSpec(name="echo", description="echo back", parameters={"type": "object"})]
    encoded = BedrockAdapter._encode_tools(tools)

    assert encoded == {
        "tools": [{"toolSpec": {"name": "echo", "description": "echo back", "inputSchema": {"json": {"type": "object"}}}}]
    }


async def test_stream_yields_text_tool_call_usage_and_stop():
    events = [
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "Hel"}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "lo"}}},
        {"contentBlockStart": {"contentBlockIndex": 1, "start": {"toolUse": {"toolUseId": "t1", "name": "echo"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 1, "delta": {"toolUse": {"input": '{"value"'}}}},
        {"contentBlockDelta": {"contentBlockIndex": 1, "delta": {"toolUse": {"input": ': "hi"}'}}}},
        {"contentBlockStop": {"contentBlockIndex": 1}},
        {"metadata": {"usage": {"inputTokens": 10, "outputTokens": 4}}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]
    adapter = BedrockAdapter(_caps())
    _wire(adapter, _FakeBedrockRuntimeClient(events))

    deltas = [d async for d in adapter.stream([Message.text("user", "hi")], system="be nice")]

    text = "".join(d.text for d in deltas if d.kind == "text")
    assert text == "Hello"
    tool_calls = [d.tool_call for d in deltas if d.kind == "tool_call"]
    assert len(tool_calls) == 1
    assert tool_calls[0].name == "echo"
    assert tool_calls[0].arguments == {"value": "hi"}
    usage = next(d for d in deltas if d.kind == "usage")
    assert usage.usage.input_tokens == 10
    assert usage.usage.output_tokens == 4
    stop = next(d for d in deltas if d.kind == "stop")
    assert stop.stop_reason == "tool_call"


async def test_stream_includes_system_and_tools_in_request():
    from harness.ir import ToolSpec

    fake_client = _FakeBedrockRuntimeClient([{"messageStop": {"stopReason": "end_turn"}}])
    adapter = BedrockAdapter(_caps())
    _wire(adapter, fake_client)

    tools = [ToolSpec(name="echo", description="echo back", parameters={"type": "object"})]
    _ = [d async for d in adapter.stream([Message.text("user", "hi")], tools=tools, system="be nice")]

    assert fake_client.last_request["system"] == [{"text": "be nice"}]
    assert fake_client.last_request["modelId"] == "anthropic.claude-3-5-sonnet-20241022-v2:0"
    assert "toolConfig" in fake_client.last_request


async def test_stream_raises_adapter_error_on_client_failure():
    adapter = BedrockAdapter(_caps())
    _wire(adapter, _FakeBedrockRuntimeClient(raises=RuntimeError("boom")))

    with pytest.raises(AdapterError, match="boom"):
        _ = [d async for d in adapter.stream([Message.text("user", "hi")])]


def test_finalize_falls_back_to_unparsed_on_bad_json():
    call = _finalize({"id": "t1", "name": "echo", "args": "{not json"})
    assert call.arguments == {"__unparsed__": "{not json"}


def test_finalize_handles_empty_args():
    call = _finalize({"id": "t1", "name": "echo", "args": ""})
    assert call.arguments == {}


async def test_list_foundation_models_uses_given_credentials(monkeypatch):
    captured_kwargs = {}

    class _FakeBedrockControlPlaneClient:
        def list_foundation_models(self):
            return {
                "modelSummaries": [
                    {"modelId": "anthropic.claude-3-5-sonnet-20241022-v2:0", "modelName": "Claude 3.5 Sonnet"},
                    {"modelId": "amazon.titan-text-express-v1"},
                ]
            }

    def fake_client(service_name, **kwargs):
        assert service_name == "bedrock"
        captured_kwargs.update(kwargs)
        return _FakeBedrockControlPlaneClient()

    monkeypatch.setattr("boto3.client", fake_client)

    class _Creds:
        access_key_id = "AKIA..."
        secret_access_key = "secret"
        session_token = "token"

    models = await list_foundation_models("us-east-1", _Creds())

    assert models == [
        {"model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0", "model_name": "Claude 3.5 Sonnet"},
        {"model_id": "amazon.titan-text-express-v1", "model_name": "amazon.titan-text-express-v1"},
    ]
    assert captured_kwargs["region_name"] == "us-east-1"
    assert captured_kwargs["aws_access_key_id"] == "AKIA..."
