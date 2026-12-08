import { createElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProfileInfo } from "@dashboard/types";

// Characterization (ADR 0149, decision 5): pins the rendered Providers route for every tab so the
// configuration-driven sign-in page and table-driven tabs must produce byte-identical markup.
const nav = vi.hoisted(() => ({ search: "" }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/providers",
  useSearchParams: () => new URLSearchParams(nav.search),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));
vi.mock("@/components/search-query", () => ({ useSearchQuery: () => ({ searchQuery: "" }) }));

import ProvidersRoute from "@/app/providers/page";
import { createDashboard } from "@/lib/dashboard";
import { renderWithDashboard } from "./support/render";

const profiles: ProfileInfo[] = [{ name: "alpha", active: false }, { name: "beta", active: true }];
const render = (search: string) => {
  nav.search = search;
  const dashboard = createDashboard({ initial: { modalProfile: { selected: "all", profiles, loaded: true } } });
  return renderWithDashboard(createElement(ProvidersRoute), dashboard);
};

beforeEach(() => {
  nav.search = "";
});

describe("Providers route markup before the provider registry refactor", () => {
  it.each(["codex", "claude", "antigravity", "opencode", "host"])("renders the %s tab", (id) => {
    expect(render(`provider=${id}`)).toMatchSnapshot();
  });

  it("sends OpenCode credentials to Settings -> Connections", () => {
    const html = render("provider=opencode");
    expect(html).toContain("Manage OpenCode credentials");
    expect(html).toContain('href="/settings?section=connections#settings-opencode"');
  });
});
