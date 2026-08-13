import { useEffect, useMemo, useReducer, useState } from "react";
import { HarnessClient } from "./ws";
import type { ModelInfo, ServerEvent } from "./types";
import { chatReducer, type ChatEntry } from "./chatTypes";
import Sidebar from "./components/Sidebar";
import Chat from "./components/Chat";
import Settings from "./components/Settings";

type Tab = "chat" | "settings";

interface Usage {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
}

export default function App() {
  const client = useMemo(() => new HarnessClient(), []);
  const [connected, setConnected] = useState(false);
  const [roles, setRoles] = useState<Record<string, string>>({});
  const [models, setModels] = useState<Record<string, ModelInfo>>({});
  const [selectedModel, setSelectedModel] = useState("plan");
  const [tab, setTab] = useState<Tab>("chat");
  const [entries, dispatch] = useReducer(chatReducer, [] as ChatEntry[]);
  const [sending, setSending] = useState(false);
  const [lastActivityAt, setLastActivityAt] = useState<number | null>(null);
  const [usage, setUsage] = useState<Usage>({ input_tokens: 0, output_tokens: 0, cost_usd: 0 });
  const [configuredKeys, setConfiguredKeys] = useState<string[]>([]);

  useEffect(() => {
    // Settings manages saving/clearing keys itself; re-check whenever the
    // user comes back to Chat so the "connect a provider" nudge clears once
    // they've actually added one, without wiring cross-component state.
    if (tab === "chat") window.harnessDesktop?.listApiKeys?.().then(setConfiguredKeys);
  }, [tab]);

  useEffect(() => {
    const offStatus = client.onStatus(setConnected);
    const offEvent = client.onEvent((event: ServerEvent) => {
      // Any event but the initial handshake means the backend is actively
      // working a turn -- used to detect long silent gaps (a local model
      // "thinking" with nothing streamed) vs. a genuinely stalled UI.
      if (event.type !== "ready") setLastActivityAt(Date.now());
      switch (event.type) {
        case "ready":
          setRoles(event.roles);
          setModels(event.models);
          break;
        case "text_delta":
          dispatch({ type: "text_delta", text: event.text });
          break;
        case "thinking_delta":
          dispatch({ type: "thinking_delta", text: event.text });
          break;
        case "tool_call":
          dispatch({
            type: "tool_call",
            call: {
              id: event.id,
              name: event.name,
              arguments: event.arguments,
              recovered: event.recovered,
            },
          });
          break;
        case "tool_result":
          dispatch({
            type: "tool_result",
            callId: event.call_id,
            content: event.content,
            isError: event.is_error,
          });
          break;
        case "reset_ok":
          break;
        case "usage":
          setUsage((prev) => ({
            input_tokens: prev.input_tokens + event.input_tokens,
            output_tokens: prev.output_tokens + event.output_tokens,
            cost_usd: (prev.cost_usd ?? 0) + (event.cost_usd ?? 0),
          }));
          break;
        case "turn_done":
          dispatch({ type: "turn_done" });
          setSending(false);
          setLastActivityAt(null);
          break;
        case "error":
          dispatch({ type: "error", message: event.message });
          setSending(false);
          setLastActivityAt(null);
          break;
      }
    });
    return () => {
      offStatus();
      offEvent();
    };
    // `client` is a stable singleton for the component's lifetime (useMemo).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleSend(wireText: string, displayText: string, attachmentNames?: string[]) {
    dispatch({ type: "user_message", text: displayText, attachments: attachmentNames });
    setSending(true);
    setLastActivityAt(Date.now());
    client.chat(wireText, selectedModel);
  }

  function handleNewSession() {
    dispatch({ type: "reset" });
    setUsage({ input_tokens: 0, output_tokens: 0, cost_usd: 0 });
    setSending(false);
    setLastActivityAt(null);
    client.reset();
    setTab("chat");
  }

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") {
        e.preventDefault();
        handleNewSession();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const hostedEnvVars = new Set(
    Object.values(models)
      .map((m) => m.api_key_env)
      .filter((env): env is string => !!env),
  );
  const needsProviderKey =
    hostedEnvVars.size > 0 && !configuredKeys.some((env) => hostedEnvVars.has(env));

  return (
    <div className="app">
      <Sidebar tab={tab} onTab={setTab} connected={connected} onNewSession={handleNewSession} />
      <main className="main">
        {tab === "chat" && (
          <Chat
            entries={entries}
            sending={sending}
            lastActivityAt={lastActivityAt}
            onSend={handleSend}
            usage={usage}
            model={selectedModel}
            roles={roles}
            models={models}
            onSelectModel={setSelectedModel}
            needsProviderKey={needsProviderKey}
            onOpenSettings={() => setTab("settings")}
          />
        )}
        {tab === "settings" && (
          <Settings
            client={client}
            roles={roles}
            models={models}
            selectedModel={selectedModel}
            onSelectModel={setSelectedModel}
          />
        )}
      </main>
    </div>
  );
}
