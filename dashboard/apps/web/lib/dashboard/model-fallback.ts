import type { FallbackPolicy, FallbackRequest, FallbackStatus, ThreadDiscovery } from "@dashboard/types";
import { FallbackPolicySchema } from "@dashboard/types";
import { createStore } from "./store";

async function request<T>(url: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(url, {
    method, cache: "no-store", ...(body === undefined ? {} : {
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    if (typeof data.detail === "string") throw new Error(data.detail);
    const errors = (data.detail?.errors ?? data.errors) as { path?: string; message?: string }[] | undefined;
    if (Array.isArray(errors) && errors.length > 0) {
      throw new Error(errors.map((err) => `${err.path ?? "fallback"}: ${err.message ?? "Invalid value"}`).join("; "));
    }
    throw new Error("Factory request failed");
  }
  return data as T;
}

export function createModelFallback(reload: () => Promise<unknown>) {
  const store = createStore({
    policy: null as FallbackPolicy | null,
    discovery: null as (ThreadDiscovery & { sandbox_id: string }) | null,
    statuses: {} as Record<string, FallbackStatus>,
    statusErrors: {} as Record<string, string>,
    busy: false, error: null as string | null,
  });
  let discoveryGeneration = 0;
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    store.set({ busy: true, error: null });
    try { return await fn(); }
    catch (error) { store.set({ error: error instanceof Error ? error.message : String(error) }); }
    finally { store.set({ busy: false }); }
  }
  async function loadPolicy() {
    const spec = await request<{ document: { fallback: unknown } }>("/api/agent-config");
    const data = FallbackPolicySchema.parse(spec.document.fallback);
    store.set({ policy: data });
    return data;
  }
  async function loadStatus(appId: string) {
    try {
      const status = await request<FallbackStatus>(`/api/apps/${encodeURIComponent(appId)}/fallback`);
      status.worker_stale = Boolean(status.state?.enabled && (!status.state.checked_at || Date.now() / 1000 - status.state.checked_at > 90));
      store.update(s => ({ ...s, statuses: { ...s.statuses, [appId]: status }, statusErrors: { ...s.statusErrors, [appId]: "" } }));
    } catch (error) {
      store.update(s => ({ ...s, statusErrors: { ...s.statusErrors, [appId]: error instanceof Error ? error.message : String(error) } }));
    }
  }
  return {
    ...store,
    loadPolicy: () => run(loadPolicy),
    savePolicy: (policy: FallbackPolicy) => run(async () => {
      const spec = await request<{ document: { fallback: unknown } }>(
        "/api/agent-config",
        "PUT",
        { sections: { fallback: policy } },
      );
      const data = FallbackPolicySchema.parse(spec.document.fallback);
      store.set({ policy: data });
      return data;
    }),
    discover: (sandboxId: string) => {
      const generation = ++discoveryGeneration;
      store.set({ discovery: null });
      return run(async () => {
        const [data] = await Promise.all([
          request<ThreadDiscovery>(`/api/sandboxes/${encodeURIComponent(sandboxId)}/t3-threads`), loadPolicy(),
        ]);
        if (generation === discoveryGeneration) store.set({ discovery: { ...data, sandbox_id: sandboxId } });
      });
    },
    clearDiscovery: () => { discoveryGeneration++; store.set({ discovery: null, error: null }); },
    register: (sandboxId: string, threadId: string, enrollment: FallbackRequest) => run(async () => {
      const data = await request<{ app: { app_id: string }; created: boolean }>(
        `/api/sandboxes/${encodeURIComponent(sandboxId)}/t3-threads/${encodeURIComponent(threadId)}`, "POST", enrollment);
      await reload();
      await loadStatus(data.app.app_id);
      return data;
    }),
    loadStatus,
    apply: (appId: string, enrollment: FallbackRequest) => run(async () => {
      await request(`/api/apps/${encodeURIComponent(appId)}/fallback`, "PUT", enrollment);
      await loadStatus(appId);
      await reload();
    }),
  };
}
export type ModelFallback = ReturnType<typeof createModelFallback>;
