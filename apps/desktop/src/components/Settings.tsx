import type { ModelInfo } from "../types";

interface Props {
  roles: Record<string, string>;
  models: Record<string, ModelInfo>;
  selectedModel: string;
  onSelectModel: (model: string) => void;
}

export default function Settings({ roles, models, selectedModel, onSelectModel }: Props) {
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
