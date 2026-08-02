import { useState } from "react";
import type { ModelInfo, ServerEvent } from "../types";
import type { HarnessClient } from "../ws";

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
};

export default function Settings({ client, roles, models, selectedModel, onSelectModel }: Props) {
  const [form, setForm] = useState(DEFAULT_FORM);
  const [status, setStatus] = useState<"idle" | "pending" | "success" | "error">("idle");
  const [statusMessage, setStatusMessage] = useState("");

  function submitAddModel() {
    if (!form.id.trim() || !form.model.trim()) return;
    setStatus("pending");
    const addedId = form.id.trim();
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type !== "ready" && event.type !== "error") return;
      off();
      if (event.type === "ready") {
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
    });
  }

  return (
    <div className="settings">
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
        <h2>Add a local model (e.g. via Ollama)</h2>
        <p className="muted">
          Registers an OpenAI-compatible endpoint. For Ollama: run <code>ollama pull &lt;tag&gt;</code>, then
          enter that tag below -- Ollama's own OpenAI-compatible API serves it at the default base URL already
          filled in.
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
