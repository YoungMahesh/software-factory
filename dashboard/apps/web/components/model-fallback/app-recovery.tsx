"use client";
import { useEffect, useState } from "react";
import type { FactoryAppView, FallbackRequest } from "@dashboard/types";
import { useModelFallback } from "@/hooks/use-dashboard";
import { EnrollmentControl } from "./enrollment-control";

export function AppRecovery({ app }: { app: FactoryAppView }) {
  const fallback = useModelFallback();
  const { loadStatus } = fallback;
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState(false);
  const [draft, setDraft] = useState<FallbackRequest | null>(null);
  const data = fallback.statuses[app.app_id];
  const state = data?.state;
  const thread = data?.thread;
  const error = fallback.statusErrors[app.app_id] || data?.error || app.fallback_error;
  useEffect(() => {
    if (app.runtime_status !== "running" || !app.thread_id) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      await loadStatus(app.app_id);
      if (active) timer = setTimeout(refresh, 30000);
    };
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [app.app_id, app.thread_id, app.runtime_status, loadStatus]);
  if (app.runtime_status !== "running" || !app.thread_id) return null;
  const stale = data?.worker_stale;
  const task = thread?.pendingRuntimeRequest ? "Waiting for your answer or approval" : thread?.blockedOnThreadWait ? "Waiting for other work"
    : thread?.lastErrorClass === "usage_limit" ? "Quota limited" : thread?.status === "running" ? "Working" : thread?.status ?? "Checking conversation…";
  const provider = data?.providers?.find(p => p.instance_id === thread?.providerInstanceId);
  return <div className="space-y-2 border-t border-hairline pt-3 text-xs">
    <p className="text-body"><span className="font-medium">Task:</span> {error ? "Status unavailable" : task}
      {thread ? ` · ${thread.modelSelection.model}` : ""}</p>
    {error && <p role="alert" className="text-error break-words">{error}</p>}
    <p className="text-muted">Fallback: {stale ? "worker status stale; apply to restart monitoring" : state?.enabled ? state.status.replaceAll("_", " ") : state?.status === "paused" ? "paused" : "off"}
      {state?.reason ? ` · ${state.reason}` : ""}</p>
    {!!data?.sequence.length && <p className="text-muted break-words">Saved sequence: {data.sequence.map(c => `${c.instance_id} · ${c.model}`).join(" → ")}</p>}
    {state?.reset_at && <p className="text-muted">Quota reset: {new Date(state.reset_at * 1000).toLocaleString()}</p>}
    <div className="flex flex-wrap gap-3">
      <button type="button" className="text-primary" onClick={() => { setEditing(!editing); setDraft(null); void fallback.loadPolicy(); }}>Manage fallback</button>
      {state?.enabled && <button type="button" disabled={fallback.busy} className="text-primary" onClick={() => void fallback.apply(app.app_id, { mode: "off", sequence: [] })}>Pause automatic fallback</button>}
      {!!state?.history.length && <button type="button" className="text-primary" onClick={() => setHistory(!history)}>Recovery history</button>}
    </div>
    {editing && <div className="space-y-3">
      <p className="text-muted">Apply explicitly replaces this conversation&apos;s saved sequence with the choices shown below.</p>
      <EnrollmentControl value={draft ?? data?.request ?? app.fallback} onChange={setDraft} policy={fallback.policy}
        providers={data?.providers ?? []} provider={data?.starting_provider ?? provider?.provider ?? app.provider} model={data?.starting_model ?? thread?.modelSelection.model ?? app.model} />
      <button type="button" disabled={fallback.busy} className="rounded-lg bg-primary px-3 py-2 text-on-primary" onClick={async () => {
        await fallback.apply(app.app_id, draft ?? data?.request ?? app.fallback);
      }}>Apply to this conversation</button>
      {fallback.error && <p role="alert" className="text-error">{fallback.error}</p>}
    </div>}
    {history && <ol className="space-y-2 max-h-48 overflow-y-auto" aria-label="Recovery history">
      {[...(state?.history ?? [])].reverse().map((item, i) => <li key={i} className="border-l border-hairline pl-2">
        <time>{new Date(item.at).toLocaleString()}</time> · {item.reason}
      </li>)}
    </ol>}
  </div>;
}
