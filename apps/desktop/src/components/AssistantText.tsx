import { useState } from "react";

interface Props {
  text: string;
  suggestedPath: string | null;
}

interface Chunk {
  kind: "text" | "code";
  content: string;
  lang?: string;
}

const CODE_FENCE = /```(\w*)\n?([\s\S]*?)```/g;

function splitCodeBlocks(text: string): Chunk[] {
  const chunks: Chunk[] = [];
  let last = 0;
  for (const match of text.matchAll(CODE_FENCE)) {
    const start = match.index ?? 0;
    if (start > last) chunks.push({ kind: "text", content: text.slice(last, start) });
    chunks.push({ kind: "code", content: match[2], lang: match[1] || undefined });
    last = start + match[0].length;
  }
  if (last < text.length) chunks.push({ kind: "text", content: text.slice(last) });
  return chunks;
}

function CodeBlock({ content, lang, suggestedPath }: { content: string; lang?: string; suggestedPath: string | null }) {
  const [savedTo, setSavedTo] = useState<string | null>(null);
  const canSave = typeof window !== "undefined" && !!window.harnessDesktop?.saveFile;

  async function save() {
    if (!window.harnessDesktop?.saveFile) return;
    const target = suggestedPath ?? "untitled.txt";
    const result = await window.harnessDesktop.saveFile(target, content);
    if (result) setSavedTo(result);
  }

  return (
    <div className="code-block">
      {lang && <div className="code-block-lang">{lang}</div>}
      <pre>
        <code>{content}</code>
      </pre>
      {canSave && (
        <div className="code-block-actions">
          <button onClick={save}>
            {suggestedPath ? `Save to ${suggestedPath}` : "Save as…"}
          </button>
          {savedTo && <span className="code-block-saved">Saved to {savedTo}</span>}
        </div>
      )}
    </div>
  );
}

export default function AssistantText({ text, suggestedPath }: Props) {
  const chunks = splitCodeBlocks(text);
  return (
    <>
      {chunks.map((chunk, i) =>
        chunk.kind === "code" ? (
          <CodeBlock key={i} content={chunk.content} lang={chunk.lang} suggestedPath={suggestedPath} />
        ) : (
          chunk.content.split("\n\n").filter(Boolean).map((para, j) => <p key={`${i}-${j}`}>{para}</p>)
        ),
      )}
    </>
  );
}
