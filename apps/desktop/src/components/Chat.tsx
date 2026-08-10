import { useEffect, useRef, useState } from "react";
import type { ChatEntry } from "../chatTypes";
import type { AttachedFile, ModelInfo } from "../types";
import ToolCallCard from "./ToolCallCard";
import AssistantText from "./AssistantText";

interface Usage {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
}

interface Props {
  entries: ChatEntry[];
  sending: boolean;
  onSend: (wireText: string, displayText: string, attachmentNames?: string[]) => void;
  usage: Usage;
  model: string;
  roles: Record<string, string>;
  models: Record<string, ModelInfo>;
  onSelectModel: (role: string) => void;
  needsProviderKey: boolean;
  onOpenSettings: () => void;
}

function buildWireText(draft: string, attachments: AttachedFile[]): string {
  if (attachments.length === 0) return draft;
  const files = attachments
    .map((a) => {
      if (a.kind === "text") {
        return `--- file: ${a.path} ---\n\`\`\`\n${a.content}\n\`\`\`${a.truncated ? "\n(truncated)" : ""}`;
      }
      // "document" and "unsupported-binary" attachments carry an instruction,
      // not raw content -- a code fence would just be misleading here.
      return `--- file: ${a.path} ---\n${a.content}`;
    })
    .join("\n\n");
  return `${files}\n\n${draft}`;
}

export default function Chat({
  entries,
  sending,
  onSend,
  usage,
  model,
  roles,
  models,
  onSelectModel,
  needsProviderKey,
  onOpenSettings,
}: Props) {
  const [draft, setDraft] = useState("");
  const unboundModels = Object.keys(models).filter((id) => !Object.values(roles).includes(id));
  const [attachments, setAttachments] = useState<AttachedFile[]>([]);
  const [lastAttachmentPath, setLastAttachmentPath] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const canAttach = typeof window !== "undefined" && !!window.harnessDesktop?.pickFiles;

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [entries]);

  async function attachFiles() {
    if (!window.harnessDesktop?.pickFiles) return;
    const picked = await window.harnessDesktop.pickFiles();
    if (picked.length === 0) return;
    setAttachments((prev) => [...prev, ...picked]);
  }

  function removeAttachment(path: string) {
    setAttachments((prev) => prev.filter((a) => a.path !== path));
  }

  function submit() {
    const text = draft.trim();
    if ((!text && attachments.length === 0) || sending) return;
    const wireText = buildWireText(text, attachments);
    const displayText = text || "(see attached file)";
    onSend(wireText, displayText, attachments.map((a) => a.name));
    if (attachments.length > 0) setLastAttachmentPath(attachments[attachments.length - 1].path);
    setDraft("");
    setAttachments([]);
  }

  return (
    <div className="chat">
      <div className="chat-list" ref={listRef}>
        {entries.length === 0 && (
          <div className="chat-empty">
            <div className="chat-empty-title">HARNESS</div>
            <p className="chat-empty-tagline">
              Search the repo, edit files, run tests. Tell me the goal and I&rsquo;ll handle the mechanical parts.
            </p>
            {needsProviderKey && (
              <button className="chat-empty-cta" onClick={onOpenSettings}>
                Connect an LLM provider to get started →
              </button>
            )}
          </div>
        )}
        {entries.map((entry, i) => {
          if (entry.kind === "user") {
            return (
              <div key={i} className="bubble bubble-user">
                {entry.attachments && entry.attachments.length > 0 && (
                  <div className="attachment-chips">
                    {entry.attachments.map((name, j) => (
                      <span key={j} className="attachment-chip">
                        📎 {name}
                      </span>
                    ))}
                  </div>
                )}
                {entry.text}
              </div>
            );
          }
          if (entry.kind === "error") {
            return (
              <div key={i} className="bubble bubble-error">
                {entry.message}
              </div>
            );
          }
          return (
            <div key={i} className="bubble bubble-assistant">
              {entry.segments.map((seg, j) => {
                if (seg.kind === "text") {
                  return <AssistantText key={j} text={seg.text} suggestedPath={lastAttachmentPath} />;
                }
                if (seg.kind === "thinking") return <p key={j} className="thinking">{seg.text}</p>;
                return <ToolCallCard key={j} call={seg.call} />;
              })}
              {entry.streaming && <span className="cursor" />}
            </div>
          );
        })}
      </div>
      <div className="composer">
        {attachments.length > 0 && (
          <div className="attachment-chips attachment-chips-draft">
            {attachments.map((a) => (
              <span
                key={a.path}
                className="attachment-chip"
                title={a.kind === "document" ? `Copied to ${a.workspacePath}` : undefined}
              >
                📎 {a.name}
                <button className="attachment-remove" onClick={() => removeAttachment(a.path)}>
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
        <div className="composer-row">
          {canAttach && (
            <button className="composer-attach" onClick={attachFiles} disabled={sending} title="Attach files">
              +
            </button>
          )}
          <textarea
            className="composer-input"
            rows={1}
            value={draft}
            placeholder="Give the agent a task…"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            disabled={sending}
          />
          <select
            className="composer-model"
            value={model}
            onChange={(e) => onSelectModel(e.target.value)}
            disabled={sending}
            title="Model"
          >
            {Object.entries(roles).map(([role, m]) => (
              <option key={role} value={role}>
                {role} · {m}
              </option>
            ))}
            {unboundModels.length > 0 && (
              <optgroup label="Other registered models">
                {unboundModels.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
          <button
            className="composer-send"
            onClick={submit}
            disabled={sending || (!draft.trim() && attachments.length === 0)}
            title={sending ? "Working…" : "Send"}
          >
            {sending ? "…" : "↑"}
          </button>
        </div>
      </div>
      <div className="usage-footer">
        {usage.input_tokens.toLocaleString()} in / {usage.output_tokens.toLocaleString()} out
        {usage.cost_usd ? ` · $${usage.cost_usd.toFixed(4)}` : ""}
      </div>
    </div>
  );
}
