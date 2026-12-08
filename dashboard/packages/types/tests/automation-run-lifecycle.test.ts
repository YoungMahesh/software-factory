import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  ACTIVE_RUN_STATUSES,
  CANCELLABLE_RUN_STATUSES,
  POLLING_RUN_STATUSES,
  RESUMABLE_RUN_STATUSES,
  RUN_DETAILS_CANCELLABLE_STATUSES,
  RUN_LIFECYCLE,
  TERMINAL_RUN_STATUSES,
  WORKER_SLOT_RUN_STATUSES,
} from "../src/index";

const ACTIVE = [
  "queued", "preparing", "running", "checking", "publishing", "awaiting_input", "cancel_requested",
];
const TERMINAL = [
  "completed", "no_change", "needs_decision", "quota_blocked", "failed", "timed_out", "cancelled",
  "interrupted", "missed", "skipped", "needs_verification", "partial",
];
const RESUMABLE = ["partial", "quota_blocked", "interrupted", "failed", "timed_out", "needs_verification"];
const WORKER_SLOT = ["preparing", "running", "checking", "publishing", "cancel_requested"];

const sorted = (values: readonly string[]) => [...values].sort();

describe("Automation Run lifecycle projection", () => {
  it("declares every Automation Run status exactly once", () => {
    const statuses = RUN_LIFECYCLE.map((row) => row.status);
    expect(statuses).toHaveLength(new Set(statuses).size);
    expect(sorted(statuses)).toEqual(sorted([...ACTIVE, ...TERMINAL]));
    expect(RUN_LIFECYCLE.every((row) => row.active !== row.terminal)).toBe(true);
    expect(RUN_LIFECYCLE.every((row) => !row.worker_slot || row.active)).toBe(true);
    expect(RUN_LIFECYCLE.every((row) => !row.resumable || row.terminal)).toBe(true);
  });

  it("derives every dashboard status list from the one projection", () => {
    expect(sorted(ACTIVE_RUN_STATUSES)).toEqual(sorted(ACTIVE));
    expect(sorted(TERMINAL_RUN_STATUSES)).toEqual(sorted(TERMINAL));
    expect(sorted(RESUMABLE_RUN_STATUSES)).toEqual(sorted(RESUMABLE));
    expect(sorted(WORKER_SLOT_RUN_STATUSES)).toEqual(sorted(WORKER_SLOT));
    expect(sorted(CANCELLABLE_RUN_STATUSES)).toEqual(
      sorted(["queued", "preparing", "running", "checking", "publishing"]),
    );
    expect(sorted(RUN_DETAILS_CANCELLABLE_STATUSES)).toEqual(
      sorted(["queued", "preparing", "running", "checking", "publishing", "awaiting_input"]),
    );
    expect(sorted(POLLING_RUN_STATUSES)).toEqual(
      sorted(["queued", "preparing", "running", "checking", "publishing", "cancel_requested"]),
    );
  });

  it("parses the checked-in JSON fixture into the same rows the Python table renders", () => {
    const raw = JSON.parse(
      readFileSync(new URL("../src/automation-run-lifecycle.json", import.meta.url), "utf8"),
    ) as unknown[];
    expect(raw).toEqual(RUN_LIFECYCLE);
  });
});
