// Removes automation runtime containers whose state lives under one isolated test data directory.
import {spawnSync} from "node:child_process";
import path from "node:path";

function automationContainerIds() {
  const listed = spawnSync("docker", ["ps", "-aq", "--filter", "label=software-factory.automation-run"], {encoding: "utf8", timeout: 30_000});
  return String(listed.stdout || "").split("\n").map((line) => line.trim()).filter(Boolean);
}

function stateSources(ids) {
  if (!ids.length) return [];
  const inspected = spawnSync("docker", ["inspect", "--format", "{{json .Mounts}}", ...ids], {encoding: "utf8", timeout: 30_000});
  return String(inspected.stdout || "").split("\n").map((line) => {
    try {
      return JSON.parse(line).find((mount) => mount.Destination === "/state")?.Source || "";
    } catch {
      return "";
    }
  });
}

/** Force-removes every automation container whose /state mount is inside dataDir. Never throws. */
export function removeAutomationContainersUnder(dataDir) {
  const ids = automationContainerIds();
  const sources = stateSources(ids);
  const prefix = `${path.resolve(dataDir)}${path.sep}`;
  const doomed = ids.filter((_, index) => String(sources[index] || "").startsWith(prefix));
  if (doomed.length) spawnSync("docker", ["rm", "-f", ...doomed], {encoding: "utf8", timeout: 60_000});
  return doomed.length;
}
