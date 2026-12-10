import { describe, expect, it } from "vitest";
import { canStartComponent, durationForRun, formatDuration, isActiveStatus, outcomeLabel, pollDelayFor, prerequisiteAction, resolveStartRequestId, stageRows } from "@/lib/dashboard/testing/view-model";
import type { TestingComponent } from "@/lib/dashboard/testing/types";

const component = (can_start: boolean, status: "ready" | "missing" | "unknown" = "ready"): TestingComponent => ({ id: "automations", name: "Automations", suites: [], can_start, prerequisites: [{ key: "worker", status, detail: "worker status" }] });
describe("testing view model", () => {
  it.each(([
    ["passed", "Passed"], ["failed", "Failed (behaviour)"], ["error", "Error (infrastructure)"], ["cancelled", "Cancelled"],
    ["timed_out", "Timed out"], ["interrupted", "Interrupted"], ["running", "Running"], ["queued", "Queued"],
  ] as const).flatMap(([status, expected]) => [[], ["behavior"], ["infrastructure"]].map((kinds) => [status, kinds, status === "failed" && kinds.includes("infrastructure") ? "Error (infrastructure)" : expected] as const)))("labels %s with failure kinds %j", (status, kinds, label) => expect(outcomeLabel(status, [...kinds])).toBe(label));
  it("starts only when can_start and every prerequisite is ready", () => { expect(canStartComponent(component(true))).toBe(true); expect(canStartComponent(component(false))).toBe(false); expect(canStartComponent(component(true, "missing"))).toBe(false); expect(canStartComponent(component(true, "unknown"))).toBe(false); });
  it("returns backend prerequisite action in its normalized view shape", () => { const action = { label: "Configure", href: "/settings" }; expect(prerequisiteAction({ key: "repo", status: "missing", detail: "missing", action })).toMatchObject(action); });
  it("orders stage rows as supplied and appends an unlisted current stage", () => { const run = { stage: "deploy", stages: [{ id: "setup", label: "Setup", status: "passed" as const }] }; expect(stageRows(run).map((stage) => stage.id)).toEqual(["setup", "deploy"]); expect(stageRows({ ...run, stage: "setup" })).toHaveLength(1); });
  it("detects active statuses", () => { expect(isActiveStatus("queued")).toBe(true); expect(isActiveStatus("running")).toBe(true); expect(isActiveStatus("passed")).toBe(false); });
  it("polls active runs every three seconds and stops for terminal runs", () => { expect(pollDelayFor({ status: "running" })).toBe(3000); expect(pollDelayFor({ status: "queued" })).toBe(3000); expect(pollDelayFor({ status: "passed" })).toBeNull(); });
  it("reuses a request id until the intent settles", () => { let calls = 0; const create = () => `request-${++calls}`; const first = resolveStartRequestId(null, false, create); expect(resolveStartRequestId(first, false, create)).toBe(first); expect(resolveStartRequestId(first, true, create)).toBe("request-2"); expect(calls).toBe(2); });
  it("formats duration at seconds and minute boundaries", () => { expect(formatDuration(59999)).toBe("59s"); expect(formatDuration(60000)).toBe("1m 0s"); expect(formatDuration(null)).toBe("—"); });
  it("uses report duration or elapsed timestamps for each run", () => { expect(durationForRun({ status: "passed", created_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:01:00Z", report: { duration_ms: 5000 } })).toBe("5s"); expect(durationForRun({ status: "running", created_at: "2026-01-01T00:00:00Z", started_at: "2026-01-01T00:00:10Z", report: null }, Date.parse("2026-01-01T00:00:15Z"))).toBe("5s"); });
});
