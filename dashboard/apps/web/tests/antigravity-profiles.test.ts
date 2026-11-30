import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { AntigravityAccountsSchema, type AntigravityAccount } from "@dashboard/types";
import { AntigravityAccountCard } from "@/components/antigravity-account-card";

vi.mock("@/components/dashboard-provider", () => ({ useDashboard: () => ({ searchQuery: "" }) }));
import AntigravityProfilesPage from "@/app/antigravity-profiles/page";

const account: AntigravityAccount = {
  id: "account-id", name: "Personal", instance_id: "antigravity", email: "me@example.invalid",
  signed_in: true, sign_in_required: false, attempt: null,
};

function card(overrides: Partial<AntigravityAccount> = {}) {
  return renderToStaticMarkup(createElement(AntigravityAccountCard, {
    account: { ...account, ...overrides }, busy: false, now: 0, act: async () => true,
  }));
}

describe("Antigravity account management", () => {
  it("has a shared account page without Modal or testing-volume controls", () => {
    const html = renderToStaticMarkup(createElement(AntigravityProfilesPage));
    expect(html).toContain("Antigravity Profiles");
    expect(html).toContain("Add account");
    expect(html).toContain("across all Modal Profiles");
    expect(html).not.toContain("Testing volumes");
    expect(html).not.toContain("<select");
  });

  it("shows saved identity, account actions, and reauthentication without A/B/C slots", () => {
    expect(card()).toContain("me@example.invalid");
    expect(card()).toContain("Sign in again");
    expect(card()).toContain("Rename");
    expect(card()).toContain("Remove");
    expect(card({ signed_in: false, sign_in_required: true })).toContain("Sign-in required");
    expect(card({ signed_in: false, sign_in_required: false })).toContain("Sign in with Google");
  });

  it("shows the browser-and-paste flow and lets a saved login coexist with a pending replacement", () => {
    const html = card({ attempt: {
      id: "attempt-id", status: "waiting", authorization_url: "https://accounts.google.com/o/oauth2/auth",
      expires_at: 900, error: null,
    } });
    expect(html).toContain("Signed in");
    expect(html).toContain("Open Google sign-in");
    expect(html).toContain("Authorization code or final browser URL");
    expect(html).toContain('autoComplete="off"');
    expect(html).toContain("Cancel login");
    expect(html).toContain("15:00 remaining");
  });

  it("validates account status and requires a known attempt lifecycle", () => {
    expect(AntigravityAccountsSchema.parse({ accounts: [account] }).accounts).toHaveLength(1);
    expect(AntigravityAccountsSchema.safeParse({ accounts: [{ ...account, attempt: { status: "unrecognized" } }] }).success).toBe(false);
  });
});
