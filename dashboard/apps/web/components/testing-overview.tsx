"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConfirmDialog, type ConfirmOptions } from "@/components/confirm-dialog";
import { cancelRun, createRun, deleteRun, getComponents, getRun, getRuns, getWritingModelOptions } from "@/lib/dashboard/testing/api";
import {
  activeRunFromError,
  canStartSuite,
  defaultSelection,
  durationForRun,
  isActiveStatus,
  missingPrerequisitesFromError,
  outcomeLabel,
  prerequisiteAction,
  requestSettled,
  resolveStartRequestId,
  selectionForModel,
} from "@/lib/dashboard/testing/view-model";
import type { WritingModelOption } from "@dashboard/types";
import type { TestRun, TestingComponent, TestingPrerequisite, TestingSelection, TestingSuite } from "@/lib/dashboard/testing/types";

const card = "min-w-0 space-y-3 rounded-xl border border-hairline bg-surface-soft p-4";
const button =
  "rounded-lg border border-hairline px-3 py-2 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-50";
const STATUS_TEXT = { ready: "Ready", missing: "Missing", unknown: "Unknown" } as const;

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
function failureKinds(run: TestRun): string[] {
  return run.report?.failures?.map((failure) => failure.kind) ?? [];
}
function started(run: TestRun): string {
  return new Date(run.started_at ?? run.created_at).toLocaleString();
}

function PrerequisiteItem({ item }: { item: TestingPrerequisite }) {
  const action = prerequisiteAction(item);
  return (
    <li className="break-words">
      <strong>{STATUS_TEXT[item.status]}</strong> — {item.detail}
      {action && (
        <>
          {" · "}
          {action.href ? (
            <Link className="underline" href={action.href}>
              {action.label}
            </Link>
          ) : (
            <span>
              {action.label}: {action.guidance}
            </span>
          )}
        </>
      )}
    </li>
  );
}

export default function TestingOverview() {
  const [components, setComponents] = useState<TestingComponent[]>([]);
  const [runs, setRuns] = useState<TestRun[]>([]);
  const [writingOptions, setWritingOptions] = useState<WritingModelOption[]>([]);
  const [selection, setSelection] = useState<TestingSelection | null>(null);
  const [error, setError] = useState("");
  const [pendingSuite, setPendingSuite] = useState<string | null>(null);
  const [busyRun, setBusyRun] = useState("");
  const [confirm, setConfirm] = useState<{ options: ConfirmOptions; runId: string } | null>(null);
  const requestId = useRef<string | null>(null);

  const refresh = useCallback(async () => {
    const [catalog, history] = await Promise.all([getComponents(), getRuns(50)]);
    setComponents(catalog);
    setRuns(history);
    return history;
  }, []);

  useEffect(() => {
    let mounted = true;
    void Promise.all([getComponents(), getRuns(50)])
      .then(([catalog, history]) => {
        if (mounted) {
          setComponents(catalog);
          setRuns(history);
        }
      })
      .catch((e: unknown) => {
        if (mounted) setError(errorMessage(e));
      });
    void getWritingModelOptions()
      .then((options) => {
        if (mounted) {
          setWritingOptions(options);
          setSelection(defaultSelection(options));
        }
      })
      .catch((e: unknown) => {
        if (mounted) setError(errorMessage(e));
      });
    return () => {
      mounted = false;
    };
  }, []);

  const activeRun = runs.find((run) => isActiveStatus(run.status));
  const activeRunId = activeRun?.id;
  const activeRunStatus = activeRun?.status;

  // Poll only while a run is queued or running; the server keeps the state, so a reload restores it.
  useEffect(() => {
    if (!activeRunId || !activeRunStatus || !isActiveStatus(activeRunStatus)) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const details = await getRun(activeRunId);
        if (stopped) return;
        setRuns((current) => current.map((item) => (item.id === details.id ? details : item)));
        if (!isActiveStatus(details.status)) void refresh();
      } catch (e) {
        if (!stopped) setError(errorMessage(e));
      }
      if (!stopped) timer = setTimeout(poll, 3000);
    };
    timer = setTimeout(poll, 3000);
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [activeRunId, activeRunStatus, refresh]);

  function upsertRun(run: TestRun) {
    setRuns((current) => [run, ...current.filter((item) => item.id !== run.id)]);
  }

  async function start(component: TestingComponent, suite: TestingSuite) {
    if (pendingSuite) return;
    requestId.current = resolveStartRequestId(requestId.current, false, () => crypto.randomUUID());
    setPendingSuite(suite.id);
    setError("");
    try {
      const run = await createRun({ component: component.id, suite: suite.id, client_request_id: requestId.current, ...(suite.live && selection ? { selection } : {}) });
      requestId.current = null;
      upsertRun(run);
      void refresh();
    } catch (e) {
      if (requestSettled(e)) requestId.current = null;
      const active = activeRunFromError(e);
      if (active) {
        upsertRun(active);
        setError("Another test run is already active.");
      } else {
        const missing = missingPrerequisitesFromError(e);
        setError(
          missing.length
            ? `Prerequisites are not ready: ${missing.map((item) => item.detail).join("; ")}.`
            : errorMessage(e),
        );
      }
    } finally {
      setPendingSuite(null);
    }
  }

  async function cancel(id: string) {
    setBusyRun(id);
    try {
      const updated = await cancelRun(id);
      setRuns((current) => current.map((run) => (run.id === id ? updated : run)));
      await refresh();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusyRun("");
    }
  }

  async function remove(id: string) {
    setBusyRun(id);
    try {
      await deleteRun(id);
      setConfirm(null);
      await refresh();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusyRun("");
    }
  }

  return (
    <main className="mx-auto w-full max-w-6xl space-y-5 px-4 py-5 sm:px-6">
      <header>
        <h1 className="text-2xl font-bold">Testing</h1>
        <p className="mt-1 text-sm text-muted">
          Run a live journey against a declared factory component, then review its durable report.
        </p>
      </header>
      {error && (
        <p role="alert" className="break-words rounded-lg border border-error/40 p-3 text-sm text-error">
          {error}
          {activeRun && (
            <>
              {" "}
              <Link className="underline" href={`/testing/runs/${encodeURIComponent(activeRun.id)}`}>
                Open active run
              </Link>
            </>
          )}
        </p>
      )}

      <section aria-label="Testable components" className="space-y-4">
        {components.map((component) =>
          component.suites.map((suite) => {
            const ready = canStartSuite(suite);
            const disabledReason = activeRun
              ? "A test run is already active."
              : pendingSuite === suite.id
                ? "A test request is in progress."
                : !ready
                  ? "Test is unavailable until every prerequisite is ready."
                  : "";
            return (
              <article key={`${component.id}/${suite.id}`} className={card} aria-labelledby={`suite-${suite.id}`}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-2">
                    <h2 id={`suite-${suite.id}`} className="text-lg font-semibold">
                      {component.label}: {suite.label}
                    </h2>
                    {suite.live && (
                      <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs">
                        <p className="rounded border border-warning/50 px-2 py-1 font-semibold">
                          LIVE · uses the dedicated GitHub fixture repository and consumes GitHub and model quota.
                        </p>
                        <p className="break-words text-muted">Uses the factory&apos;s saved OpenCode Go sign-in. Review and implementation both use this model.</p>
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    className={button}
                    disabled={!ready || Boolean(activeRun) || pendingSuite !== null}
                    onClick={() => void start(component, suite)}
                  >
                    {pendingSuite === suite.id ? "Starting…" : "Test"}
                  </button>
                </div>
                {suite.live && (
                  <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
                    <label className="block min-w-0 space-y-1.5">
                      <span className="text-xs font-medium text-muted">Model</span>
                      <select
                        aria-label="Model"
                        className="w-full min-w-0 rounded-lg border border-hairline bg-canvas px-3 py-2.5 text-base text-ink focus:border-primary focus:outline-none sm:text-sm"
                        value={selection?.model ?? ""}
                        disabled={!writingOptions.some((option) => option.provider === "opencode" && option.issues_ready)}
                        onChange={(event) => setSelection(selectionForModel(writingOptions, event.target.value))}
                      >
                        {writingOptions.filter((option) => option.provider === "opencode" && option.issues_ready).map((option) => (
                          <option key={option.id} value={option.model}>{option.label}</option>
                        ))}
                      </select>
                    </label>
                    <label className="block min-w-0 space-y-1.5">
                      <span className="text-xs font-medium text-muted">Thinking Effort</span>
                      <select
                        aria-label="Thinking Effort"
                        className="w-full min-w-0 rounded-lg border border-hairline bg-canvas px-3 py-2.5 text-base text-ink focus:border-primary focus:outline-none sm:text-sm disabled:opacity-60"
                        value={selection?.thought_level ?? ""}
                        disabled={!selection || !(writingOptions.find((option) => option.model === selection.model)?.thought_levels?.length)}
                        onChange={(event) => setSelection((current) => current ? { ...current, thought_level: event.target.value } : current)}
                      >
                        {(writingOptions.find((option) => option.model === selection?.model)?.thought_levels ?? []).map((level) => (
                          <option key={level.id} value={level.id}>{level.label}</option>
                        ))}
                      </select>
                    </label>
                    {!writingOptions.some((option) => option.provider === "opencode" && option.issues_ready) && (
                      <p role="status" className="break-words text-sm text-muted sm:col-span-2">
                        {writingOptions.find((option) => option.provider === "opencode")?.issues_detail || "No OpenCode model is ready for the live Issues suite."}
                      </p>
                    )}
                  </div>
                )}
                {disabledReason && (
                  <p role="status" className="text-sm text-muted">
                    {disabledReason}
                  </p>
                )}
                <ul className="space-y-2 text-sm">
                  {suite.prerequisites.map((item) => (
                    <PrerequisiteItem key={item.key} item={item} />
                  ))}
                </ul>
              </article>
            );
          }),
        )}
        {!components.length && !error && (
          <p role="status" className="text-sm text-muted">
            Loading testable components…
          </p>
        )}
      </section>

      <section className="space-y-3" aria-label="Test run history">
        <h2 className="text-xl font-semibold">Test runs</h2>
        {activeRun && (
          <article className={`${card} border-primary/50`} aria-live="polite" aria-atomic="true">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-semibold">
                  {outcomeLabel(activeRun.status, failureKinds(activeRun))}: {activeRun.suite}
                </p>
                <p className="text-sm text-muted">
                  Current stage: {activeRun.stages?.find((stage) => stage.id === activeRun.stage)?.label ?? activeRun.stage ?? activeRun.status}
                  {activeRun.stage_message ? ` — ${activeRun.stage_message}` : ""}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link className={button} href={`/testing/runs/${encodeURIComponent(activeRun.id)}`}>
                  Open report
                </Link>
                <button
                  type="button"
                  className={button}
                  disabled={busyRun === activeRun.id}
                  onClick={() => void cancel(activeRun.id)}
                >
                  Cancel
                </button>
              </div>
            </div>
          </article>
        )}
        {!runs.length && <p className="text-sm text-muted">No test runs yet.</p>}
        <div className="space-y-2">
          {runs.map((run) => (
            <article
              key={run.id}
              className="flex min-w-0 flex-wrap items-center justify-between gap-3 rounded-lg border border-hairline p-3"
            >
              <div className="min-w-0">
                <p className="break-words font-medium">
                  {run.suite} · {outcomeLabel(run.status, failureKinds(run))}
                </p>
                <p className="text-sm text-muted">
                  Started {started(run)} · {durationForRun(run)}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link className={button} href={`/testing/runs/${encodeURIComponent(run.id)}`}>
                  View report
                </Link>
                {isActiveStatus(run.status) ? (
                  <button
                    type="button"
                    className={button}
                    disabled={busyRun === run.id}
                    onClick={() => void cancel(run.id)}
                  >
                    Cancel
                  </button>
                ) : (
                  <button
                    type="button"
                    className={button}
                    disabled={busyRun === run.id}
                    onClick={() =>
                      setConfirm({
                        runId: run.id,
                        options: {
                          title: "Delete test report?",
                          message: "This deletes the run history and its own saved artifacts.",
                          confirmLabel: "Delete report",
                          destructive: true,
                        },
                      })
                    }
                  >
                    Delete
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      </section>
      <ConfirmDialog
        options={confirm?.options ?? null}
        onCancel={() => setConfirm(null)}
        onConfirm={() => confirm && void remove(confirm.runId)}
      />
    </main>
  );
}
