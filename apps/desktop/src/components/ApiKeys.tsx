import { useEffect, useState } from "react";

export interface ProviderKey {
  envVar: string;
  label: string;
}

const FRIENDLY_NAMES: Record<string, string> = {
  ANTHROPIC_API_KEY: "Anthropic (Claude)",
  OPENAI_API_KEY: "OpenAI",
};

export function friendlyProviderName(envVar: string): string {
  if (FRIENDLY_NAMES[envVar]) return FRIENDLY_NAMES[envVar];
  const words = envVar.replace(/_API_KEY$/, "").split("_").filter(Boolean);
  return words.map((w) => w[0] + w.slice(1).toLowerCase()).join(" ") || envVar;
}

interface Props {
  providerKeys: ProviderKey[];
}

export default function ApiKeys({ providerKeys }: Props) {
  const [configured, setConfigured] = useState<Set<string>>(new Set());
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const available = typeof window !== "undefined" && !!window.harnessDesktop?.listApiKeys;

  useEffect(() => {
    if (!available) return;
    window.harnessDesktop!.listApiKeys!().then((names) => {
      setConfigured(new Set(names));
      setLoaded(true);
    });
  }, [available]);

  async function save(envVar: string) {
    const value = (drafts[envVar] ?? "").trim();
    if (!value || !window.harnessDesktop?.setApiKey) return;
    setBusy(envVar);
    await window.harnessDesktop.setApiKey(envVar, value);
    setConfigured((prev) => new Set(prev).add(envVar));
    setDrafts((prev) => ({ ...prev, [envVar]: "" }));
    setBusy(null);
  }

  async function clear(envVar: string) {
    if (!window.harnessDesktop?.clearApiKey) return;
    setBusy(envVar);
    await window.harnessDesktop.clearApiKey(envVar);
    setConfigured((prev) => {
      const next = new Set(prev);
      next.delete(envVar);
      return next;
    });
    setBusy(null);
  }

  if (!available) {
    return (
      <p className="muted">
        Key management is only available in the desktop app. Outside it, set the provider&rsquo;s environment
        variable yourself (e.g. <code>ANTHROPIC_API_KEY</code>) before launching.
      </p>
    );
  }

  if (providerKeys.length === 0) {
    return <p className="muted">No hosted models are registered yet, so nothing needs a key.</p>;
  }

  return (
    <div className="api-keys">
      {providerKeys.map(({ envVar, label }) => {
        const isSet = configured.has(envVar);
        return (
          <div key={envVar} className="api-key-row">
            <div className="api-key-label">
              <span>{label}</span>
              <span className={`api-key-badge${isSet ? " api-key-set" : ""}`}>
                {loaded ? (isSet ? "Connected" : "Not connected") : "…"}
              </span>
            </div>
            <input
              type="password"
              placeholder={isSet ? "Replace saved key" : "Paste API key"}
              value={drafts[envVar] ?? ""}
              onChange={(e) => setDrafts({ ...drafts, [envVar]: e.target.value })}
              disabled={busy === envVar}
            />
            <button onClick={() => save(envVar)} disabled={busy === envVar || !(drafts[envVar] ?? "").trim()}>
              {busy === envVar ? "Saving…" : "Connect"}
            </button>
            {isSet && (
              <button className="api-key-clear" onClick={() => clear(envVar)} disabled={busy === envVar}>
                Remove
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
