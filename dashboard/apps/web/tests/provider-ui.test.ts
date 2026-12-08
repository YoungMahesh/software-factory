import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ProviderManifestSchema } from "@dashboard/types";
import { PROVIDER_UI } from "@/components/provider-ui";
import { PROVIDER_TABS } from "@/components/provider-tabs";
import {
  PROVIDER_LABELS,
  PROVIDER_UI_DATA,
  PROVIDER_UI_LIST,
  providerLabel,
  providerLabelsFor,
  providersFor,
} from "@/lib/provider-ui";

// The fixture is the backend's GET /api/providers (a Python test pins it to the route), so these checks hold the
// dashboard's table to the Provider Registry (ADR 0149, decision 4).
const manifest = ProviderManifestSchema.parse(JSON.parse(readFileSync(new URL("./fixtures/provider-manifest.json", import.meta.url), "utf8")));

describe("PROVIDER_UI_DATA agrees with the Provider manifest", () => {
  it("declares one row per manifest id, in dashboard order, with matching capabilities and labels", () => {
    const manifestIds = manifest.map((entry) => entry.id);
    expect(Object.keys(PROVIDER_UI_DATA)).toEqual(manifestIds);
    expect(PROVIDER_UI_LIST.map((entry) => entry.id)).toEqual(manifestIds);

    for (const entry of manifest) {
      const data = PROVIDER_UI_DATA[entry.id as keyof typeof PROVIDER_UI_DATA];
      expect(data.id).toBe(entry.id);
      expect(data.tabLabel).toBe(entry.title);
      expect(data.hostWide).toBe(entry.pool === null);
      expect(data.kind === "pool").toBe(entry.pool !== null);
      expect(data.quota).toBe(entry.quota);
      expect(data.automation).toBe(entry.automation);
      if (entry.pool !== null) {
        if (data.kind !== "pool") throw new Error(`${entry.id} should be a pool row`);
        expect(data.prefixSetting).toBe(entry.pool.prefix_setting_key);
      }
    }
  });

  it("derives capability subsets and safe fallback labels from PROVIDER_UI_DATA", () => {
    expect(providersFor("quota")).toEqual(manifest.filter((entry) => entry.quota).map((entry) => entry.id));
    expect(providersFor("automation")).toEqual(manifest.filter((entry) => entry.automation).map((entry) => entry.id));
    expect(PROVIDER_LABELS).toEqual(Object.fromEntries(manifest.map((entry) => [entry.id, entry.title])));
    expect(providerLabelsFor(providersFor("automation"))).toEqual(
      Object.fromEntries(manifest.filter((entry) => entry.automation).map((entry) => [entry.id, entry.title])),
    );

    for (const entry of manifest) {
      expect(providerLabel(entry.id)).toBe(entry.title);
    }
    for (const fallback of ["custom", "toString", "valueOf", "constructor", "__proto__"]) {
      expect(providerLabel(fallback)).toBe(fallback);
    }
  });
});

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
