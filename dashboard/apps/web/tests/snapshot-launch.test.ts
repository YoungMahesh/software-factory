import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";
import {
  SnapshotLaunchModal,
  type SnapshotLaunchTarget,
} from "@/components/modals/snapshot-launch-modal";
import { renderWithDashboard } from "./support/render";

describe("snapshot launch name", () => {
  it.each([
    [{ source_sandbox_name: "original-deadbeef", name: "golden-image" }, "original-deadbeef"],
    [{ source_sandbox_name: "resumed-original", name: "other" }, "resumed-original"],
    [{ source_sandbox_name: "app-snapshot", name: "other" }, "app-snapshot"],
    [{ name: "original-deadbeef-snapshot" }, "original-deadbeef"],
    [{ name: "resumed-original-snapshot" }, "resumed-original"],
    [{ source_sandbox_name: " ", name: "custom-label" }, "custom-label"],
    [{ name: "Unnamed Snapshot" }, "12345678"],
    [{ name: null }, "12345678"],
    [{ name: "snapshot" }, "12345678"],
  ] satisfies [Partial<SnapshotLaunchTarget>, string][])(
    "prefills an editable name from %j",
    (metadata, expected) => {
      const html = renderWithDashboard(createElement(SnapshotLaunchModal, {
        target: { image_id: "im-1234567890", ...metadata },
        profiles: [], selectedProfile: "all",
        onClose: vi.fn(), onToast: vi.fn(), onLaunched: vi.fn(),
      }));
      const input = html.match(/<input[^>]*placeholder="sandbox-name"[^>]*>/)?.[0];
      expect(input).toContain(`value="${expected}"`);
      expect(input).not.toMatch(/disabled|readonly/);
    },
  );
});

describe("snapshot launch controls", () => {
  it("does not offer T3 as a selectable snapshot launch feature", () => {
    const html = renderWithDashboard(createElement(SnapshotLaunchModal, {
      target: { image_id: "im-1234567890", name: "golden" },
      profiles: [], selectedProfile: "all",
      onClose: vi.fn(), onToast: vi.fn(), onLaunched: vi.fn(),
    }));
    expect(html).not.toContain("T3 Code Server");
    expect(html).not.toContain('"t3":');
  });
});
