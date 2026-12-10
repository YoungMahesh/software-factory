// Runs one claimed Test Run: heartbeats its lease, runs the suite in isolated state, and reports one terminal outcome.
import path from "node:path";
import {mkdir, rm, writeFile} from "node:fs/promises";
import {parseOptions} from "../automation-e2e/config.mjs";
import {runAutomationSuite as defaultRunSuite} from "../automation-e2e/suite.mjs";
import {HEARTBEAT_SECONDS} from "./config.mjs";
import {listArtifacts, runDirectory} from "./artifacts.mjs";

const stageLabel = (id) => id.replaceAll("-", " ");

/** Suite options for one run: isolated state under stateRoot, the durable report directory, and no state retention. */
export function suiteOptions({config, run, env}) {
  const stateDir = path.join(config.stateRoot, run.id);
  const options = parseOptions(
    ["--data-dir", path.join(stateDir, "data"), "--report-dir", runDirectory(config.reportsRoot, run.id), "--timeout-minutes", String(config.timeoutMinutes)],
    env,
  );
  // The operator's chosen model and thought level (backend shape) become the suite's selection.
  const selection = run.selection ? {model: run.selection.model, thoughtLevel: run.selection.thought_level} : undefined;
  return {...options, ...(selection ? {selection} : {}), ffmpeg: env.FFMPEG_PATH || "ffmpeg", keepData: false, keepArtifacts: false, retainStateOnFailure: false};
}

/** The suite environment for one run: the allowlisted base plus the key the backend supplied for this claim only. */
export function runEnvironment({env, run}) {
  const key = run.runtime_secrets?.OPENCODE_GO_API_KEY;
  return key ? {...env, OPENCODE_GO_API_KEY: key} : {...env};
}

/**
 * @returns {Promise<{outcome: string, unwound: boolean, finished: boolean}>}
 * finished is false when the lease was lost, so this worker must not report an outcome for the run.
 */
export async function executeRun({run, config, api, env: baseEnv, repoRoot, shutdownSignal = undefined, log = () => {}, runSuite = defaultRunSuite, heartbeatSeconds = HEARTBEAT_SECONDS}) {
  const env = runEnvironment({env: baseEnv, run});
  const controller = new AbortController();
  const stages = new Map();
  let current = {stage: null, message: ""};
  let leaseLost = false;
  const onShutdown = () => controller.abort(new Error("The Testing Worker is stopping"));
  shutdownSignal?.addEventListener("abort", onShutdown, {once: true});

  const heartbeat = async () => {
    try {
      const result = await api.heartbeat(run.id, {
        workerId: config.workerId,
        stage: current.stage,
        stageMessage: current.message,
        stages: [...stages.values()],
      });
      if (result.cancel_requested && !controller.signal.aborted) {
        log(`${run.id}: cancellation requested`);
        controller.abort(new Error("Run cancelled by the operator"));
      }
    } catch (error) {
      if (error.status === 409) {
        leaseLost = true;
        log(`${run.id}: lease lost; another owner now holds this run`);
        controller.abort(new Error("The Test Run lease was lost"));
      } else {
        log(`${run.id}: heartbeat failed (${error.message}); retrying`);
      }
    }
  };
  const timer = setInterval(() => void heartbeat(), heartbeatSeconds * 1000);

  const reporter = {
    stage(id, status, message = "") {
      stages.set(id, {id, label: stageLabel(id), status, message});
      if (status === "running") current = {stage: id, message};
      else if (current.stage === id) current = {stage: id, message};
    },
    async artifact() {},
    async write() {},
  };

  let result;
  const startedAt = new Date().toISOString();
  try {
    const options = suiteOptions({config, run, env});
    result = await runSuite({repoRoot, env, options, reporter, signal: controller.signal, log});
  } catch (error) {
    // Setup failed before the suite could write its own report, so the worker writes the structured one.
    result = {
      outcome: "error",
      unwound: true,
      report: {
        outcome: "error",
        component: run.component,
        suite: run.suite,
        started_at: startedAt,
        finished_at: new Date().toISOString(),
        stages: [...stages.values()],
        failures: [{stage: current.stage || "prepare-fixture", reason: error.message, kind: "infrastructure"}],
      },
    };
    const directory = runDirectory(config.reportsRoot, run.id);
    await mkdir(directory, {recursive: true, mode: 0o700});
    await writeFile(path.join(directory, "report.json"), `${JSON.stringify(result.report, null, 2)}\n`);
  } finally {
    clearInterval(timer);
    shutdownSignal?.removeEventListener("abort", onShutdown);
  }

  const unwound = result.unwound !== false;
  if (leaseLost) {
    if (unwound) await rm(path.join(config.stateRoot, run.id), {recursive: true, force: true});
    return {outcome: result.outcome, unwound, finished: false};
  }

  const directory = runDirectory(config.reportsRoot, run.id);
  const artifacts = await listArtifacts(directory);
  let outcome = result.outcome;
  let error = null;
  if (outcome === "passed" && !artifacts.names.includes("video.mp4")) {
    outcome = "error";
    error = "The browser recording was not written, so the run cannot pass.";
  } else if (outcome !== "passed") {
    error = (result.report?.failures || []).map((item) => item.reason).join("; ") || null;
  }
  const body = {workerId: config.workerId, outcome, report: result.report, artifacts: artifacts.names, error};
  try {
    await api.finish(run.id, body);
  } catch (finishError) {
    // The backend refuses a pass whose evidence it cannot see; record that as an error rather than losing the run.
    if (finishError.status !== 422 || outcome !== "passed") throw finishError;
    await api.finish(run.id, {...body, outcome: "error", error: finishError.detail || finishError.message});
    outcome = "error";
  }

  if (unwound) await rm(path.join(config.stateRoot, run.id), {recursive: true, force: true});
  return {outcome, unwound, finished: true};
}
