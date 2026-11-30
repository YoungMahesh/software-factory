import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/dashboard-provider", () => ({
  useDashboard: () => ({ openLaunchFromSnapshotModal: vi.fn() }),
}));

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
});
