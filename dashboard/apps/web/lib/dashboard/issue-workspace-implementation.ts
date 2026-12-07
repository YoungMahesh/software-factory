import type {
  AutomationModelChoice,
  AutomationSelection,
  AutomationSignIn,
} from "./automations";
import type { ImplementationRun, VerificationSession } from "./issue-workspace-types";

export const IMPLEMENTATION_TERMINAL = new Set([
  "completed",
  "no_change",
  "cancelled",
  "needs_decision",
  "quota_blocked",
  "failed",
  "timed_out",
  "interrupted",
  "missed",
  "skipped",
  "needs_verification",
  "partial",
]);

export function selectionReady(
  selection: AutomationSelection | null | undefined,
  models: AutomationModelChoice[],
  signIns: AutomationSignIn[],
) {
  if (
    !selection ||
    !selection.model ||
    !selection.sign_in_id ||
    !selection.provider
  ) {
    return false;
  }
  const choice = models.find(
    (model) =>
      model.provider === selection.provider &&
      model.model === selection.model,
  );
  if (!choice) return false;
  const signIn = signIns.find((item) => item.id === selection.sign_in_id);
  if (!signIn || signIn.provider !== selection.provider || !signIn.ready) {
    return false;
  }
  const option = selection.options[choice.option_key];
  return option == null || choice.options.includes(String(option));
}

export function implementationReady(
  orchestrator: AutomationSelection | null | undefined,
  subagent: AutomationSelection | null | undefined,
  models: AutomationModelChoice[],
  signIns: AutomationSignIn[],
) {
  return (
    selectionReady(orchestrator, models, signIns) &&
    selectionReady(subagent, models, signIns)
  );
}

export function orchestratorPrefill(
  session: VerificationSession | null,
): AutomationSelection | null {
  return session?.model ?? null;
}

/** Backend states that accept an explicit resume request. */
export const PUBLICATION_RESUMABLE = new Set([
  "partial",
  "quota_blocked",
  "interrupted",
  "failed",
  "timed_out",
  "needs_verification",
]);

/**
 * Whether the page may offer comment-only publication recovery.
 *
 * A PR link and an unconfirmed comment are required, so a publishing window or
 * a legacy completed run cannot show a button the backend would reject.
 */
export function canResumePublication(
  run: ImplementationRun | null | undefined,
) {
  if (!run || !run.pr_url || run.comment_state === "commented") return false;
  return PUBLICATION_RESUMABLE.has(run.status);
}

export function isImplementationRunActive(
  run: ImplementationRun | null | undefined,
) {
  return Boolean(run && !IMPLEMENTATION_TERMINAL.has(run.status));
}

const STAGES = [
  { key: "queued", label: "Queued" },
  { key: "preparing", label: "Preparing" },
  { key: "implementing", label: "Implementing" },
  { key: "awaiting_input", label: "Awaiting input" },
  { key: "checking", label: "Checking" },
  { key: "publishing", label: "Publishing" },
  { key: "terminal", label: "Terminal" },
] as const;

const STAGE_BY_STATUS: Record<string, number> = {
  queued: 0,
  preparing: 1,
  awaiting_input: 3,
  checking: 4,
  publishing: 5,
};
const TERMINAL_STAGE = 6;
const DEFAULT_STAGE = 2;

export function implementationStage(status: string | null | undefined) {
  let index = DEFAULT_STAGE;
  if (status && status in STAGE_BY_STATUS) index = STAGE_BY_STATUS[status];
  else if (status && IMPLEMENTATION_TERMINAL.has(status)) index = TERMINAL_STAGE;
  return { ...STAGES[index], index };
}

export function implementationStages() {
  return STAGES;
}

export function implementationQuestions(run: ImplementationRun | null) {
  if (!run || run.status !== "awaiting_input") return [];
  return (run.pending_inputs ?? []).filter(
    (question) => !question.state || question.state === "pending",
  );
}

export function planSubtasks(run: ImplementationRun | null) {
  return run?.orchestration?.subtasks ?? [];
}
