# Harness Desktop

Native desktop app for the [harness](../../README.md) agent, inspired by
[Hermes Desktop](https://github.com/NousResearch/hermes-agent/tree/main/apps/desktop)'s
architecture: a thin Electron shell, a React renderer, and the agent itself
running as a headless backend process the renderer talks to over a
WebSocket. Scaled down to this project's actual size (milestone 1, no
persistence layer yet) -- chat with live tool calls, a workspace file
browser, and a settings screen for roles/models. No onboarding wizard,
updater, voice, or remote connections; those are Hermes Desktop features this
project doesn't have the underlying support for yet.

## How it works

Three boundaries, same split Hermes Desktop uses:

- **Electron** (`electron/main.ts`) resolves and spawns the Python backend,
  owns the window, and exposes nothing to the renderer except a WebSocket
  URL (via a `contextBridge` preload -- no Node integration in the
  renderer).
- **React** (`src/`) owns the chat transcript, file browser, and settings
  UI. All state is driven by JSON events from the backend; see
  `src/types.ts` for the wire protocol types.
- **The agent** runs as `harness-serve` (`src/harness/runtime/server.py` at
  the repo root) -- the same `Gateway` + tool registry + shim ladder as
  `cli.py`, exposed over a WebSocket instead of printed to a console. One
  connection = one conversation; no state survives a restart yet.

Backend resolution (`electron/main.ts`): prefer the repo's own
`.venv/Scripts/harness-serve.exe` if `uv sync` has already created it,
otherwise fall back to `uv run harness-serve`.

## Development

From the repo root, once (installs Python deps including `websockets`):

```bash
uv sync --all-extras
```

Then, from this directory:

```bash
npm install
npm run dev          # Vite renderer (hot reload) + Electron + backend
```

Other scripts:

```bash
npm run typecheck    # tsc, both the renderer and electron/ configs
npm run build        # vite build (renderer) + tsc (electron main/preload)
npm run start         # launch the last build without rebuilding
npm run dist:win     # build + package a Windows installer (NSIS) via electron-builder
```

Override the backend port with `HARNESS_DESKTOP_PORT` (default `8765`) if
something else is already listening there.

## Known limitations (v1)

- **No streaming tool-call recovery display polish**: for non-native shim
  rungs (grammar/structured/ReAct -- see `models/shim/`), the raw envelope
  text streams to the chat bubble before the tool call is recovered from it.
  Native tool calling (Anthropic, most OpenAI-compatible servers) doesn't
  have this quirk. In practice only native works end-to-end today anyway --
  `json_schema_to_gbnf()` is still a stub.
- **No session persistence**: closing the app drops the conversation.
  `runtime/state.py` (an event-sourced log) is still unimplemented project-wide.
- **No failover**: `Session.run_turn` streams directly from the resolved
  model with no fallback chain, unlike `Gateway.complete()`. A failed call
  surfaces as a chat error bubble.
