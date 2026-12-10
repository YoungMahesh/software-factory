import { afterEach, describe, expect, it, vi } from "vitest";
import { createRun, getWritingModelOptions, TestingApiError } from "@/lib/dashboard/testing/api";
import { activeRunFromError, missingPrerequisitesFromError, requestSettled } from "@/lib/dashboard/testing/view-model";

afterEach(() => vi.unstubAllGlobals());

const response = (status: number, body: unknown) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: "Response",
  json: async () => body,
});
const input = {
  component: "automations", suite: "live-issues", client_request_id: "request-1",
  selection: { provider: "opencode", model: "opencode-go/deepseek-v4.1-flash", thought_level: "max" },
};

describe("testing API createRun", () => {
  it("posts the contract body and returns the created run", async () => {
    const fetchMock = vi.fn().mockResolvedValue(response(201, { id: "trun_1" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(createRun(input)).resolves.toEqual({ id: "trun_1" });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/testing/runs",
      expect.objectContaining({ method: "POST", body: JSON.stringify(input) }),
    );
  });

  it("surfaces the backend detail for 401 and keeps the status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response(401, { detail: "Not authenticated" })));
    await expect(createRun(input)).rejects.toMatchObject({ status: 401, message: "Not authenticated" });
  });

  it("reads the active run from a 409 and the missing prerequisites from a 412", async () => {
    const active = { id: "trun_active", status: "queued" };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(response(409, { detail: { active_run: active } })));
    const conflict = await createRun(input).catch((error: unknown) => error);
    expect(conflict).toBeInstanceOf(TestingApiError);
    expect(activeRunFromError(conflict)).toEqual(active);
    expect(requestSettled(conflict)).toBe(true);

    const missing = [{ key: "testing_worker", status: "missing", detail: "Testing worker claimed within the last 60 seconds" }];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(response(412, { detail: { missing } })));
    const unmet = await createRun(input).catch((error: unknown) => error);
    expect(missingPrerequisitesFromError(unmet)).toEqual(missing);
  });

  it("treats a network failure as unsettled so the request id is reused", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const failure = await createRun(input).catch((error: unknown) => error);
    expect(failure).toMatchObject({ status: 0 });
    expect(requestSettled(failure)).toBe(false);
  });
});

describe("testing API writing model options", () => {
  it("reads and returns only the options list from Factory Settings", async () => {
    const options = [{ provider: "opencode", model: "opencode-go/deepseek-v4.1-flash", label: "DeepSeek", issues_ready: true }];
    const fetchMock = vi.fn().mockResolvedValue(response(200, { writing_model: "ignored", options }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(getWritingModelOptions()).resolves.toEqual(options);
    expect(fetchMock).toHaveBeenCalledWith("/api/settings", expect.objectContaining({ cache: "no-store" }));
  });
});
