import { describe, expect, it, vi } from "vitest";
import IssueWorkspacePage from "@/components/issue-workspace-page";
import { createDashboard } from "@/lib/dashboard";
import {
  canApplyReviewedActions,
  createIssueWorkspace,
  hasUpdateChange,
  isSessionStale,
  reviewedCloseComment,
  updatePreview,
} from "@/lib/dashboard/issue-workspace";
import type {
  ReviewedActionOutcome,
  VerificationSession,
} from "@/lib/dashboard/issue-workspace";
import { renderWithDashboard } from "./support/render";
import {
  automations,
  findings,
  issue,
  response,
  session,
} from "./support/issue-verification";

const reviewed = (patch: Partial<VerificationSession> = {}) =>
  session({
    state: "ready",
    findings: {
      ...findings,
      recommendation: "update",
      close_comment: "The feature already exists on main.",
      proposed_title: "Reviewed title",
      proposed_body: "Reviewed body",
    },
    reviewed_actions: {
      close_comment: "The feature already exists on main.",
      update_title: "Reviewed title",
      update_body: "Reviewed body",
      stale: false,
      stale_reason: null,
    },
    action_receipts: [],
    ...patch,
  });

const outcome = (
  patch: Partial<ReviewedActionOutcome> = {},
): ReviewedActionOutcome => ({
  action: "close",
  applied: true,
  partial: false,
  message: "Issue closed with the reviewed explanation.",
  receipt: {
    id: "receipt-1",
    session_id: "session-1",
    action: "close",
    reviewed_version: "fingerprint-1234567890",
    state: "closed",
    payload: { comment: "The feature already exists on main." },
    marker: null,
    detail: "closing comment posted and the Issue is closed",
    created_at: "2026-12-07T04:00:00Z",
    updated_at: "2026-12-07T04:00:00Z",
  },
  ...patch,
});

describe("Reviewed action helpers", () => {
  it("previews exactly the reviewed title and body changes", () => {
    const value = reviewed();
    const preview = updatePreview(value, issue);

    expect(reviewedCloseComment(value)).toBe(
      "The feature already exists on main.",
    );
    expect(preview.map((item) => item.field)).toEqual(["title", "body"]);
    expect(preview.map((item) => item.changed)).toEqual([true, true]);
    expect(hasUpdateChange(value, issue)).toBe(true);
    expect(canApplyReviewedActions(value)).toBe(true);
    expect(isSessionStale(value)).toBe(false);
  });

  it("blocks both actions while a question round is open or the session is stale", () => {
    expect(
      canApplyReviewedActions(
        reviewed({
          rounds: [
            {
              index: 1,
              state: "awaiting",
              questions: [],
              findings: null,
              created_at: "2026-12-07T02:00:00Z",
              submitted_at: null,
            },
          ],
        }),
      ),
    ).toBe(false);
    expect(canApplyReviewedActions(reviewed({ state: "verifying" }))).toBe(
      false,
    );
    const stale = reviewed({
      stale: true,
      stale_reason: "The Issue changed.",
      reviewed_actions: {
        close_comment: null,
        update_title: null,
        update_body: null,
        stale: true,
        stale_reason: "The Issue changed.",
      },
    });
    expect(isSessionStale(stale)).toBe(true);
    expect(canApplyReviewedActions(stale)).toBe(false);
  });
});

describe("Reviewed action domain module", () => {
  it("posts an explicit Close confirmation and refreshes the Issue", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(response(outcome()))
      .mockResolvedValueOnce(response({ ...issue, state: "closed" }));
    const subject = createIssueWorkspace(
      { request: request as typeof fetch },
      {
        repo: "org/repo",
        number: 4,
        issue,
        session: reviewed(),
      },
    );

    const result = await subject.applyAction("session-1", {
      action: "close",
      expectedVersion: "fingerprint-1234567890",
      comment: "The feature already exists on main.",
    });

    expect(result?.receipt.state).toBe("closed");
    expect(request.mock.calls[0]?.[0]).toBe(
      "/api/issue-workspace/sessions/session-1/actions",
    );
    expect(JSON.parse(String((request.mock.calls[0]?.[1] as RequestInit).body))).toEqual({
      action: "close",
      expected_version: "fingerprint-1234567890",
      comment: "The feature already exists on main.",
    });
    expect(subject.snapshot().actionBusy).toBeNull();
    expect(subject.snapshot().lastAction?.receipt.state).toBe("closed");
    expect(subject.snapshot().issue?.state).toBe("closed");
  });

  it("sends only the reviewed Update fields", async () => {
    const request = vi
      .fn()
      .mockResolvedValueOnce(
        response(outcome({ action: "update", receipt: { ...outcome().receipt, action: "update", state: "update_applied" } })),
      )
      .mockResolvedValueOnce(response(issue));
    const subject = createIssueWorkspace(
      { request: request as typeof fetch },
      { repo: "org/repo", number: 4, issue, session: reviewed() },
    );

    await subject.applyAction("session-1", {
      action: "update",
      expectedVersion: "fingerprint-1234567890",
      title: "Reviewed title",
    });

    expect(JSON.parse(String((request.mock.calls[0]?.[1] as RequestInit).body))).toEqual({
      action: "update",
      expected_version: "fingerprint-1234567890",
      title: "Reviewed title",
    });
  });

  it("keeps a stale 409 visible and reloads the stale session", async () => {
    const stale = reviewed({
      stale: true,
      stale_reason: "The repository main branch changed.",
    });
    const request = vi
      .fn()
      .mockResolvedValueOnce(
        response(
          {
            detail:
              "The repository main branch changed since this verification session reviewed it.",
          },
          409,
        ),
      )
      .mockResolvedValueOnce(response(stale));
    const subject = createIssueWorkspace(
      { request: request as typeof fetch },
      { repo: "org/repo", number: 4, issue, session: reviewed() },
    );

    const result = await subject.applyAction("session-1", {
      action: "update",
      expectedVersion: "fingerprint-1234567890",
      title: "Reviewed title",
    });

    expect(result).toBeNull();
    expect(subject.snapshot().actionError).toContain("main branch changed");
    expect(subject.snapshot().session?.stale).toBe(true);
    expect(subject.snapshot().actionBusy).toBeNull();
  });

  it("reloads the session by id so a needs_verification receipt survives an action error", async () => {
    const receipt = {
      ...outcome().receipt,
      state: "needs_verification" as const,
      detail: "closing comment result is unconfirmed",
    };
    const request = vi
      .fn()
      .mockResolvedValueOnce(
        response(
          { detail: "GitHub could not confirm the action." },
          502,
        ),
      )
      .mockResolvedValueOnce(
        response(reviewed({ action_receipts: [receipt] })),
      );
    const subject = createIssueWorkspace(
      { request: request as typeof fetch },
      { repo: "org/repo", number: 4, issue, session: reviewed() },
    );

    const result = await subject.applyAction("session-1", {
      action: "close",
      expectedVersion: "fingerprint-1234567890",
      comment: "The feature already exists on main.",
    });

    expect(result).toBeNull();
    expect(request.mock.calls[1]?.[0]).toBe(
      "/api/issue-workspace/sessions/session-1",
    );
    expect(subject.snapshot().actionError).toContain(
      "GitHub could not confirm the action.",
    );
    expect(subject.snapshot().session?.action_receipts?.[0]?.state).toBe(
      "needs_verification",
    );
  });

  it("ignores another action while one is already busy", async () => {
    const request = vi.fn();
    const subject = createIssueWorkspace(
      { request: request as typeof fetch },
      {
        repo: "org/repo",
        number: 4,
        issue,
        session: reviewed(),
        actionBusy: "close",
      },
    );

    const result = await subject.applyAction("session-1", {
      action: "update",
      expectedVersion: "fingerprint-1234567890",
      title: "Reviewed title",
    });

    expect(result).toBeNull();
    expect(request).not.toHaveBeenCalled();
  });
});

describe("Reviewed actions panel", () => {
  it("renders exactly Close issue and Update issue with the close explanation and diff", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: reviewed({ action_receipts: [outcome().receipt] }),
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Reviewed actions");
    expect(html).toContain("Close issue");
    expect(html).toContain("Update issue");
    expect(html).toContain("Closing explanation");
    expect(html).toContain("The feature already exists on main.");
    expect(html).toContain("Reviewed title");
    expect(html).toContain("Reviewed body");
    expect(html).toContain('aria-label="title update preview"');
    expect(html).toContain('aria-label="body update preview"');
    expect(html).toContain('aria-label="Reviewed update body"');
    expect(html).toMatch(/>Before</);
    expect(html).toMatch(/>After</);
    expect(html).toContain("Closed on GitHub");
    const reviewedActions = html
      .split('aria-label="Reviewed actions"')[1]
      .split('aria-label="Issue description"')[0];
    expect(reviewedActions).not.toContain("Implement");
  });

  it("shows a stale alert instead of active GitHub actions", () => {
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: reviewed({
              stale: true,
              stale_reason: "The Issue changed since verification.",
              reviewed_actions: {
                close_comment: "The feature already exists on main.",
                update_title: "Reviewed title",
                update_body: "Reviewed body",
                stale: true,
                stale_reason: "The Issue changed since verification.",
              },
            }),
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Refreshed verification is required");
    expect(html).toContain("The Issue changed since verification.");
    expect(html).not.toContain('aria-label="Close issue"');
    expect(html).not.toContain('aria-label="Update issue"');
  });

  it("shows busy and partial receipt states", () => {
    const partial = outcome({
      partial: true,
      message:
        "The closing comment was posted, but the Issue is still open. Retry to reconcile the close without posting another comment.",
      receipt: {
        ...outcome().receipt,
        state: "comment_posted",
        detail: "closing comment posted; Issue closure was not confirmed",
      },
    });
    const html = renderWithDashboard(
      <IssueWorkspacePage repo="org/repo" number={4} />,
      createDashboard({
        initial: {
          issueWorkspace: {
            repo: "org/repo",
            number: 4,
            issue,
            session: reviewed(),
            actionBusy: "close",
            lastAction: partial,
          },
          automations,
        },
      }),
    );

    expect(html).toContain("Closing…");
    expect(html).toContain("Closing comment posted; close pending");
    expect(html).toContain(
      "The closing comment was posted, but the Issue is still open.",
    );
    expect(html).toContain('disabled=""');
  });
});
