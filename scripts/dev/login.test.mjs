import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { loginPath } from "./data-dir.mjs";
import { generateLogin, resolveLogin } from "./login.mjs";

function withDir(fn) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sf-login-"));
  try {
    return fn(dir);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

test("generated logins are random and long enough", () => {
  const a = generateLogin();
  const b = generateLogin();
  assert.match(a.username, /^factory-[0-9a-f]{6}$/);
  assert.match(a.password, /^[A-Za-z0-9_-]{24}$/);
  assert.notEqual(a.password, b.password);
});

test("first run saves the login with 0600 and the second run reuses it", { skip: process.platform === "win32" }, () => {
  withDir((dir) => {
    const first = resolveLogin({ env: {}, dataDir: dir });
    assert.equal(first.source, "generated");
    assert.equal(fs.statSync(loginPath(dir)).mode & 0o777, 0o600);
    const second = resolveLogin({ env: {}, dataDir: dir });
    assert.equal(second.source, "saved");
    assert.deepEqual([second.username, second.password], [first.username, first.password]);
  });
});

test("environment values override the saved login without rewriting the file", () => {
  withDir((dir) => {
    const saved = resolveLogin({ env: {}, dataDir: dir });
    const before = fs.readFileSync(loginPath(dir), "utf8");
    const both = resolveLogin({ env: { WEB_UI_USERNAME: "ada", WEB_UI_PASSWORD: "pw" }, dataDir: dir });
    assert.deepEqual([both.username, both.password, both.source], ["ada", "pw", "environment"]);
    const onlyUser = resolveLogin({ env: { WEB_UI_USERNAME: "ada" }, dataDir: dir });
    assert.deepEqual([onlyUser.username, onlyUser.password], ["ada", saved.password]);
    assert.equal(fs.readFileSync(loginPath(dir), "utf8"), before);
  });
});

test("a full environment override creates no login file", () => {
  withDir((dir) => {
    resolveLogin({ env: { WEB_UI_USERNAME: "ada", WEB_UI_PASSWORD: "pw" }, dataDir: dir });
    assert.equal(fs.existsSync(loginPath(dir)), false);
  });
});

test("a corrupt login file is reported, not overwritten", () => {
  withDir((dir) => {
    fs.writeFileSync(loginPath(dir), "{not json");
    assert.throws(() => resolveLogin({ env: {}, dataDir: dir }), /Cannot read/);
    fs.writeFileSync(loginPath(dir), JSON.stringify({ username: "", password: "x" }));
    assert.throws(() => resolveLogin({ env: {}, dataDir: dir }), /not a valid login file/);
    assert.equal(fs.readFileSync(loginPath(dir), "utf8"), JSON.stringify({ username: "", password: "x" }));
  });
});
