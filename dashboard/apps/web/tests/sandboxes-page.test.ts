import { createElement } from "react";
import { describe, expect, it } from "vitest";
import type { T3ConnectView } from "@dashboard/types";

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

  it("offers the Factory Host T3Code button below the sandbox list", () => {
    const html = renderWithDashboard(
      createElement(SandboxesPage),
      createDashboard({ path: "/sandboxes", initial: { inventory: { sandboxes } } }),
    );
    expect(html).toContain("Factory Host");
    expect(html).toContain("View or generate Factory Host T3 Code pairing links");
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

  it("disables Snapshot on running sandboxes missing a recorded launch_config and enables it when present", () => {
    const recordedSandbox = {
      id: "sb-recorded",
      name: "Recorded",
      running: true,
      profile: "alpha",
      features: {
        sandbox_id: "sb-recorded",
        launch_config: {
          vm: true,
          memory: 1,
          modal: false,
          sops: false,
          react_native: false,
          metro_port: 8081,
          no_cloudflare: false,
          xfce: false,
          xfce_port: 3000,
          xfce_password: null,
          testing: false,
          repo: "software-factory",
          github_branch: "main",
        },
      },
    };
    const legacySandbox = {
      id: "sb-legacy",
      name: "Legacy",
      running: true,
      profile: "alpha",
      features: null,
    };
    const html = renderWithDashboard(
      createElement(SandboxesPage),
      createDashboard({
        path: "/sandboxes",
        initial: { inventory: { sandboxes: [recordedSandbox, legacySandbox] as never } },
      }),
    );
    const blockedBtns = html.match(/<button[^>]*disabled=""[^>]*title="Snapshot unavailable: sandbox lacks a recorded launch configuration[^"]*"[^>]*>/g) ?? [];
    const enabledBtns = html.match(/<button[^>]*title="Capture a filesystem snapshot"[^>]*>/g) ?? [];
    expect(blockedBtns.length).toBeGreaterThanOrEqual(2);
    expect(enabledBtns.length).toBeGreaterThanOrEqual(2);
    for (const btn of enabledBtns) expect(btn).not.toMatch(/\sdisabled=/);
  });
});
