"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConfirmDialog, type ConfirmOptions } from "@/components/confirm-dialog";
import { cancelRun, createRun, deleteRun, getComponents, getRun, getRuns, TestingApiError } from "@/lib/dashboard/testing/api";
import { canStartComponent, durationForRun, isActiveStatus, outcomeLabel, pollDelayFor, prerequisiteAction, resolveStartRequestId } from "@/lib/dashboard/testing/view-model";
import type { TestRun, TestingComponent } from "@/lib/dashboard/testing/types";

const card = "min-w-0 space-y-3 rounded-xl border border-hairline bg-surface-soft p-4";
const button = "rounded-lg border border-hairline px-3 py-2 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-50";
const errorMessage = (error: unknown) => error instanceof Error ? error.message : String(error);
function failures(run: TestRun) { return run.report?.failures?.map((failure) => failure.kind) ?? []; }
function time(value?: string | null) { return value ? new Date(value).toLocaleString() : "—"; }

export default function TestingOverview() {
  const [components, setComponents] = useState<TestingComponent[]>([]);
  const [runs, setRuns] = useState<TestRun[]>([]);
  const [error, setError] = useState("");
  const [conflictRunId, setConflictRunId] = useState("");
  const [pending, setPending] = useState(false);
  const [busyRun, setBusyRun] = useState("");
  const [confirm, setConfirm] = useState<{ options: ConfirmOptions; runId: string } | null>(null);
  const requestId = useRef<string | null>(null);
  const refresh = useCallback(async () => {
    const [catalog, history] = await Promise.all([getComponents(), getRuns(50)]);
    setComponents(catalog); setRuns(history); setError("");
    return history;
  }, []);

  useEffect(() => { let mounted = true; void Promise.all([getComponents(), getRuns(50)]).then(([catalog, history]) => { if (mounted) { setComponents(catalog); setRuns(history); } }).catch((e) => { if (mounted) setError(errorMessage(e)); }); return () => { mounted = false; }; }, []);
  const activeRun = runs.find((run) => isActiveStatus(run.status));
  const activeRunId = activeRun?.id;
  const activeRunStatus = activeRun?.status;
  useEffect(() => {
    if (!activeRunId || !activeRunStatus || !pollDelayFor({ status: activeRunStatus })) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const poll = async () => {
      try {
        const details = await getRun(activeRunId);
        if (stopped) return;
        setRuns((current) => current.map((item) => item.id === details.id ? details : item));
        if (!isActiveStatus(details.status)) void refresh();
      } catch (e) { if (!stopped) setError(errorMessage(e)); }
      if (!stopped) timer = setTimeout(poll, 3000);
    };
    timer = setTimeout(poll, 3000);
    return () => { stopped = true; if (timer) clearTimeout(timer); };
  }, [activeRunId, activeRunStatus, refresh]);

  async function start(component: TestingComponent, suite: string) {
    if (pending) return;
    requestId.current = resolveStartRequestId(requestId.current, false, () => crypto.randomUUID());
    setPending(true); setError(""); setConflictRunId("");
    try {
      const run = await createRun({ component: component.id, suite, client_request_id: requestId.current });
      requestId.current = null;
      setRuns((current) => [run, ...current.filter((item) => item.id !== run.id)]);
      void refresh();
    } catch (e) {
      if (e instanceof TestingApiError && e.status === 409) {
        const body = e.body as { run?: TestRun; active_run?: TestRun; active_run_id?: string; run_id?: string } | null;
        const existing = body?.run ?? body?.active_run;
        const existingId = existing?.id ?? body?.active_run_id ?? body?.run_id ?? "";
        if (existing) setRuns((current) => [existing, ...current.filter((item) => item.id !== existing.id)]);
        if (existingId) { setConflictRunId(existingId); setError("Another test run is active."); }
        else setError(`Another test run is active. ${e.message}`);
      } else if (e instanceof TestingApiError && e.status === 412) {
        const body = e.body as { unmet_prerequisites?: Array<{ key?: string; detail?: string }> } | null;
        setError(`Prerequisites are not ready: ${(body?.unmet_prerequisites ?? []).map((p) => `${p.key ?? "Prerequisite"}: ${p.detail ?? "not ready"}`).join("; ") || e.message}`);
      } else setError(errorMessage(e));
    } finally { setPending(false); requestId.current = null; }
  }
  async function cancel(id: string) { setBusyRun(id); try { const updated = await cancelRun(id); setRuns((current) => current.map((run) => run.id === id ? updated : run)); await refresh(); } catch (e) { setError(errorMessage(e)); } finally { setBusyRun(""); } }
  async function remove(id: string) { setBusyRun(id); try { await deleteRun(id); setConfirm(null); await refresh(); } catch (e) { setError(errorMessage(e)); } finally { setBusyRun(""); } }

  return <main className="mx-auto w-full max-w-6xl space-y-5 px-4 py-5 sm:px-6">
    <header><h1 className="text-2xl font-bold">Testing</h1><p className="mt-1 text-sm text-muted">Run a live journey against a declared Factory component, then review its durable report.</p></header>
    {error && <p role="alert" className="break-words rounded-lg border border-error/40 p-3 text-sm text-error">{error} {(conflictRunId || (error.includes("active") && activeRun?.id)) && <Link className="underline" href={`/testing/runs/${encodeURIComponent(conflictRunId || activeRun?.id || "")}`}>Open active run</Link>}</p>}
    <section aria-label="Testable components" className="space-y-4">
      {components.map((component) => <article key={component.id} className={card}>
        <h2 className="text-lg font-semibold">{component.name}</h2>
        {component.suites.map((suite) => <div key={suite.id} className="rounded-lg border border-hairline bg-canvas p-3">
          <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-medium">{suite.name ?? suite.label ?? suite.id}</h3>{suite.description && <p className="text-sm text-muted">{suite.description}</p>}</div>
            <div className="flex flex-wrap items-center gap-2"><span className="rounded border border-warning/50 px-2 py-1 text-xs font-semibold">LIVE · uses the dedicated GitHub fixture repository and consumes GitHub and model quota</span><button className={button} disabled={!canStartComponent(component) || pending || Boolean(activeRun)} onClick={() => void start(component, suite.id)}>Test</button></div>
          </div>
          {(!canStartComponent(component) || pending || activeRun) && <p className="mt-2 text-sm" role="status">{component.reason || (activeRun ? "A test run is already active." : pending ? "A test request is in progress." : "Test unavailable until all prerequisites are ready.")}</p>}
          {component.prerequisites.length > 0 && <ul className="mt-3 space-y-2 text-sm">{component.prerequisites.map((item) => { const action = prerequisiteAction(item); return <li key={item.key} className="break-words"><strong>{item.key}: {item.status}</strong> — {item.detail}{action && <> · {action.href ? <Link className="underline" href={action.href}>{action.label}</Link> : <span>{action.guidance ?? action.label}</span>}</>}</li>; })}</ul>}
        </div>)}
      </article>)}
      {!components.length && !error && <p role="status" className="text-sm text-muted">Loading testable components…</p>}
    </section>
    <section className="space-y-3"><h2 className="text-xl font-semibold">Test runs</h2>
      {activeRun && <article className={`${card} border-primary/50`} aria-live="polite" aria-atomic="true"><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="font-semibold">{outcomeLabel(activeRun.status, failures(activeRun))}: {activeRun.suite}</p><p className="text-sm text-muted">Current stage: {activeRun.stages?.find((s) => s.id === activeRun.stage)?.label ?? activeRun.stage ?? activeRun.status}{activeRun.stage_message ? ` — ${activeRun.stage_message}` : ""}</p></div><div className="flex gap-2"><Link className={button} href={`/testing/runs/${encodeURIComponent(activeRun.id)}`}>Open report</Link><button className={button} disabled={busyRun === activeRun.id} onClick={() => void cancel(activeRun.id)}>Cancel</button></div></div></article>}
      {!runs.length && <p className="text-sm text-muted">No test runs yet.</p>}
      <div className="space-y-2">{runs.map((run) => <article key={run.id} className="flex min-w-0 flex-wrap items-center justify-between gap-3 rounded-lg border border-hairline p-3"><div className="min-w-0"><p className="font-medium break-words">{run.suite} · {outcomeLabel(run.status, failures(run))}</p><p className="text-sm text-muted">Started {time(run.started_at ?? run.created_at)} · {durationForRun(run)}</p></div><div className="flex flex-wrap gap-2"><Link className={button} href={`/testing/runs/${encodeURIComponent(run.id)}`}>View report</Link>{isActiveStatus(run.status) ? <button className={button} disabled={busyRun === run.id} onClick={() => void cancel(run.id)}>Cancel</button> : <button className={button} disabled={busyRun === run.id} onClick={() => setConfirm({ runId: run.id, options: { title: "Delete test report?", message: "This deletes the run history and its own saved artifacts.", confirmLabel: "Delete report", destructive: true } })}>Delete</button>}</div></article>)}</div>
    </section>
    <ConfirmDialog options={confirm?.options ?? null} onCancel={() => setConfirm(null)} onConfirm={() => confirm && void remove(confirm.runId)} />
  </main>;
}
