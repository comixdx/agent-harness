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
  const [ollamaStatus, setOllamaStatus] = useState<"idle" | "checking" | "done">("idle");
  const [ollamaAvailable, setOllamaAvailable] = useState(false);
  const [ollamaModels, setOllamaModels] = useState<string[]>([]);

  const providerKeys = useMemo(() => {
    const envVars = new Set<string>();
    for (const info of Object.values(models)) {
      if (info.api_key_env) envVars.add(info.api_key_env);
    }
    return Array.from(envVars).map((envVar) => ({ envVar, label: friendlyProviderName(envVar) }));
  }, [models]);

  function registerModel(
    id: string,
    fields: Record<string, unknown>,
    apiKeyEnv?: string,
    apiKeyValue?: string,
    onSuccess?: () => void,
  ) {
    setStatus("pending");
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "ready" && event.type !== "error") return;
      off();
      if (event.type === "ready") {
        if (apiKeyEnv && apiKeyValue) {
          window.harnessDesktop?.setApiKey?.(apiKeyEnv, apiKeyValue);
        }
        setStatus("success");
        setStatusMessage(`Registered ${id}. Select it from the chat composer.`);
        onSuccess?.();
      } else {
        setStatus("error");
        setStatusMessage(event.message);
      }
    });
    client.addModel({ id, ...fields, ...(apiKeyEnv ? { api_key_env: apiKeyEnv } : {}) });
  }

  function submitAddModel() {
    if (!form.id.trim() || !form.model.trim()) return;
    const addedId = form.id.trim();
    const apiKeyValue = form.apiKey.trim();
    const envVar = apiKeyValue ? deriveEnvVarName(addedId) : undefined;
    registerModel(
      addedId,
      {
        provider: "openai_compat",
        model: form.model.trim(),
        base_url: form.baseUrl.trim(),
        context_window: Number(form.contextWindow) || 32768,
        native_tools: form.nativeTools,
        structured_output: true,
      },
      envVar,
      apiKeyValue,
      () => setForm(DEFAULT_FORM),
    );
  }

  async function detectOllama() {
    setOllamaStatus("checking");
    const result = await window.harnessDesktop?.detectOllama?.();
    setOllamaAvailable(result?.available ?? false);
    setOllamaModels(result?.models ?? []);
    setOllamaStatus("done");
  }

  function addOllamaModel(tag: string) {
    registerModel(`ollama/${tag}`, {
      provider: "openai_compat",
      model: tag,
      base_url: "http://localhost:11434/v1",
      context_window: 32768,
      native_tools: true,
      structured_output: true,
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
        <div className="ollama-detect">
          <button onClick={detectOllama} disabled={ollamaStatus === "checking"}>
            {ollamaStatus === "checking" ? "Checking…" : "Autodetect Ollama"}
          </button>
          {ollamaStatus === "done" && !ollamaAvailable && (
            <p className="add-model-status add-model-error">
              Couldn&rsquo;t reach Ollama at localhost:11434 -- make sure it&rsquo;s running.
            </p>
          )}
          {ollamaStatus === "done" && ollamaAvailable && ollamaModels.length === 0 && (
            <p className="muted">Ollama is running but has no models pulled yet.</p>
          )}
          {ollamaStatus === "done" && ollamaAvailable && ollamaModels.length > 0 && (
            <ul className="cloud-provider-list">
              {ollamaModels.map((tag) => {
                const id = `ollama/${tag}`;
                const alreadyAdded = id in models;
                return (
                  <li key={tag}>
                    <span>{tag}</span>
                    <button onClick={() => addOllamaModel(tag)} disabled={alreadyAdded || status === "pending"}>
                      {alreadyAdded ? "Added" : "Add"}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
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
