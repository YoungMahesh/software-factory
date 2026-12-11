// Status rules of the developer check runner (ADR 0187): missing prerequisites, skipped tests, failures and coverage.
import {test} from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  EXIT,
  runChecks,
  selectChecks,
  skipCount,
  skipReasons,
  stepEnvironment,
  UnknownSubsystemError,
  verdictFor,
} from "./runner.mjs";

const okProbe = () => ({ok: true, detail: "present"});
const missingProbe = () => ({ok: false, detail: "absent"});

function fixtureChecks() {
  return [
    {id: "tool:unit", subsystem: "tool", label: "unit", requires: ["node"], steps: [{cwd: "/repo", argv: ["unit-a"]}, {cwd: "/repo", argv: ["unit-b"]}], reportsSkips: true},
    {id: "tool:covered", subsystem: "tool", label: "covered", requires: ["node"], steps: [{cwd: "/repo", argv: ["covered"]}], coveredBy: "tool:unit"},
    {id: "docs:needs-docker", subsystem: "docs", label: "docker", requires: ["docker"], steps: [{cwd: "/repo", argv: ["docker-step"]}]},
  ];
}

function recordingExec(results = {}) {
  const calls = [];
  const exec = async ({argv}) => {
    calls.push(argv[0]);
    return results[argv[0]] ?? {status: 0, output: ""};
  };
  return {exec, calls};
}

async function run(checks, {mode = "complete", probes = {node: okProbe, docker: okProbe}, exec, log = () => {}} = {}) {
  const logDir = fs.mkdtempSync(path.join(os.tmpdir(), "check-runner-"));
  try {
    return await runChecks({checks, mode, repoRoot: "/repo", logDir, probes, exec, log});
  } finally {
    fs.rmSync(logDir, {recursive: true, force: true});
  }
}

test("a complete run reports a covered check without executing it", async () => {
  const {exec, calls} = recordingExec();
  const results = await run(fixtureChecks(), {exec});
  const covered = results.find((result) => result.id === "tool:covered");
  assert.equal(covered.status, "covered");
  assert.equal(covered.reason, "run by tool:unit");
  assert.ok(!calls.includes("covered"), "a covered check must not run in a complete run");
});

test("a focused run executes a covered check", async () => {
  const {exec, calls} = recordingExec();
  const results = await run(fixtureChecks().filter((check) => check.subsystem === "tool"), {mode: "focused", exec});
  assert.ok(calls.includes("covered"));
  assert.deepEqual(results.map((result) => result.status), ["passed", "passed"]);
});

test("a missing prerequisite is incomplete and its commands never run", async () => {
  const {exec, calls} = recordingExec();
  const results = await run(fixtureChecks(), {probes: {node: okProbe, docker: missingProbe}, exec});
  const docker = results.find((result) => result.id === "docs:needs-docker");
  assert.equal(docker.status, "incomplete");
  assert.match(docker.reason, /missing docker: .* \(absent\)/);
  assert.ok(!calls.includes("docker-step"));
});

test("a failing step fails the check and stops its later steps", async () => {
  const {exec, calls} = recordingExec({"unit-a": {status: 1, output: ""}});
  const results = await run(fixtureChecks().slice(0, 1), {exec});
  assert.equal(results[0].status, "failed");
  assert.match(results[0].reason, /step 1 of 2 exited 1/);
  assert.deepEqual(calls, ["unit-a"]);
});

test("skipped tests make a passing check incomplete and name the skip reasons", async () => {
  const output = "3 passed, 2 skipped in 1.2s\nSKIPPED [1] sandboxes/tests/test_a.py:9: needs Docker\nSKIPPED [1] sandboxes/tests/test_b.py:4: root user\n";
  const {exec} = recordingExec({"unit-a": {status: 0, output}});
  const results = await run(fixtureChecks().slice(0, 1), {exec});
  assert.equal(results[0].status, "incomplete");
  assert.match(results[0].reason, /^2 tests skipped, so the check is missing evidence: sandboxes\/tests\/test_a\.py:9: needs Docker; sandboxes\/tests\/test_b\.py:4: root user \(log: /);
});

test("a check without skip detection passes even when its output mentions skips", async () => {
  const checks = fixtureChecks().slice(0, 1).map((check) => ({...check, reportsSkips: false}));
  const {exec} = recordingExec({"unit-a": {status: 0, output: "2 skipped"}});
  const results = await run(checks, {exec});
  assert.equal(results[0].status, "passed");
});

test("prerequisites are probed once per directory, however many checks need them", async () => {
  let probes = 0;
  const probe = () => {
    probes += 1;
    return {ok: true, detail: "present"};
  };
  const checks = [0, 1, 2].map((index) => ({id: `t:${index}`, subsystem: "t", label: "t", requires: ["node"], steps: [{cwd: "/repo", argv: [`s${index}`]}]}));
  await run(checks, {probes: {node: probe}});
  assert.equal(probes, 1);
});

test("the verdict prefers failed over incomplete, and incomplete over passed; covered counts as passing", () => {
  const status = (...values) => values.map((value) => ({status: value}));
  assert.deepEqual(
    {verdict: verdictFor(status("passed", "covered")).verdict, exit: verdictFor(status("passed", "covered")).exitCode},
    {verdict: "passed", exit: EXIT.passed},
  );
  assert.equal(verdictFor(status("incomplete", "passed")).exitCode, EXIT.incomplete);
  assert.equal(verdictFor(status("incomplete", "failed")).exitCode, EXIT.failed);
  assert.equal(verdictFor(status("failed")).verdict, "failed");
});

test("selectChecks returns every check for a complete run and rejects unknown subsystems", () => {
  const checks = fixtureChecks();
  assert.equal(selectChecks(checks).length, checks.length);
  assert.deepEqual(selectChecks(checks, {subsystems: ["docs"]}).map((check) => check.id), ["docs:needs-docker"]);
  assert.throws(() => selectChecks(checks, {subsystems: ["nope"]}), UnknownSubsystemError);
});

test("skipCount reads the last pytest summary and skipReasons reads SKIPPED lines", () => {
  assert.equal(skipCount("455 passed, 2 skipped in 48s"), 2);
  assert.equal(skipCount("1 failed, 4 passed in 2s"), 0);
  assert.equal(skipCount("1 skipped\n4 passed, 3 skipped in 9s"), 3);
  assert.deepEqual(skipReasons("SKIPPED [1] a.py:1: one\nSKIPPED [2] b.py:2: two"), ["a.py:1: one", "b.py:2: two"]);
});

test("a step environment adds its values and a null value removes an inherited variable", () => {
  const inherited = {PATH: "/bin", TZ: "Asia/Kolkata", DEFAULT_TIMEZONE: "Asia/Kolkata"};
  assert.deepEqual(stepEnvironment(inherited, {TZ: null, DEFAULT_TIMEZONE: null, EXTRA: "1"}), {PATH: "/bin", EXTRA: "1"});
  assert.deepEqual(stepEnvironment(inherited), inherited);
  assert.equal(inherited.TZ, "Asia/Kolkata", "the inherited environment is not modified");
});
