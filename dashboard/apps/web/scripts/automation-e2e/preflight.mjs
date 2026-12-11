// Execution preflight for a Test Run (ADR 0187). Every prerequisite is checked before any live work starts, so the operator
// sees all unmet prerequisites at once and the fixture repository is not changed for a run that cannot finish.
import {spawnSync} from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const DEFAULT_BASE_IMAGE = "factory-automation-runtime:local";

function isExecutable(file) {
  try {
    fs.accessSync(file, fs.constants.X_OK);
    return fs.statSync(file).isFile();
  } catch {
    return false;
  }
}

/** True when `command` is an executable file on PATH, or an executable path when it contains a separator. */
export function commandOnPath(command, env) {
  if (command.includes(path.sep)) return isExecutable(command);
  return (env.PATH || "").split(path.delimiter).some((dir) => dir && isExecutable(path.join(dir, command)));
}

function dockerImageReady(image, env) {
  return spawnSync("docker", ["image", "inspect", "--format", "{{.Id}}", image], {env, encoding: "utf8", timeout: 30_000}).status === 0;
}

/**
 * The prerequisites a Test Run cannot start without, as messages in the order an operator fixes them. The cheap checks
 * run first; the Docker probe runs only when they pass. The caller builds the dashboard only when this list is empty.
 * @param {{repoRoot: string, env: Record<string, string | undefined>, options: {browser?: string, ffmpeg?: string}, dockerImageReady?: (image: string, env: any) => boolean}} input
 * @returns {string[]}
 */
export function preflightProblems({repoRoot, env, options, dockerImageReady: probeImage = dockerImageReady}) {
  const problems = [];
  if (!(env.GH_TOKEN || env.GITHUB_TOKEN)) problems.push("GH_TOKEN or GITHUB_TOKEN is required for the live fixture repository.");
  if (!env.OPENCODE_GO_API_KEY) problems.push("The OpenCode Go sign-in is not available to this run. The Factory Backend supplies it to the Testing Worker; the CLI needs OPENCODE_GO_API_KEY.");
  if (!fs.existsSync(path.join(repoRoot, ".venv", "bin", "python"))) problems.push("The Python environment is missing. Run `pnpm run dev` once from the repository root.");
  if (!fs.existsSync(path.join(repoRoot, "dashboard", "apps", "web", "node_modules", "next"))) problems.push("Dashboard dependencies are missing. Run `pnpm install` from the repository root.");
  const ffmpeg = options.ffmpeg || env.FFMPEG_PATH || "ffmpeg";
  if (!commandOnPath(ffmpeg, env)) problems.push(`Recording needs ffmpeg (FFMPEG_PATH); ${ffmpeg} was not found, and a run without a video cannot pass.`);
  const browser = options.browser || env.CHROME_PATH || "chromium";
  if (!commandOnPath(browser, env)) problems.push(`The browser journey needs a Chromium executable (CHROME_PATH); ${browser} was not found.`);
  if (problems.length) return problems;
  const baseImage = env.FACTORY_AUTOMATION_BASE_IMAGE || DEFAULT_BASE_IMAGE;
  if (!probeImage(baseImage, env)) {
    problems.push(`Docker image ${baseImage} is not available. Start Docker, then build it with docker build --target runtime -t factory-automation-runtime:local -f sandboxes/automation-runtime/Dockerfile .`);
  }
  return problems;
}
