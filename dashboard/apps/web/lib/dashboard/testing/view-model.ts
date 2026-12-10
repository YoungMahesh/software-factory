import type { WritingModelOption } from "@dashboard/types";
import type { TestRun, TestStage, TestStatus, TestingAction, TestingPrerequisite, TestingSelection, TestingSuite } from "./types";
import { TestingApiError } from "./api";

export function isActiveStatus(status: TestStatus): boolean { return status === "queued" || status === "running"; }
export function outcomeLabel(status: TestStatus, failureKinds: string[] = []): string {
  if (status === "failed") return failureKinds.includes("infrastructure") ? "Error (infrastructure)" : "Failed (behaviour)";
  return ({ passed: "Passed", error: "Error (infrastructure)", cancelled: "Cancelled", timed_out: "Timed out", interrupted: "Interrupted", running: "Running", queued: "Queued" } as const)[status];
}
export function canStartSuite(suite: TestingSuite): boolean {
  return suite.can_start === true && suite.prerequisites.every((item) => item.status === "ready");
}
export function prerequisiteAction(prerequisite: TestingPrerequisite): TestingAction | null {
  return prerequisite.action ?? null;
}
function readyOpenCodeOptions(options: WritingModelOption[]): WritingModelOption[] {
  return options.filter((option) => option.provider === "opencode" && option.issues_ready);
}
function initialThoughtLevel(option: WritingModelOption): string {
  const levels = option.thought_levels ?? [];
  if (option.default_thought_level && levels.some((level) => level.id === option.default_thought_level)) return option.default_thought_level;
  if (levels.some((level) => level.id === "max")) return "max";
  return levels[0]?.id ?? "";
}
export function defaultSelection(options: WritingModelOption[]): TestingSelection | null {
  const ready = readyOpenCodeOptions(options);
  const chosen = ready.find((option) => option.model === "opencode-go/deepseek-v4.1-flash" && option.thought_levels?.some((level) => level.id === "max"))
    ?? ready.find((option) => option.is_default)
    ?? ready[0];
  return chosen ? { provider: chosen.provider, model: chosen.model, thought_level: chosen.model === "opencode-go/deepseek-v4.1-flash" && chosen.thought_levels?.some((level) => level.id === "max") ? "max" : initialThoughtLevel(chosen) } : null;
}
export function selectionForModel(options: WritingModelOption[], model: string): TestingSelection | null {
  const option = readyOpenCodeOptions(options).find((item) => item.model === model);
  return option ? { provider: option.provider, model: option.model, thought_level: initialThoughtLevel(option) } : null;
}
export function selectionLabel(selection: TestingSelection | null | undefined, options: WritingModelOption[] = []): string {
  if (!selection) return "Default (DeepSeek V4.1 Flash, Max)";
  const option = options.find((item) => item.provider === selection.provider && item.model === selection.model);
  const model = option?.label ?? selection.model;
  const level = option?.thought_levels?.find((item) => item.id === selection.thought_level)?.label ?? selection.thought_level;
  return `${model}${level ? ` · ${level}` : ""}`;
}
/** The active run named by a 409 response, when the backend supplied it. */
export function activeRunFromError(error: unknown): TestRun | null {
  if (!(error instanceof TestingApiError) || error.status !== 409) return null;
  const detail = error.detail as { active_run?: TestRun } | null;
  return detail?.active_run ?? null;
}
/** The unmet prerequisites named by a 412 response. */
export function missingPrerequisitesFromError(error: unknown): TestingPrerequisite[] {
  if (!(error instanceof TestingApiError) || error.status !== 412) return [];
  const detail = error.detail as { missing?: TestingPrerequisite[] } | null;
  return detail?.missing ?? [];
}
/** True once the backend has answered definitively, so the next start intent may use a new request id. */
export function requestSettled(error: unknown): boolean {
  return error instanceof TestingApiError && error.status > 0 && error.status < 500;
}
export function stageRows(run: Pick<TestRun, "stages" | "stage">): TestStage[] {
  const rows = [...(run.stages ?? [])];
  if (run.stage && !rows.some((stage) => stage.id === run.stage)) rows.push({ id: run.stage, label: run.stage, status: "running" });
  return rows;
}
export function pollDelayFor(run: Pick<TestRun, "status">): number | null { return isActiveStatus(run.status) ? 3000 : null; }
export function resolveStartRequestId(current: string | null, settled: boolean, create: () => string): string {
  return current && !settled ? current : create();
}
export function formatDuration(milliseconds?: number | null): string {
  if (milliseconds == null || !Number.isFinite(milliseconds)) return "—";
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${seconds % 60}s`;
}
export function durationForRun(run: Pick<TestRun, "status" | "created_at" | "started_at" | "finished_at" | "report">, now = Date.now()): string {
  if (run.report?.duration_ms != null) return formatDuration(run.report.duration_ms);
  const start = run.started_at ? Date.parse(run.started_at) : Date.parse(run.created_at);
  const end = run.finished_at ? Date.parse(run.finished_at) : isActiveStatus(run.status) ? now : Number.NaN;
  return Number.isFinite(start) && Number.isFinite(end) ? formatDuration(end - start) : "—";
}
