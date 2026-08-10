import { useMemo, useState } from "react";
import type { ModelInfo, ServerEvent } from "../types";
import type { HarnessClient } from "../ws";
import ApiKeys, { friendlyProviderName } from "./ApiKeys";
import { AzureOpenAI, AwsBedrock } from "./CloudProviders";

interface Props {
  client: HarnessClient;
  roles: Record<string, string>;
  models: Record<string, ModelInfo>;
  selectedModel: string;
  onSelectModel: (model: string) => void;
}

const DEFAULT_FORM = {
  id: "",
  model: "",
  baseUrl: "http://localhost:11434/v1",
  contextWindow: "32768",
  nativeTools: true,
  apiKey: "",
};

function deriveEnvVarName(id: string): string {
  const base = id.toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  return base.endsWith("_API_KEY") ? base : `${base}_API_KEY`;
}

export default function Settings({ client, roles, models, selectedModel, onSelectModel }: Props) {
  const [form, setForm] = useState(DEFAULT_FORM);
  const [status, setStatus] = useState<"idle" | "pending" | "success" | "error">("idle");
  const [statusMessage, setStatusMessage] = useState("");

  const providerKeys = useMemo(() => {
    const envVars = new Set<string>();
    for (const info of Object.values(models)) {
      if (info.api_key_env) envVars.add(info.api_key_env);
    }
    return Array.from(envVars).map((envVar) => ({ envVar, label: friendlyProviderName(envVar) }));
  }, [models]);

  function submitAddModel() {
    if (!form.id.trim() || !form.model.trim()) return;
    setStatus("pending");
    const addedId = form.id.trim();
    const apiKeyValue = form.apiKey.trim();
    const envVar = apiKeyValue ? deriveEnvVarName(addedId) : undefined;
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "ready" && event.type !== "error") return;
      off();
      if (event.type === "ready") {
        if (envVar && apiKeyValue) {
          window.harnessDesktop?.setApiKey?.(envVar, apiKeyValue);
        }
        setStatus("success");
        setStatusMessage(`Registered ${addedId}. Select it from the chat composer.`);
        setForm(DEFAULT_FORM);
      } else {
        setStatus("error");
        setStatusMessage(event.message);
      }
    });
    client.addModel({
      id: addedId,
      provider: "openai_compat",
      model: form.model.trim(),
      base_url: form.baseUrl.trim(),
      context_window: Number(form.contextWindow) || 32768,
      native_tools: form.nativeTools,
      structured_output: true,
      ...(envVar ? { api_key_env: envVar } : {}),
    });
  }

  return (
    <div className="settings">
      <section>
        <h2>Connect an LLM provider</h2>
        <p className="muted">
          Paste an API key to use a hosted model (Anthropic, OpenAI, or anything else you&rsquo;ve registered
          below). Keys are encrypted on disk via your OS keychain and only ever handed to the local backend
          process -- never sent anywhere else.
        </p>
        <ApiKeys providerKeys={providerKeys} />
      </section>

      <section>
        <h2>Sign in with a cloud account</h2>
        <p className="muted">
          For Azure OpenAI and AWS Bedrock, an account sign-in is genuinely available -- no API key needed.
        </p>
        <AzureOpenAI client={client} />
        <AwsBedrock client={client} />
      </section>

      <section>
        <h2>Active role</h2>
        <p className="muted">Which role the chat composer sends messages as.</p>
        <select value={selectedModel} onChange={(e) => onSelectModel(e.target.value)}>
          {Object.entries(roles).map(([role, model]) => (
            <option key={role} value={role}>
              {role} → {model}
            </option>
          ))}
        </select>
      </section>

      <section>
        <h2>Add a model (Ollama, or any other OpenAI-compatible service)</h2>
        <p className="muted">
          For Ollama: run <code>ollama pull &lt;tag&gt;</code>, then enter that tag below -- its OpenAI-compatible
          API serves it at the default base URL already filled in. For a hosted provider (Mistral, Groq,
          Together, etc.), point the base URL at their endpoint and paste an API key -- it&rsquo;ll show up
          above the next time you open this tab.
        </p>
        <div className="add-model-form">
          <label>
            Harness ID
            <input
              type="text"
              placeholder="local/llama3.1"
              value={form.id}
              onChange={(e) => setForm({ ...form, id: e.target.value })}
            />
          </label>
          <label>
            Model tag
            <input
              type="text"
              placeholder="llama3.1:8b"
              value={form.model}
              onChange={(e) => setForm({ ...form, model: e.target.value })}
            />
          </label>
          <label>
            Base URL
            <input
              type="text"
              value={form.baseUrl}
              onChange={(e) => setForm({ ...form, baseUrl: e.target.value })}
            />
          </label>
          <label>
            Context window
            <input
              type="number"
              value={form.contextWindow}
              onChange={(e) => setForm({ ...form, contextWindow: e.target.value })}
            />
          </label>
          <label>
            API key (optional -- for a hosted provider)
            <input
              type="password"
              placeholder="Leave blank for a local server"
              value={form.apiKey}
              onChange={(e) => setForm({ ...form, apiKey: e.target.value })}
            />
          </label>
          <label className="add-model-checkbox">
            <input
              type="checkbox"
              checked={form.nativeTools}
              onChange={(e) => setForm({ ...form, nativeTools: e.target.checked })}
            />
            Native tool calling
          </label>
          <button onClick={submitAddModel} disabled={status === "pending" || !form.id.trim() || !form.model.trim()}>
            {status === "pending" ? "Adding…" : "Add model"}
          </button>
        </div>
        {status === "success" && <p className="add-model-status add-model-ok">{statusMessage}</p>}
        {status === "error" && <p className="add-model-status add-model-error">{statusMessage}</p>}
      </section>

      <section>
        <h2>Roles</h2>
        <table>
          <thead>
            <tr>
              <th>Role</th>
              <th>Model</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(roles).map(([role, model]) => (
              <tr key={role}>
                <td>{role}</td>
                <td>{model}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Registered models</h2>
        <table>
          <thead>
            <tr>
              <th>Model</th>
              <th>Provider</th>
              <th>Where</th>
              <th>Context</th>
              <th>Native tools</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(models).map(([id, info]) => (
              <tr key={id}>
                <td>{id}</td>
                <td>{info.provider}</td>
                <td>{info.local ? "local" : "hosted"}</td>
                <td>{info.context_window.toLocaleString()}</td>
                <td>{info.native_tools ? "yes" : "no"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
