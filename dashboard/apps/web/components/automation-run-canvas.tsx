"use client";

import { useState, type ComponentType } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ChevronRight,
  CircleDashed,
  Clock,
  Cpu,
  ExternalLink,
  FileCode2,
  GitBranch,
  GitPullRequest,
  Layers,
  ListTree,
  Loader2,
  PauseCircle,
  PlayCircle,
  ShieldCheck,
  Sparkles,
  Terminal,
  Workflow,
  XCircle,
} from "lucide-react";
import type {
  AutomationOrchestrationRun,
  OrchestrationEvent,
  OrchestrationSubtask,
  ReviewCheck,
  SubtaskPhase,
} from "@/lib/dashboard/automation-orchestration";

type Icon = ComponentType<{ className?: string }>;

const BUTTON =
  "inline-flex items-center gap-1.5 rounded-lg border border-hairline bg-canvas px-3 py-2 text-xs font-medium text-body transition hover:border-primary/40 hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
const CARD = "rounded-2xl border border-hairline bg-surface-soft";

const RUN_STATUS: Record<
  AutomationOrchestrationRun["status"],
  { label: string; icon: Icon; pill: string; spin?: boolean }
> = {
  running: { label: "Running", icon: Loader2, pill: "border-primary/30 bg-primary/10 text-primary-active", spin: true },
  needs_decision: { label: "Needs decision", icon: AlertTriangle, pill: "border-warning/40 bg-warning/15 text-ink" },
  completed: { label: "Completed", icon: CheckCircle2, pill: "border-success/30 bg-success/10 text-success" },
  failed: { label: "Failed", icon: XCircle, pill: "border-error/30 bg-error/10 text-error" },
  cancelled: { label: "Cancelled", icon: XCircle, pill: "border-hairline bg-surface-soft text-muted" },
};

const SUBTASK_STATUS: Record<
  OrchestrationSubtask["status"],
  { label: string; icon: Icon; pill: string; dot: string; spin?: boolean }
> = {
  done: { label: "Done", icon: CheckCircle2, pill: "border-success/30 bg-success/10 text-success", dot: "bg-success" },
  running: { label: "Running", icon: Loader2, pill: "border-primary/30 bg-primary/10 text-primary-active", dot: "bg-primary", spin: true },
  queued: { label: "Queued", icon: CircleDashed, pill: "border-hairline bg-canvas text-muted", dot: "bg-muted-soft" },
  blocked: { label: "Blocked", icon: AlertTriangle, pill: "border-error/30 bg-error/10 text-error", dot: "bg-error" },
};

const EVENT_ICON: Record<OrchestrationEvent["kind"], Icon> = {
  spawn: Sparkles,
  delegate: ArrowRight,
  start: PlayCircle,
  complete: CheckCircle2,
  test: Terminal,
  decision: AlertTriangle,
};

const EVENT_TONE: Record<OrchestrationEvent["kind"], string> = {
  spawn: "border-primary/30 bg-primary/10 text-primary-active",
  delegate: "border-hairline bg-surface-soft text-body",
  start: "border-primary/30 bg-primary/10 text-primary-active",
  complete: "border-success/30 bg-success/10 text-success",
  test: "border-hairline bg-canvas text-muted",
  decision: "border-warning/40 bg-warning/15 text-ink",
};

const PHASES: { key: SubtaskPhase; label: string; caption: string }[] = [
  { key: "discover", label: "Discover", caption: "Read before changing" },
  { key: "implement", label: "Implement", caption: "The authority move" },
  { key: "verify", label: "Verify", caption: "Contracts and evidence" },
];

function SpinIcon({ icon: IconComponent, spin, className }: { icon: Icon; spin?: boolean; className?: string }) {
  return <IconComponent className={`${className ?? "h-3.5 w-3.5"} ${spin ? "animate-spin" : ""}`} />;
}

function RunStatusPill({ status, label }: { status: AutomationOrchestrationRun["status"]; label?: string }) {
  const row = RUN_STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${row.pill}`}>
      <SpinIcon icon={row.icon} spin={row.spin} />
      {label ?? row.label}
    </span>
  );
}

function SubtaskStatusPill({ status }: { status: OrchestrationSubtask["status"] }) {
  const row = SUBTASK_STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${row.pill}`}>
      <SpinIcon icon={row.icon} spin={row.spin} className="h-3 w-3" />
      {row.label}
    </span>
  );
}

function ReviewCheckRow({ check }: { check: ReviewCheck }) {
  const tone =
    check.state === "passed"
      ? "text-success"
      : check.state === "failed"
        ? "text-error"
        : "text-muted";
  const IconComponent = check.state === "passed" ? CheckCircle2 : check.state === "failed" ? XCircle : CircleDashed;
  return (
    <div className="flex items-start gap-2 text-xs">
      <IconComponent className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${tone}`} />
      <div className="min-w-0">
        <span className="font-medium text-ink">{check.label}</span>
        <span className="text-muted"> · {check.detail}</span>
      </div>
    </div>
  );
}

export function AutomationRunCanvas({
  run,
  preview = false,
}: {
  run: AutomationOrchestrationRun;
  preview?: boolean;
}) {
  const preferred = run.subtasks.find((task) => task.status === "running" || task.status === "blocked")
    ?? run.subtasks.find((task) => task.status !== "done")
    ?? run.subtasks[0];
  const [selectedId, setSelectedId] = useState(preferred?.id ?? "");
  const selected = run.subtasks.find((task) => task.id === selectedId) ?? preferred;
  const done = run.subtasks.filter((task) => task.status === "done").length;
  const running = run.subtasks.filter((task) => task.status === "running").length;
  const blocked = run.subtasks.filter((task) => task.status === "blocked").length;
  const hasPhases = run.subtasks.length > 0 && run.subtasks.every((task) => Boolean(task.phase));
  const columns = hasPhases
    ? PHASES.map((phase) => ({
        key: phase.key,
        label: phase.label,
        caption: phase.caption,
        cards: run.subtasks.filter((task) => task.phase === phase.key),
      }))
    : [
        { key: "done", label: "Completed", caption: "Finished subagent threads", cards: run.subtasks.filter((task) => task.status === "done") },
        { key: "running", label: "In flight", caption: "Currently working", cards: run.subtasks.filter((task) => task.status === "running") },
        { key: "queued", label: "Waiting", caption: "Planned or blocked", cards: run.subtasks.filter((task) => task.status === "queued" || task.status === "blocked") },
      ];


  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
            <a href="/automations" className="hover:text-ink">Automations</a>
            <ChevronRight className="h-3 w-3" />
            <span className="font-mono">{run.id}</span>
            {preview && (
              <span className="rounded-full border border-primary/30 bg-primary/10 px-2 py-0.5 font-sans text-[10px] font-semibold uppercase tracking-wider text-primary-active">
                Design preview
              </span>
            )}
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-ink">{run.taskName}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
            <span className="font-mono">{run.repo}</span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1"><GitBranch className="h-3 w-3" />{run.branch}</span>
            <span aria-hidden="true">·</span>
            <span className="font-mono">base {run.baseCommit}</span>
            <span aria-hidden="true">·</span>
            <span>{run.source}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <RunStatusPill status={run.status} label={run.statusLabel} />
          <button type="button" className={BUTTON} disabled={!preview} title={preview ? "Illustrative in the design preview" : "Thread deep links are not available in this build"}>
            <ExternalLink className="h-3.5 w-3.5" />
            Open T3 thread
          </button>
          <button type="button" className={BUTTON} disabled={!preview} title={preview ? "Illustrative in the design preview" : "Pause is not wired in this build"}>
            <PauseCircle className="h-3.5 w-3.5" />
            Pause
          </button>
        </div>
      </header>

      <section className={`${CARD} p-4`} aria-label="Run progress">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 font-medium text-ink">
            <Clock className="h-4 w-4 text-primary" />
            Orchestrator run
          </div>
          <div className="flex items-center gap-3 text-muted">
            <span>started {run.startedAt}</span>
            <span className="font-mono text-ink">{run.elapsed}</span>
            <span>deadline {run.deadlineAt}</span>
          </div>
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-hairline" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={run.elapsedPercent}>
          <div
            className={`h-full rounded-full ${run.status === "needs_decision" ? "bg-warning" : run.status === "completed" ? "bg-success" : "bg-primary"}`}
            style={{ width: `${run.elapsedPercent}%` }}
          />
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted">
          <span className="inline-flex items-center gap-1"><ListTree className="h-3 w-3" />{done}/{run.subtasks.length} subtasks done</span>
          {running > 0 && <span className="inline-flex items-center gap-1"><Loader2 className="h-3 w-3 animate-spin" />{running} running</span>}
          {blocked > 0 && <span className="inline-flex items-center gap-1 text-error"><AlertTriangle className="h-3 w-3" />{blocked} blocked</span>}
          <span className="inline-flex items-center gap-1"><Cpu className="h-3 w-3" />{run.orchestrator.model}</span>
          <span className="inline-flex items-center gap-1"><ShieldCheck className="h-3 w-3" />{run.orchestrator.signIn}</span>
        </div>
      </section>

      {run.review.decision && (
        <div role="alert" className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-warning/40 bg-warning/10 p-3">
          <div className="flex min-w-0 items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
            <div className="min-w-0">
              <p className="text-xs font-semibold text-ink">Needs decision</p>
              <p className="text-[11px] leading-relaxed text-body">{run.review.decision.question}</p>
            </div>
          </div>
          <button type="button" className={`${BUTTON} shrink-0 bg-canvas`} disabled={!preview} title={preview ? "Illustrative in the design preview" : "Thread deep links are not available in this build"}>
            <ExternalLink className="h-3.5 w-3.5" />
            Open in T3
          </button>
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(21rem,0.65fr)]">
        <div className="min-w-0 space-y-5">
          <section className="rounded-2xl border border-surface-dark-elevated bg-surface-dark p-5 text-on-dark shadow-sm" aria-label="Orchestrator">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-primary/40 bg-primary/20 text-primary">
                  <Workflow className="h-5 w-5" />
                </span>
                <div>
                  <p className="text-[10px] uppercase tracking-[0.18em] text-on-dark-soft">Orchestrator</p>
                  <h2 className="text-base font-semibold">T3 Code Thread</h2>
                </div>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-on-dark-soft/30 bg-surface-dark-elevated px-2.5 py-1 text-[11px] font-medium text-on-dark">
                <span className="relative flex h-2 w-2">
                  <span className={`absolute inline-flex h-full w-full rounded-full ${run.orchestrator.status === "running" ? "animate-ping bg-primary/60" : "bg-success/60"}`} />
                  <span className={`relative inline-flex h-2 w-2 rounded-full ${run.orchestrator.status === "running" ? "bg-primary" : "bg-success"}`} />
                </span>
                {run.orchestrator.status}
              </span>
            </div>
            <p className="mt-4 max-w-2xl text-sm leading-relaxed text-on-dark-soft">{run.orchestrator.plan}</p>
            <p className="mt-2 max-w-2xl text-xs leading-relaxed text-on-dark-soft/80">{run.orchestrator.rationale}</p>
            <div className="mt-4 grid gap-2 text-[11px] text-on-dark-soft sm:grid-cols-3">
              <div className="rounded-lg border border-surface-dark-elevated bg-surface-dark-soft p-2.5">
                <span className="block text-[9px] uppercase tracking-widest text-on-dark-soft/60">Thread</span>
                <span className="mt-0.5 block truncate font-mono text-on-dark">{run.orchestrator.threadId}</span>
              </div>
              <div className="rounded-lg border border-surface-dark-elevated bg-surface-dark-soft p-2.5">
                <span className="block text-[9px] uppercase tracking-widest text-on-dark-soft/60">Model</span>
                <span className="mt-0.5 block truncate text-on-dark">{run.orchestrator.model}</span>
              </div>
              <div className="rounded-lg border border-surface-dark-elevated bg-surface-dark-soft p-2.5">
                <span className="block text-[9px] uppercase tracking-widest text-on-dark-soft/60">Plan</span>
                <span className="mt-0.5 block text-on-dark">{run.orchestrator.subtaskCount} subtasks</span>
              </div>
            </div>
          </section>

          <section className={`${CARD} p-4`} aria-label="Subtask plan">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <Layers className="h-4 w-4 text-primary" />
                  Subtask plan
                </h2>
                <p className="mt-0.5 text-[11px] text-muted">
                  {hasPhases
                    ? "The orchestrator split the work by authority boundary, not by file count."
                    : "No phase plan was published; the board is showing T3 thread status."}
                </p>
              </div>
              <span className="rounded-full border border-hairline bg-canvas px-2.5 py-1 text-[10px] font-medium text-muted">
                {done} done · {run.subtasks.length - done} open
              </span>
            </div>
            <div className="mt-4 grid gap-3 md:grid-cols-3">
              {columns.map((column) => {
                const cards = column.cards;
                return (
                  <div key={column.key} className="space-y-2">
                    <div className="flex items-baseline justify-between gap-2 border-b border-hairline pb-1.5">
                      <div>
                        <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-ink">{column.label}</p>
                        <p className="text-[10px] text-muted">{column.caption}</p>
                      </div>
                      <span className="text-[10px] text-muted">{cards.length}</span>
                    </div>
                    <div className="space-y-2">
                      {cards.map((task) => {
                        const active = task.id === selected?.id;
                        const status = SUBTASK_STATUS[task.status];
                        return (
                          <button
                            key={task.id}
                            type="button"
                            onClick={() => setSelectedId(task.id)}
                            aria-pressed={active}
                            className={`w-full rounded-xl border p-3 text-left transition ${
                              active
                                ? "border-primary bg-primary/8 shadow-sm"
                                : "border-hairline bg-canvas hover:border-primary/40"
                            }`}
                          >
                            <div className="flex items-start justify-between gap-2">
                              <span className="rounded-full border border-hairline bg-surface-soft px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-muted">
                                {task.role}
                              </span>
                              <span className={`mt-0.5 h-2 w-2 shrink-0 rounded-full ${status.dot}`} title={status.label} />
                            </div>
                            <p className="mt-2 text-xs font-semibold leading-snug text-ink">{task.title}</p>
                            <p className="mt-1 truncate text-[10px] text-muted">{task.model}</p>
                            <div className="mt-2 flex items-center justify-between gap-2 text-[10px] text-muted">
                              <span>{task.duration}</span>
                              <span className="truncate font-mono">{task.threadId}</span>
                            </div>
                            {task.dependsOn.length > 0 && (
                              <div className="mt-2 flex flex-wrap items-center gap-1 text-[9px] text-muted">
                                <span className="uppercase tracking-wide">after</span>
                                {task.dependsOn.map((dep) => (
                                  <span key={dep} className="rounded bg-surface-soft px-1.5 py-0.5 font-mono">{dep}</span>
                                ))}
                              </div>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
            {!run.subtasks.length && (
              <p className="mt-3 rounded-lg border border-dashed border-hairline bg-canvas px-3 py-2 text-[11px] leading-relaxed text-muted">
                No subagent threads yet. The orchestrator may still be planning, or it may handle this task in one thread.
              </p>
            )}
          </section>

          {selected && (
            <section className={`${CARD} p-4`} aria-label="Selected subtask">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="text-[10px] uppercase tracking-[0.14em] text-muted">Selected subtask</p>
                  <h3 className="mt-0.5 text-sm font-semibold text-ink">{selected.title}</h3>
                </div>
                <SubtaskStatusPill status={selected.status} />
              </div>
              <p className="mt-2 text-xs leading-relaxed text-body">{selected.summary}</p>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">Files in scope</p>
                  <div className="mt-1.5 space-y-1">
                    {(selected.files ?? ["No files assigned yet"]).map((file) => (
                      <p key={file} className="flex items-center gap-1.5 font-mono text-[10px] text-body">
                        <FileCode2 className="h-3 w-3 shrink-0 text-muted" />
                        <span className="truncate">{file}</span>
                      </p>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">Artifacts</p>
                  <div className="mt-1.5 space-y-1">
                    {(selected.artifacts ?? ["No artifact published yet"]).map((artifact) => (
                      <p key={artifact} className="flex items-center gap-1.5 font-mono text-[10px] text-body">
                        <Terminal className="h-3 w-3 shrink-0 text-muted" />
                        <span className="truncate">{artifact}</span>
                      </p>
                    ))}
                  </div>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" className={BUTTON} disabled={!preview} title={preview ? "Illustrative in the design preview" : "Thread deep links are not available in this build"}>
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open subagent thread
                </button>
                <button type="button" className={BUTTON} disabled={!preview} title={preview ? "Illustrative in the design preview" : "Transcript view is not wired in this build"}>
                  <Bot className="h-3.5 w-3.5" />
                  View transcript
                </button>
              </div>
            </section>
          )}
        </div>

        <div className="min-w-0 space-y-5">
          <section className={`${CARD} p-4`} aria-label="Live activity">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
                <Activity className="h-4 w-4 text-primary" />
                Live activity
              </h2>
              <span className="inline-flex items-center gap-1 text-[10px] text-muted">
                <span className={`h-1.5 w-1.5 rounded-full ${run.live ? "animate-pulse bg-success" : "bg-muted-soft"}`} />
                {run.live ? "live · auto-refresh 5s" : "saved snapshot"}
              </span>
            </div>
            <ol className="mt-3 space-y-3 border-l border-hairline pl-4">
              {run.events.map((event, index) => {
                const IconComponent = EVENT_ICON[event.kind];
                return (
                  <li key={`${event.at}-${index}`} className="relative">
                    <span className={`absolute -left-[1.42rem] top-0.5 flex h-5 w-5 items-center justify-center rounded-full border bg-canvas ${EVENT_TONE[event.kind]}`}>
                      <IconComponent className="h-3 w-3" />
                    </span>
                    <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
                      <span className="text-[10px] font-semibold text-ink">{event.actor}</span>
                      <span className="font-mono text-[9px] text-muted">{event.at}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-body">{event.text}</p>
                  </li>
                );
              })}
            </ol>
          </section>

          <section className={`${CARD} p-4`} aria-label="Review gate">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
              <ShieldCheck className="h-4 w-4 text-primary" />
              Review gate
            </h2>
            <p className="mt-0.5 text-[11px] text-muted">The orchestrator cannot publish until these pass.</p>
            <div className="mt-3 space-y-2">
              {run.review.checks.map((check) => <ReviewCheckRow key={check.label} check={check} />)}
            </div>
            {run.summary && (
              <p className="mt-3 max-h-32 overflow-auto rounded-lg border border-hairline bg-canvas px-3 py-2 text-[11px] leading-relaxed text-body">
                {run.summary}
              </p>
            )}
            {run.review.prUrl && (
              <a
                href={run.review.prUrl}
                target="_blank"
                rel="noreferrer"
                className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-success/30 bg-success/10 px-3 py-2 text-xs font-medium text-success hover:bg-success/15"
              >
                <span className="inline-flex items-center gap-1.5"><GitPullRequest className="h-3.5 w-3.5" />Pull request opened</span>
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
            {run.review.decision && (
              <div className="mt-3 rounded-lg border border-warning/40 bg-warning/10 p-3">
                <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-warning">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  Needs decision
                </p>
                <p className="mt-1 text-xs font-medium text-ink">{run.review.decision.question}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-body">{run.review.decision.detail}</p>
                <button type="button" className={`${BUTTON} mt-2 bg-canvas`} disabled={!preview} title={preview ? "Illustrative in the design preview" : "Thread deep links are not available in this build"}>
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open in T3
                </button>
              </div>
            )}
          </section>

          <section className={`${CARD} p-4`} aria-label="Run context">
            <h2 className="text-sm font-semibold text-ink">Run context</h2>
            <dl className="mt-2 space-y-1.5 text-[10px]">
              <div className="flex items-baseline justify-between gap-3">
                <dt className="text-muted">Repository</dt>
                <dd className="truncate font-mono text-body">{run.repo}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-3">
                <dt className="text-muted">Branch</dt>
                <dd className="truncate font-mono text-body">{run.branch}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-3">
                <dt className="text-muted">Base commit</dt>
                <dd className="font-mono text-body">{run.baseCommit}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-3">
                <dt className="text-muted">Image</dt>
                <dd className="truncate font-mono text-body">{run.imageDigest}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-3">
                <dt className="text-muted">Container</dt>
                <dd className="truncate font-mono text-body">{run.containerId}</dd>
              </div>
            </dl>
          </section>
        </div>
      </div>

      {preview && (
        <p className="rounded-xl border border-dashed border-hairline bg-canvas px-4 py-3 text-[11px] leading-relaxed text-muted">
          Design preview with seeded orchestration data. The live view will read the orchestrator thread and its delegated
          subagent threads from the run&apos;s T3 shell snapshot; thread buttons are illustrative until that projection is wired.
        </p>
      )}
    </div>
  );
}
