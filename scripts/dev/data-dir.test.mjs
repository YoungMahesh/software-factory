import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { dbPath, ensureDataDir, loginPath, resolveDataDir, toolsBinDir } from "./data-dir.mjs";

const repoRoot = "/work/software-factory";

test("defaults to ~/.software-factory", () => {
  assert.equal(resolveDataDir({ env: {}, home: "/home/ada", repoRoot }), "/home/ada/.software-factory");
});

test("FACTORY_DATA_DIR overrides the default and expands ~", () => {
  assert.equal(resolveDataDir({ env: { FACTORY_DATA_DIR: "/srv/factory" }, home: "/home/ada", repoRoot }), "/srv/factory");
  assert.equal(resolveDataDir({ env: { FACTORY_DATA_DIR: "~/factory-data" }, home: "/home/ada", repoRoot }), "/home/ada/factory-data");
});

test("a blank FACTORY_DATA_DIR falls back to the default", () => {
  assert.equal(resolveDataDir({ env: { FACTORY_DATA_DIR: "  " }, home: "/home/ada", repoRoot }), "/home/ada/.software-factory");
});

test("refuses a data directory inside the repository", () => {
  assert.throws(() => resolveDataDir({ env: { FACTORY_DATA_DIR: `${repoRoot}/.data` }, home: "/home/ada", repoRoot }), /inside the repository/);
  assert.throws(() => resolveDataDir({ env: { FACTORY_DATA_DIR: repoRoot }, home: "/home/ada", repoRoot }), /inside the repository/);
  assert.equal(resolveDataDir({ env: { FACTORY_DATA_DIR: `${repoRoot}-data` }, home: "/home/ada", repoRoot }), `${repoRoot}-data`);
});

test("file locations sit directly in the data directory", () => {
  assert.equal(dbPath("/d"), "/d/factory.db");
  assert.equal(loginPath("/d"), "/d/login.json");
  assert.equal(toolsBinDir("/d"), "/d/bin");
});

test("ensureDataDir creates the directory with 0700 and tightens an existing one", { skip: process.platform === "win32" }, () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sf-data-"));
  try {
    const dir = path.join(root, "nested", "data");
    ensureDataDir(dir);
    assert.equal(fs.statSync(dir).mode & 0o777, 0o700);
    fs.chmodSync(dir, 0o755);
    ensureDataDir(dir);
    assert.equal(fs.statSync(dir).mode & 0o777, 0o700);
    assert.ok(fs.statSync(path.join(dir, "bin")).isDirectory());
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
