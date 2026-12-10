import { afterEach, describe, expect, it, vi } from "vitest";
import { createRun, TestingApiError } from "@/lib/dashboard/testing/api";

afterEach(() => vi.unstubAllGlobals());
const response = (status: number, body: unknown) => ({ ok: status >= 200 && status < 300, status, statusText: "Response", json: async () => body });
describe("testing API createRun", () => {
  it("creates a run with the contract body", async () => { const fetchMock = vi.fn().mockResolvedValue(response(201, { id: "trun_1" })); vi.stubGlobal("fetch", fetchMock); await expect(createRun({ component: "automations", suite: "live-issues", client_request_id: "req-1" })).resolves.toEqual({ id: "trun_1" }); expect(fetchMock).toHaveBeenCalledWith("/api/testing/runs", expect.objectContaining({ method: "POST", body: JSON.stringify({ component: "automations", suite: "live-issues", client_request_id: "req-1" }) })); });
  it.each([409, 412, 401])("preserves %s response status and body", async (status) => { vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response(status, { detail: "blocked" }))); await expect(createRun({ component: "automations", suite: "live-issues", client_request_id: "req-1" })).rejects.toMatchObject<Partial<TestingApiError>>({ status, body: { detail: "blocked" }, message: "blocked" }); });
});
