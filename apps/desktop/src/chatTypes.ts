export interface ToolCallEntry {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  recovered: boolean;
  result?: { content: string; isError: boolean };
}

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "thinking"; text: string; startedAt: number; endedAt: number | null }
  | { kind: "tool"; call: ToolCallEntry };

export type ChatEntry =
  | { kind: "user"; text: string; attachments?: string[] }
  | { kind: "assistant"; segments: Segment[]; streaming: boolean }
  | { kind: "error"; message: string };

export type ChatAction =
  | { type: "user_message"; text: string; attachments?: string[] }
  | { type: "text_delta"; text: string }
  | { type: "thinking_delta"; text: string }
  | { type: "tool_call"; call: ToolCallEntry }
  | { type: "tool_result"; callId: string; content: string; isError: boolean }
  | { type: "turn_done" }
  | { type: "error"; message: string }
  | { type: "reset" };

// A thinking segment closes (gets its endedAt stamped) the moment anything
// else starts after it -- another segment kind, or the turn finishing. Until
// then it's still "live" and its elapsed time keeps counting up in the UI.
function closeOpenThinking(segments: Segment[]): Segment[] {
  const last = segments[segments.length - 1];
  if (last?.kind === "thinking" && last.endedAt == null) {
    return [...segments.slice(0, -1), { ...last, endedAt: Date.now() }];
  }
  return segments;
}

export function chatReducer(entries: ChatEntry[], action: ChatAction): ChatEntry[] {
  switch (action.type) {
    case "user_message":
      return [...entries, { kind: "user", text: action.text, attachments: action.attachments }];

    case "text_delta":
    case "thinking_delta": {
      const segKind = action.type === "text_delta" ? "text" : "thinking";
      const last = entries[entries.length - 1];
      if (last?.kind === "assistant" && last.streaming) {
        const segs = last.segments;
        const lastSeg = segs[segs.length - 1];
        if (lastSeg && lastSeg.kind === segKind) {
          const grown: Segment = { ...lastSeg, text: lastSeg.text + action.text } as Segment;
          return [...entries.slice(0, -1), { ...last, segments: [...segs.slice(0, -1), grown] }];
        }
        const newSeg: Segment =
          segKind === "thinking"
            ? { kind: "thinking", text: action.text, startedAt: Date.now(), endedAt: null }
            : { kind: "text", text: action.text };
        return [...entries.slice(0, -1), { ...last, segments: [...closeOpenThinking(segs), newSeg] }];
      }
      const newSeg: Segment =
        segKind === "thinking"
          ? { kind: "thinking", text: action.text, startedAt: Date.now(), endedAt: null }
          : { kind: "text", text: action.text };
      return [...entries, { kind: "assistant", streaming: true, segments: [newSeg] }];
    }

    case "tool_call": {
      const last = entries[entries.length - 1];
      const seg: Segment = { kind: "tool", call: action.call };
      if (last?.kind === "assistant" && last.streaming) {
        return [...entries.slice(0, -1), { ...last, segments: [...closeOpenThinking(last.segments), seg] }];
      }
      return [...entries, { kind: "assistant", streaming: true, segments: [seg] }];
    }

    case "tool_result": {
      const last = entries[entries.length - 1];
      if (last?.kind !== "assistant") return entries;
      const segments = last.segments.map((s) =>
        s.kind === "tool" && s.call.id === action.callId
          ? { ...s, call: { ...s.call, result: { content: action.content, isError: action.isError } } }
          : s,
      );
      return [...entries.slice(0, -1), { ...last, segments }];
    }

    case "turn_done": {
      const last = entries[entries.length - 1];
      if (last?.kind !== "assistant") return entries;
      return [...entries.slice(0, -1), { ...last, segments: closeOpenThinking(last.segments), streaming: false }];
    }

    case "error":
      return [...entries, { kind: "error", message: action.message }];

    case "reset":
      return [];

    default:
      return entries;
  }
}
