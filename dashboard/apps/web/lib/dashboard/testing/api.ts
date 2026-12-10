import type { StartRunInput, TestRun, TestingComponent, TestingComponentsResponse, TestingRunsResponse } from "./types";

export class TestingApiError extends Error {
  constructor(message: string, readonly status: number, readonly body: unknown) { super(message); this.name = "TestingApiError"; }
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown; error?: string } | null;
    const detail = typeof body?.detail === "string" ? body.detail : body?.error;
    throw new TestingApiError(detail ?? `${response.status} ${response.statusText}`, response.status, body);
  }
  return response.json() as Promise<T>;
}
export async function getComponents(): Promise<TestingComponent[]> { return (await request<TestingComponentsResponse>("/api/testing/components")).components; }
export async function getRuns(limit = 50): Promise<TestRun[]> { return (await request<TestingRunsResponse>(`/api/testing/runs?limit=${limit}`)).runs; }
export function getRun(id: string): Promise<TestRun> { return request(`/api/testing/runs/${encodeURIComponent(id)}`); }
export function createRun(input: StartRunInput): Promise<TestRun> { return request("/api/testing/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) }); }
export function cancelRun(id: string): Promise<TestRun> { return request(`/api/testing/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" }); }
export async function deleteRun(id: string): Promise<void> { await request(`/api/testing/runs/${encodeURIComponent(id)}`, { method: "DELETE" }); }
