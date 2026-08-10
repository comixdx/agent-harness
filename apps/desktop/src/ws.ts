import type { ServerEvent } from "./types";

type EventListener = (event: ServerEvent) => void;
type StatusListener = (connected: boolean) => void;

/** Thin WebSocket client with auto-reconnect (backend takes a few seconds
 * to boot on first launch) and a typed pub/sub surface for the two things
 * the UI cares about: server events, and connection status. */
export class HarnessClient {
  private ws: WebSocket | null = null;
  private readonly url: string;
  private readonly eventListeners = new Set<EventListener>();
  private readonly statusListeners = new Set<StatusListener>();
  private retryDelayMs = 500;
  private closed = false;

  constructor(url?: string) {
    this.url = url ?? window.harnessDesktop?.wsUrl ?? "ws://127.0.0.1:8765";
    this.connect();
  }

  private connect(): void {
    const ws = new WebSocket(this.url);
    this.ws = ws;

    ws.onopen = () => {
      this.retryDelayMs = 500;
      this.statusListeners.forEach((fn) => fn(true));
      this.send({ type: "hello" });
    };
    ws.onmessage = (ev) => {
      const data = JSON.parse(ev.data as string) as ServerEvent;
      this.eventListeners.forEach((fn) => fn(data));
    };
    ws.onclose = () => {
      this.statusListeners.forEach((fn) => fn(false));
      if (this.closed) return;
      setTimeout(() => this.connect(), this.retryDelayMs);
      this.retryDelayMs = Math.min(this.retryDelayMs * 2, 5000);
    };
    ws.onerror = () => ws.close();
  }

  onEvent(fn: EventListener): () => void {
    this.eventListeners.add(fn);
    return () => this.eventListeners.delete(fn);
  }

  onStatus(fn: StatusListener): () => void {
    this.statusListeners.add(fn);
    return () => this.statusListeners.delete(fn);
  }

  send(msg: Record<string, unknown>): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(msg));
    }
  }

  chat(text: string, model: string): void {
    this.send({ type: "chat", text, model });
  }

  reset(): void {
    this.send({ type: "reset" });
  }

  addModel(fields: Record<string, unknown>): void {
    this.send({ type: "add_model", ...fields });
  }

  azureLogin(): void {
    this.send({ type: "azure_login" });
  }

  azureListDeployments(endpoint: string, apiVersion?: string): void {
    this.send({ type: "azure_list_deployments", endpoint, api_version: apiVersion });
  }

  awsSsoLogin(startUrl: string, region: string): void {
    this.send({ type: "aws_sso_login", start_url: startUrl, region });
  }

  awsListAccounts(startUrl: string, region: string): void {
    this.send({ type: "aws_list_accounts", start_url: startUrl, region });
  }

  awsListRoles(startUrl: string, region: string, accountId: string): void {
    this.send({ type: "aws_list_roles", start_url: startUrl, region, account_id: accountId });
  }

  awsListModels(region: string, sso?: { startUrl: string; accountId: string; roleName: string }): void {
    this.send({
      type: "aws_list_models",
      region,
      ...(sso ? { start_url: sso.startUrl, account_id: sso.accountId, role_name: sso.roleName } : {}),
    });
  }

  close(): void {
    this.closed = true;
    this.ws?.close();
  }
}
