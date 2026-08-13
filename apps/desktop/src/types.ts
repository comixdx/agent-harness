export interface ModelInfo {
  provider: string;
  local: boolean;
  context_window: number;
  native_tools: boolean;
  api_key_env: string | null;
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
  | { type: "error"; message: string }
  | { type: "azure_login_ok"; account: string }
  | { type: "azure_deployments"; deployments: string[] }
  | { type: "aws_sso_verification"; verification_uri: string; user_code: string }
  | { type: "aws_sso_login_ok" }
  | { type: "aws_accounts"; accounts: { account_id: string; account_name: string }[] }
  | { type: "aws_roles"; roles: string[] }
  | { type: "aws_models"; models: { model_id: string; model_name: string }[] };

export interface OllamaDetectResult {
  available: boolean;
  models: string[];
}

export interface AttachedFile {
  path: string;
  name: string;
  content: string;
  truncated: boolean;
  kind: "text" | "document" | "unsupported-binary";
  workspacePath?: string;
}

declare global {
  interface Window {
    harnessDesktop?: {
      wsUrl: string;
      pickFiles?: () => Promise<AttachedFile[]>;
      saveFile?: (suggestedPath: string, content: string) => Promise<string | null>;
      exportFile?: (workspaceRelativePath: string) => Promise<string | null>;
      listApiKeys?: () => Promise<string[]>;
      setApiKey?: (envVar: string, value: string) => Promise<boolean>;
      clearApiKey?: (envVar: string) => Promise<boolean>;
      detectOllama?: () => Promise<OllamaDetectResult>;
    };
  }
}
