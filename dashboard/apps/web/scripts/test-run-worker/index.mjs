#!/usr/bin/env node
// Testing Worker: claims one queued Test Run at a time from the Factory Backend and runs it (ADR 0183).
import {fileURLToPath} from "node:url";
import {workerApi} from "./api.mjs";
import {LEASE_SECONDS, suiteEnvironment, workerConfig} from "./config.mjs";
import {executeRun} from "./execute.mjs";

const repoRoot = fileURLToPath(new URL("../../../../../", import.meta.url)).replace(/\/$/, "");
const say = (message) => process.stdout.write(`[testing-worker ${new Date().toISOString().slice(11, 19)}] ${message}\n`);

function sleep(milliseconds, signal) {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, milliseconds);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      resolve();
    }, {once: true});
  });
}

export async function runWorker({env = process.env, shutdown = new AbortController()} = {}) {
  const config = workerConfig(env, {repoRoot});
  const api = workerApi({baseUrl: config.backendUrl, username: config.username, password: config.password});
  const suiteEnv = suiteEnvironment(env);
  say(`Polling ${config.backendUrl} as ${config.workerId}`);
  let consecutiveFailures = 0;
  while (!shutdown.signal.aborted) {
    let run;
    try {
      run = await api.claim({workerId: config.workerId, leaseSeconds: LEASE_SECONDS, runnerImage: config.runnerImage});
      consecutiveFailures = 0;
    } catch (error) {
      consecutiveFailures += 1;
      say(`claim failed: ${error.message}`);
      await sleep(Math.min(60_000, 2_000 * 2 ** Math.min(consecutiveFailures, 5)), shutdown.signal);
      continue;
    }
    if (!run) {
      await sleep(config.pollSeconds * 1000, shutdown.signal);
      continue;
    }
    say(`Claimed ${run.id} (${run.component}/${run.suite})`);
    const result = await executeRun({run, config, api, env: suiteEnv, repoRoot, shutdownSignal: shutdown.signal, log: say});
    say(`${run.id}: ${result.outcome}${result.finished ? "" : " (lease lost; not reported)"}`);
    if (!result.unwound) {
      say("Suite work did not stop; exiting so the service restarts with clean state");
      return 3;
    }
  }
  say("Stopped");
  return 0;
}

const isEntry = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1];
if (isEntry) {
  const shutdown = new AbortController();
  for (const signal of ["SIGINT", "SIGTERM"]) {
    process.on(signal, () => {
      say(`${signal} received; the current run will be cancelled`);
      shutdown.abort();
    });
  }
  runWorker({shutdown}).then(
    (code) => { process.exitCode = code; },
    (error) => {
      process.stderr.write(`Testing Worker failed to start: ${error.message}\n`);
      process.exitCode = 1;
    },
  );
}
