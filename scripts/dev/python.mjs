// Python discovery and the `.venv` of the Local Factory (ADR 0131, decision 1).
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { atLeast, parseVersion } from "./versions.mjs";

export const MIN_PYTHON = "3.11";
const CANDIDATES = ["python3.13", "python3.12", "python3.11", "python3", "python"];
const STAMP_NAME = ".factory-pyproject.sha256";

export function sha256OfFile(file) {
  return crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
}

/** Hash of `pyproject.toml`; the venv install is skipped while it is unchanged. */
export const hashPyproject = (repoRoot) => sha256OfFile(path.join(repoRoot, "pyproject.toml"));

export function venvPython(venvDir) {
  return path.join(venvDir, process.platform === "win32" ? "Scripts" : "bin", process.platform === "win32" ? "python.exe" : "python");
}

function probe(command) {
  const result = spawnSync(command, ["--version"], { encoding: "utf8" });
  if (result.error || result.status !== 0) return null;
  const version = parseVersion(`${result.stdout}${result.stderr}`);
  return version ? { command, version } : null;
}

/** First interpreter on PATH that is at least Python 3.11, plus every interpreter that was too old. */
export function findPython(probeFn = probe, candidates = CANDIDATES) {
  const tooOld = [];
  for (const command of candidates) {
    const found = probeFn(command);
    if (!found) continue;
    if (atLeast(found.version, MIN_PYTHON)) return { found, tooOld };
    tooOld.push(found);
  }
  return { found: null, tooOld };
}

export function needsInstall({ venvDir, pyprojectHash }) {
  const stamp = path.join(venvDir, STAMP_NAME);
  if (!fs.existsSync(venvPython(venvDir)) || !fs.existsSync(stamp)) return true;
  return fs.readFileSync(stamp, "utf8").trim() !== pyprojectHash;
}

export function writeStamp({ venvDir, pyprojectHash }) {
  fs.writeFileSync(path.join(venvDir, STAMP_NAME), `${pyprojectHash}\n`);
}

function run(command, args, options) {
  const result = spawnSync(command, args, { stdio: "inherit", ...options });
  if (result.error) throw new Error(`Cannot run ${command}: ${result.error.message}`);
  if (result.status !== 0) throw new Error(`${command} ${args.join(" ")} exited with status ${result.status}.`);
}

/**
 * Creates `.venv` when missing and installs the backend unless `pyproject.toml` is unchanged.
 * Returns `{ python, installed }`.
 */
export function ensureVenv({ repoRoot, python, log }) {
  const venvDir = path.join(repoRoot, ".venv");
  const py = venvPython(venvDir);
  if (fs.existsSync(py)) {
    const existing = probe(py);
    if (!existing || !atLeast(existing.version, MIN_PYTHON)) {
      throw new Error(
        `${venvDir} uses Python ${existing?.version ?? "of unknown version"}, which is older than ${MIN_PYTHON}. Delete it and run again.`,
      );
    }
  } else {
    log(`Creating .venv with ${python.command} ${python.version}`);
    run(python.command, ["-m", "venv", venvDir], { cwd: repoRoot });
  }
  const pyprojectHash = hashPyproject(repoRoot);
  if (!needsInstall({ venvDir, pyprojectHash })) {
    log("Backend dependencies are up to date (pyproject.toml unchanged)");
    return { python: py, installed: false };
  }
  log("Installing the Factory Backend into .venv (first run takes a minute)");
  run(py, ["-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-e", "."], { cwd: repoRoot });
  writeStamp({ venvDir, pyprojectHash });
  return { python: py, installed: true };
}
