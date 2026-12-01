import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CodexSignInView } from "@dashboard/types";
import { CodexSignInCard } from "@/components/codex-sign-in-card";

const base: CodexSignInView = {
  profile: "A", role: "sandbox", saved_login: true, state: "available", owner: null,
  account: "alice@example.test", last_login_at: null, attempt: null,
};
const render = (row: CodexSignInView) => renderToStaticMarkup(createElement(CodexSignInCard, {
  row, now: Date.parse("2026-11-28T12:00:00Z"), busy: false, act: async () => {},
}));

describe("Codex Sign-in login", () => {
  it("blocks login while a sandbox or refresher owns the Sign-in", () => {
    for (const state of ["in use", "quota refresher", "unknown"]) {
      const html = render({ ...base, state, owner: "repo-sandbox" });
      expect(html).toContain("repo-sandbox");
      expect(html).toContain("disabled");
      expect(html).toContain("until this sign-in is free");
    }
  });

  it("labels a launch reservation as reserved, not in use, and says when it can be cleared", () => {
    const html = render({ ...base, state: "reserving", owner: "repo-sandbox", clearable_at: "2026-11-29T16:55:37Z" });
    expect(html).toContain("Reserved by a launch");
    expect(html).toContain("Clearable after");
    expect(html).not.toContain("In use by");
    expect(html).toContain("until this sign-in is free");
  });

  it("renders a resumable sign-in code with copy button, expiry, and cancellation", () => {
    const html = render({ ...base, state: "login", attempt: {
      id: "attempt-1", status: "pending", started_at: "2026-11-28T12:00:00Z",
      expires_at: "2026-11-28T12:15:00Z", finished_at: null, error: null,
      verification_url: "https://auth.openai.com/codex/device", user_code: "ABCD-1234",
    } });
    expect(html).toContain("ABCD-1234");
    expect(html).toContain("Copy code");
    expect(html).toContain("https://auth.openai.com/codex/device");
    expect(html).toContain("15m 0s");
    expect(html).toContain("Cancel login for A");
    expect(html).not.toContain("Re-login to A");
  });

  it("shows saving progress and hides login and cancel buttons while persisting credentials", () => {
    const html = render({ ...base, state: "login", attempt: {
      id: "attempt-save", status: "saving", started_at: "2026-11-28T12:00:00Z",
      expires_at: "2026-11-28T12:15:00Z", finished_at: null, error: null,
      verification_url: null, user_code: null,
    } });
    expect(html).toContain("Saving ChatGPT sign-in");
    expect(html).not.toContain("Cancel login for A");
    expect(html).not.toContain("Re-login to A");
  });

  it("distinguishes saved credentials from validity and retains previous identity after failure", () => {
    const html = render({ ...base, attempt: {
      id: "attempt-2", status: "failed", started_at: "2026-11-28T12:00:00Z",
      expires_at: "2026-11-28T12:15:00Z", finished_at: "2026-11-28T12:01:00Z",
      verification_url: null, user_code: null, error: "Sign-in could not complete.",
    } });
    expect(html).toContain("alice@example.test");
    expect(html).toContain("validity not checked");
    expect(html).toContain("Sign-in could not complete.");
    expect(html).toContain("text-error");
    expect(html).not.toContain("text-danger");
    expect(html).toContain("Re-login");
  });
});

describe("Codex Sign-in claim refresh", () => {
  it("offers the refresh control on sandbox Sign-ins A and C only", () => {
    for (const profile of ["A", "C"] as const) {
      const html = render({ ...base, profile, role: "sandbox" });
      expect(html).toContain(`aria-label="Refresh sandbox claim for ${profile}"`);
      expect(html).toContain("Refresh claim");
    }
    const refresher = render({ ...base, profile: "B", role: "quota refresher" });
    expect(refresher).not.toContain("Refresh claim");
  });

  it("follows the Sign-in role reported by the API instead of the Sign-in letter", () => {
    expect(render({ ...base, profile: "C", role: "quota refresher" })).not.toContain("Refresh claim");
    expect(render({ ...base, profile: "B", role: "sandbox" })).toContain("Refresh claim");
  });

  it("backs the stale and reserving claim notes with a refresh control on the Codex card", () => {
    const stale = render({ ...base, state: "stale", owner: "vanished-sandbox" });
    expect(stale).toContain("Last claimed by");
    expect(stale).toContain("claim is stale and can be cleared");
    expect(stale).toContain('aria-label="Refresh sandbox claim for A"');

    const reserving = render({
      ...base, state: "reserving", owner: "launching-sandbox", clearable_at: "2026-11-29T16:55:37Z",
    });
    expect(reserving).toContain("Reserved by a launch");
    expect(reserving).toContain('aria-label="Refresh sandbox claim for A"');
    expect(reserving).toContain("a launch that is still starting is protected for five minutes");
  });

  it("keeps the refresh control available while another sandbox claims the Sign-in", () => {
    const html = render({ ...base, state: "unknown", owner: "vanished-sandbox" });
    expect(html).toContain("vanished-sandbox");
    expect(html).toContain("Refresh sandbox claim for A");
    expect(html).toContain("Recorded owner");
    expect(html).toContain("The claim is cleared only if that sandbox is gone;");
  });
});
