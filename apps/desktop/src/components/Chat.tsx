import { useEffect, useRef, useState } from "react";
import type { ChatEntry } from "../chatTypes";
import ToolCallCard from "./ToolCallCard";

interface Usage {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
}

interface Props {
  entries: ChatEntry[];
  sending: boolean;
  onSend: (text: string) => void;
  usage: Usage;
  model: string;
}

export default function Chat({ entries, sending, onSend, usage, model }: Props) {
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [entries]);

  function submit() {
    const text = draft.trim();
    if (!text || sending) return;
    onSend(text);
    setDraft("");
  }

  return (
    <div className="chat">
      <div className="chat-list" ref={listRef}>
        {entries.length === 0 && (
          <div className="chat-empty">Ask the agent to do something in this workspace.</div>
        )}
        {entries.map((entry, i) => {
          if (entry.kind === "user") {
            return (
              <div key={i} className="bubble bubble-user">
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
                if (seg.kind === "text") return <p key={j}>{seg.text}</p>;
                if (seg.kind === "thinking") return <p key={j} className="thinking">{seg.text}</p>;
                return <ToolCallCard key={j} call={seg.call} />;
              })}
              {entry.streaming && <span className="cursor" />}
            </div>
          );
        })}
      </div>
      <div className="composer">
        <textarea
          value={draft}
          placeholder={`Message (${model})…`}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          disabled={sending}
        />
        <button onClick={submit} disabled={sending || !draft.trim()}>
          {sending ? "Working…" : "Send"}
        </button>
      </div>
      <div className="usage-footer">
        {usage.input_tokens.toLocaleString()} in / {usage.output_tokens.toLocaleString()} out
        {usage.cost_usd ? ` · $${usage.cost_usd.toFixed(4)}` : ""}
      </div>
    </div>
  );
}
