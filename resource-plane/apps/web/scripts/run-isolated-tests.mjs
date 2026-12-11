// Runs the Resource Plane test suite with containers and data that belong to this run only.
// The Docker-backed tests start, migrate and remove containers by name, so running them unisolated on a machine that has
// a Resource Plane of its own would disturb that Resource Plane. This wrapper gives the run a unique container prefix and
// its own data directory, and removes the containers it created when the run ends.
import {spawnSync} from "node:child_process";
import {randomBytes} from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";

const appDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const prefix = `rp-test-${randomBytes(4).toString("hex")}`;
// Inside .data (the Resource Plane's ignored data directory) so that Docker bind mounts resolve on every host.
const dataDir = path.join(appDir, ".data", "test-runs", prefix);
const containers = [`${prefix}-postgres`, `${prefix}-seaweedfs`];
const testFiles = fs
  .readdirSync(path.join(appDir, "tests"))
  .filter((name) => name.endsWith(".test.ts"))
  .sort()
  .map((name) => path.join("tests", name));

let status = 1;
try {
  fs.mkdirSync(dataDir, {recursive: true});
  const result = spawnSync(
    path.join(appDir, "node_modules", ".bin", "tsx"),
    ["--test", "--test-force-exit", "--test-concurrency=1", ...testFiles],
    {
      cwd: appDir,
      stdio: "inherit",
      env: {...process.env, RESOURCE_PLANE_CONTAINER_PREFIX: prefix, DATA_DIR: dataDir},
    },
  );
  status = result.status ?? 1;
} finally {
  // Only the containers this run named; the rest of the machine's Docker state is left alone.
  for (const name of containers) spawnSync("docker", ["rm", "-f", name], {stdio: "ignore"});
  fs.rmSync(dataDir, {recursive: true, force: true});
  // Removes the run's parent directories only when they are empty, so .data keeps anything else in it.
  for (const dir of [path.dirname(dataDir), path.dirname(path.dirname(dataDir))]) {
    try {
      fs.rmdirSync(dir);
    } catch {
      // Not empty, or already gone.
    }
  }
}
process.exit(status);
