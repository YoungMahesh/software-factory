// Durable report directory for one Test Run. The suite writes straight into it; the worker only inventories it.
import {lstat} from "node:fs/promises";
import path from "node:path";

// Mirrors MEDIA_TYPES in sandboxes/sandbox/testing/_artifacts.py. Changing one requires changing the other.
export const ARTIFACT_NAMES = Object.freeze([
  "report.json",
  "video.mp4",
  "screenshots/desktop.png",
  "screenshots/mobile.png",
  "logs/harness.log",
]);

const RUN_ID = /^trun_[A-Fa-f0-9]{24}$/;

export function runDirectory(reportsRoot, runId) {
  if (!RUN_ID.test(runId)) throw new Error(`Invalid Test Run id: ${runId}`);
  const root = path.resolve(reportsRoot);
  const directory = path.resolve(root, runId);
  if (!directory.startsWith(`${root}${path.sep}`)) throw new Error("Test Run directory escapes the reports root");
  return directory;
}

/** Lists the registered artifacts that exist as regular files (symbolic links are refused). */
export async function listArtifacts(directory) {
  const names = [];
  const bytes = {};
  for (const name of ARTIFACT_NAMES) {
    try {
      const info = await lstat(path.join(directory, name));
      if (!info.isFile()) continue;
      names.push(name);
      bytes[name] = info.size;
    } catch {
      // Missing artifacts are simply not listed; the backend refuses a pass without the video.
    }
  }
  return {names, bytes};
}
