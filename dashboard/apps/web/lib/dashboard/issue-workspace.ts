import { createStore } from "./store";
import {
  isVerificationActive,
  isVerificationPolling,
  POLL_MS,
} from "./issue-workspace-rounds";
import type {
  AnswerInput,
  IssueDetail,
  IssueWorkspace,
  IssueWorkspaceDeps,
  IssueWorkspaceState,
  ReviewedActionInput,
  ReviewedActionOutcome,
  VerificationSession,
} from "./issue-workspace-types";
import type { AutomationSelection } from "./automations";

export * from "./issue-workspace-types";
export * from "./issue-workspace-rounds";
export * from "./issue-workspace-actions";

const message = (error: unknown) =>
  error instanceof Error ? error.message : String(error);

const validNumber = (number: number) => Number.isInteger(number) && number > 0;

export function createIssueWorkspace(
  deps: IssueWorkspaceDeps = {},
  initial: Partial<IssueWorkspaceState> = {},
): IssueWorkspace {
  const request: typeof fetch =
    deps.request ?? ((input, init) => fetch(input, init));
  const timer = deps.interval ?? ((fn, ms) => setInterval(fn, ms));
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
    sessionAnswering: false,
    sessionAsking: false,
    sessionError: "",
    actionBusy: null,
    actionError: "",
    lastAction: null,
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

  async function postSession(
    url: string,
    body: unknown,
    own: number,
  ): Promise<VerificationSession | null> {
    const session = await json<VerificationSession>(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (own !== sessionGeneration) return null;
    store.set({ session, sessionError: "" });
    if (isVerificationPolling(session)) startPolling();
    else stopPolling();
    return session;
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
          sessionAnswering: false,
          sessionAsking: false,
          actionBusy: null,
          actionError: "",
          lastAction: null,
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
        store.set({
          session: null,
          sessionError: "",
          sessionLoading: false,
          sessionAnswering: false,
          sessionAsking: false,
          actionBusy: null,
          actionError: "",
          lastAction: null,
        });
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
      store.set({
        sessionLoading: true,
        sessionError: "",
        sessionAnswering: false,
        sessionAsking: false,
      });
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
    async startVerification(repo, number, selection: AutomationSelection) {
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
        await postSession(
          "/api/issue-workspace/sessions",
          { repo, number, model: selection },
          own,
        );
        if (own === sessionGeneration) store.set({ sessionStarting: false });
      } catch (error) {
        if (own === sessionGeneration) {
          store.set({ sessionStarting: false, sessionError: message(error) });
        }
      }
    },
    async answerRound(sessionId, round, answers: AnswerInput[]) {
      if (store.snapshot().sessionAnswering) return;
      const own = ++sessionGeneration;
      stopPolling();
      store.set({ sessionAnswering: true, sessionError: "" });
      try {
        await postSession(
          `/api/issue-workspace/sessions/${encodeURIComponent(sessionId)}/answers`,
          { round, answers },
          own,
        );
        if (own === sessionGeneration) store.set({ sessionAnswering: false });
      } catch (error) {
        if (own === sessionGeneration) {
          store.set({ sessionAnswering: false, sessionError: message(error) });
        }
      }
    },
    async askQuestion(sessionId, text) {
      const question = text.trim();
      if (!question || store.snapshot().sessionAsking) return false;
      const own = ++sessionGeneration;
      stopPolling();
      store.set({ sessionAsking: true, sessionError: "" });
      try {
        await postSession(
          `/api/issue-workspace/sessions/${encodeURIComponent(sessionId)}/questions`,
          { text: question },
          own,
        );
        if (own !== sessionGeneration) return false;
        store.set({ sessionAsking: false });
        return true;
      } catch (error) {
        if (own === sessionGeneration) {
          store.set({ sessionAsking: false, sessionError: message(error) });
        }
        return false;
      }
    },
    async applyAction(sessionId, input: ReviewedActionInput) {
      if (store.snapshot().actionBusy) return null;
      if (store.snapshot().session?.id !== sessionId) return null;
      const own = sessionGeneration;
      store.set({ actionBusy: input.action, actionError: "" });
      try {
        const outcome = await json<ReviewedActionOutcome>(
          `/api/issue-workspace/sessions/${encodeURIComponent(sessionId)}/actions`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              action: input.action,
              expected_version: input.expectedVersion,
              ...(input.comment !== undefined
                ? { comment: input.comment }
                : {}),
              ...(input.title !== undefined ? { title: input.title } : {}),
              ...(input.body !== undefined ? { body: input.body } : {}),
            }),
          },
        );
        if (own !== sessionGeneration) return null;
        store.set({ actionBusy: null, actionError: "", lastAction: outcome });
        const { repo, number } = store.snapshot();
        if (repo && number) {
          const refresh = ++generation;
          await read(repo, number, refresh, true);
        }
        return outcome;
      } catch (error) {
        if (own !== sessionGeneration) return null;
        store.set({ actionBusy: null, actionError: message(error) });
        const { repo, number } = store.snapshot();
        if (repo && number) {
          const refresh = ++sessionGeneration;
          try {
            const params = new URLSearchParams({
              repo,
              number: String(number),
            });
            const session = await json<VerificationSession | null>(
              `/api/issue-workspace/sessions?${params}`,
            );
            if (refresh === sessionGeneration) {
              store.set({ session, sessionLoading: false });
              if (isVerificationPolling(session)) startPolling();
              else stopPolling();
            }
          } catch {
            // Keep the action error visible even when the session refresh fails.
          }
        }
        return null;
      }
    },
    pollSession,
    stopPolling,
  };
}
