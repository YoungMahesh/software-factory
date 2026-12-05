"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, Loader2, RefreshCw } from "lucide-react";
import { AutomationRunCanvas } from "@/components/automation-run-canvas";
import {
  orchestrationFromPayload,
  type AutomationCanvasPayload,
} from "@/lib/dashboard/automation-orchestration";

const ACTIVE = new Set(["queued", "preparing", "running", "checking", "publishing", "cancel_requested"]);

export function AutomationLiveRun({ runId }: { runId: string }) {
  const [payload, setPayload] = useState<AutomationCanvasPayload | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function load() {
      try {
        const response = await fetch(`/api/automation-runs/${encodeURIComponent(runId)}/canvas`, { cache: "no-store" });
        if (!response.ok) {
          const detail = await response.text().catch(() => "");
          throw new Error(detail || `Run canvas request failed (${response.status})`);
        }
        const next = (await response.json()) as AutomationCanvasPayload;
        if (cancelled) return;
        setPayload(next);
        setError("");
        setLoading(false);
        if (ACTIVE.has(next.run.status)) timer = setTimeout(load, 5000);
      } catch (reason) {
        if (cancelled) return;
        setError(reason instanceof Error ? reason.message : String(reason));
        setLoading(false);
      }
    }

    void load();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [runId, refresh]);

  if (loading && !payload) {
    return (
      <div className="space-y-4">
        <a href="/automations" className="inline-flex items-center gap-1.5 text-xs text-muted hover:text-ink">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Automations
        </a>
        <section className="flex items-center gap-3 rounded-2xl border border-hairline bg-surface-soft p-6 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin text-primary" />
          Loading the run canvas…
        </section>
      </div>
    );
  }

  if (!payload) {
    return (
      <div className="space-y-4">
        <a href="/automations" className="inline-flex items-center gap-1.5 text-xs text-muted hover:text-ink">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Automations
        </a>
        <section role="alert" className="space-y-3 rounded-2xl border border-error/30 bg-error/5 p-6">
          <h1 className="text-lg font-semibold text-ink">Run canvas unavailable</h1>
          <p className="text-sm text-body">{error || "The Automation Run could not be loaded."}</p>
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-lg border border-hairline bg-canvas px-3 py-2 text-xs font-medium"
            onClick={() => { setLoading(true); setRefresh((value) => value + 1); }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        </section>
      </div>
    );
  }

  const run = orchestrationFromPayload(payload);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <a href="/automations" className="inline-flex items-center gap-1.5 text-xs text-muted hover:text-ink">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Automations
        </a>
        <div className="flex items-center gap-2">
          <span className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${run.live ? "border-success/30 bg-success/10 text-success" : "border-hairline bg-surface-soft text-muted"}`}>
            {run.live ? "Live" : "Snapshot"}
          </span>
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-lg border border-hairline bg-canvas px-3 py-2 text-xs font-medium"
            onClick={() => { setRefresh((value) => value + 1); }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>
      {error && <p role="status" className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-xs text-body">{error}</p>}
      <AutomationRunCanvas run={run} />
    </div>
  );
}
