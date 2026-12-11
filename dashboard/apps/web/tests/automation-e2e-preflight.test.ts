// Execution preflight and the report's time split (ADR 0187). Preflight is checked against real files on a temporary
// checkout; the Docker probe is replaced so no container runtime is needed.
import {describe, expect, it} from "vitest";
import {chmod, mkdir, mkdtemp, rm, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {commandOnPath, preflightProblems} from "../scripts/automation-e2e/preflight.mjs";
import {reportTimings, stageMilliseconds} from "../scripts/automation-e2e/timings.mjs";

async function withCheckout<T>(callback: (root: string, bin: string) => Promise<T>): Promise<T> {
  const root = await mkdtemp(path.join(os.tmpdir(), "e2e-preflight-"));
  try {
    const bin = path.join(root, "bin");
    await mkdir(bin);
    return await callback(root, bin);
  } finally {
    await rm(root, {recursive: true, force: true});
  }
}

async function executable(file: string) {
  await mkdir(path.dirname(file), {recursive: true});
  await writeFile(file, "#!/bin/sh\nexit 0\n");
  await chmod(file, 0o755);
}

async function readyCheckout(root: string, bin: string) {
  await executable(path.join(root, ".venv", "bin", "python"));
  await mkdir(path.join(root, "dashboard", "apps", "web", "node_modules", "next"), {recursive: true});
  await executable(path.join(bin, "ffmpeg"));
  await executable(path.join(bin, "chromium"));
  return {PATH: bin, GH_TOKEN: "synthetic-token", OPENCODE_GO_API_KEY: "synthetic-key"};
}

describe("execution preflight of a Test Run", () => {
  it("reports every missing prerequisite at once and never starts the Docker probe", async () => {
    await withCheckout(async (root) => {
      let probed = false;
      const problems = preflightProblems({
        repoRoot: root,
        env: {PATH: ""},
        options: {browser: "chromium", ffmpeg: "ffmpeg"},
        dockerImageReady: () => {
          probed = true;
          return true;
        },
      });
      expect(problems).toHaveLength(6);
      expect(problems[0]).toMatch(/GH_TOKEN or GITHUB_TOKEN/);
      expect(problems.join(" ")).toMatch(/OpenCode Go sign-in/);
      expect(problems.join(" ")).toMatch(/Python environment is missing/);
      expect(problems.join(" ")).toMatch(/Dashboard dependencies are missing/);
      expect(problems.join(" ")).toMatch(/ffmpeg/);
      expect(problems.join(" ")).toMatch(/Chromium executable/);
      expect(probed).toBe(false);
    });
  });

  it("names a Docker image that is not available once everything else is present", async () => {
    await withCheckout(async (root, bin) => {
      const env = await readyCheckout(root, bin);
      const missing = preflightProblems({repoRoot: root, env, options: {browser: "chromium"}, dockerImageReady: () => false});
      expect(missing).toEqual([expect.stringMatching(/^Docker image factory-automation-runtime:local is not available/)]);
      expect(preflightProblems({repoRoot: root, env, options: {browser: "chromium"}, dockerImageReady: () => true})).toEqual([]);
    });
  });

  it("uses the configured base image name when probing Docker", async () => {
    await withCheckout(async (root, bin) => {
      const env = {...(await readyCheckout(root, bin)), FACTORY_AUTOMATION_BASE_IMAGE: "custom-runtime:test"};
      const probed: string[] = [];
      preflightProblems({repoRoot: root, env, options: {browser: "chromium"}, dockerImageReady: (image: string) => (probed.push(image), true)});
      expect(probed).toEqual(["custom-runtime:test"]);
    });
  });
});

describe("commandOnPath", () => {
  it("finds an executable on PATH and ignores a file that is not executable", async () => {
    await withCheckout(async (_root, bin) => {
      await executable(path.join(bin, "ffmpeg"));
      await writeFile(path.join(bin, "plain"), "not a program");
      expect(commandOnPath("ffmpeg", {PATH: bin})).toBe(true);
      expect(commandOnPath("plain", {PATH: bin})).toBe(false);
      expect(commandOnPath("absent", {PATH: bin})).toBe(false);
    });
  });

  it("checks a path with a separator directly", async () => {
    await withCheckout(async (_root, bin) => {
      const browser = path.join(bin, "chrome");
      expect(commandOnPath(browser, {PATH: ""})).toBe(false);
      await executable(browser);
      expect(commandOnPath(browser, {PATH: ""})).toBe(true);
    });
  });
});

describe("the report's time split", () => {
  const stage = (id: string, started: string | null, finished: string | null) => ({id, started_at: started, finished_at: finished});

  it("reports preflight, setup, execution and cleanup apart", () => {
    const stages = [
      stage("prepare-fixture", "2026-12-11T10:00:00.000Z", "2026-12-11T10:00:30.000Z"),
      stage("local-factory-ready", "2026-12-11T10:00:30.000Z", "2026-12-11T10:01:00.000Z"),
      stage("browser-journey", "2026-12-11T10:01:00.000Z", "2026-12-11T10:05:00.000Z"),
      stage("reload-evidence", "2026-12-11T10:05:00.000Z", "2026-12-11T10:05:10.000Z"),
      stage("cleanup", "2026-12-11T10:05:10.000Z", "2026-12-11T10:05:15.000Z"),
    ];
    expect(reportTimings({stages, preflightMs: 1234.4, totalMs: 320_000})).toEqual({
      preflight_ms: 1234,
      setup_ms: 60_000,
      execution_ms: 250_000,
      cleanup_ms: 5_000,
      total_ms: 320_000,
    });
  });

  it("counts a stage that never finished as zero, and never a negative duration", () => {
    expect(stageMilliseconds(stage("browser-journey", "2026-12-11T10:00:00.000Z", null))).toBe(0);
    expect(stageMilliseconds(stage("cleanup", "2026-12-11T10:00:10.000Z", "2026-12-11T10:00:00.000Z"))).toBe(0);
    expect(reportTimings({stages: [], preflightMs: 0, totalMs: 0})).toEqual({preflight_ms: 0, setup_ms: 0, execution_ms: 0, cleanup_ms: 0, total_ms: 0});
  });
});
