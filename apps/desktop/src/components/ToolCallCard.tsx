import type { ToolCallEntry } from "../chatTypes";

export default function ToolCallCard({ call }: { call: ToolCallEntry }) {
  const status = !call.result ? "running" : call.result.isError ? "error" : "done";
  return (
    <div className={`tool-card tool-${status}`}>
      <div className="tool-card-head">
        <span className="tool-name">{call.name}</span>
        {call.recovered && <span className="tool-recovered">recovered</span>}
        <span className="tool-status">
          {status === "running" ? "running…" : status === "error" ? "error" : "done"}
        </span>
      </div>
      <pre className="tool-args">{JSON.stringify(call.arguments)}</pre>
      {call.result && <pre className="tool-result">{call.result.content}</pre>}
    </div>
  );
}
