import { createStore, type Observable } from "./store";
import type { AutomationSelection } from "./automations";

/** One GitHub Issue relationship shown as context on the issue page. */
export interface IssueDependency {
  repo: string;
  number: number;
  title: string;
  url: string;
  state: string;
}

/** A direct Issue read, independent of Inbox eligibility or the retained graph. */
export interface IssueDetail {
  repo: string;
  number: number;
  title: string;
  body: string;
  state: string;
  labels: string[];
  url: string;
  updated_at: string;
  fingerprint: string;
  blocked_by: IssueDependency[];
  blocking: IssueDependency[];
  dependencies_known: boolean;
  dependency_error: string | null;
  fetched_at: string;
}

export type VerificationState =
  | "queued"
  | "preparing"
  | "verifying"
  | "awaiting_answers"
  | "ready"
  | "needs_decision"
  | "quota_blocked"
  | "failed"
  | "cancelled";

export interface VerificationIssueVersion {
  title: string;
  body: string;
  labels: string[];
  fingerprint: string;
  updated_at: string;
}

export interface VerificationBaseline {
  ref: string;
  commit: string;
  verified_at: string;
}

export interface VerificationEvidence {
  file: string;
  lines?: string | null;
  code?: string | null;
  note?: string | null;
}

export interface VerificationQuestion {
  id: string;
  round: number;
  text: string;
  recommended_answer: string;
  state: "pending" | "answered";
  answer?: Record<string, unknown> | null;
}

export interface VerificationFindings {
  recommendation: "valid" | "close" | "update";
  summary: string;
  evidence: VerificationEvidence[];
  proposed_title?: string | null;
  proposed_body?: string | null;
  close_comment?: string | null;
  questions: VerificationQuestion[];
}

export interface VerificationSession {
  id: string;
  repo: string;
  number: number;
  state: VerificationState;
  issue_version: VerificationIssueVersion;
  baseline: VerificationBaseline | null;
  model: AutomationSelection;
  findings: VerificationFindings | null;
  questions: VerificationQuestion[];
  image_digest?: string | null;
  error: string | null;
  failure_stage: "preparation" | "execution" | null;
  created_at: string;
  updated_at: string;
  claimed_at: string | null;
  verified_at: string | null;
  finished_at: string | null;
  deadline_at: string | null;
}

export interface IssueWorkspaceState {
  repo: string;
  number: number | null;
  issue: IssueDetail | null;
  loading: boolean;
  error: string;
  session: VerificationSession | null;
  sessionLoading: boolean;
  sessionStarting: boolean;
  sessionError: string;
}

export interface IssueWorkspaceDeps {
  request?: typeof fetch;
  interval?: (fn: () => void, ms: number) => ReturnType<typeof setInterval>;
  clearInterval?: (handle: ReturnType<typeof setInterval>) => void;
}

export interface IssueWorkspace extends Observable<IssueWorkspaceState> {
  /** Read the Issue for the current route; a successful read for the same route is reused. */
  load(repo: string, number: number): Promise<void>;
  /** Re-read only the Issue, keeping the previous read visible while the request is in flight. */
  refresh(): Promise<void>;
  /** Load the active verification session for the route, or null. */
  loadSession(repo: string, number: number): Promise<void>;
  /** Start or return the active Issue Verification Session. */
  startVerification(
    repo: string,
    number: number,
    selection: AutomationSelection,
  ): Promise<void>;
  /** Fetch one progress update while a verification is queued, preparing, or verifying. */
  pollSession(): Promise<void>;
  stopPolling(): void;
}

const message = (error: unknown) =>
  error instanceof Error ? error.message : String(error);

const validNumber = (number: number) => Number.isInteger(number) && number > 0;
const ACTIVE_POLL_STATES: VerificationState[] = [
  "queued",
  "preparing",
  "verifying",
];

export function isVerificationPolling(session: VerificationSession | null) {
  return Boolean(session && ACTIVE_POLL_STATES.includes(session.state));
}

export function isVerificationActive(session: VerificationSession | null) {
  return Boolean(
    session && session.state !== "failed" && session.state !== "cancelled",
  );
}

export const POLL_MS = 2500;

export function createIssueWorkspace(
  deps: IssueWorkspaceDeps = {},
  initial: Partial<IssueWorkspaceState> = {},
): IssueWorkspace {
  const request: typeof fetch =
    deps.request ?? ((input, init) => fetch(input, init));
  const timer =
    deps.interval ?? ((fn, ms) => setInterval(fn, ms));
  const clear = deps.clearInterval ?? ((handle) => clearInterval(handle));
  const store = createStore<IssueWorkspaceState>({
    repo: "",
    number: null,
    issue: null,
    loading: false,
    error: "",
    session: null,
    sessionLoading: false,
    sessionStarting: false,
    sessionError: "",
    ...initial,
  });
  let generation = 0;
  let sessionGeneration = 0;
  let poll: ReturnType<typeof setInterval> | null = null;

  async function json<T>(url: string, init?: RequestInit): Promise<T> {
    const response = await request(url, { cache: "no-store", ...init });
    const data = (await response.json().catch(() => null)) as
      | T
      | { detail?: string; error?: string }
      | null;
    if (!response.ok) {
      throw new Error(
        (data as { detail?: string } | null)?.detail ??
          (data as { error?: string } | null)?.error ??
          `${response.status} ${response.statusText}`,
      );
    }
    return data as T;
  }

  function stopPolling() {
    if (poll !== null) clear(poll);
    poll = null;
  }

  function startPolling() {
    if (poll !== null) return;
    if (!isVerificationPolling(store.snapshot().session)) return;
    poll = timer(() => void pollSession(), POLL_MS);
  }

  async function pollSession() {
    const current = store.snapshot().session;
    if (!current || !isVerificationPolling(current)) {
      stopPolling();
      return;
    }
    const own = sessionGeneration;
    try {
      const progress = await json<{ session: VerificationSession }>(
        `/api/issue-workspace/sessions/${encodeURIComponent(current.id)}/progress`,
      );
      if (own !== sessionGeneration) return;
      if (store.snapshot().session?.id !== current.id) return;
      store.set({ session: progress.session, sessionError: "" });
      if (!isVerificationPolling(progress.session)) stopPolling();
    } catch (error) {
      if (own === sessionGeneration) {
        store.set({ sessionError: message(error) });
      }
    }
  }

  async function read(
    repo: string,
    number: number,
    own: number,
    keepIssue: boolean,
  ) {
    try {
      const params = new URLSearchParams({ repo, number: String(number) });
      const data = await json<IssueDetail>(
        `/api/issue-workspace/issue?${params}`,
      );
      if (own === generation) {
        store.set({ issue: data, loading: false, error: "" });
      }
    } catch (error) {
      if (own === generation) {
        store.set({
          ...(keepIssue ? {} : { issue: null }),
          loading: false,
          error: message(error),
        });
      }
    }
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    async load(repo, number) {
      if (!repo || !validNumber(number)) {
        generation += 1;
        sessionGeneration += 1;
        stopPolling();
        store.set({
          repo,
          number: validNumber(number) ? number : null,
          issue: null,
          loading: false,
          error: "A valid repository and Issue number are required.",
          session: null,
          sessionError: "",
        });
        return;
      }
      const current = store.snapshot();
      if (
        current.repo === repo &&
        current.number === number &&
        (current.loading || current.issue)
      ) {
        return;
      }
      if (current.repo !== repo || current.number !== number) {
        sessionGeneration += 1;
        stopPolling();
        store.set({ session: null, sessionError: "", sessionLoading: false });
      }
      const own = ++generation;
      store.set({
        repo,
        number,
        issue: null,
        loading: true,
        error: "",
      });
      await read(repo, number, own, false);
    },
    async refresh() {
      const { repo, number, loading } = store.snapshot();
      if (!repo || !number || loading) return;
      const own = ++generation;
      store.set({ loading: true, error: "" });
      await read(repo, number, own, true);
    },
    async loadSession(repo, number) {
      if (!repo || !validNumber(number)) {
        sessionGeneration += 1;
        stopPolling();
        store.set({
          session: null,
          sessionLoading: false,
          sessionError: "A valid repository and Issue number are required.",
        });
        return;
      }
      const own = ++sessionGeneration;
      stopPolling();
      store.set({ sessionLoading: true, sessionError: "" });
      try {
        const params = new URLSearchParams({ repo, number: String(number) });
        const session = await json<VerificationSession | null>(
          `/api/issue-workspace/sessions?${params}`,
        );
        if (own !== sessionGeneration) return;
        store.set({ session, sessionLoading: false });
        if (isVerificationPolling(session)) startPolling();
        else stopPolling();
      } catch (error) {
        if (own === sessionGeneration) {
          store.set({ sessionLoading: false, sessionError: message(error) });
        }
      }
    },
    async startVerification(repo, number, selection) {
      if (
        !repo ||
        !validNumber(number) ||
        store.snapshot().sessionStarting ||
        isVerificationActive(store.snapshot().session)
      ) {
        return;
      }
      const own = ++sessionGeneration;
      stopPolling();
      store.set({ sessionStarting: true, sessionError: "" });
      try {
        const session = await json<VerificationSession>(
          "/api/issue-workspace/sessions",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ repo, number, model: selection }),
          },
        );
        if (own !== sessionGeneration) return;
        store.set({
          session,
          sessionStarting: false,
          sessionLoading: false,
          sessionError: "",
        });
        if (isVerificationPolling(session)) startPolling();
        else stopPolling();
      } catch (error) {
        if (own === sessionGeneration) {
          store.set({ sessionStarting: false, sessionError: message(error) });
        }
      }
    },
    pollSession,
    stopPolling,
  };
}
