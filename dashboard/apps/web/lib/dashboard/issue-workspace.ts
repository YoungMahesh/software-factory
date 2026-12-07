import { createStore, type Observable } from "./store";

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

export interface IssueWorkspaceState {
  repo: string;
  number: number | null;
  issue: IssueDetail | null;
  loading: boolean;
  error: string;
}

export interface IssueWorkspaceDeps {
  request?: typeof fetch;
}

export interface IssueWorkspace extends Observable<IssueWorkspaceState> {
  /** Read the Issue for the current route; a successful read for the same route is reused. */
  load(repo: string, number: number): Promise<void>;
  /** Re-read only the Issue, keeping the previous read visible while the request is in flight. */
  refresh(): Promise<void>;
}

const message = (error: unknown) =>
  error instanceof Error ? error.message : String(error);

const validNumber = (number: number) => Number.isInteger(number) && number > 0;

export function createIssueWorkspace(
  deps: IssueWorkspaceDeps = {},
  initial: Partial<IssueWorkspaceState> = {},
): IssueWorkspace {
  const request: typeof fetch =
    deps.request ?? ((input, init) => fetch(input, init));
  const store = createStore<IssueWorkspaceState>({
    repo: "",
    number: null,
    issue: null,
    loading: false,
    error: "",
    ...initial,
  });
  let generation = 0;

  async function read(
    repo: string,
    number: number,
    own: number,
    keepIssue: boolean,
  ) {
    try {
      const params = new URLSearchParams({ repo, number: String(number) });
      const response = await request(`/api/issue-workspace/issue?${params}`, {
        cache: "no-store",
      });
      const data = (await response.json().catch(() => null)) as
        | IssueDetail
        | { detail?: string; error?: string }
        | null;
      if (!response.ok) {
        throw new Error(
          (data as { detail?: string; error?: string } | null)?.detail ??
            (data as { error?: string } | null)?.error ??
            `${response.status} ${response.statusText}`,
        );
      }
      if (own === generation) {
        store.set({ issue: data as IssueDetail, loading: false, error: "" });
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
        store.set({
          repo,
          number: validNumber(number) ? number : null,
          issue: null,
          loading: false,
          error: "A valid repository and Issue number are required.",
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
  };
}
