import { afterEach, describe, expect, it, vi } from "vitest";
import { createToolsReport } from "@/lib/dashboard/tools-report";

const stubFetch = (handler: () => Response | Promise<Response>) => {
  const fetchMock = vi.fn(async () => handler());
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
};

afterEach(() => vi.unstubAllGlobals());

describe("the Local Factory tool report", () => {
  it("adopts the saved report and becomes ready", async () => {
    const fetchMock = stubFetch(() =>
      Response.json({
        available: true,
        generated_at: "2026-12-01T10:00:00Z",
        tools: [{ name: "opencode", tier: "detected", status: "missing", detail: "not installed", hint: "Install it." }],
      }),
    );
    const report = createToolsReport();
    expect(report.snapshot().status).toBe("idle");
    await report.load();
    expect(fetchMock).toHaveBeenCalledWith("/api/host-config/tools", { cache: "no-store" });
    expect(report.snapshot()).toMatchObject({ status: "ready", available: true });
    expect(report.snapshot().tools.map((tool) => tool.name)).toEqual(["opencode"]);
  });

  it("is ready but unavailable on a Factory Host, which has no report", async () => {
    stubFetch(() => Response.json({ available: false, generated_at: null, tools: [] }));
    const report = createToolsReport();
    await report.load();
    expect(report.snapshot()).toMatchObject({ status: "ready", available: false, tools: [] });
  });

  it.each([
    ["an error status", () => new Response("no", { status: 503 })],
    ["a malformed body", () => Response.json({ available: "yes" })],
  ])("marks itself unavailable, without throwing, on %s", async (_name, respond) => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    stubFetch(respond);
    const report = createToolsReport();
    await expect(report.load()).resolves.toBeUndefined();
    expect(report.snapshot().status).toBe("unavailable");
  });
});
