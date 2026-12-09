import { describe, expect, it, vi } from "vitest";
import IssueWorkspacePage from "@/components/issue-workspace-page";
import { createDashboard } from "@/lib/dashboard";
import {
  createIssueWorkspace,
  type IssueDetail,
} from "@/lib/dashboard/issue-workspace";
import type { DependencyGraph } from "@/lib/dashboard/automation-dependency-graph";
import { deferred, renderWithDashboard } from "./support/render";

const issue: IssueDetail = {
  repo: "org/repo",
  number: 4,
  title: "Closed issue",
  body: "## Details\n\nFull Markdown body",
  state: "closed",
  labels: ["bug", "verify"],
  url: "https://github.com/org/repo/issues/4",
  updated_at: "2026-12-06T12:00:00Z",
  fingerprint: "fingerprint",
  blocked_by: [],
  blocking: [],
  dependencies_known: true,
  dependency_error: null,
  fetched_at: "2026-12-07T01:02:03Z",
};

const graph: DependencyGraph = {
  repo: "org/repo",
  nodes: [],
  edges: [],
  cycles: [],
  mermaid: "flowchart LR",
  open_issues: 0,
  issues: [],
  refreshed_at: "2026-12-01T12:00:00Z",
};

const response = (data: unknown, status = 200) =>
  Response.json(data, { status });

describe("Issue workspace domain module", () => {
  it("loads a direct Issue read and exposes loading state", async () => {
    const pending = deferred<Response>();
    const request = vi.fn().mockReturnValue(pending.promise);
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    const loading = subject.load("org/repo", 4);
    expect(subject.snapshot()).toMatchObject({
      repo: "org/repo",
      number: 4,
      issue: null,
      loading: true,
      error: "",
    });

    pending.resolve(response(issue));
    await loading;
    expect(subject.snapshot()).toMatchObject({
      issue,
      loading: false,
      error: "",
    });
    expect(request.mock.calls[0]?.[0]).toBe(
      "/api/issue-workspace/issue?repo=org%2Frepo&number=4",
    );
  });

  it("does not read the retained graph or Inbox when refreshing only the Issue", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(issue))
      .mockResolvedValueOnce(response({ ...issue, body: "Fresh body" }));
    const subject = createIssueWorkspace({ request: request as typeof fetch });
    await subject.load("org/repo", 4);

    const refreshing = subject.refresh();
    expect(subject.snapshot().issue).toEqual(issue);
    expect(subject.snapshot().loading).toBe(true);
    await refreshing;

    expect(subject.snapshot().issue?.body).toBe("Fresh body");
    expect(request).toHaveBeenCalledTimes(2);
    expect(
      request.mock.calls.every(([url]) =>
        String(url).startsWith("/api/issue-workspace/issue?"),
      ),
    ).toBe(true);
  });

  it("fences a late read after the route changes to another Issue", async () => {
    const stale = deferred<Response>();
    const request = vi.fn((url: string) =>
      String(url).includes("number=4")
        ? stale.promise
        : Promise.resolve(response({ ...issue, number: 5, title: "Next issue" })),
    );
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    const first = subject.load("org/repo", 4);
    await subject.load("org/repo", 5);
    stale.resolve(response(issue));
    await first;

    expect(subject.snapshot()).toMatchObject({
      number: 5,
      issue: { number: 5, title: "Next issue" },
      loading: false,
    });
  });

  it("fences a late refresh after navigation to another repository", async () => {
    const lateRefresh = deferred<Response>();
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(issue))
      .mockReturnValueOnce(lateRefresh.promise)
      .mockResolvedValueOnce(
        response({ ...issue, repo: "org/other", number: 9, title: "Other" }),
      );
    const subject = createIssueWorkspace({ request: request as typeof fetch });
    await subject.load("org/repo", 4);

    const refreshing = subject.refresh();
    await subject.load("org/other", 9);
    lateRefresh.resolve(response({ ...issue, body: "Stale refresh" }));
    await refreshing;

    expect(subject.snapshot()).toMatchObject({
      repo: "org/other",
      number: 9,
      issue: { title: "Other" },
    });
  });

  it("keeps not-found and access-denied detail in the dashboard state", async () => {
    const request = vi.fn(async () =>
      response({ detail: "Issue #4 was not found in org/repo." }, 404),
    );
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    await subject.load("org/repo", 4);

    expect(subject.snapshot()).toMatchObject({
      issue: null,
      loading: false,
      error: "Issue #4 was not found in org/repo.",
    });
  });

  it("retains the displayed Issue when a manual refresh fails", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(issue))
      .mockResolvedValueOnce(response({ detail: "GitHub unavailable" }, 502));
    const subject = createIssueWorkspace({ request: request as typeof fetch });
    await subject.load("org/repo", 4);

    await subject.refresh();

    expect(subject.snapshot()).toMatchObject({
      issue,
      loading: false,
      error: "GitHub unavailable",
    });
  });

  it("reports an invalid repository or number without contacting the backend", async () => {
    const request = vi.fn();
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    await subject.load("", 0);

    expect(subject.snapshot().error).toContain("valid repository and Issue");
    expect(subject.snapshot().loading).toBe(false);
    expect(request).not.toHaveBeenCalled();
  });
});

describe("Issue workspace page", () => {
  it("renders the Issue, both dependency directions, freshness and explicit GitHub action", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        path: "/automations/issues/4?repo=org%2Frepo",
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue: {
              ...issue,
              blocked_by: [
                {
                  repo: "org/other",
                  number: 3,
                  title: "Prerequisite",
                  url: "https://github.com/org/other/issues/3",
                  state: "closed",
                },
              ],
              blocking: [
                {
                  repo: "org/repo",
                  number: 8,
                  title: "Dependent",
                  url: "https://github.com/org/repo/issues/8",
                  state: "open",
                },
              ],
            },
          },
          automationGraph: { repo: "org/repo", graph },
        },
      }),
    );

    expect(html).toContain("org/repo · Issue #4");
    expect(html).toContain("Closed issue");
    expect(html).toContain(">closed<");
    expect(html).toContain("bug");
    expect(html).toContain("verify");
    expect(html).toContain("Full Markdown body");
    expect(html).toContain("Blocked by");
    expect(html).toContain("Blocking");
    expect(html).toContain('href="/automations/issues/3?repo=org%2Fother"');
    expect(html).toContain('href="/automations/issues/8?repo=org%2Frepo"');
    expect(html).toContain('href="/automations?repo=org%2Frepo"');
    expect(html).toContain('href="https://github.com/org/repo/issues/4"');
    expect(html).toContain("Open on GitHub");
    expect(html).toContain("Issue read:");
    expect(html).toContain("Dec 7, 2026");
    expect(html).toContain("Issues snapshot:");
    expect(html).toContain("Dec 1, 2026");
    expect(html).toContain("Refresh issue");
  });

  it("renders an access error in-dashboard with only an explicit GitHub link", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={404} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 404,
            issue: null,
            loading: false,
            error: "Issue #404 was not found in org/repo.",
          },
        },
      }),
    );

    expect(html).toContain('role="alert"');
    expect(html).toContain("Issue #404 was not found in org/repo.");
    expect(html).toContain('href="https://github.com/org/repo/issues/404"');
    expect(html).toContain("Check this Issue on GitHub");
    expect(html).toContain('href="/automations?repo=org%2Frepo"');
    expect(html).not.toContain("http-equiv=\"refresh\"");
    expect(html).not.toContain("window.location");
  });

  it("renders a loading state inside the dashboard shell", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue: null,
            loading: true,
            error: "",
          },
        },
      }),
    );

    expect(html).toContain('role="status"');
    expect(html).toContain("Loading Issue");
  });
});
