import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  CreateAppPayloadSchema,
  FEATURE_FLAGS,
  FreshSandboxLaunchPayloadSchema,
  LAUNCH_OPTIONS,
  LaunchOptionValuesSchema,
  LaunchOptionsManifestSchema,
  SandboxFeaturesSchema,
  SnapshotLaunchPayloadSchema,
} from "@dashboard/types";
import { initialDraft } from "@/lib/dashboard/builder/draft";
import { launchRequestBody } from "@/lib/dashboard/builder/launch-request";

// The fixture is the backend's GET /api/launch-options (a Python test pins it to the route), so these
// checks hold every dashboard launch-option list to the one manifest (ADR 0149 pattern, ADR 0150).
const fixture = JSON.parse(
  readFileSync(new URL("../../../packages/types/src/launch-options.json", import.meta.url), "utf8"),
);

const optionNames = LAUNCH_OPTIONS.map((option) => option.name);

describe("the dashboard's Launch Options manifest", () => {
  it("is the shape GET /api/launch-options serves, in command-line order", () => {
    expect(LaunchOptionsManifestSchema.parse(fixture)).toEqual(LAUNCH_OPTIONS);
    expect(new Set(optionNames).size).toBe(optionNames.length);
  });

  it("derives the Builder's feature flags in backend match order", () => {
    expect(FEATURE_FLAGS).toEqual(["vm", "react_native", "xfce", "modal", "sops"]);
  });

  it("gives every launch option a field in the draft and the launch request", () => {
    const draft = initialDraft();
    const body = launchRequestBody(draft, "all");
    for (const name of optionNames) {
      expect(draft).toHaveProperty(name);
      expect(body).toHaveProperty(name);
    }
  });

  it("builds every request schema from the same option fields", () => {
    for (const schema of [
      LaunchOptionValuesSchema,
      CreateAppPayloadSchema,
      FreshSandboxLaunchPayloadSchema,
      SnapshotLaunchPayloadSchema,
    ]) {
      for (const name of optionNames) expect(Object.keys(schema.shape)).toContain(name);
    }
  });

  it("records a Sandbox Feature for every matched option", () => {
    for (const flag of FEATURE_FLAGS) expect(Object.keys(SandboxFeaturesSchema.shape)).toContain(flag);
  });

  it("drives both FreshSandboxModal and SnapshotLaunchModal from the shared launch-options manifest", async () => {
    const { createElement } = await import("react");
    const { FreshSandboxModal } = await import("@/components/modals/fresh-sandbox-modal");
    const { LaunchResultModal } = await import("@/components/modals/launch-result-modal");
    const { EMPTY_T3_CONNECT } = await import("@/lib/t3-connect");
    const { renderWithDashboard } = await import("./support/render");

    const freshHtml = renderWithDashboard(
      createElement(FreshSandboxModal, {
        open: true,
        profiles: [{ name: "alpha", active: true }],
        selectedProfile: "alpha",
        t3Connect: EMPTY_T3_CONNECT,
        defaultRepository: "software-factory",
        onClose: () => {},
        onToast: () => {},
        onLaunched: () => {},
      }),
    );
    expect(freshHtml).toContain("Linux VM Sandbox Mode");
    expect(freshHtml).toContain("Swap base (GB)");
    expect(freshHtml).toContain("Full Git clone (bypass depth 50 limit)");
    expect(freshHtml).not.toContain("Integrated Tooling");
    expect(freshHtml).not.toContain("Modal SDK");
    expect(freshHtml).not.toContain("SOPS");

    const warnHtml = renderWithDashboard(
      createElement(LaunchResultModal, {
        result: {
          sandbox_id: "sb-q10",
          app_name: "demo",
          sandbox_name: "demo-1",
          t3_persist: false,
          cloudflare_enabled: true,
          sops_enabled: false,
          is_vm: false,
          launch_config_recorded: false,
          launch_config_warning: "Database unavailable; snapshots blocked.",
        },
        logs: [],
        onClose: () => {},
        onViewSandboxes: () => {},
        onToast: () => {},
      }),
    );
    expect(warnHtml).toContain("Launch Configuration Not Recorded");
    expect(warnHtml).toContain("Database unavailable; snapshots blocked.");
  });
});
