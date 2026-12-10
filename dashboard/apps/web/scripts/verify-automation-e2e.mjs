#!/usr/bin/env node
import {fileURLToPath} from "node:url";
import path from "node:path";
import {OptionError, parseOptions, usage} from "./automation-e2e/config.mjs";
import {runAutomationSuite} from "./automation-e2e/suite.mjs";

const repoRoot = fileURLToPath(new URL("../../../../", import.meta.url)).replace(/\/$/, "");
const output = {
  stage() {},
  async artifact() {},
  async write(report) { this.report = report; },
};
async function main() {
  let options;
  try { options = parseOptions(process.argv.slice(2)); }
  catch (error) {
    if (error instanceof OptionError) { process.stderr.write(`${error.message}\n\n${usage()}\n`); return 2; }
    throw error;
  }
  if (options.help) { process.stdout.write(`${usage()}\n`); return 0; }
  const result = await runAutomationSuite({repoRoot: path.resolve(repoRoot), env: process.env, options, reporter: output, log: (message) => process.stdout.write(`${message}\n`)});
  const serialized = `${JSON.stringify(result.report, null, 2)}\n`;
  (result.outcome === "passed" ? process.stdout : process.stderr).write(serialized);
  return result.outcome === "passed" ? 0 : 1;
}
main().then((code) => { process.exitCode = code; }).catch((error) => {
  process.stderr.write(`Automation E2E failed before setup completed: ${error.stack || error.message}\n`);
  process.exitCode = 1;
});
