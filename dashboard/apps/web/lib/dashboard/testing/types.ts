export type TestStatus = "queued" | "running" | "passed" | "failed" | "error" | "cancelled" | "timed_out" | "interrupted";
export type PrerequisiteStatus = "ready" | "missing" | "unknown";
export interface TestingPrerequisite { key: string; status: PrerequisiteStatus; detail: string; action?: { label: string; href?: string; url?: string; guidance?: string } | null }
export interface TestingSuite { id: string; name: string; label?: string; description?: string }
export interface TestingComponent { id: string; name: string; suites: TestingSuite[]; prerequisites: TestingPrerequisite[]; can_start: boolean; reason?: string | null }
export interface TestStage { id: string; label: string; status: "pending" | "running" | "passed" | "failed" | "skipped"; started_at?: string | null; finished_at?: string | null; duration_ms?: number | null; message?: string | null }
export interface TestFailure { stage: string; reason: string; kind: "infrastructure" | "behavior" }
export interface TestReport {
  outcome?: TestStatus; component?: string; suite?: string; started_at?: string | null; finished_at?: string | null; duration_ms?: number | null;
  revision?: string | null; runtime?: { mode?: string | null; automation_base_image_id?: string | null; testing_runner_image_id?: string | null; [key: string]: unknown };
  stages?: TestStage[]; failures?: TestFailure[]; fixture?: Record<string, unknown>;
  model?: unknown; delegated_children?: unknown; delegated_child?: unknown; independent_verification?: unknown; reload?: unknown;
  recording?: { status?: string; reason?: string | null; [key: string]: unknown }; artifacts?: string[];
  cleanup?: { status?: string; [key: string]: unknown }; service_logs?: unknown;
}
export interface TestRun {
  id: string; component: string; suite: string; status: TestStatus; stage?: string | null; stage_message?: string | null;
  stages: TestStage[]; report?: TestReport | null; artifacts: string[]; error?: string | null; created_at: string;
  started_at?: string | null; finished_at?: string | null; updated_at?: string | null; revision?: number;
}
export interface TestingComponentsResponse { components: TestingComponent[] }
export interface TestingRunsResponse { runs: TestRun[] }
export interface StartRunInput { component: string; suite: string; client_request_id: string }
