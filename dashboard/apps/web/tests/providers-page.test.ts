import { createElement, isValidElement, type ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProfileInfo } from "@dashboard/types";

const nav = vi.hoisted(() => ({ search: "", pathname: "/settings", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(nav.search),
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
}));
vi.mock("@/components/search-query", () => ({ useSearchQuery: () => ({ searchQuery: "" }) }));

import SettingsPage from "@/app/settings/page";
import { ProviderTabList, nextProviderTabId } from "@/components/provider-tab-list";
import { PROVIDER_TABS, providerTabHref, resolveProviderTab } from "@/components/provider-tabs";
import { ProvidersSection } from "@/components/settings/providers-section";
import { createDashboard } from "@/lib/dashboard";
import { renderWithDashboard } from "./support/render";

const profiles: ProfileInfo[] = [{ name: "alpha", active: false }, { name: "beta", active: true }];
const dashboard = () => createDashboard({ initial: { modalProfile: { selected: "all", profiles, loaded: true } } });
const render = (search: string) => {
  nav.pathname = "/settings";
  nav.search = search.startsWith("section=") ? search : `section=providers&${search}`;
  return renderWithDashboard(createElement(SettingsPage), dashboard());
};

const HEADINGS = { codex: "Codex Sign-ins", claude: "Claude Sign-ins", antigravity: "Antigravity Sign-ins", opencode: "OpenCode", host: "Factory Host Sign-ins" } as const;

beforeEach(() => nav.replace.mockClear());

describe("Providers tab registry", () => {
  it("lists Codex, Claude, Antigravity, OpenCode, and Factory Host with Codex as the default", () => {
    expect(PROVIDER_TABS.map((tab) => [tab.id, tab.label, tab.hostWide])).toEqual([
      ["codex", "Codex", false],
      ["claude", "Claude", false],
      ["antigravity", "Antigravity", true],
      ["opencode", "OpenCode", true],
      ["host", "Factory Host", true],
    ]);
  });

  it("selects by the provider query and falls back to Codex for a missing or unknown value", () => {
    for (const id of ["codex", "claude", "antigravity", "opencode", "host"]) expect(resolveProviderTab(id).id).toBe(id);
    for (const value of [null, undefined, "", "unknown", "CODEX", "OpenCode"]) expect(resolveProviderTab(value).id).toBe("codex");
    expect(providerTabHref("claude")).toBe("/settings?section=providers&provider=claude");
    expect(providerTabHref("opencode")).toBe("/settings?section=providers&provider=opencode");
  });
});

describe("Providers under Factory Settings", () => {
  it("shows the Providers section heading and an accessible tablist with the selected tab", () => {
    const html = render("provider=claude");
    expect(html).toContain('id="settings-providers"');
    expect(html).toContain(">Providers</h2>");
    expect(html).toContain('role="tablist"');
    expect(html).toContain('role="tabpanel"');
    expect(html.match(/role="tab"/g)).toHaveLength(5);
    expect(html).toMatch(/id="provider-tab-claude"[^>]*aria-selected="true"/);
    expect(html).toMatch(/id="provider-tab-codex"[^>]*aria-selected="false"/);
    expect(html).toMatch(/id="provider-tab-antigravity"[^>]*aria-selected="false"/);
    expect(html).toMatch(/id="provider-tab-opencode"[^>]*aria-selected="false"/);
    expect(html).toMatch(/id="provider-tab-host"[^>]*aria-selected="false"/);
    expect(html).toContain('aria-labelledby="provider-tab-claude"');
    expect(html).toMatch(/id="provider-tab-claude"[^>]*tabindex="0"/);
    expect(html).toMatch(/id="provider-tab-codex"[^>]*tabindex="-1"/);
  });

  it.each(Object.entries(HEADINGS))("mounts only the %s tab when ?provider selects it", (id, heading) => {
    const html = render(`provider=${id}`);
    expect(html).toContain(`>${heading}</h2>`);
    for (const [other, otherHeading] of Object.entries(HEADINGS)) {
      if (other !== id) expect(html).not.toContain(otherHeading + "</h2>");
    }
  });

  it.each(["", "provider=nope", "other=1"])("falls back to the Codex tab for %j", (search) => {
    const html = render(search);
    expect(html).toContain(">Codex Sign-ins</h2>");
    expect(html).toMatch(/id="provider-tab-codex"[^>]*aria-selected="true"/);
    expect(html).not.toContain("Claude Sign-ins</h2>");
    expect(html).not.toContain("Antigravity Sign-ins</h2>");
    expect(html).not.toContain("OpenCode</h2>");
  });

  it("keeps today's Codex and Claude behavior: inline Modal Profile selector, destination, A/B/C cards, Refresh", () => {
    const codex = render("provider=codex");
    expect(codex).toContain('id="codex-modal-profile"');
    expect(codex).toContain("Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher.");
    expect(codex).toContain("Refresh");
    expect(render("provider=claude")).toContain('id="claude-modal-profile"');
  });

  it("keeps the host-wide Antigravity tab free of Modal Profile controls", () => {
    const html = render("provider=antigravity");
    expect(html).toContain("Add sign-in");
    expect(html).not.toContain("modal-profile");
  });

  it("keeps the host-wide OpenCode tab free of Modal Profile controls", () => {
    const html = render("provider=opencode");
    expect(html).toMatch(/id="provider-tab-opencode"[^>]*aria-selected="true"/);
    expect(html).toContain("Manage OpenCode credentials");
    expect(html).toContain('href="/settings?section=connections#settings-opencode"');
    expect(html).not.toContain("modal-profile");
  });
});

/** The component functions use no React hooks of their own, so their element trees can be read without a DOM. */
type Element = ReactElement<Record<string, unknown>>;
function findAll(node: unknown, match: (element: Element) => boolean): Element[] {
  if (Array.isArray(node)) return node.flatMap((child) => findAll(child, match));
  if (!isValidElement<Record<string, unknown>>(node)) return [];
  return [...(match(node) ? [node] : []), ...findAll(node.props.children, match)];
}

describe("Providers tab switching", () => {
  it("replaces the Settings URL without scrolling or a history entry, and ignores the already selected tab", () => {
    nav.search = "section=providers&provider=codex";
    const list = findAll(ProvidersSection(), (element) => element.type === ProviderTabList)[0];
    const onSelect = list.props.onSelect as (id: string) => void;
    onSelect("codex");
    expect(nav.replace).not.toHaveBeenCalled();
    onSelect("opencode");
    expect(nav.replace).toHaveBeenCalledExactlyOnceWith("/settings?section=providers&provider=opencode", { scroll: false });
  });

  it("selects a tab on click and moves with arrow, Home, and End keys wrapping at both ends", () => {
    const onSelect = vi.fn();
    const list = ProviderTabList({ activeId: "codex", onSelect });
    const tabs = findAll(list, (element) => element.props.role === "tab");
    expect(tabs.map((tab) => tab.props.id)).toEqual(["provider-tab-codex", "provider-tab-claude", "provider-tab-antigravity", "provider-tab-opencode", "provider-tab-host"]);
    (tabs[1].props.onClick as () => void)();
    expect(onSelect).toHaveBeenLastCalledWith("claude");

    expect(nextProviderTabId("codex", "ArrowRight")).toBe("claude");
    expect(nextProviderTabId("antigravity", "ArrowRight")).toBe("opencode");
    expect(nextProviderTabId("opencode", "ArrowRight")).toBe("host");
    expect(nextProviderTabId("host", "ArrowRight")).toBe("codex");
    expect(nextProviderTabId("codex", "ArrowLeft")).toBe("host");
    expect(nextProviderTabId("claude", "Home")).toBe("codex");
    expect(nextProviderTabId("claude", "End")).toBe("host");
    expect(nextProviderTabId("claude", "Enter")).toBeNull();

    const focus = vi.fn();
    const preventDefault = vi.fn();
    const onKeyDown = (list as Element).props.onKeyDown as (event: unknown) => void;
    onKeyDown({ key: "ArrowRight", preventDefault, currentTarget: { querySelector: () => ({ focus }) } });
    expect(onSelect).toHaveBeenLastCalledWith("claude");
    expect(preventDefault).toHaveBeenCalled();
    expect(focus).toHaveBeenCalled();
    onSelect.mockClear();
    onKeyDown({ key: "a", preventDefault: vi.fn(), currentTarget: {} });
    expect(onSelect).not.toHaveBeenCalled();
  });
});
