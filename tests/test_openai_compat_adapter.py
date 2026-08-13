import httpx
import respx

from harness.ir import Message
from harness.models.adapters.openai_compat import OpenAICompatAdapter
from harness.models.capabilities import ModelCaps


def _caps(**overrides) -> ModelCaps:
    fields = {
        "id": "local/test",
        "provider": "openai_compat",
        "model": "test-model",
        "base_url": "http://localhost:11434/v1",
        "context_window": 32768,
        "native_tools": True,
        **overrides,
    }
    return ModelCaps(**fields)


async def _stream_deltas(sse_body: bytes):
    with respx.mock:
        respx.post("http://localhost:11434/v1/chat/completions").mock(
            return_value=httpx.Response(200, content=sse_body, headers={"content-type": "text/event-stream"})
        )
        adapter = OpenAICompatAdapter(_caps())
        deltas = [d async for d in adapter.stream([Message.text("user", "hi")])]
        await adapter.aclose()
    return deltas


async def test_ollama_style_reasoning_field_becomes_thinking_delta():
    sse_body = (
        b'data: {"choices":[{"delta":{"reasoning":"let me think"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"the answer"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
        b'"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\n'
        b"data: [DONE]\n\n"
    )

    deltas = await _stream_deltas(sse_body)

    thinking = [d for d in deltas if d.kind == "thinking"]
    assert [d.text for d in thinking] == ["let me think"]
    text = [d for d in deltas if d.kind == "text"]
    assert [d.text for d in text] == ["the answer"]


async def test_deepseek_style_reasoning_content_field_becomes_thinking_delta():
    sse_body = (
        b'data: {"choices":[{"delta":{"reasoning_content":"pondering"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
        b"data: [DONE]\n\n"
    )

    deltas = await _stream_deltas(sse_body)

    thinking = [d for d in deltas if d.kind == "thinking"]
    assert [d.text for d in thinking] == ["pondering"]


async def test_no_reasoning_field_produces_no_thinking_delta():
    sse_body = (
        b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
        b"data: [DONE]\n\n"
    )

    deltas = await _stream_deltas(sse_body)

    assert not any(d.kind == "thinking" for d in deltas)
