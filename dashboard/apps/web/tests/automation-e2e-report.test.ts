import {describe, expect, it} from "vitest";
import {mkdtemp, rm} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {appendEvidenceFailures, outcomeFor, runAutomationSuite} from "../scripts/automation-e2e/suite.mjs";

const ids = ["prepare-fixture", "create-issue", "start-services", "runtime-ready", "local-factory-ready", "browser-journey", "subagent-evidence", "publication-evidence", "independent-check", "reload-evidence", "cleanup"];
type Report = {outcome: string; stages: {id: string; status: string}[]; cleanup: {status: string}; failures: {kind: string; stage: string; reason: string}[]};

describe("automation E2E persistent report", () => {
  it("writes an incremental report with ordered pending stages when prerequisites fail", async () => {
    const root = await mkdtemp(path.join(os.tmpdir(), "e2e-report-"));
    const writes: Report[] = [];
    const reporter = {stage: () => {}, artifact: () => {}, write: (report: Report) => writes.push(structuredClone(report))};
    try {
      const result = await runAutomationSuite({repoRoot: root, env: {NODE_ENV: "test"}, options: {repo: "org/repo", dataDir: path.join(root, "data"), reportDir: path.join(root, "report"), timeoutMinutes: 1, keepData: false}, reporter, log: () => {}});
      expect(writes.length).toBeGreaterThan(2);
      expect(writes[0].outcome).toBe("running");
      expect(result.outcome).toBe("error");
      expect(result.report.stages.map((stage: {id: string}) => stage.id)).toEqual(ids);
      expect(result.report.stages.at(-1)?.status).toBe("passed");
      expect(result.report.cleanup.status).toBe("retained");
      expect(result.report.failures).toContainEqual(expect.objectContaining({kind: "infrastructure", stage: "prepare-fixture"}));
      expect(writes.at(-1)?.failures.length).toBeGreaterThan(0);
    } finally { await rm(root, {recursive: true, force: true}); }
  });

  it("maps an aborted preflight to cancelled", async () => {
    const root = await mkdtemp(path.join(os.tmpdir(), "e2e-report-"));
    const controller = new AbortController(); controller.abort();
    const result = await runAutomationSuite({repoRoot: root, env: {NODE_ENV: "test"}, options: {repo: "org/repo", dataDir: path.join(root, "data"), reportDir: path.join(root, "report"), timeoutMinutes: 1}, reporter: {stage() {}, artifact() {}, write() {}}, signal: controller.signal});
    expect(result.outcome).toBe("cancelled");
    expect(result.report.finished_at).toBeTruthy();
    await rm(root, {recursive: true, force: true});
  });

  it("maps evidence, timeout, and infrastructure outcomes", () => {
    expect(outcomeFor({timedOut: false, aborted: false, evidenceFailed: true})).toBe("failed");
    expect(outcomeFor({timedOut: true, aborted: false, evidenceFailed: false})).toBe("timed_out");
    expect(outcomeFor({timedOut: false, aborted: false, evidenceFailed: false})).toBe("error");
  });

  it("places behavior evidence failures in the report before it is written", () => {
    const report = {failures: [] as {stage: string; reason: string; kind: string}[]};
    appendEvidenceFailures(report, ["missing pull request evidence"], {status: "failed"});
    expect(report.failures).toEqual([
      {stage: "reload-evidence", reason: "missing pull request evidence", kind: "behavior"},
      {stage: "reload-evidence", reason: "recording was not finalized", kind: "behavior"},
    ]);
  });
});
