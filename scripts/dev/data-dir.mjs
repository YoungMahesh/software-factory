// Data directory of the Local Factory (ADR 0131, decision 3).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const DEFAULT_DATA_DIRNAME = ".software-factory";

function expandHome(value, home) {
  if (value === "~") return home;
  if (value.startsWith("~/")) return path.join(home, value.slice(2));
  return value;
}

export function isInside(child, parent) {
  const rel = path.relative(parent, child);
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

/**
 * Resolves the data directory: `FACTORY_DATA_DIR` when set, else `~/.software-factory`.
 * It must stay outside the repository so credentials cannot be committed.
 */
export function resolveDataDir({ env = process.env, home = os.homedir(), repoRoot }) {
  const configured = (env.FACTORY_DATA_DIR ?? "").trim();
  const dir = path.resolve(configured ? expandHome(configured, home) : path.join(home, DEFAULT_DATA_DIRNAME));
  if (repoRoot && isInside(dir, path.resolve(repoRoot))) {
    throw new Error(
      `The data directory ${dir} is inside the repository. Choose a path outside it with FACTORY_DATA_DIR.`,
    );
  }
  return dir;
}

/** Creates the directory (and its `bin/` for downloaded tools) with 0700 permissions. */
export function ensureDataDir(dir) {
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  if (process.platform !== "win32") fs.chmodSync(dir, 0o700);
  fs.mkdirSync(path.join(dir, "bin"), { recursive: true, mode: 0o700 });
  return dir;
}

export const dbPath = (dir) => path.join(dir, "factory.db");
export const loginPath = (dir) => path.join(dir, "login.json");
export const toolsBinDir = (dir) => path.join(dir, "bin");
export const toolsReportPath = (dir) => path.join(dir, "tools.json");
