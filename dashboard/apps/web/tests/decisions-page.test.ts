import { createElement, type ComponentType, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DecisionsSchema, type Decision } from "@dashboard/types";
import { DecisionsPage } from "@/components/decisions-page";
import { createDashboard } from "@/lib/dashboard";
import { createDecisions } from "@/lib/dashboard/decisions";
import { renderWithDashboard } from "./support/render";

const mocks = vi.hoisted(() => ({
  pathname: "/decisions",
  search: "",
  quotas: {
    state: null,
    error: null,
    busy: false,
    refreshing: false,
    reload: vi.fn(),
    run: vi.fn(),
  },
}));

vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
  useSearchParams: () => new URLSearchParams(mocks.search),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));
vi.mock("@/components/quota-provider", () => ({ useQuotas: () => mocks.quotas }));

import { DashboardShell } from "@/components/dashboard-shell";

const SHA_A = "a".repeat(64);
const SHA_B = "b".repeat(64);

const pendingAdoption: Decision = {
  id: "adopt-example-service-auth",
  kind: "project-feature-adoption",
  subject: "example-service",
  repo: "example-service",
  title: "Confirm feature adoption for example-service",
  exact_text:
    "Adopt features for example-service:\n- auth (dependencies: database, web)\n- database\n- web\nSIGNUP_OPEN: true\nSIGNUP_ALLOWLIST: operator@example.com",
  sha256: SHA_A,
  sha256_valid: true,
  who_may_answer: "operator",
  state: "pending",
  created_at: "2026-12-06T00:00:00Z",
  answered_at: null,
  answered_by: null,
  answer: null,
  evidence: [
    {
      label: "Default branch scan",
      detail: "pg in src/db/index.ts",
      url: null,
    },
  ],
  leak_check: null,
  details: {
    features: ["web", "database", "auth"],
    signup_emails: ["operator@example.com"],
  },
};

const blockedProposal: Decision = {
  id: "absorb-session-revoke",
  kind: "absorption-proposal",
  subject: "auth-revoke-sessions-on-password-change",
  repo: "example-service",
  title: "File generalized absorption proposal for auth feature",
  exact_text: "Propose adding password-change session revocation guidance.",
  sha256: SHA_B,
  sha256_valid: false,
  who_may_answer: "operator",
  state: "pending",
  created_at: "2026-12-05T12:00:00Z",
  answered_at: null,
  answered_by: null,
  answer: null,
  evidence: [],
  leak_check: {
    passed: false,
    refusals: ["Matched private token literal"],
    warnings: [],
    notes: [],
  },
  details: {},
};

const approvedAdoption: Decision = {
  ...pendingAdoption,
  id: "adopt-example-service-approved",
  state: "approved",
  answered_at: "2026-12-06T01:00:00Z",
  answered_by: "operator",
  answer: {
    decision: "approved",
    expected_sha256: SHA_A,
    features: ["web", "database", "auth"],
  },
};

afterEach(() => vi.unstubAllGlobals());

describe("Decisions page and module", () => {
  it("validates Decision records with DecisionsSchema", () => {
    const parsed = DecisionsSchema.parse([pendingAdoption, blockedProposal, approvedAdoption]);
    expect(parsed).toHaveLength(3);
    expect(parsed[0].sha256).toBe(SHA_A);
  });

  it("renders pending, leak-blocked, and integrity-mismatch states cleanly", () => {
    const html = renderToStaticMarkup(
      createElement(DecisionsPage, {
        decisions: [pendingAdoption, blockedProposal, approvedAdoption],
        loaded: true,
        error: null,
      }),
    );
    expect(html).toContain("Pending (2)");
    expect(html).toContain("Answered (1)");
    expect(html).toContain("All (3)");
    expect(html).toContain(pendingAdoption.exact_text);
    expect(html).toContain("pg in src/db/index.ts");
    expect(html).toContain("Exact text integrity check failed");
    expect(html).toContain("Leak check:");
    expect(html).toContain("Refused");
    expect(html).toContain("Matched private token literal");
  });

  it("renders empty and error states with a link to Projects", () => {
    const emptyHtml = renderToStaticMarkup(
      createElement(DecisionsPage, { decisions: [], loaded: true, error: null }),
    );
    expect(emptyHtml).toContain("No pending decisions right now");
    expect(emptyHtml).toContain("/projects");

    const errHtml = renderToStaticMarkup(
      createElement(DecisionsPage, { decisions: [], loaded: true, error: "store unavailable" }),
    );
    expect(errHtml).toContain("Decisions could not be loaded");
    expect(errHtml).toContain("store unavailable");
  });

  it("shows pending count badge in DashboardShell navigation", () => {
    const dashboard = createDashboard({
      initial: {
        decisions: {
          decisions: [pendingAdoption, approvedAdoption],
          loaded: true,
        },
      },
    });
    const Shell = DashboardShell as unknown as ComponentType<{ children?: ReactNode }>;
    const html = renderWithDashboard(createElement(Shell, null, createElement("div", null, "Body")), dashboard);
    expect(html).toContain("nav-tab-decisions");
    expect(html).toContain(">1<");
  });

  it("loads, answers, and surfaces stale sha256 errors in createDecisions", async () => {
    const notify = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/decisions" && (!init?.method || init.method === "GET")) {
          return Response.json([approvedAdoption, pendingAdoption]);
        }
        if (url === `/api/decisions/${pendingAdoption.id}/answer` && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as { expected_sha256: string };
          if (body.expected_sha256 !== SHA_A) {
            return Response.json({ detail: "exact text sha256 mismatch" }, { status: 409 });
          }
          return Response.json({
            ...pendingAdoption,
            state: "approved",
            answered_at: "2026-12-07T00:00:00Z",
            answered_by: "operator",
          });
        }
        return Response.json({}, { status: 404 });
      }),
    );

    const mod = createDecisions({ notify });
    await mod.load();
    expect(mod.snapshot().loaded).toBe(true);
    expect(mod.pendingCount()).toBe(1);

    const mismatch = await mod.answer(pendingAdoption.id, {
      decision: "approved",
      expected_sha256: "f".repeat(64),
    });
    expect(mismatch).toBeNull();
    expect(notify).toHaveBeenCalledWith(expect.stringContaining("sha256 mismatch"), "error");
    expect(mod.pendingCount()).toBe(1);

    const ok = await mod.answer(pendingAdoption.id, {
      decision: "approved",
      expected_sha256: SHA_A,
    });
    expect(ok?.state).toBe("approved");
    expect(mod.pendingCount()).toBe(0);
    expect(notify).toHaveBeenCalledWith(expect.stringContaining("Approved"), "success");
  });
});
