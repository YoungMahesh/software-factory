import { afterEach, describe, expect, it, vi } from "vitest";
import { loadFactoryVersions } from "@/lib/dashboard/factory-versions";

afterEach(() => vi.unstubAllGlobals());

describe("loadFactoryVersions", () => {
  it("reports each build identity as soon as it lands", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) =>
      url === "/api/version"
        ? Response.json({ commit: "1234567abcdef", commit_short: "1234567", ref: "main", dirty: false })
        : Response.json({ dashboard_commit: "abcdef1234567" }),
    ));
    const patches: unknown[] = [];
    await loadFactoryVersions((patch) => patches.push(patch));
    expect(patches).toContainEqual({ version: expect.objectContaining({ commit_short: "1234567" }) });
    expect(patches).toContainEqual({ dashboardCommit: "abcdef1234567" });
  });

  it("keeps one build identity when the other request fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url === "/api/version") throw new Error("offline");
      return Response.json({ dashboard_commit: "abcdef1234567" });
    }));
    const patches: unknown[] = [];
    await loadFactoryVersions((patch) => patches.push(patch));
    expect(patches).toEqual([{ dashboardCommit: "abcdef1234567" }]);
  });
});
