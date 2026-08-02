# harness

Model-agnostic agentic harness with graph-first retrieval.

## What exists

| Path | State |
|---|---|
| `ir.py` | done — canonical message/tool IR |
| `models/capabilities.py` + `models.toml` | done — caps registry, role bindings, fallbacks |
| `models/shim/` | ladder done; `json_schema_to_gbnf()` stubbed |
| `models/adapters/openai_compat.py` | done — llama.cpp, vLLM, Ollama, OpenAI |
| `models/adapters/anthropic.py` | done — Messages API + Models API discovery |
| `models/gateway.py` | done — routing, failover, ledger |
| `tools/registry.py` + `tools/builtin/fs.py` | done — read_file, write_file (validates on write), bash |
| `context/retrieval.py` + `tools/builtin/graph.py` | done — `GraphPort` over the `graphify` CLI (graph_query/path/explain/refresh); lazy local build, no LLM key needed |
| `cli.py` | done — minimal loop |
| `runtime/server.py` + `apps/desktop/` | done — WebSocket agent server (`harness-serve`) + Electron/React desktop app: chat with live tool calls, file browser, settings. See [`apps/desktop/README.md`](apps/desktop/README.md) |
| `runtime/state.py`, `eval/` | empty — next |

## Run

```bash
uv sync --all-extras
uv run harness "list the python files and count the lines" -m anthropic/haiku-4-5
uv run harness "same task" -m local/qwen3-8b     # needs json_schema_to_gbnf first
uv run pytest -q
```

Graph-first retrieval (`graph_query`/`graph_path`/`graph_explain`/`graph_refresh`)
needs the `graphify` CLI on `PATH`: `uv tool install graphifyy` (one-time, outside
this project's venv). Without it, those tools return a clear error and the model
falls back to `read_file`/`bash`. The graph is built lazily on first call --
local tree-sitter parse, `--code-only`, no API key -- and cached at
`graphify-out/graph.json`.

Desktop app (chat + file browser + settings, inspired by Hermes Desktop):
see [`apps/desktop/README.md`](apps/desktop/README.md).

## Milestone 1 exit criteria

The same task runs against a local model and a hosted one, taking different
rungs of the shim ladder, with zero provider branching outside `models/`:

```bash
grep -rn 'provider ==\|"anthropic"\|"ollama"' src/harness/runtime src/harness/context src/harness/tools
# must return nothing
```

## Next

1. `json_schema_to_gbnf()` — object/string/number/enum/array subset.
2. `runtime/state.py` — event-sourced JSONL; the eval replayer reads the same log.
3. `serve.py` — expose an OpenAI-compatible endpoint so graphify's semantic pass
   points at this gateway via `OPENAI_BASE_URL`, unifying model policy and ledger.


## Fixes applied after first run

Four bugs found by actually running the loop, each at a boundary the previous
test never reached:

1. `NativeStrategy.request_kwargs` returned `{"tools": ...}` while the gateway
   also passed tools positionally -> `TypeError`. Now returns `{}`.
2. `ModelCaps.local` keyed off missing pricing, mislabelling hosted models.
   Now keys off `api_key_env`.
3. OpenAI-compat encoder sent `"content": None` on tool-call turns. OpenAI
   tolerates it; Ollama returns `invalid message content type: <nil>`.
   Now sends `""`.
4. `write_file` reported success on syntactically broken output. It now parses
   .py/.json/.toml after writing and returns the error as the tool result, so
   the model gets a turn to repair it.

Note on (4): constrained decoding does NOT prevent this class of bug. A model
can emit perfectly well-formed JSON whose *content* is broken code. Grammar
constrains structure; only verification catches semantics.

## Known Windows gaps

- `bash` tool dispatches to `cmd.exe`. Swap to
  `create_subprocess_exec("powershell", "-NoProfile", "-Command", args.command)`.
- `WORKSPACE = Path.cwd()` is captured at import time.
- No compaction yet: a 32k local model will overflow on real files.
