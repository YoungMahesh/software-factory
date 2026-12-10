import type { WritingModelOption } from "@dashboard/types";
import type { StartRunInput, TestRun, TestingComponent, TestingComponentsResponse, TestingRunsResponse } from "./types";

/** A failed call. `status` is 0 when the request never got a response; `detail` is the backend's `detail` value. */
export class TestingApiError extends Error {
  constructor(message: string, readonly status: number, readonly detail: unknown) {
    super(message);
    this.name = "TestingApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { cache: "no-store", ...init });
  } catch (error) {
    throw new TestingApiError(error instanceof Error ? error.message : "The request did not reach the dashboard.", 0, null);
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = body?.detail ?? null;
    throw new TestingApiError(typeof detail === "string" ? detail : `Request failed with ${response.status}.`, response.status, detail);
  }
  return response.json() as Promise<T>;
}
export async function getComponents(): Promise<TestingComponent[]> { return (await request<TestingComponentsResponse>("/api/testing/components")).components; }
export async function getWritingModelOptions(): Promise<WritingModelOption[]> {
  return (await request<{ options: WritingModelOption[] }>("/api/settings")).options ?? [];
}
export async function getRuns(limit = 50): Promise<TestRun[]> { return (await request<TestingRunsResponse>(`/api/testing/runs?limit=${limit}`)).runs; }
export function getRun(id: string): Promise<TestRun> { return request(`/api/testing/runs/${encodeURIComponent(id)}`); }
export function createRun(input: StartRunInput): Promise<TestRun> { return request("/api/testing/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) }); }
export function cancelRun(id: string): Promise<TestRun> { return request(`/api/testing/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" }); }
export async function deleteRun(id: string): Promise<void> { await request(`/api/testing/runs/${encodeURIComponent(id)}`, { method: "DELETE" }); }
