// Prepared dashboard builds for Test Runs (ADR 0187).
// A Test Run serves the Factory Dashboard from a production build named by a fingerprint of its inputs. When the same
// inputs were built before, the run reuses that build; the run's own state (data directory, database, ports, logs) is always
// new. Next.js keeps distDir inside the project, so builds live in `.next-prepared/<key>`, apart from the `.next` of a dev server.
import {spawn, spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export const PREPARED_SCHEMA = 1;
export const PREPARED_DIRECTORY = ".next-prepared";
const MARKER = "prepared.json";
const LOCK = "build.lock";
// Next.js rewrites these tracked files to point at the build directory, so they are restored after every build.
const RESTORED_FILES = ["next-env.d.ts", "tsconfig.json"];
// Generated output and dependencies are not build inputs.
const EXCLUDED_SEGMENTS = new Set(["node_modules", ".next", PREPARED_DIRECTORY, ".git", "test-results", "coverage"]);
// Build output that the standalone server does not read.
const DISCARDED = ["cache", "diagnostics", "trace"];

export class PreparedBuildError extends Error {
  constructor(message, output = "") {
    super(message);
    this.output = output;
  }
}

export const appDirectory = (repoRoot) => path.join(repoRoot, "dashboard", "apps", "web");

const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
const excluded = (relativePath) => relativePath.split("/").some((segment) => EXCLUDED_SEGMENTS.has(segment));

function walk(repoRoot, relativeDir) {
  const found = [];
  for (const entry of fs.readdirSync(path.join(repoRoot, relativeDir), {withFileTypes: true})) {
    const relative = path.posix.join(relativeDir, entry.name);
    if (excluded(relative)) continue;
    if (entry.isDirectory()) found.push(...walk(repoRoot, relative));
    else if (entry.isFile()) found.push(relative);
  }
  return found;
}

/**
 * Repository-relative files that a dashboard build reads: the dashboard tree and the root lockfile, as the working tree
 * has them now (uncommitted edits count). Git lists them when the checkout is a repository; otherwise the tree is walked.
 */
export function buildInputPaths(repoRoot) {
  const listed = spawnSync("git", ["-C", repoRoot, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "dashboard", "pnpm-lock.yaml"], {encoding: "utf8"});
  const candidates = listed.status === 0
    ? listed.stdout.split("\0")
    : [...(fs.existsSync(path.join(repoRoot, "dashboard")) ? walk(repoRoot, "dashboard") : []), "pnpm-lock.yaml"];
  const present = candidates.filter((file) => file && !excluded(file) && fs.existsSync(path.join(repoRoot, file)));
  return [...new Set(present)].sort();
}

function installedNextVersion(repoRoot) {
  const manifest = path.join(appDirectory(repoRoot), "node_modules", "next", "package.json");
  if (!fs.existsSync(manifest)) return "missing";
  return JSON.parse(fs.readFileSync(manifest, "utf8")).version;
}

/**
 * The name of the build for the current inputs: the dashboard files, the installed Next.js version, the Node version and
 * every NEXT_PUBLIC_ value (they are compiled into the bundle). Ignored or generated files do not change it.
 */
/**
 * @param {{repoRoot: string, env?: Record<string, string | undefined>}} input
 * @returns {{key: string, inputs: number}}
 */
export function fingerprint({repoRoot, env = process.env}) {
  const inputs = buildInputPaths(repoRoot);
  const publicValues = Object.keys(env).filter((name) => name.startsWith("NEXT_PUBLIC_")).sort().map((name) => [name, env[name] ?? ""]);
  const hash = createHash("sha256");
  hash.update(JSON.stringify({schema: PREPARED_SCHEMA, node: process.version, next: installedNextVersion(repoRoot), publicValues}));
  for (const file of inputs) hash.update(`\n${file}\0${sha256(fs.readFileSync(path.join(repoRoot, file)))}`);
  return {key: hash.digest("hex").slice(0, 16), inputs: inputs.length};
}

function readMarker(dir, key) {
  let marker;
  try {
    marker = JSON.parse(fs.readFileSync(path.join(dir, MARKER), "utf8"));
  } catch {
    return null;
  }
  if (marker?.schema !== PREPARED_SCHEMA || marker.key !== key || typeof marker.server !== "string") return null;
  const serverDir = path.join(dir, marker.server);
  return fs.existsSync(path.join(serverDir, "server.js")) ? {serverDir} : null;
}

/** Next.js standalone output: the directory that holds `apps/web/server.js` inside `standalone/`. */
function findStandaloneServer(root) {
  const queue = [{dir: root, depth: 0}];
  while (queue.length) {
    const {dir, depth} = queue.shift();
    if (depth > 8 || !fs.existsSync(dir)) continue;
    for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
      if (entry.isFile() && entry.name === "server.js" && dir.endsWith(path.join("apps", "web"))) return dir;
      if (entry.isDirectory() && entry.name !== "node_modules") queue.push({dir: path.join(dir, entry.name), depth: depth + 1});
    }
  }
  throw new PreparedBuildError("The production build has no standalone apps/web/server.js");
}

/** Copies the static chunks and public files beside the standalone server, as the Factory Host image does. */
function completeStandalone({dir, key, appDir}) {
  const staticFiles = path.join(dir, "static");
  if (!fs.existsSync(staticFiles)) throw new PreparedBuildError("The production build produced no static files");
  const server = findStandaloneServer(path.join(dir, "standalone"));
  fs.cpSync(staticFiles, path.join(server, PREPARED_DIRECTORY, key, "static"), {recursive: true});
  const publicFiles = path.join(appDir, "public");
  if (fs.existsSync(publicFiles)) fs.cpSync(publicFiles, path.join(server, "public"), {recursive: true});
  for (const name of DISCARDED) fs.rmSync(path.join(dir, name), {recursive: true, force: true});
  return path.relative(dir, server);
}

function snapshotRestorable(appDir) {
  const saved = RESTORED_FILES.map((name) => {
    const file = path.join(appDir, name);
    return [file, fs.existsSync(file) ? fs.readFileSync(file) : null];
  });
  return () => {
    for (const [file, bytes] of saved) {
      if (bytes && !(fs.existsSync(file) && fs.readFileSync(file).equals(bytes))) fs.writeFileSync(file, bytes);
    }
  };
}

const processAlive = (pid) => {
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error.code === "EPERM";
  }
};

/** One build at a time per checkout; a lock left by a dead process is taken over. */
function acquireLock(root) {
  const file = path.join(root, LOCK);
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      fs.writeFileSync(file, `${process.pid}\n`, {flag: "wx"});
      return () => fs.rmSync(file, {force: true});
    } catch (error) {
      if (error.code !== "EEXIST") throw error;
      const holder = Number(fs.readFileSync(file, "utf8"));
      if (holder && processAlive(holder) && holder !== process.pid) {
        throw new PreparedBuildError(`Another dashboard build is running for this checkout (pid ${holder}). Wait for it to finish.`);
      }
      fs.rmSync(file, {force: true});
    }
  }
  throw new PreparedBuildError("Could not take the dashboard build lock");
}

function pruneOtherBuilds(root, key) {
  for (const name of fs.readdirSync(root)) {
    if (name !== key && name !== LOCK) fs.rmSync(path.join(root, name), {recursive: true, force: true});
  }
}

/** The first output lines that name the failure, so the run's error says what broke without opening the log. */
export function failureSummary(output) {
  const lines = String(output)
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => /error|failed|cannot/i.test(line) && !line.startsWith("at "));
  return lines.slice(0, 3).join(" | ").slice(0, 400);
}

/** Runs `next build` into the named distDir. Output goes to the log file; an abort stops the build. */
export function runNextBuild({appDir, distDir, env, signal, logPath}) {
  return new Promise((resolve, reject) => {
    const log = logPath ? fs.createWriteStream(logPath, {flags: "a"}) : null;
    const child = spawn(process.execPath, [path.join(appDir, "node_modules", "next", "dist", "bin", "next"), "build"], {
      cwd: appDir,
      env: {...env, NODE_ENV: "production", FACTORY_DASHBOARD_DIST_DIR: distDir, NEXT_TELEMETRY_DISABLED: "1"},
      stdio: ["ignore", "pipe", "pipe"],
    });
    let tail = "";
    const capture = (chunk) => {
      log?.write(chunk);
      tail = (tail + chunk).slice(-20_000);
    };
    const onAbort = () => child.kill("SIGTERM");
    signal?.addEventListener("abort", onAbort, {once: true});
    child.stdout.on("data", capture);
    child.stderr.on("data", capture);
    child.on("error", (error) => {
      signal?.removeEventListener("abort", onAbort);
      reject(new PreparedBuildError(`next build could not start: ${error.message}`));
    });
    child.on("close", (code) => {
      signal?.removeEventListener("abort", onAbort);
      log?.end();
      if (code === 0) return resolve();
      const summary = failureSummary(tail);
      const cancelled = signal?.aborted ? " after the run was cancelled" : "";
      reject(new PreparedBuildError(`next build exited ${code ?? "without a status"}${cancelled}${summary ? `: ${summary}` : ""}`, tail));
    });
  });
}

/**
 * Returns a prepared dashboard for the current inputs, building it only when no build with that name exists.
 * @param {{
 *   repoRoot: string,
 *   env?: Record<string, string | undefined>,
 *   signal?: AbortSignal,
 *   logPath?: string,
 *   log?: (line: string) => void,
 *   build?: (options: {appDir: string, distDir: string, env: Record<string, string | undefined>, signal?: AbortSignal, logPath?: string}) => Promise<void>,
 *   now?: () => number,
 * }} options `build` is the build step; tests replace it.
 * @returns {Promise<{status: "reused" | "built", key: string, serverDir: string, durationMs: number, inputs: number}>}
 */
export async function ensurePreparedDashboard({repoRoot, env = process.env, signal, logPath, log = () => {}, build = runNextBuild, now = () => Date.now()}) {
  const appDir = appDirectory(repoRoot);
  const root = path.join(appDir, PREPARED_DIRECTORY);
  const {key, inputs} = fingerprint({repoRoot, env});
  const reused = readMarker(path.join(root, key), key);
  if (reused) {
    log(`Dashboard build ${key} is prepared; reusing it`);
    return {status: "reused", key, serverDir: reused.serverDir, durationMs: 0, inputs};
  }
  fs.mkdirSync(root, {recursive: true});
  const release = acquireLock(root);
  try {
    // Another run may have built this name while this one waited for the lock.
    const again = readMarker(path.join(root, key), key);
    if (again) return {status: "reused", key, serverDir: again.serverDir, durationMs: 0, inputs};
    log(`Building the dashboard for ${inputs} input files (build ${key}); this takes a few minutes`);
    const started = now();
    const dir = path.join(root, key);
    fs.rmSync(dir, {recursive: true, force: true});
    const restore = snapshotRestorable(appDir);
    let server;
    try {
      await build({appDir, distDir: `${PREPARED_DIRECTORY}/${key}`, env, signal, logPath});
      server = completeStandalone({dir, key, appDir});
    } catch (error) {
      // A partial build is never kept: without its marker it could not be reused, but it would only take disk space.
      fs.rmSync(dir, {recursive: true, force: true});
      throw error;
    } finally {
      restore();
    }
    const durationMs = now() - started;
    fs.writeFileSync(path.join(dir, MARKER), `${JSON.stringify({schema: PREPARED_SCHEMA, key, server, inputs, node: process.version, next: installedNextVersion(repoRoot), built_at: new Date(now()).toISOString(), duration_ms: durationMs}, null, 2)}\n`);
    pruneOtherBuilds(root, key);
    log(`Dashboard build ${key} took ${Math.round(durationMs / 1000)}s`);
    return {status: "built", key, serverDir: path.join(dir, server), durationMs, inputs};
  } finally {
    release();
  }
}
