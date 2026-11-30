import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";
import type { T3ConnectView } from "@dashboard/types";

const mocks = vi.hoisted(() => ({
  dashboard: { openSnapshotModal: vi.fn(), openT3LinksModal: vi.fn() },
}));
vi.mock("@/components/dashboard-provider", () => ({ useDashboard: () => mocks.dashboard }));

import SandboxesPage from "@/app/sandboxes/page";
import { createDashboard } from "@/lib/dashboard";
import { renderWithDashboard } from "./support/render";

const signedIn: T3ConnectView = {
  status: "signed_in",
  account: { user_id: "user-1", email: "operator@example.test" },
  attempt: null,
  links: [
    {
      sandbox_id: "sb-1",
      profile: "alpha",
      name: "Alpha",
      status: "linked",
      desired: true,
      error_code: null,
      error: null,
      updated_at: "2026-11-30T10:00:00Z",
    },
  ],
};

const sandboxes = [
  { id: "sb-1", name: "Alpha", running: true, profile: "alpha", app_name: "alpha-app" },
  { id: "sb-2", name: "Stopped", running: false, profile: "alpha" },
] as never;

describe("Sandboxes page", () => {
  it("lists only running sandboxes from Inventory", () => {
    const html = renderWithDashboard(
      createElement(SandboxesPage),
      createDashboard({ path: "/sandboxes", initial: { inventory: { sandboxes } } }),
    );
    expect(html).toContain("sb-1");
    expect(html).not.toContain("sb-2");
  });

  it("shows the T3 Connect account and each running sandbox's link from the module", () => {
    const html = renderWithDashboard(
      createElement(SandboxesPage),
      createDashboard({ path: "/sandboxes", initial: { inventory: { sandboxes }, t3Connect: { view: signedIn } } }),
    );
    expect(html).toContain("Connected as operator@example.test");
    expect(html).toContain("Link sb-1 to T3 Connect");
    expect(html).toMatch(/aria-label="Link sb-1 to T3 Connect"[^>]*aria-checked="true"/);
    expect(html).not.toContain("sb-2");
  });

  it("disables linking while an account action is in flight", () => {
    const html = renderWithDashboard(
      createElement(SandboxesPage),
      createDashboard({ path: "/sandboxes", initial: { inventory: { sandboxes }, t3Connect: { view: signedIn, busy: true } } }),
    );
    expect(html).toMatch(/aria-label="Link sb-1 to T3 Connect"[^>]*disabled/);
  });
});
