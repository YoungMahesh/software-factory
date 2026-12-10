import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import {testingWorkerPlan} from "./testing.mjs";

const login = {username: "operator", password: "synthetic-password"};
const dataDir = path.join("/var/tmp", "local-factory-data");
const allTools = {commandOnPath: () => true, fileExists: () => true, dockerReachable: () => true};

test("a Local Factory starts the Testing Worker only when its tools are present", () => {
  const plan = testingWorkerPlan({env: {PATH: "/usr/bin", CHROME_PATH: "/usr/bin/chromium-test"}, dataDir, backendUrl: "http://127.0.0.1:8000", login, probe: {...allTools, commandOnPath: (command) => command === "ffmpeg", fileExists: () => false}});
  assert.equal(plan.ok, false);
  assert.match(plan.reason, /Chromium/);
  assert.doesNotMatch(plan.reason, /ffmpeg/);
});

test("missing Docker disables Testing with a reason and no worker environment", () => {
  const plan = testingWorkerPlan({env: {PATH: "/usr/bin"}, dataDir, backendUrl: "http://127.0.0.1:8000", login, probe: {...allTools, dockerReachable: () => false}});
  assert.deepEqual(plan, {ok: false, reason: "missing a reachable Docker daemon"});
});

test("the worker receives its own state and report directories and no unrelated shell secrets", () => {
  const plan = testingWorkerPlan({
    env: {PATH: "/usr/bin", HOME: "/home/op", CHROME_PATH: "/usr/bin/chromium", GH_TOKEN: "synthetic-gh", OPENCODE_GO_API_KEY: "synthetic-key", SOME_OTHER_SECRET: "must-not-pass"},
    dataDir,
    backendUrl: "http://127.0.0.1:8000",
    login,
    probe: allTools,
    workerId: "test-worker",
  });
  assert.equal(plan.ok, true);
  assert.equal(plan.env.FACTORY_TESTING_STATE_DIR, path.join(dataDir, "testing-state"));
  assert.equal(plan.env.FACTORY_TESTING_REPORTS_DIR, path.join(dataDir, "testing-reports"));
  assert.equal(plan.env.FACTORY_TESTING_BACKEND_URL, "http://127.0.0.1:8000");
  assert.equal(plan.env.GH_TOKEN, "synthetic-gh");
  assert.equal(plan.env.OPENCODE_GO_API_KEY, "synthetic-key");
  assert.equal(plan.env.SOME_OTHER_SECRET, undefined);
  assert.equal(plan.env.FACTORY_TESTING_WORKER_ID, "test-worker");
});
