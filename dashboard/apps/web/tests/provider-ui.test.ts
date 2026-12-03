import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ProviderManifestSchema } from "@dashboard/types";
import { PROVIDER_UI } from "@/components/provider-ui";
import { PROVIDER_TABS } from "@/components/provider-tabs";

// The fixture is the backend's GET /api/providers (a Python test pins it to the route), so these checks hold the
// dashboard's table to the Provider Registry (ADR 0149, decision 4).
const manifest = ProviderManifestSchema.parse(JSON.parse(readFileSync(new URL("./fixtures/provider-manifest.json", import.meta.url), "utf8")));

describe("PROVIDER_UI agrees with the Provider manifest", () => {
  it("has one row per manifest id, in dashboard order", () => {
    expect(Object.keys(PROVIDER_UI)).toEqual(manifest.map((entry) => entry.id));
  });

  it("gives each Provider the tab label and host-wide flag of its manifest title", () => {
    for (const entry of manifest) {
      expect(PROVIDER_UI[entry.id as keyof typeof PROVIDER_UI].tabLabel).toBe(entry.title);
    }
    expect(PROVIDER_UI.antigravity.hostWide).toBe(true);
    expect(PROVIDER_UI.opencode.hostWide).toBe(true);
    expect(PROVIDER_UI.codex.hostWide).toBe(false);
    expect(PROVIDER_UI.claude.hostWide).toBe(false);
  });

  it("is a Sign-in Pool page exactly where the manifest declares a pool", () => {
    for (const entry of manifest) {
      expect(PROVIDER_UI[entry.id as keyof typeof PROVIDER_UI].kind === "pool").toBe(entry.pool !== null);
    }
  });

  it("gives every pool Provider the fields its page needs", () => {
    for (const entry of manifest.filter((item) => item.pool !== null)) {
      const ui = PROVIDER_UI[entry.id as keyof typeof PROVIDER_UI];
      if (ui.kind !== "pool") throw new Error(`${entry.id} should be a pool page`);
      for (const field of [ui.title, ui.subtitle, ui.apiBase, ui.selectId, ui.searchPrefix, ui.loadingLabel, ui.unavailableLabel, ui.guidanceText, ui.prefixSetting]) {
        expect(field.trim()).not.toBe("");
      }
      expect(ui.apiBase).toMatch(/^\/api\//);
      expect(ui.searchPrefix).toBe(entry.id);
      expect(ui.prefixSetting.endsWith("_pool_prefix")).toBe(true);
      expect(typeof ui.Card).toBe("function");
    }
  });

  it("lists the manifest Providers as tabs, then the Factory Host", () => {
    expect(PROVIDER_TABS.map((tab) => tab.id)).toEqual([...manifest.map((entry) => entry.id), "host"]);
  });
});
