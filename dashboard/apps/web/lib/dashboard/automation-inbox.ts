import { ACTIVE_RUN_STATUS_SET, AUTOMATION_TIMEZONE } from "@dashboard/types";
import { createStore, type Observable } from "./store";
import type { DependencyGraph } from "./automation-dependency-graph";
import type { AutomationRun, AutomationSelection, AutomationTask } from "./automations";

/** One open Issue in the retained repository snapshot shared by List and Dependencies. */
export interface AutomationIssue {
  number: number;
  title: string;
  state: string;
  labels: string[];
  updated_at: string;
  url: string;
  ready: boolean;
  blocked: boolean;
  in_cycle: boolean;
}

/** Shared repository execution configuration; never a runnable or scheduled task. */
export interface RepositorySettings {
  repo: string;
  revision: number;
  branch?: string | null;
  dockerfile: string;
  required_tools: Array<{ name: string; command: string[]; expected?: string }>;
  required_checks: string[][];
  deadline_minutes: number;
  models: AutomationSelection[];
  orchestrator?: AutomationSelection | null;
  subagent?: AutomationSelection | null;
  image_digest?: string | null;
  readiness?: { ready: boolean; detail: string; checks?: unknown[] };
  updated_at?: string;
}

export interface PendingInput {
  id: string;
  question_id?: string;
  question: string;
  state?: string;
  required?: boolean;
  header?: string;
  options?: Array<{ label: string; description?: string }>;
}

export interface AutomationRunDetail extends AutomationRun {
  pending_inputs?: PendingInput[];
  input_answers?: Array<Record<string, unknown>>;
  awaiting_input_since?: string | null;
  remaining_seconds?: number | null;
  continue_pending?: boolean;
}

export interface AutomationInboxState {
  repo: string;
  snapshot: DependencyGraph | null;
  loading: boolean;
  refreshing: boolean;
  error: string;
  settings: RepositorySettings | null;
  timezone: string;
  settingsLoading: boolean;
  settingsError: string;
  settingsSaving: boolean;
  runs: AutomationRun[];
  runDetails: Record<string, AutomationRunDetail>;
  answerBusy: boolean;
}

export interface AutomationInboxDeps {
  request?: typeof fetch;
  runs?: Observable<{ runs: AutomationRun[]; tasks?: AutomationTask[] }>;
  now?: () => Date;
}

export interface AutomationInbox extends Observable<AutomationInboxState> {
  seedDefaultRepository(repo: string): void;
  selectRepository(repo: string): void;
  loadSnapshot(): Promise<void>;
  refreshIssues(): Promise<void>;
  loadSettings(): Promise<void>;
  saveSettings(settings: Partial<RepositorySettings>): Promise<void>;
  checkSettings(): Promise<void>;
  inspectRun(runId: string): Promise<void>;
  answerRun(runId: string, requestId: string, answers: Record<string, string>): Promise<void>;
  cancelRun(runId: string): Promise<void>;
}

const activeStatuses = ACTIVE_RUN_STATUS_SET;
const message = (error: unknown) => error instanceof Error ? error.message : String(error);

export function createAutomationInbox(
  deps: AutomationInboxDeps = {},
  initial: Partial<AutomationInboxState> = {},
): AutomationInbox {
  const request: typeof fetch = deps.request ?? ((input, init) => fetch(input, init));
  const runsSource = deps.runs;
  const store = createStore<AutomationInboxState>({
    repo: "",
    snapshot: null,
    loading: false,
    refreshing: false,
    error: "",
    settings: null,
    timezone: AUTOMATION_TIMEZONE,
    settingsLoading: false,
    settingsError: "",
    settingsSaving: false,
    runs: runsSource?.snapshot().runs ?? [],
    runDetails: {},
    answerBusy: false,
    ...initial,
  });
  let generation = 0;
  let snapshotSequence = 0;
  let settingsSequence = 0;
  let defaultSeeded = false;

  async function json<T>(url: string, init?: RequestInit): Promise<T> {
    const response = await request(url, { cache: "no-store", ...init });
    if (!response.ok) {
      const data = (await response.json().catch(() => null)) as {
        detail?: string;
        error?: string;
      } | null;
      throw new Error(data?.detail ?? data?.error ?? `${response.status} ${response.statusText}`);
    }
    return response.json() as Promise<T>;
  }

  function seedDefaultRepository(repo: string) {
    if (!repo || defaultSeeded) return;
    defaultSeeded = true;
    if (!store.snapshot().repo) selectRepository(repo);
  }

  function selectRepository(repo: string) {
    if (repo === store.snapshot().repo) return;
    generation += 1;
    store.set({
      repo,
      snapshot: null,
      loading: false,
      refreshing: false,
      error: "",
      settings: null,
      settingsError: "",
    });
    if (repo) {
      void loadSnapshot();
      void loadSettings();
    }
  }

  async function loadSnapshot() {
    const { repo } = store.snapshot();
    if (!repo) return;
    const ownGeneration = generation;
    const sequence = ++snapshotSequence;
    store.set({ loading: true, error: "" });
    try {
      const data = await json<{ repo: string; snapshot: DependencyGraph | null }>(
        `/api/automation-issue-snapshot?repo=${encodeURIComponent(repo)}`,
      );
      if (ownGeneration !== generation || sequence !== snapshotSequence) return;
      store.set({ snapshot: data.snapshot, loading: false, error: "" });
    } catch (error) {
      if (ownGeneration === generation && sequence === snapshotSequence) {
        store.set({ loading: false, error: message(error) });
      }
    }
  }

  async function loadSettings() {
    const { repo } = store.snapshot();
    if (!repo) return;
    const ownGeneration = generation;
    const sequence = ++settingsSequence;
    store.set({ settingsLoading: true, settingsError: "" });
    try {
      const data = await json<{
        repo: string;
        settings: RepositorySettings | null;
        timezone?: string;
      }>(`/api/automation-repository-settings?repo=${encodeURIComponent(repo)}`);
      if (ownGeneration === generation && sequence === settingsSequence) {
        store.set({
          settings: data.settings,
          ...(typeof data.timezone === "string" && data.timezone.trim()
            ? { timezone: data.timezone.trim() }
            : {}),
          settingsError: "",
        });
      }
    } catch (error) {
      if (ownGeneration === generation && sequence === settingsSequence) {
        store.set({ settingsError: message(error) });
      }
    } finally {
      if (ownGeneration === generation && sequence === settingsSequence) {
        store.set({ settingsLoading: false });
      }
    }
  }

  async function inspectRun(runId: string) {
    try {
      const detail = await json<AutomationRunDetail>(
        `/api/automation-runs/${encodeURIComponent(runId)}`,
      );
      store.set({
        runDetails: { ...store.snapshot().runDetails, [runId]: detail },
        runs: [detail, ...store.snapshot().runs.filter((run) => run.id !== runId)],
      });
    } catch (error) {
      store.set({ error: message(error) });
    }
  }

  runsSource?.subscribe(() => {
    const source = runsSource.snapshot();
    store.set({ runs: source.runs });
    const repo = store.snapshot().repo;
    const details = { ...store.snapshot().runDetails };
    for (const run of source.runs) {
      const issue = (run as AutomationRun & { issue?: { repo?: string; number?: number } }).issue;
      if (details[run.id] || (issue?.repo === repo && run.status === "awaiting_input")) {
        const rich = run as AutomationRunDetail;
        if (Array.isArray(rich.pending_inputs) || details[run.id]) {
          details[run.id] = { ...details[run.id], ...rich };
        } else {
          void inspectRun(run.id);
        }
      }
    }
    store.set({ runDetails: details });
  });
  if (runsSource) {
    for (const run of runsSource.snapshot().runs) {
      if (run.status === "awaiting_input") void inspectRun(run.id);
    }
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    seedDefaultRepository,
    selectRepository,
    loadSnapshot,
    async refreshIssues() {
      const { repo, refreshing } = store.snapshot();
      if (!repo || refreshing) return;
      const ownGeneration = generation;
      const sequence = ++snapshotSequence;
      store.set({ refreshing: true, error: "" });
      try {
        const data = await json<{ repo: string; snapshot: DependencyGraph }>(
          "/api/automation-issue-snapshot/refresh",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ repo }),
          },
        );
        if (ownGeneration !== generation || sequence !== snapshotSequence) return;
        store.set({ snapshot: data.snapshot, refreshing: false, error: "" });
      } catch (error) {
        // A failed refresh keeps the previous complete snapshot and its timestamp.
        if (ownGeneration === generation && sequence === snapshotSequence) {
          store.set({ refreshing: false, error: message(error) });
        }
      }
    },
    loadSettings,
    async saveSettings(settings) {
      const { repo } = store.snapshot();
      if (!repo) return;
      const ownGeneration = generation;
      const sequence = ++settingsSequence;
      store.set({ settingsSaving: true, settingsError: "" });
      try {
        const payload: Record<string, unknown> = {
          repo,
          branch: settings.branch ?? null,
          dockerfile: settings.dockerfile ?? "",
          required_tools: settings.required_tools ?? [],
          required_checks: settings.required_checks ?? [],
          deadline_minutes: Number(settings.deadline_minutes ?? 90),
          models: settings.models ?? [],
          orchestrator: settings.orchestrator ?? null,
          subagent: settings.subagent ?? null,
        };
        const saved = await json<{
          repo: string;
          settings: RepositorySettings;
          timezone?: string;
        }>("/api/automation-repository-settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (ownGeneration === generation && sequence === settingsSequence) {
          store.set({
            settings: saved.settings,
            ...(typeof saved.timezone === "string" && saved.timezone.trim()
              ? { timezone: saved.timezone.trim() }
              : {}),
          });
        }
      } catch (error) {
        if (ownGeneration === generation && sequence === settingsSequence) {
          store.set({ settingsError: message(error) });
        }
      } finally {
        if (ownGeneration === generation && sequence === settingsSequence) {
          store.set({ settingsSaving: false });
        }
      }
    },
    async checkSettings() {
      const { repo, settings } = store.snapshot();
      if (!repo || !settings) return;
      const ownGeneration = generation;
      try {
        const data = await json<{
          repo: string;
          settings: RepositorySettings;
          timezone?: string;
        }>("/api/automation-repository-settings/check", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ repo }),
        });
        if (ownGeneration === generation) {
          store.set({
            settings: data.settings,
            ...(typeof data.timezone === "string" && data.timezone.trim()
              ? { timezone: data.timezone.trim() }
              : {}),
          });
        }
      } catch (error) {
        if (ownGeneration === generation) {
          store.set({ settingsError: message(error) });
        }
      }
    },
    inspectRun,
    async answerRun(runId, requestId, answers) {
      store.set({ answerBusy: true, error: "" });
      try {
        const run = await json<AutomationRunDetail>(
          `/api/automation-runs/${encodeURIComponent(runId)}/answer`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ request_id: requestId, answers }),
          },
        );
        store.set({
          runDetails: { ...store.snapshot().runDetails, [runId]: run },
          runs: [run, ...store.snapshot().runs.filter((item) => item.id !== runId)],
        });
      } catch (error) {
        store.set({ error: message(error) });
      } finally {
        store.set({ answerBusy: false });
      }
    },
    async cancelRun(runId) {
      try {
        const run = await json<AutomationRunDetail>(
          `/api/automation-runs/${encodeURIComponent(runId)}/cancel`,
          { method: "POST" },
        );
        store.set({
          runDetails: { ...store.snapshot().runDetails, [runId]: run },
          runs: [run, ...store.snapshot().runs.filter((item) => item.id !== runId)],
        });
      } catch (error) {
        store.set({ error: message(error) });
      }
    },
  };
}

export { activeStatuses };
