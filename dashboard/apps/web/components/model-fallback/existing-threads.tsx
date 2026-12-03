"use client";
import { useState } from "react";
import type { FallbackRequest } from "@dashboard/types";
import { useInventory, useModelFallback } from "@/hooks/use-dashboard";
import { EnrollmentControl } from "./enrollment-control";

export function ExistingThreads({ sandboxId, booting }: { sandboxId: string | null; booting: boolean }) {
  const fallback = useModelFallback();
  const inventory = useInventory();
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState("");
  const [enrollment, setEnrollment] = useState<FallbackRequest>({ mode: "default", sequence: [] });
  const data = fallback.discovery?.sandbox_id === sandboxId ? fallback.discovery : null;
  const thread = data?.threads.find(t => t.id === selected);
  const provider = data?.providers.find(p => p.instance_id === thread?.providerInstanceId);
  return <div className="space-y-3">
    <button type="button" disabled={!sandboxId || booting || fallback.busy} className="text-sm text-primary disabled:opacity-40"
      onClick={() => { setOpen(!open); setSelected(""); if (!open && sandboxId) void fallback.discover(sandboxId); }}>
      Open T3 threads
    </button>
    {open && <div className="rounded-xl border border-hairline bg-canvas p-4 space-y-3">
      <p className="text-xs text-muted">Register an existing conversation as a Factory App. Its conversation and worktree stay in place.</p>
      {fallback.error && <p role="alert" className="text-sm text-error">{fallback.error}</p>}
      {!data ? <p className="text-sm text-muted">{fallback.busy ? "Loading conversations…" : "Could not load conversations. Close and reopen to retry."}</p> : <>
        <label className="block text-sm space-y-1"><span>T3 conversation</span>
          <select className="w-full rounded-lg border border-hairline bg-surface-soft px-3 py-2" value={selected} onChange={e => setSelected(e.target.value)}>
            <option value="">Select a conversation</option>{data.threads.map(t => <option key={t.id} value={t.id}>{t.title} · {t.lastErrorClass === "usage_limit" ? "quota limited" : t.status}{t.app_id ? " · Already registered" : ""}</option>)}
          </select>
        </label>
        {!data.threads.length && <p className="text-sm text-muted">No eligible conversations. Settled, archived, delegated, and waiting conversations are hidden.</p>}
        {thread && !thread.app_id && <EnrollmentControl value={enrollment} onChange={setEnrollment} policy={fallback.policy}
          providers={data.providers} provider={provider?.provider ?? ""} model={thread.modelSelection.model} />}
        {thread && <button type="button" disabled={fallback.busy || (!thread.app_id && enrollment.mode === "custom" && !enrollment.sequence.length)}
          className="rounded-lg bg-primary text-on-primary px-4 py-2 text-sm disabled:opacity-40" onClick={async () => {
            if (!sandboxId) return;
            if (thread.app_id) {
              const existing = inventory.apps.find(app => app.app_id === thread.app_id);
              if (existing) { await inventory.openFactoryApp(existing); return; }
            }
            const result = await fallback.register(sandboxId, thread.id, enrollment);
            if (result) { setOpen(false); setSelected(""); }
          }}>{fallback.busy ? "Registering…" : thread.app_id ? "Open existing Factory App" : "Add as Factory App"}</button>}
      </>}
    </div>}
  </div>;
}
