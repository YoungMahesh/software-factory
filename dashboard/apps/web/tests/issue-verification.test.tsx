import { describe, expect, it, vi } from "vitest";
import IssueWorkspacePage from "@/components/issue-workspace-page";
import { createDashboard } from "@/lib/dashboard";
import {
  createIssueWorkspace,
  type IssueDetail,
  type VerificationSession,
} from "@/lib/dashboard/issue-workspace";
import type {
  AutomationModelChoice,
  AutomationSelection,
  AutomationSignIn,
} from "@/lib/dashboard/automations";
import { deferred, renderWithDashboard } from "./support/render";

const issue: IssueDetail = {
  repo: "org/repo",
  number: 4,
  title: "Verify this Issue",
  body: "## Details\n\nFull Markdown body",
  state: "open",
  labels: ["bug"],
  url: "https://github.com/org/repo/issues/4",
  updated_at: "2026-12-06T12:00:00Z",
  fingerprint: "fingerprint-1234567890",
  blocked_by: [],
  blocking: [],
  dependencies_known: true,
  dependency_error: null,
  fetched_at: "2026-12-07T01:02:03Z",
};

const model: AutomationModelChoice = {
  provider: "codex",
  model: "gpt-verification",
  label: "Codex · Verification",
  option_key: "reasoningEffort",
  options: ["low", "high"],
  default_option: "high",
};
const signIn: AutomationSignIn = {
  id: "sign-in-1",
  provider: "codex",
  name: "Codex Account",
  ready: true,
};
const selection: AutomationSelection = {
  provider: "codex",
  sign_in_id: "sign-in-1",
  model: "gpt-verification",
  options: { reasoningEffort: "high" },
};

const session = (patch: Partial<VerificationSession> = {}): VerificationSession => ({
  id: "session-1",
  repo: "org/repo",
  number: 4,
  state: "verifying",
  issue_version: {
    title: "Verify this Issue",
    body: "Full Markdown body",
    labels: ["bug"],
    fingerprint: "fingerprint-1234567890",
    updated_at: "2026-12-06T12:00:00Z",
  },
  baseline: {
    ref: "refs/heads/main",
    commit: "abcdef1234567890abcdef1234567890abcdef12",
    verified_at: "2026-12-07T02:03:04Z",
  },
  model: selection,
  findings: null,
  questions: [],
  image_digest: null,
  error: null,
  failure_stage: null,
  created_at: "2026-12-07T01:00:00Z",
  updated_at: "2026-12-07T01:00:00Z",
  claimed_at: "2026-12-07T01:00:01Z",
  verified_at: null,
  finished_at: null,
  deadline_at: "2026-12-07T02:30:00Z",
  ...patch,
});

const findings = {
  recommendation: "valid" as const,
  summary: "The endpoint still exists and the Issue remains valid.",
  evidence: [
    {
      file: "src/app.py",
      lines: "10-20",
      code: "def app(): ...",
      note: "The endpoint is still registered.",
    },
  ],
  proposed_title: null,
  proposed_body: null,
  close_comment: null,
  questions: [],
};

const response = (data: unknown, status = 200) => Response.json(data, { status });

function timerHarness() {
  const polls: Array<() => void> = [];
  const interval = vi.fn((fn: () => void) => {
    polls.push(fn);
    return polls.length as unknown as ReturnType<typeof setInterval>;
  });
  const clearInterval = vi.fn();
  return { polls, interval, clearInterval };
}

describe("Issue verification domain module", () => {
  it("loads a durable session and polls only while verification is active", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(session({ state: "ready" })))
      .mockResolvedValueOnce(response(session({ state: "verifying" })));
    const { polls, interval, clearInterval } = timerHarness();
    const subject = createIssueWorkspace({
      request: request as typeof fetch,
      interval,
      clearInterval,
    });

    await subject.loadSession("org/repo", 4);
    expect(subject.snapshot().session?.state).toBe("ready");
    expect(polls).toHaveLength(0);
    expect(request.mock.calls[0]?.[0]).toBe(
      "/api/issue-workspace/sessions?repo=org%2Frepo&number=4",
    );

    await subject.loadSession("org/repo", 4);
    expect(polls).toHaveLength(1);
    expect(clearInterval).not.toHaveBeenCalled();
  });

  it("starts verification with the selected model and stops polling when findings arrive", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(session({ state: "queued" })))
      .mockResolvedValueOnce(response({ session: session({ state: "ready", findings }) }));
    const { polls, interval, clearInterval } = timerHarness();
    const subject = createIssueWorkspace({
      request: request as typeof fetch,
      interval,
      clearInterval,
    });

    await subject.startVerification("org/repo", 4, selection);

    expect(request.mock.calls[0]?.[0]).toBe("/api/issue-workspace/sessions");
    expect(request.mock.calls[0]?.[1]).toMatchObject({ method: "POST" });
    expect(
      JSON.parse(String((request.mock.calls[0]?.[1] as RequestInit).body)),
    ).toEqual({ repo: "org/repo", number: 4, model: selection });
    expect(subject.snapshot().session?.state).toBe("queued");
    expect(polls).toHaveLength(1);

    await subject.pollSession();

    expect(subject.snapshot().session?.state).toBe("ready");
    expect(subject.snapshot().session?.findings?.summary).toContain("remains valid");
    expect(clearInterval).toHaveBeenCalled();
    const calls = request.mock.calls.length;
    await subject.pollSession();
    expect(request.mock.calls.length).toBe(calls);
  });

  it("fences a late session read after navigating to another Issue", async () => {
    const stale = deferred<Response>();
    const request = vi.fn((url: string) =>
      String(url).includes("number=4")
        ? stale.promise
        : Promise.resolve(response(session({ id: "session-5", number: 5 }))),
    );
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    const first = subject.loadSession("org/repo", 4);
    await subject.loadSession("org/repo", 5);
    stale.resolve(response(session({ id: "session-4", number: 4 })));
    await first;

    expect(subject.snapshot().session?.id).toBe("session-5");
  });

  it("keeps a start error visible without creating a session", async () => {
    const request = vi.fn(async () =>
      response({ detail: "The selected Provider Sign-in is not ready." }, 400),
    );
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    await subject.startVerification("org/repo", 4, selection);

    expect(subject.snapshot().session).toBeNull();
    expect(subject.snapshot().sessionStarting).toBe(false);
    expect(subject.snapshot().sessionError).toBe(
      "The selected Provider Sign-in is not ready.",
    );
  });

  it("keeps the displayed findings when one progress poll fails", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(session({ state: "verifying" })))
      .mockResolvedValueOnce(response({ detail: "Backend unavailable" }, 502));
    const { polls, interval, clearInterval } = timerHarness();
    const subject = createIssueWorkspace({
      request: request as typeof fetch,
      interval,
      clearInterval,
    });
    await subject.loadSession("org/repo", 4);

    await subject.pollSession();

    expect(subject.snapshot().session?.state).toBe("verifying");
    expect(subject.snapshot().sessionError).toBe("Backend unavailable");
    expect(polls).toHaveLength(1);
    expect(clearInterval).not.toHaveBeenCalled();
  });

  it("clears a session when the route changes to another Issue", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(issue))
      .mockResolvedValueOnce(response({ ...issue, number: 5, title: "Next" }));
    const subject = createIssueWorkspace(
      { request: request as typeof fetch },
      { session: session(), repo: "org/repo", number: 4 },
    );

    await subject.load("org/repo", 5);

    expect(subject.snapshot().session).toBeNull();
  });
});

describe("Issue verification panel", () => {
  const automations = {
    models: [model],
    signIns: [signIn],
  };

  it("renders the recorded Issue version, exact main commit, recommendation, and evidence", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: session({
              state: "ready",
              findings,
              verified_at: "2026-12-07T03:04:05Z",
            }),
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Verify Issue");
    expect(html).toContain("Findings ready");
    expect(html).toContain("fingerprint-");
    expect(html).toContain("Dec 6, 2026");
    expect(html).toContain("abcdef1234567890abcdef1234567890abcdef12");
    expect(html).toContain("Dec 7, 2026");
    expect(html).toContain("Codex · gpt-verification");
    expect(html).toContain("The endpoint still exists");
    expect(html).toContain("src/app.py:10-20");
    expect(html).toContain("The endpoint is still registered.");
    expect(html).toContain("Verification completed");
    expect(html).not.toContain("Custom Answer");
    expect(html).not.toContain(">Yes<");
  });

  it("renders preparation errors instead of findings", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: session({
              state: "failed",
              failure_stage: "preparation",
              error: "Latest main preparation failed: no remote main branch",
              baseline: null,
            }),
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Preparation failed");
    expect(html).toContain("no remote main branch");
    expect(html).toContain("Main commit not resolved yet");
    expect(html).not.toContain("Recommendation");
  });

  it("renders an actionable unavailable-model pause", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: session({
              state: "needs_decision",
              error: "The selected Provider Sign-in is unavailable; choose another Sign-in",
            }),
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Decision needed");
    expect(html).toContain("choose another Sign-in");
  });

  it("offers the selected model and an enabled Verify Issue button", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: { repo: "org/repo", number: 4, issue },
          automations,
        },
      }),
    );

    expect(html).toContain('aria-label="Verification Provider"');
    expect(html).toContain('aria-label="Verification Sign-in"');
    expect(html).toContain('aria-label="Verification model"');
    expect(html).toContain('aria-label="Verification reasoning"');
    expect(html).toContain('value="sign-in-1"');
    expect(html).toContain('value="gpt-verification"');
    expect(html).not.toContain('disabled=""');
  });

  it("renders the recorded questions with their recommended answers", () => {
    const question = {
      id: "q1-1",
      round: 1,
      text: "Should the old endpoint be removed?",
      recommended_answer: "Yes, remove it in the update",
      state: "pending" as const,
    };
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: session({
              state: "awaiting_answers",
              findings: { ...findings, questions: [question] },
              questions: [question],
            }),
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Answers required");
    expect(html).toContain("Should the old endpoint be removed?");
    expect(html).toContain("Recommended answer: Yes, remove it in the update");
    expect(html).not.toContain("Custom Answer");
  });
});
