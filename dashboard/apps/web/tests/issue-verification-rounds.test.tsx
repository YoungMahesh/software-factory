import { describe, expect, it, vi } from "vitest";
import IssueWorkspacePage from "@/components/issue-workspace-page";
import { createDashboard } from "@/lib/dashboard";
import {
  createIssueWorkspace,
  isVerificationActive,
  isVerificationTerminal,
  roundAnswersComplete,
  type AnswerDraft,
} from "@/lib/dashboard/issue-workspace";
import { renderWithDashboard } from "./support/render";
import {
  automations,
  findings,
  issue,
  question,
  response,
  round,
  session,
  timerHarness,
} from "./support/issue-verification";

function panel(sessionValue: ReturnType<typeof session>) {
  return renderWithDashboard(
    <IssueWorkspacePage repo="org/repo" number={4} />,
    createDashboard({
      initial: {
        issueWorkspace: {
          repo: "org/repo",
          number: 4,
          issue,
          session: sessionValue,
        },
        automations,
      },
    }),
  );
}

describe("Issue verification Q&A domain module", () => {
  it("answers a complete round and resumes polling for the continuation", async () => {
    const queued = session({
      state: "queued",
      continue_pending: true,
      pending_round: 1,
    });
    const request = vi.fn(async (url: string, init?: RequestInit) => {
      void url;
      void init;
      return response(queued);
    });
    const { polls, interval, clearInterval } = timerHarness();
    const subject = createIssueWorkspace({
      request: request as typeof fetch,
      interval,
      clearInterval,
    });
    const answers = [
      { question_id: "r1-1", mode: "yes" as const },
      { question_id: "r1-2", mode: "custom" as const, custom_answer: "Keep it" },
    ];

    await subject.answerRound("session-1", 1, answers);

    expect(request.mock.calls[0]?.[0]).toBe(
      "/api/issue-workspace/sessions/session-1/answers",
    );
    expect(
      JSON.parse(String((request.mock.calls[0]?.[1] as RequestInit).body)),
    ).toEqual({ round: 1, answers });
    expect(subject.snapshot().session?.state).toBe("queued");
    expect(subject.snapshot().sessionAnswering).toBe(false);
    expect(polls).toHaveLength(1);
  });

  it("keeps an answer error visible and does not start polling", async () => {
    const request = vi.fn(async () =>
      response({ detail: "The verification round was already submitted" }, 409),
    );
    const { polls, interval, clearInterval } = timerHarness();
    const subject = createIssueWorkspace({
      request: request as typeof fetch,
      interval,
      clearInterval,
    });

    await subject.answerRound("session-1", 1, [
      { question_id: "r1-1", mode: "yes" },
    ]);

    expect(subject.snapshot().sessionAnswering).toBe(false);
    expect(subject.snapshot().sessionError).toBe(
      "The verification round was already submitted",
    );
    expect(polls).toHaveLength(0);
  });

  it("asks a trimmed operator question and resumes the same session", async () => {
    const request = vi.fn(async (url: string, init?: RequestInit) => {
      void url;
      void init;
      return response(session({ state: "queued", continue_pending: true }));
    });
    const { polls, interval, clearInterval } = timerHarness();
    const subject = createIssueWorkspace({
      request: request as typeof fetch,
      interval,
      clearInterval,
    });

    const asked = await subject.askQuestion(
      "session-1",
      "  Does the test cover this?  ",
    );

    expect(asked).toBe(true);
    expect(request.mock.calls[0]?.[0]).toBe(
      "/api/issue-workspace/sessions/session-1/questions",
    );
    expect(
      JSON.parse(String((request.mock.calls[0]?.[1] as RequestInit).body)),
    ).toEqual({ text: "Does the test cover this?" });
    expect(polls).toHaveLength(1);
  });

  it("does not post an empty operator question", async () => {
    const request = vi.fn(async () => response(session()));
    const subject = createIssueWorkspace({ request: request as typeof fetch });

    const asked = await subject.askQuestion("session-1", "   ");

    expect(asked).toBe(false);
    expect(request).not.toHaveBeenCalled();
  });

  it("gates Submit on a Yes or nonempty Custom Answer for every question", () => {
    const two = round({
      questions: [question(), question({ id: "r1-2" })],
    });
    const drafts: Record<string, AnswerDraft> = {};

    expect(roundAnswersComplete(two, drafts)).toBe(false);
    drafts["r1-1"] = { mode: "yes", custom: "" };
    expect(roundAnswersComplete(two, drafts)).toBe(false);
    drafts["r1-2"] = { mode: "custom", custom: "   " };
    expect(roundAnswersComplete(two, drafts)).toBe(false);
    drafts["r1-2"] = { mode: "custom", custom: "Disagree, keep it" };
    expect(roundAnswersComplete(two, drafts)).toBe(true);
    expect(
      roundAnswersComplete(round({ questions: [], state: "submitted" }), {}),
    ).toBe(false);
  });

  it("distinguishes blocking verification states from terminal history", () => {
    const blocking = [
      "queued",
      "preparing",
      "verifying",
      "awaiting_answers",
    ] as const;
    const terminal = [
      "ready",
      "failed",
      "needs_decision",
      "quota_blocked",
      "cancelled",
    ] as const;
    for (const state of blocking) {
      expect(isVerificationActive(session({ state }))).toBe(true);
      expect(isVerificationTerminal(session({ state }))).toBe(false);
    }
    for (const state of terminal) {
      expect(isVerificationActive(session({ state }))).toBe(false);
      expect(isVerificationTerminal(session({ state }))).toBe(true);
    }
  });
});

describe("Issue verification Q&A panel", () => {
  it("renders the current round with Yes and Custom Answer and a disabled Submit", () => {
    const current = round();
    const html = panel(
      session({
        state: "awaiting_answers",
        findings: { ...findings, questions: current.questions },
        questions: current.questions,
        rounds: [current],
      }),
    );

    expect(html).toContain("Answers required");
    expect(html).toContain("Round 1 questions");
    expect(html).toContain("Should the old endpoint be removed?");
    expect(html).toContain("Recommended answer: Yes, remove it in the update");
    expect(html).toContain(">Yes<");
    expect(html).toContain("Custom Answer");
    expect(html).toContain("Submit answers");
    expect(html).toContain('disabled=""');
    expect(html).not.toContain("Verification Provider");
    expect(html).not.toContain("Verify again");
  });

  it("renders previous rounds, answers, findings, and evidence in order", () => {
    const answered = question({
      answer: {
        mode: "yes",
        text: "Yes, remove it in the update",
      },
      state: "answered",
    });
    const first = round({
      state: "submitted",
      questions: [answered],
      findings: {
        ...findings,
        summary: "Round one evidence",
        evidence: [{ file: "src/round1.py", lines: "1-5" }],
        questions: [],
      },
      submitted_at: "2026-12-07T02:10:00Z",
    });
    const second = round({
      index: 2,
      questions: [
        question({
          id: "r2-1",
          round: 2,
          text: "Keep the compatibility shim?",
          recommended_answer: "Yes, for one release",
        }),
      ],
    });
    const html = panel(
      session({
        state: "awaiting_answers",
        findings: { ...findings, questions: second.questions },
        questions: second.questions,
        rounds: [first, second],
      }),
    );

    expect(html).toContain("Round history");
    expect(html).toContain("Round 1");
    expect(html).toContain("Yes:");
    expect(html).toContain("Yes, remove it in the update");
    expect(html).toContain("Round one evidence");
    expect(html).toContain("src/round1.py:1-5");
    expect(html).toContain("Round 2 questions");
    expect(html).toContain("Keep the compatibility shim?");
  });

  it("offers a re-verify action and operator question form for ready findings", () => {
    const submitted = round({
      state: "submitted",
      questions: [
        question({
          answer: { mode: "custom", text: "Keep it for now" },
          state: "answered",
        }),
      ],
    });
    const html = panel(
      session({
        state: "ready",
        findings,
        rounds: [submitted],
      }),
    );

    expect(html).toContain("Findings ready");
    expect(html).toContain('aria-label="Verification Provider"');
    expect(html).toContain("Verify again");
    expect(html).toContain("Ask the agent a question or challenge a finding");
    expect(html).toContain("Ask question");
    expect(html).toContain("Keep it for now");
    expect(html).not.toContain("Answers required");
  });

  it("shows operator questions, replies, and an actionable re-verify pause", () => {
    const html = panel(
      session({
        state: "quota_blocked",
        error: "The selected Provider quota is blocked until it resets",
        operator_questions: [
          {
            id: "op-1",
            text: "Does the test cover this?",
            state: "answered",
            reply: "Yes, it covers round history.",
            asked_at: "2026-12-07T02:00:00Z",
            answered_at: "2026-12-07T02:05:00Z",
          },
        ],
      }),
    );

    expect(html).toContain("Quota blocked");
    expect(html).toContain("Operator questions");
    expect(html).toContain("Does the test cover this?");
    expect(html).toContain("Agent reply: Yes, it covers round history.");
    expect(html).toContain("Verify again");
  });
});
