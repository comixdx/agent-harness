import asyncio

import httpx
import orjson

from harness.ir import Message, ToolCallBlock, ToolResultBlock
from harness.models.adapters.openai_compat import OpenAICompatAdapter
from harness.models.capabilities import ModelRegistry

seen = {}
def handler(request):
    body = orjson.loads(request.content)
    seen["msgs"] = body["messages"]
    for m in body["messages"]:
        assert m.get("content") is not None, f"null content in {m}"
    sse = b'data: {"choices":[{"delta":{"content":"done"},"finish_reason":"stop"}]}\n\ndata: [DONE]'
    return httpx.Response(200, content=sse, headers={"content-type":"text/event-stream"})

async def main():
    caps = ModelRegistry.load().get("local/ollama-qwen3")
    a = OpenAICompatAdapter(caps, httpx.AsyncClient(base_url="http://x/v1", transport=httpx.MockTransport(handler)))
    convo = [
        Message.text("user", "read app.py"),
        Message(role="assistant", content=[ToolCallBlock(id="c1", name="read_file", arguments={"path":"app.py"})]),
        Message.tool_results([ToolResultBlock(call_id="c1", content="print('hi')")]),
    ]
    async for d in a.stream(convo, None): pass
    for m in seen["msgs"]:
        print(m["role"], "| content=" + repr(m["content"]), "| tool_calls" if m.get("tool_calls") else "")
    await a.aclose()
asyncio.run(main())
