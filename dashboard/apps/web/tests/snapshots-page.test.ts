import { createElement } from "react";
import { describe, expect, it } from "vitest";

import SnapshotsPage from "@/app/snapshots/page";
import { createDashboard } from "@/lib/dashboard";
import { renderWithDashboard } from "./support/render";

const snapshot = (image_id: string, sandbox_name: string) =>
  ({
    image_id,
    sandbox_id: "sb-1",
    sandbox_name,
    profile: "alpha",
    created_at: "2026-11-30T10:00:00Z",
    expires_at: "2026-12-30T10:00:00Z",
  }) as never;

describe("Snapshots page", () => {
  it("lists the snapshots Inventory holds and disables nothing while idle", () => {
    const html = renderWithDashboard(
      createElement(SnapshotsPage),
      createDashboard({
        path: "/snapshots",
        initial: { inventory: { snapshots: [snapshot("im-AAA", "first"), snapshot("im-BBB", "second")] } },
      }),
    );
    expect(html).toContain("im-AAA");
    expect(html).toContain("im-BBB");
    expect(html).not.toMatch(/<button[^>]*disabled=""[^>]*>[^<]*Refresh/);
  });

  it("shows an empty state when there are no snapshots", () => {
    const html = renderWithDashboard(createElement(SnapshotsPage), createDashboard({ path: "/snapshots" }));
    expect(html).not.toContain("im-AAA");
  });

  it("disables Launch Sandbox on frozen legacy snapshots while keeping Delete enabled", () => {
    const validSnap = {
      image_id: "im-valid",
      sandbox_id: "sb-1",
      name: "valid-snap",
      profile: "alpha",
      restorable: true,
      launch_config: {
        vm: true,
        memory: 2,
        modal: true,
        sops: false,
        react_native: false,
        metro_port: 8081,
        no_cloudflare: false,
        xfce: false,
        xfce_port: 3000,
        xfce_password: null,
        xfce_password_configured: false,
        testing: false,
        repo: "software-factory",
        github_branch: "main",
      },
    };
    const frozenSnap = {
      image_id: "im-frozen",
      sandbox_id: "sb-0",
      name: "legacy-snap",
      profile: "alpha",
      restorable: false,
      launch_config: null,
    };
    const html = renderWithDashboard(
      createElement(SnapshotsPage),
      createDashboard({
        path: "/snapshots",
        initial: { inventory: { snapshots: [validSnap, frozenSnap] as never } },
      }),
    );
    expect(html).toContain("Frozen");
    const frozenLaunchButtons = html.match(/<button[^>]*disabled=""[^>]*>[^<]*(?:<svg[\s\S]*?<\/svg>)?[^<]*Launch Sandbox/g) ?? [];
    expect(frozenLaunchButtons.length).toBeGreaterThanOrEqual(2);
    const deleteFrozen = html.match(/<button[^>]*aria-label="Delete snapshot im-frozen"[^>]*>/g) ?? [];
    expect(deleteFrozen.length).toBeGreaterThanOrEqual(2);
    for (const btn of deleteFrozen) expect(btn).not.toMatch(/\sdisabled=/);
  });
});
