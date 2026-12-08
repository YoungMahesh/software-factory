import { beforeEach, describe, expect, it, vi } from "vitest";

const redirected = vi.hoisted(() => ({ url: "" }));
vi.mock("next/navigation", () => ({
  redirect: (url: string) => {
    redirected.url = url;
    throw new Error("NEXT_REDIRECT");
  },
}));

import ProvidersRoute from "@/app/providers/page";

async function redirectFor(query: Record<string, string | string[] | undefined>) {
  redirected.url = "";
  await expect(ProvidersRoute({ searchParams: Promise.resolve(query) })).rejects.toThrow("NEXT_REDIRECT");
  return redirected.url;
}

beforeEach(() => {
  redirected.url = "";
});

describe("retired /providers route", () => {
  it("redirects a selected Provider into the Settings Providers section", async () => {
    expect(await redirectFor({ provider: "claude" })).toBe("/settings?section=providers&provider=claude");
    expect(await redirectFor({ provider: "opencode" })).toBe("/settings?section=providers&provider=opencode");
  });

  it("opens the default Provider tab when none is selected, and passes unknown values through for the tab registry to resolve", async () => {
    expect(await redirectFor({})).toBe("/settings?section=providers");
    expect(await redirectFor({ provider: "unknown" })).toBe("/settings?section=providers&provider=unknown");
    expect(await redirectFor({ provider: ["host", "claude"] })).toBe("/settings?section=providers&provider=host");
  });
});
