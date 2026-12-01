import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { ensureSops, SOPS_SHA256, SOPS_VERSION, sha256Hex, sopsAsset, sopsPath, verifySha256 } from "./sops.mjs";

test("every supported platform maps to a release asset with a digest", () => {
  for (const [platform, arch, name] of [
    ["linux", "x64", `sops-v${SOPS_VERSION}.linux.amd64`],
    ["linux", "arm64", `sops-v${SOPS_VERSION}.linux.arm64`],
    ["darwin", "x64", `sops-v${SOPS_VERSION}.darwin.amd64`],
    ["darwin", "arm64", `sops-v${SOPS_VERSION}.darwin.arm64`],
  ]) {
    const asset = sopsAsset(platform, arch);
    assert.equal(asset.name, name);
    assert.equal(asset.url, `https://github.com/getsops/sops/releases/download/v${SOPS_VERSION}/${name}`);
    assert.match(asset.sha256, /^[0-9a-f]{64}$/);
  }
  assert.equal(Object.keys(SOPS_SHA256).length, 4);
  assert.equal(sopsAsset("win32", "x64"), null);
  assert.equal(sopsAsset("linux", "ia32"), null);
});

test("verifySha256 accepts the right digest and rejects everything else", () => {
  const data = Buffer.from("sops");
  assert.ok(verifySha256(data, sha256Hex(data)));
  assert.ok(verifySha256(data, sha256Hex(data).toUpperCase()));
  assert.ok(!verifySha256(Buffer.from("other"), sha256Hex(data)));
});

function fakeAsset(content, status = 200) {
  const data = Buffer.from(content);
  return async () => ({ ok: status === 200, status, arrayBuffer: async () => data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) });
}

function withDataDir(fn) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sf-sops-"));
  fs.mkdirSync(path.join(dir, "bin"));
  return Promise.resolve(fn(dir)).finally(() => fs.rmSync(dir, { recursive: true, force: true }));
}

test("ensureSops installs a verified download and then reuses it", () =>
  withDataDir(async (dir) => {
    const body = "pretend-sops-binary";
    const digest = sha256Hex(Buffer.from(body));
    const original = SOPS_SHA256["linux-x64"];
    SOPS_SHA256["linux-x64"] = digest;
    try {
      const first = await ensureSops({ dataDir: dir, platform: "linux", arch: "x64", fetchImpl: fakeAsset(body) });
      assert.equal(first.status, "downloaded");
      assert.equal(fs.readFileSync(sopsPath(dir), "utf8"), body);
      if (process.platform !== "win32") assert.equal(fs.statSync(sopsPath(dir)).mode & 0o111, 0o111);
      const second = await ensureSops({ dataDir: dir, platform: "linux", arch: "x64", fetchImpl: async () => assert.fail("must not download again") });
      assert.equal(second.status, "present");
    } finally {
      SOPS_SHA256["linux-x64"] = original;
    }
  }));

test("ensureSops refuses a download whose checksum does not match and leaves nothing behind", () =>
  withDataDir(async (dir) => {
    const result = await ensureSops({ dataDir: dir, platform: "linux", arch: "x64", fetchImpl: fakeAsset("tampered") });
    assert.equal(result.status, "failed");
    assert.match(result.detail, /checksum mismatch/);
    assert.deepEqual(fs.readdirSync(path.join(dir, "bin")), []);
  }));

test("ensureSops reports HTTP and network failures without throwing", () =>
  withDataDir(async (dir) => {
    const http = await ensureSops({ dataDir: dir, platform: "linux", arch: "x64", fetchImpl: fakeAsset("", 404) });
    assert.equal(http.status, "failed");
    const net = await ensureSops({ dataDir: dir, platform: "linux", arch: "x64", fetchImpl: async () => { throw new Error("offline"); } });
    assert.equal(net.status, "failed");
    assert.equal((await ensureSops({ dataDir: dir, platform: "win32", arch: "x64" })).status, "unsupported");
  }));

test("a tampered binary in the data directory is never trusted", () =>
  withDataDir(async (dir) => {
    fs.writeFileSync(sopsPath(dir), "tampered");
    const result = await ensureSops({ dataDir: dir, platform: "linux", arch: "x64", fetchImpl: fakeAsset("also-wrong") });
    assert.equal(result.status, "failed");
    assert.equal(fs.readFileSync(sopsPath(dir), "utf8"), "tampered", "left untouched on failure");
  }));
