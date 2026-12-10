import {createServer} from "node:http";
import type {AddressInfo} from "node:net";
import {describe, expect, it} from "vitest";
import {mkdtemp, readFile, rm} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {runAutomationSuite} from "../scripts/automation-e2e/suite.mjs";

// The live journey is never reached here: each case stops before any GitHub, model or Docker call.
async function withRoots<T>(callback: (roots: {repoRoot: string; reportDir: string; dataDir: string}) => Promise<T>): Promise<T> {
  const root = await mkdtemp(path.join(os.tmpdir(), "e2e-suite-"));
  try {
    return await callback({repoRoot: root, reportDir: path.join(root, "reports", "run"), dataDir: path.join(root, "state")});
  } finally {
    await rm(root, {recursive: true, force: true});
  }
}

function options(roots: {reportDir: string; dataDir: string}, extra: Record<string, unknown> = {}) {
  return {
    repo: "example/automation-e2e-fixture",
    issue: null,
    dataDir: roots.dataDir,
    reportDir: roots.reportDir,
    timeoutMinutes: 5,
    keepArtifacts: false,
    keepData: false,
    retainStateOnFailure: false,
    createFixture: false,
    resetFixture: false,
    browser: "chromium",
    ...extra,
  };
}

function recordingReporter() {
  const writes: Array<{outcome: string}> = [];
  return {
    writes,
    stage() {},
    async artifact() {},
    async write(report: {outcome: string}) {
      writes.push({outcome: report.outcome});
    },
  };
}

describe("automation E2E suite outcomes", () => {
  it("reports a missing live credential as an infrastructure error with a durable report", async () => {
    await withRoots(async (roots) => {
      const reporter = recordingReporter();
      const selection = {model: "opencode-go/other-model", thoughtLevel: "high"};
      const result = await runAutomationSuite({
        repoRoot: roots.repoRoot,
        env: {PATH: process.env.PATH ?? "", NODE_ENV: "test"} as NodeJS.ProcessEnv,
        options: options(roots, {selection}),
        reporter,
      });
      expect(result.outcome).toBe("error");
      expect(result.unwound).toBe(true);
      expect(result.report.failures).toEqual([
        expect.objectContaining({stage: "prepare-fixture", kind: "infrastructure", reason: expect.stringContaining("GH_TOKEN")}),
      ]);
      expect(result.report.selection).toEqual({provider: "opencode", model: selection.model, thought_level: selection.thoughtLevel});
      expect(result.report.stages.find((stage: {id: string}) => stage.id === "prepare-fixture")).toMatchObject({status: "failed"});
      expect(result.report.stages.find((stage: {id: string}) => stage.id === "browser-journey")).toMatchObject({status: "skipped"});
      expect(result.report.cleanup.status).toBe("retained");
      const onDisk = JSON.parse(await readFile(path.join(roots.reportDir, "report.json"), "utf8"));
      expect(onDisk.outcome).toBe("error");
      expect(reporter.writes.at(-1)?.outcome).toBe("error");
    });
  });

  it("returns cancelled when the signal is already aborted, and never starts services", async () => {
    await withRoots(async (roots) => {
      const controller = new AbortController();
      controller.abort(new Error("Run cancelled by the operator"));
      const result = await runAutomationSuite({
        repoRoot: roots.repoRoot,
        env: {PATH: process.env.PATH ?? "", GH_TOKEN: "synthetic", OPENCODE_GO_API_KEY: "synthetic", NODE_ENV: "test"} as NodeJS.ProcessEnv,
        options: options(roots),
        reporter: recordingReporter(),
        signal: controller.signal,
      });
      expect(result.outcome).toBe("cancelled");
      expect(result.report.stages.every((stage: {status: string}) => stage.status !== "running")).toBe(true);
      await expect(readFile(path.join(roots.dataDir, "e2e-logs", "backend.log"), "utf8")).rejects.toThrow();
    });
  });
});

describe("automation E2E dashboard warm-up", () => {
  it("waits for a slow first compile and then accepts the run's login", async () => {
    const {warmRoute} = await import("../scripts/automation-e2e/suite.mjs");
    const seen: string[] = [];
    const server = createServer((request, response) => {
      seen.push(String(request.headers.authorization));
      setTimeout(() => {
        response.statusCode = request.headers.authorization === `Basic ${Buffer.from("runner:secret").toString("base64")}` ? 200 : 401;
        response.end("ok");
      }, 1500);
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", () => resolve()));
    const {port} = server.address() as AddressInfo;
    try {
      await expect(warmRoute(`http://127.0.0.1:${port}/automations`, {username: "runner", password: "secret"}, 10_000)).resolves.toBeUndefined();
      await expect(warmRoute(`http://127.0.0.1:${port}/automations`, {username: "runner", password: "wrong"}, 10_000)).rejects.toThrow(/answered 401/);
      expect(seen[0]).toBe(`Basic ${Buffer.from("runner:secret").toString("base64")}`);
    } finally {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });
});
