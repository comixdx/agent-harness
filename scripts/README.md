# Manual checks

Standalone scripts (not pytest) that exercise the adapters against mocked
transports. No API key needed, no network.

    uv run python scripts/check_anthropic_mock.py     # tools encoding, streamed tool_use, usage
    uv run python scripts/check_openai_roundtrip.py   # 3-message tool round trip, no null content

Both caught real bugs: the duplicate `tools` argument and the null `content`
field Ollama rejects. Run them after touching anything in models/adapters/.
