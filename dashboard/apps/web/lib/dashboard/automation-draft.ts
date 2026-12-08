import { AUTOMATION_TIMEZONE } from "@dashboard/types";
import {
  AUTOMATION_PROVIDERS,
  type AutomationModelChoice,
  type AutomationProvider,
  type AutomationSelection,
  type AutomationSignIn,
  type AutomationTask,
} from "./automation-types";

const emptyTask = (timezone = AUTOMATION_TIMEZONE): Partial<AutomationTask> => ({
  name: "",
  repo: "",
  branch: "",
  skill: "",
  prompt: "",
  files: {},
  dockerfile: "",
  required_tools: [],
  required_checks: [],
  schedule_time: "09:00",
  timezone,
  grace_minutes: 30,
  deadline_minutes: 90,
  models: [],
  issue_labels: [],
  enabled: false,
});

export function automationDraft(task?: AutomationTask, timezone = AUTOMATION_TIMEZONE): Partial<AutomationTask> {
  return task ? structuredClone(task) : emptyTask(timezone);
}

export function defaultOptionForChoice(choice?: AutomationModelChoice): Record<string, unknown> {
  return choice?.default_option ? { [choice.option_key]: choice.default_option } : {};
}

export function switchAutomationProvider(
  provider: AutomationProvider,
  modelChoices: AutomationModelChoice[],
  signIns: AutomationSignIn[],
): Partial<AutomationSelection> {
  const model = modelChoices.find((m) => m.provider === provider);
  const available = signIns.filter((s) => s.provider === provider);
  const signIn = available.find((s) => s.ready) ?? available[0];
  return {
    provider,
    model: model?.model ?? "",
    sign_in_id: signIn?.id ?? "",
    options: defaultOptionForChoice(model),
  };
}

export function switchAutomationModel(
  provider: AutomationProvider,
  modelId: string,
  modelChoices: AutomationModelChoice[],
): Partial<AutomationSelection> {
  const choice = modelChoices.find((m) => m.provider === provider && m.model === modelId);
  return { model: modelId, options: defaultOptionForChoice(choice) };
}

export function setAutomationReasoningOption(
  selection: AutomationSelection,
  choice: AutomationModelChoice | undefined,
  value: string,
): Record<string, unknown> {
  if (!choice) return {};
  return value ? { [choice.option_key]: value } : {};
}

export function addAutomationModel(
  current: AutomationSelection[],
  modelChoices: AutomationModelChoice[],
  signIns: AutomationSignIn[],
): AutomationSelection[] {
  const chosenProvider =
    AUTOMATION_PROVIDERS.find((p) => signIns.some((s) => s.provider === p && s.ready) && modelChoices.some((m) => m.provider === p)) ??
    AUTOMATION_PROVIDERS.find((p) => signIns.some((s) => s.provider === p) && modelChoices.some((m) => m.provider === p));
  if (!chosenProvider) return current;
  const patch = switchAutomationProvider(chosenProvider, modelChoices, signIns);
  if (!patch.model || !patch.sign_in_id) return current;
  return [...current, {
    provider: chosenProvider,
    sign_in_id: patch.sign_in_id,
    model: patch.model,
    options: patch.options ?? {},
  }];
}

export function isTaskEnableable(task: AutomationTask | null, signIns: AutomationSignIn[]): boolean {
  if (!task || !task.readiness?.ready || !task.prompt.trim() || !task.models.length) return false;
  return task.models.every((m) => signIns.some((s) => s.id === m.sign_in_id && s.provider === m.provider && s.ready));
}

export function formatTimeZoneShort(timeZone: string, date = new Date()): string {
  try {
    const part = new Intl.DateTimeFormat("en-IN", {
      timeZone,
      timeZoneName: "short",
    })
      .formatToParts(date)
      .find((item) => item.type === "timeZoneName")?.value;
    return part || timeZone;
  } catch {
    return timeZone;
  }
}

export function formatNextExecution(
  task: AutomationTask | null,
  nextRuns: Record<string, string | null>,
  fallbackTimezone = AUTOMATION_TIMEZONE,
): string {
  if (!task) return "—";
  if (!task.enabled) return "Paused";
  const timeZone = task.timezone || fallbackTimezone;
  const nextIso = nextRuns[task.id];
  if (!nextIso) return `${task.schedule_time} ${formatTimeZoneShort(timeZone)} (daily)`;
  const parsed = new Date(nextIso);
  if (Number.isNaN(parsed.getTime())) return nextIso;
  try {
    const formatted = new Intl.DateTimeFormat("en-IN", {
      timeZone,
      dateStyle: "medium",
      timeStyle: "short",
    }).format(parsed);
    return `${formatted} ${formatTimeZoneShort(timeZone, parsed)}`;
  } catch {
    return nextIso;
  }
}

export function parseTaskDraftPayload(
  draft: Partial<AutomationTask>,
  filesText: string,
  toolsText: string,
  labelsText: string,
  checksText?: string,
  defaultTimezone = AUTOMATION_TIMEZONE,
): Partial<AutomationTask> {
  const files = JSON.parse(filesText) as unknown;
  const tools = JSON.parse(toolsText) as unknown;
  if (!files || Array.isArray(files) || typeof files !== "object" || !Array.isArray(tools)) {
    throw new Error("Files must be an object and required tools must be a list.");
  }
  let requiredChecks = draft.required_checks ?? [];
  if (checksText !== undefined) {
    const checks = JSON.parse(checksText) as unknown;
    if (
      !Array.isArray(checks) ||
      checks.some(
        (argv) =>
          !Array.isArray(argv) ||
          !argv.length ||
          argv.some((part) => typeof part !== "string" || !part.trim()),
      )
    ) {
      throw new Error("Required checks must be a list of nonempty argv string lists.");
    }
    requiredChecks = checks as string[][];
  }
  return {
    ...draft,
    files: files as Record<string, string>,
    required_tools: tools as AutomationTask["required_tools"],
    required_checks: requiredChecks,
    issue_labels: labelsText.split(",").map((x) => x.trim()).filter(Boolean),
    timezone: draft.timezone || defaultTimezone,
    enabled: false,
  };
}
