import { T3ConnectLinkSchema, T3ConnectViewSchema, type T3ConnectView } from "@dashboard/types";
export type { T3ConnectStatus, T3ConnectLinkStatus, T3ConnectLink, T3ConnectView } from "@dashboard/types";

export const EMPTY_T3_CONNECT: T3ConnectView = {
  status: "signed_out", account: null, attempt: null, links: [],
};

export function t3ConnectNeedsPolling(view: T3ConnectView): boolean {
  return view.attempt?.status === "pending" || view.status === "disconnect_pending" ||
    view.links.some((link) => link.status === "linking" || link.status === "unlinking");
}

export function t3ConnectDefaultEnabled(view: T3ConnectView, t3Enabled: boolean): boolean {
  return t3Enabled && view.status === "signed_in";
}

export function resolveT3ConnectLaunchRequest(view: T3ConnectView, t3Enabled: boolean, requested: boolean): boolean {
  return t3Enabled && view.status === "signed_in" && requested;
}

export function safeT3ConnectMessage(message: string): string {
  return message
    .replace(/(?:access|refresh|bearer)\s+token\s*[:=]?\s*\S+/gi, "credential")
    .replace(/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, "[redacted credential]")
    .replace(/\b(?:sk|t3c|t3_connect)[-_][A-Za-z0-9_-]{16,}\b/g, "[redacted credential]");
}

export async function requestT3Connect<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...init });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json() as { detail?: unknown; error?: unknown };
      const detail = body.detail ?? body.error;
      if (typeof detail === "string") message = detail;
    } catch { /* Keep a safe, readable status message. */ }
    throw new Error(safeT3ConnectMessage(message));
  }
  const body: unknown = await response.json();
  const schema = path.startsWith("/api/sandboxes/") ? T3ConnectLinkSchema : T3ConnectViewSchema;
  const parsed = schema.safeParse(body);
  if (!parsed.success) throw new Error("T3 Connect returned an invalid status response.");
  return parsed.data as T;
}

export function t3ConnectSandboxPath(id: string): string {
  return `/api/sandboxes/${encodeURIComponent(id)}/t3-connect`;
}
