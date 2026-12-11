#!/usr/bin/env node
// The developer check entry point (ADR 0187). Run from the repository root:
//   pnpm check                  complete: every required automated check, each once
//   pnpm check <subsystem>...   focused: the named subsystem's checks
//   pnpm check --list          the declared checks, their coverage and prerequisite state (runs nothing)
import {fileURLToPath} from "node:url";
import path from "node:path";
import {developerChecks, PREREQUISITES, SUBSYSTEMS} from "./checks/registry.mjs";
import {defaultProbes, prerequisiteCache, unmetPrerequisites} from "./checks/prerequisites.mjs";
import {formatResult, runChecks, selectChecks, UnknownSubsystemError, verdictFor} from "./checks/runner.mjs";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const USAGE_EXIT = 64;

const usage = `Usage: pnpm check [--list | --help | <subsystem>...]

  pnpm check                 Complete run: every required automated check, each run once.
                             Checks whose tests another check already runs show as COVERED.
  pnpm check <subsystem>...  Focused run of the named subsystems: ${Object.keys(SUBSYSTEMS).join(", ")}.
  pnpm check --list          Show the declared checks, what covers them, and whether their prerequisites are present.

Exit status: 0 passed, 1 failed, 2 incomplete (a prerequisite is missing or tests were skipped), 64 usage.
Logs of each check are written to .cache/checks/.`;

const out = (line = "") => process.stdout.write(`${line}\n`);

function listChecks(checks) {
  const cache = prerequisiteCache(defaultProbes(repoRoot));
  out("Declared checks");
  for (const check of checks) {
    const missing = unmetPrerequisites(check, cache, repoRoot);
    const state = missing.length ? `missing ${missing.map((item) => item.key).join(", ")}` : "prerequisites present";
    const covered = check.coveredBy ? `  (complete runs skip it: covered by ${check.coveredBy})` : "";
    out(`  ${check.id.padEnd(32)} ${state}${covered}`);
    out(`      ${check.label}`);
  }
  out("");
  out("Prerequisites");
  for (const [key, description] of Object.entries(PREREQUISITES)) out(`  ${key.padEnd(34)} ${description}`);
}

async function main(argv) {
  if (argv.includes("--help") || argv.includes("-h")) {
    out(usage);
    return 0;
  }
  const flags = argv.filter((arg) => arg.startsWith("-"));
  if (flags.some((flag) => flag !== "--list")) {
    process.stderr.write(`Unknown option ${flags.join(", ")}.\n\n${usage}\n`);
    return USAGE_EXIT;
  }
  const checks = developerChecks(repoRoot);
  if (flags.includes("--list")) {
    listChecks(checks);
    return 0;
  }
  const subsystems = argv.filter((arg) => !arg.startsWith("-"));
  let selected;
  try {
    selected = selectChecks(checks, {subsystems});
  } catch (error) {
    if (error instanceof UnknownSubsystemError) {
      process.stderr.write(`${error.message}\n`);
      return USAGE_EXIT;
    }
    throw error;
  }
  const mode = subsystems.length ? "focused" : "complete";
  out(`${mode === "complete" ? "Complete" : "Focused"} developer checks (${selected.length} declared). Logs: .cache/checks/`);
  const results = await runChecks({
    checks: selected,
    mode,
    repoRoot,
    logDir: path.join(repoRoot, ".cache", "checks"),
    probes: defaultProbes(repoRoot),
    log: out,
  });
  const {verdict, exitCode, counts} = verdictFor(results);
  out("");
  out("Summary");
  for (const result of results) out(formatResult(result));
  out("");
  out(`Verdict: ${verdict} (${counts.passed} passed, ${counts.failed} failed, ${counts.incomplete} incomplete, ${counts.covered} covered)`);
  return exitCode;
}

main(process.argv.slice(2)).then(
  (code) => {
    process.exitCode = code;
  },
  (error) => {
    process.stderr.write(`Developer checks could not run: ${error.stack || error.message}\n`);
    process.exitCode = 1;
  },
);
