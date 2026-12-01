// `sops` as a checksummed per-platform download into the data directory (ADR 0131, decision 4).
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { toolsBinDir } from "./data-dir.mjs";

// Same release as the Factory Backend image (sandboxes/Dockerfile). The digests come from
// the release's own sops-v3.13.3.checksums.txt.
export const SOPS_VERSION = "3.13.3";
export const SOPS_SHA256 = {
  "linux-x64": "e5bec3346a873ae91d871550f3e698c1aad962aff462a080e40f25fde17fef6b",
  "linux-arm64": "53b0abacd38ef1b12a66d6c100956691b9cefce018d91f81e73ddf7438b94d77",
  "darwin-x64": "42162d5cef10b74fcf80a045a70e658d7ce6e63d6ea1be6f347e44015714468d",
  "darwin-arm64": "b97c0d434aab577dc40310e8d22ff9e45eef4c80638ab978daae9b4681c59286",
};
const GOARCH = { x64: "amd64", arm64: "arm64" };

/** Release asset for a platform, or null when there is no pinned build. */
export function sopsAsset(platform, arch) {
  const key = `${platform}-${arch}`;
  const sha256 = SOPS_SHA256[key];
  if (!sha256 || !GOARCH[arch]) return null;
  const name = `sops-v${SOPS_VERSION}.${platform}.${GOARCH[arch]}`;
  return { key, name, sha256, url: `https://github.com/getsops/sops/releases/download/v${SOPS_VERSION}/${name}` };
}

export const sha256Hex = (data) => crypto.createHash("sha256").update(data).digest("hex");

export function verifySha256(data, expected) {
  return sha256Hex(data) === expected.toLowerCase();
}

export const sopsPath = (dataDir) => path.join(toolsBinDir(dataDir), "sops");

/**
 * Makes sure a verified `sops` is in `<dataDir>/bin`. Returns `{ status, path?, detail }` where
 * status is `present`, `downloaded`, `unsupported`, or `failed`. Never throws.
 */
export async function ensureSops({ dataDir, platform = process.platform, arch = process.arch, fetchImpl = fetch, log = () => {} }) {
  const asset = sopsAsset(platform, arch);
  if (!asset) return { status: "unsupported", detail: `no pinned sops build for ${platform}-${arch}` };
  const target = sopsPath(dataDir);
  try {
    if (fs.existsSync(target) && verifySha256(fs.readFileSync(target), asset.sha256)) {
      return { status: "present", path: target, detail: `v${SOPS_VERSION}, checksum verified` };
    }
    log(`Downloading sops v${SOPS_VERSION} (${asset.key})`);
    const response = await fetchImpl(asset.url, { signal: AbortSignal.timeout(120_000) });
    if (!response.ok) throw new Error(`HTTP ${response.status} from ${asset.url}`);
    const data = Buffer.from(await response.arrayBuffer());
    if (!verifySha256(data, asset.sha256)) {
      throw new Error(`checksum mismatch for ${asset.name}; refusing to install it`);
    }
    const partial = `${target}.partial`;
    fs.writeFileSync(partial, data, { mode: 0o755 });
    fs.chmodSync(partial, 0o755);
    fs.renameSync(partial, target);
    return { status: "downloaded", path: target, detail: `v${SOPS_VERSION}, checksum verified` };
  } catch (error) {
    return { status: "failed", detail: error.message };
  }
}
