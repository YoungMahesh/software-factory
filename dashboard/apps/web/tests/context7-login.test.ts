import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Context7Connect } from "@/components/settings/context7-connect";
import {
  cancelContext7Login,
  loadContext7Login,
  pollContext7Login,
  startContext7Login,
} from "@/lib/context7-login";
import { createDashboard } from "@/lib/dashboard";
import { renderWithDashboard } from "./support/render";

const pending = {
  user_code: "ABCD-EFGH",
  verification_uri: "https://context7.com/oauth/device",
  verification_uri_complete: null,
  expires_at: "2026-12-08T12:00:00Z",
  interval: 5,
};

describe("Context7 Connect requests", () => {
  const fetchMock = vi.fn();
  const reply = (body: unknown, status = 200) => fetchMock.mockResolvedValueOnce(Response.json(body, { status }));
  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  it("starts, polls, and cancels through the device-flow routes", async () => {
    vi.stubGlobal("fetch", fetchMock);
    reply({ pending });
    expect((await startContext7Login()).pending?.user_code).toBe("ABCD-EFGH");
    expect(fetchMock).toHaveBeenLastCalledWith("/api/context7-login", { cache: "no-store", method: "POST" });

    reply({ pending });
    await pollContext7Login();
    expect(fetchMock).toHaveBeenLastCalledWith("/api/context7-login/poll", { cache: "no-store", method: "POST" });

    reply({ pending: null });
    await cancelContext7Login();
    expect(fetchMock).toHaveBeenLastCalledWith("/api/context7-login", { cache: "no-store", method: "DELETE" });
  });

  it("loads with GET and rejects a malformed view", async () => {
    vi.stubGlobal("fetch", fetchMock);
    reply({ pending });
    expect((await loadContext7Login()).pending?.user_code).toBe("ABCD-EFGH");
    expect(fetchMock).toHaveBeenLastCalledWith("/api/context7-login", { cache: "no-store", signal: undefined });

    reply({ pending: { user_code: "x" } });
    await expect(loadContext7Login()).rejects.toThrow();
  });

  it("throws the server detail for a refused start", async () => {
    vi.stubGlobal("fetch", fetchMock);
    reply({ detail: "Context7 is temporarily unavailable. Try again." }, 503);
    await expect(startContext7Login()).rejects.toThrow("Context7 is temporarily unavailable. Try again.");
  });
});

describe("Context7 Connect control", () => {
  it("offers the Connect button before any request", () => {
    const html = renderWithDashboard(createElement(Context7Connect), createDashboard({}));
    expect(html).toContain("Connect Context7");
    expect(html).not.toContain("Waiting for approval");
  });
});
