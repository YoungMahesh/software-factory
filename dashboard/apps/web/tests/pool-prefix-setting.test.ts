import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";
import type { HostConfigItem } from "@dashboard/types";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("section=host-defaults"),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

import SettingsPage from "@/app/settings/page";
import { LocalFactoryStatusNotice } from "@/components/local-factory-status-notice";
import { PoolPrefixSetting, poolHasSignIns } from "@/components/pool-prefix-setting";
import { createDashboard } from "@/lib/dashboard";
import type { HostConfigState } from "@/lib/dashboard/host-config";
import { renderWithDashboard } from "./support/render";

const prefix: HostConfigItem = {
  key: "codex_pool_prefix",
  label: "Codex Sign-in Pool prefix",
  type: "volume-prefix",
  secret: false,
  exportable: false,
  section: "providers",
  configured: true,
  source: "default",
  updated_at: null,
  value: "factory-codex",
};
const host = (item: HostConfigItem = prefix): HostConfigState => ({ status: "ready", credentials: [], settings: [item] });
const row = (state: string, saved_login = false) => ({ profile: "A", role: "sandbox", saved_login, state, owner: null, account: null, last_login_at: null, attempt: null });
const empty = { profiles: [row("not created"), row("available")] };
const render = (pool: Parameters<typeof PoolPrefixSetting>[0]["pool"], item?: HostConfigItem) =>
  renderWithDashboard(
    createElement(PoolPrefixSetting, { settingKey: "codex_pool_prefix", pool }),
    createDashboard({ initial: { hostConfig: host(item) } }),
  );
const control = (html: string, id: string) => html.match(new RegExp(`<(?:input|button)[^>]*id="${id}"[^>]*>`))?.[0] ?? "";

describe("poolHasSignIns", () => {
  it("is unknown until the pool loads, then true for a saved login or any hold, and false for an empty pool", () => {
    expect(poolHasSignIns(null)).toBeNull();
    expect(poolHasSignIns(empty)).toBe(false);
    expect(poolHasSignIns({ profiles: [row("available", true)] })).toBe(true);
    for (const state of ["in use", "reserving", "unknown", "login", "quota refresher"]) {
      expect(poolHasSignIns({ profiles: [row(state)] })).toBe(true);
    }
  });
});

describe("Sign-in Pool prefix under Settings → Providers (Advanced)", () => {
  it("is editable, with Save, while no Sign-in exists", () => {
    const html = render(empty);
    expect(html).toContain("<summary");
    expect(html).toContain(">Advanced</summary>");
    expect(control(html, "pool-prefix-codex_pool_prefix")).toContain('value="factory-codex"');
    expect(control(html, "pool-prefix-codex_pool_prefix")).not.toContain('disabled=""');
    expect(control(html, "pool-prefix-codex_pool_prefix-save")).toContain('disabled=""'); // nothing changed yet
    expect(html).not.toContain("Read-only");
  });

  it("offers to return to the default only for a prefix that was saved or imported", () => {
    expect(control(render(empty), "pool-prefix-codex_pool_prefix-remove")).toBe("");
    const imported = render(empty, { ...prefix, source: "imported", value: "our-profiles" });
    expect(control(imported, "pool-prefix-codex_pool_prefix")).toContain('value="our-profiles"');
    expect(control(imported, "pool-prefix-codex_pool_prefix-remove")).not.toBe("");
  });

  it("is read-only, with the reason, once a Sign-in exists, and offers no way to change it", () => {
    for (const pool of [{ profiles: [row("available", true)] }, { profiles: [row("in use")] }]) {
      const html = render(pool, { ...prefix, source: "imported" });
      expect(control(html, "pool-prefix-codex_pool_prefix")).toContain('disabled=""');
      expect(html).toContain("Read-only: a Sign-in already exists");
      expect(html).toContain("orphan");
      expect(control(html, "pool-prefix-codex_pool_prefix-save")).toBe("");
      expect(control(html, "pool-prefix-codex_pool_prefix-remove")).toBe("");
    }
  });

  it("stays read-only until the pool is known, so a slow load cannot invite a change", () => {
    const html = render(null);
    expect(control(html, "pool-prefix-codex_pool_prefix")).toContain('disabled=""');
    expect(html).toContain("Checking for existing Sign-ins");
    expect(control(html, "pool-prefix-codex_pool_prefix-save")).toBe("");
  });

  it("renders nothing when the backend registers no such setting", () => {
    const html = renderWithDashboard(
      createElement(PoolPrefixSetting, { settingKey: "codex_pool_prefix", pool: empty }),
      createDashboard({ initial: { hostConfig: { status: "ready", credentials: [], settings: [] } } }),
    );
    expect(html).toBe("");
  });

  it("is not listed under Host defaults in Settings", () => {
    const html = renderWithDashboard(
      createElement(SettingsPage),
      createDashboard({ initial: { hostConfig: host() } }),
    );
    expect(html).not.toContain("Codex Sign-in Pool prefix");
    expect(html).not.toContain("settings-host-codex_pool_prefix");
  });
});

describe("Local Factory pool-status notice", () => {
  it("says in-sandbox codexprofile and claudeprofile status need a public HTTPS endpoint", () => {
    const html = renderWithDashboard(createElement(LocalFactoryStatusNotice));
    expect(html).toContain("Local Factory");
    expect(html).toContain("codexprofile status");
    expect(html).toContain("claudeprofile status");
    expect(html).toContain("public HTTPS endpoint");
  });
});
