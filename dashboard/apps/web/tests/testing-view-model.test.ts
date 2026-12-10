import { describe, expect, it } from "vitest";
import {
  canStartSuite,
  durationForRun,
  formatDuration,
  isActiveStatus,
  outcomeLabel,
  pollDelayFor,
  prerequisiteAction,
  resolveStartRequestId,
  stageRows,
} from "@/lib/dashboard/testing/view-model";
import type { TestingPrerequisite, TestingSuite } from "@/lib/dashboard/testing/types";

const check = (status: TestingPrerequisite["status"]): TestingPrerequisite => ({ key: "testing_worker", status, detail: "worker status" });
const suite = (can_start: boolean, prerequisites: TestingPrerequisite[] = [check("ready")]): TestingSuite => ({
  id: "live-issues",
  label: "Live Issues",
  live: true,
  can_start,
  prerequisites,
});

describe("testing view model", () => {
  it.each([
    ["passed", [], "Passed"],
    ["failed", [], "Failed (behaviour)"],
    ["failed", ["behavior"], "Failed (behaviour)"],
    ["failed", ["infrastructure"], "Error (infrastructure)"],
    ["error", [], "Error (infrastructure)"],
    ["cancelled", [], "Cancelled"],
    ["timed_out", [], "Timed out"],
    ["interrupted", [], "Interrupted"],
    ["running", [], "Running"],
    ["queued", [], "Queued"],
  ] as const)("labels %s with failure kinds %j as %s", (status, kinds, label) => {
    expect(outcomeLabel(status, [...kinds])).toBe(label);
  });

  it("starts a suite only when the backend allows it and every prerequisite is ready", () => {
    expect(canStartSuite(suite(true))).toBe(true);
    expect(canStartSuite(suite(false))).toBe(false);
    expect(canStartSuite(suite(true, [check("missing")]))).toBe(false);
    expect(canStartSuite(suite(true, [check("unknown")]))).toBe(false);
  });

  it("returns the prerequisite action as the backend supplied it", () => {
    const action = { label: "Open Settings", href: "/settings" };
    expect(prerequisiteAction({ ...check("missing"), action })).toEqual(action);
    expect(prerequisiteAction({ ...check("missing"), action: null })).toBeNull();
  });

  it("orders stage rows as supplied and appends an unlisted current stage", () => {
    const run = { stage: "deploy", stages: [{ id: "setup", label: "Setup", status: "passed" as const }] };
    expect(stageRows(run).map((stage) => stage.id)).toEqual(["setup", "deploy"]);
    expect(stageRows({ ...run, stage: "setup" })).toHaveLength(1);
  });

  it("detects active statuses and polls only while a run is active", () => {
    expect(isActiveStatus("queued")).toBe(true);
    expect(isActiveStatus("running")).toBe(true);
    expect(isActiveStatus("passed")).toBe(false);
    expect(pollDelayFor({ status: "running" })).toBe(3000);
    expect(pollDelayFor({ status: "passed" })).toBeNull();
  });

  it("reuses a start request id until the intent settles", () => {
    let calls = 0;
    const create = () => `request-${++calls}`;
    const first = resolveStartRequestId(null, false, create);
    expect(resolveStartRequestId(first, false, create)).toBe(first);
    expect(resolveStartRequestId(first, true, create)).toBe("request-2");
    expect(calls).toBe(2);
  });

  it("formats durations at the seconds and minute boundaries", () => {
    expect(formatDuration(59999)).toBe("59s");
    expect(formatDuration(60000)).toBe("1m 0s");
    expect(formatDuration(null)).toBe("—");
  });

  it("uses the report duration, or elapsed timestamps for a run without one", () => {
    expect(
      durationForRun({ status: "passed", created_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:01:00Z", report: { duration_ms: 5000 } }),
    ).toBe("5s");
    expect(
      durationForRun(
        { status: "running", created_at: "2026-01-01T00:00:00Z", started_at: "2026-01-01T00:00:10Z", report: null },
        Date.parse("2026-01-01T00:00:15Z"),
      ),
    ).toBe("5s");
  });
});
