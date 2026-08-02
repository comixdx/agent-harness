import asyncio

import httpx
import orjson

from harness.models.gateway import Gateway
from harness.tools import builtin  # noqa: F401  (registers tools on import)
from harness.tools.registry import registry

SSE = [
  b'data: {"type":"message_start","message":{"usage":{"input_tokens":42}}}',
  b'data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"tu_1","name":"read_file"}}',
  b'data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\\"path\\":"}}',
  b'data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"\\"app.py\\"}"}}',
  b'data: {"type":"content_block_stop","index":0}',
  b'data: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":17}}',
]

def handler(request):
    body = orjson.loads(request.content)
    assert "tools" in body, "tools missing from request"
    assert body["tools"][0]["name"] == "read_file"
    assert "input_schema" in body["tools"][0]
    return httpx.Response(200, content=b"\n\n".join(SSE), headers={"content-type":"text/event-stream"})

async def main():
    g = Gateway()
    caps = g.resolve("anthropic/haiku-4-5")
    from harness.models.adapters.anthropic import AnthropicAdapter
    g._adapters[caps.id] = AnthropicAdapter(caps, httpx.AsyncClient(
        base_url="https://api.anthropic.com", transport=httpx.MockTransport(handler)))
    print(f"{caps.id} -> {g.strategy(caps).name} ({'local' if caps.local else 'hosted'})")
    r = await g.complete("anthropic/haiku-4-5", [__import__("harness.ir",fromlist=["Message"]).Message.text("user","read app.py")],
                         registry.specs("act"), system="be brief")
    call = r.message.tool_calls[0]
    print("tool_call:", call.name, call.arguments, "stop:", r.stop_reason)
    print("usage:", r.usage.input_tokens, "in /", r.usage.output_tokens, "out")
    await g.aclose()

asyncio.run(main())
