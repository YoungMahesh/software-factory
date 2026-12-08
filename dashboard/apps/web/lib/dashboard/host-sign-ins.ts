import { extractApiError } from "@/lib/format";
import { providerLabelsFor } from "@/lib/provider-ui";
import type { Notify } from "./feedback";
import { createStore, type Observable } from "./store";

export type HostSignInProvider = "codex" | "claude";
export const HOST_SIGN_IN_PROVIDERS: readonly HostSignInProvider[] = ["codex", "claude"];
export const HOST_SIGN_IN_PROVIDER_LABELS: Record<HostSignInProvider, string> =
  providerLabelsFor(HOST_SIGN_IN_PROVIDERS);

export interface HostSignInAttempt {
  id: string;
  status: string;
  detail?: string;
  verification_url?: string;
  user_code?: string;
  authorization_url?: string;
}

export interface HostSignInEntry {
  id: string;
  provider: HostSignInProvider;
  name: string;
  ready: boolean;
  account?: string | null;
  busy: boolean;
  attempt?: HostSignInAttempt | null;
  detail?: string;
}

export interface HostSignInsState {
  rows: HostSignInEntry[];
  busyId: string | null;
  error: string | null;
}

export interface HostSignInsDeps {
  notify?: Notify;
  request?: typeof fetch;
  interval?: (fn: () => void, ms: number) => ReturnType<typeof setInterval>;
  clearInterval?: (handle: ReturnType<typeof setInterval>) => void;
}

export interface HostSignIns extends Observable<HostSignInsState> {
  load(force?: boolean): Promise<void>;
  start(): () => void;
  create(provider: HostSignInProvider, name: string): Promise<boolean>;
  startLogin(id: string): Promise<void>;
  submitClaudeCode(id: string, code: string): Promise<boolean>;
  cancelLogin(id: string): Promise<void>;
  remove(id: string): Promise<void>;
  clearError(): void;
}

const POLL_MS = 2500;
const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

export function createHostSignIns(
  deps: HostSignInsDeps = {},
  initial: Partial<HostSignInsState> = {},
): HostSignIns {
  const request = deps.request ?? fetch;
  const timer = deps.interval ?? setInterval;
  const clear = deps.clearInterval ?? clearInterval;
  const notify = deps.notify;
  const store = createStore<HostSignInsState>({ rows: [], busyId: null, error: null, ...initial });
  let seq = 0;
  let loading = false;
  let active = false;
  let controller: AbortController | null = null;
  let poll: ReturnType<typeof setInterval> | null = null;

  async function api(path: string, method = "GET", body?: unknown, signal?: AbortSignal) {
    const response = await request(`/api/host-sign-ins${path}`, {
      method,
      cache: "no-store",
      signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) throw new Error((await extractApiError(response)).message);
    return response.json();
  }

  async function load(force = false) {
    if (loading && !force) return;
    if (force) controller?.abort();
    const own = new AbortController();
    controller = own;
    loading = true;
    const id = ++seq;
    try {
      const data = await api("", "GET", undefined, own.signal) as { sign_ins?: HostSignInEntry[] };
      if (id === seq && active) {
        store.set({ rows: data.sign_ins ?? [], error: null });
      }
    } catch (err) {
      if (!own.signal.aborted && id === seq && active) {
        store.set({ error: msg(err, "Host sign-ins unavailable") });
      }
    } finally {
      if (id === seq) loading = false;
    }
  }

  async function act(id: string, path: string, method = "POST", body?: unknown, successMessage?: string): Promise<boolean> {
    store.set({ busyId: id, error: null });
    try {
      await api(`/${encodeURIComponent(id)}${path}`, method, body);
      await load(true);
      if (successMessage) notify?.(successMessage, "success");
      return true;
    } catch (err) {
      const message = msg(err, "Action failed");
      store.set({ error: message });
      notify?.(message, "error");
      return false;
    } finally {
      store.set({ busyId: null });
    }
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    load,
    start() {
      active = true;
      void load(true);
      poll = timer(() => void load(false), POLL_MS);
      return () => {
        active = false;
        seq++;
        controller?.abort();
        if (poll) clear(poll);
        poll = null;
      };
    },
    async create(provider, name) {
      store.set({ busyId: "new", error: null });
      try {
        await api("", "POST", { provider, name });
        await load(true);
        notify?.("Factory Host Sign-in added.", "success");
        return true;
      } catch (err) {
        const message = msg(err, "Could not create sign-in");
        store.set({ error: message });
        notify?.(message, "error");
        return false;
      } finally {
        store.set({ busyId: null });
      }
    },
    async startLogin(id) {
      await act(id, "/login");
    },
    submitClaudeCode(id, code) {
      return act(id, "/login/code", "POST", { code }, "Claude sign-in saved.");
    },
    async cancelLogin(id) {
      await act(id, "/login", "DELETE", undefined, "Sign-in cancelled.");
    },
    async remove(id) {
      await act(id, "", "DELETE", undefined, "Factory Host Sign-in removed.");
    },
    clearError: () => store.set({ error: null }),
  };
}
