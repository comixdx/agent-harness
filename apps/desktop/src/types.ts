export interface ModelInfo {
  provider: string;
  local: boolean;
  context_window: number;
  native_tools: boolean;
}

export type ServerEvent =
  | { type: "ready"; roles: Record<string, string>; models: Record<string, ModelInfo> }
  | { type: "reset_ok" }
  | { type: "text_delta"; text: string }
  | { type: "thinking_delta"; text: string }
  | { type: "tool_call"; id: string; name: string; arguments: Record<string, unknown>; recovered: boolean }
  | { type: "tool_result"; call_id: string; content: string; is_error: boolean }
  | { type: "usage"; input_tokens: number; output_tokens: number; cost_usd: number | null }
  | { type: "turn_done"; stop_reason?: string }
  | { type: "error"; message: string };

export interface AttachedFile {
  path: string;
  name: string;
  content: string;
  truncated: boolean;
}

declare global {
  interface Window {
    harnessDesktop?: {
      wsUrl: string;
      pickFiles?: () => Promise<AttachedFile[]>;
      saveFile?: (suggestedPath: string, content: string) => Promise<string | null>;
    };
  }
}
