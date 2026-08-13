import { useEffect, useRef, useState } from "react";

interface Props {
  text: string;
  startedAt: number;
  endedAt: number | null;
}

export default function ThinkingBlock({ text, startedAt, endedAt }: Props) {
  const live = endedAt == null;
  const [expanded, setExpanded] = useState(true);
  const [, tick] = useState(0);
  const autoCollapsed = useRef(false);

  // Tick once a second while still streaming, purely to keep the "Ns" label
  // live -- no state actually depends on it.
  useEffect(() => {
    if (!live) return;
    const id = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, [live]);

  // Auto-collapse the instant thinking finishes, once -- keeps a long
  // reasoning block from permanently dominating the transcript, but a user
  // who manually reopens it afterward keeps their choice.
  useEffect(() => {
    if (!live && !autoCollapsed.current) {
      autoCollapsed.current = true;
      setExpanded(false);
    }
  }, [live]);

  const elapsedSeconds = Math.max(0, Math.round(((endedAt ?? Date.now()) - startedAt) / 1000));
  const label = live ? `Thinking… ${elapsedSeconds}s` : `Thought for ${elapsedSeconds}s`;
  const paragraphs = text.split(/\n{2,}/).filter((p) => p.trim());

  return (
    <div className={`thinking-block${live ? " thinking-active" : ""}`}>
      <button className="thinking-header" onClick={() => setExpanded((e) => !e)}>
        <span className="thinking-icon" aria-hidden="true">
          🧠
        </span>
        <span className="thinking-label">{label}</span>
        <span className={`thinking-chevron${expanded ? " open" : ""}`} aria-hidden="true">
          ▾
        </span>
      </button>
      {expanded && (
        <div className="thinking-body">
          {paragraphs.length > 0 ? paragraphs.map((p, i) => <p key={i}>{p}</p>) : <p>{text}</p>}
        </div>
      )}
    </div>
  );
}
