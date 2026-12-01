import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { findPython, hashPyproject, needsInstall, venvPython, writeStamp } from "./python.mjs";

test("findPython returns the first interpreter that is 3.11 or newer", () => {
  const versions = { python3: "3.10.12", python: "3.12.1" };
  const { found, tooOld } = findPython((cmd) => (versions[cmd] ? { command: cmd, version: versions[cmd] } : null), ["python3.13", "python3", "python"]);
  assert.deepEqual(found, { command: "python", version: "3.12.1" });
  assert.deepEqual(tooOld, [{ command: "python3", version: "3.10.12" }]);
});

test("findPython reports interpreters that are too old", () => {
  const { found, tooOld } = findPython((cmd) => ({ command: cmd, version: "3.9.0" }), ["python3"]);
  assert.equal(found, null);
  assert.equal(tooOld.length, 1);
});

test("findPython accepts 3.11.0 exactly and rejects 3.10.99", () => {
  assert.ok(findPython(() => ({ command: "p", version: "3.11.0" }), ["p"]).found);
  assert.equal(findPython(() => ({ command: "p", version: "3.10.99" }), ["p"]).found, null);
});

function withRepo(fn) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sf-py-"));
  try {
    fs.writeFileSync(path.join(root, "pyproject.toml"), "[project]\nname = \"x\"\n");
    return fn(root);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test("the pyproject hash changes with the file and is stable otherwise", () => {
  withRepo((root) => {
    const first = hashPyproject(root);
    assert.match(first, /^[0-9a-f]{64}$/);
    assert.equal(hashPyproject(root), first);
    fs.appendFileSync(path.join(root, "pyproject.toml"), "# change\n");
    assert.notEqual(hashPyproject(root), first);
  });
});

test("the install is skipped only when the stamp matches and the venv exists", () => {
  withRepo((root) => {
    const venvDir = path.join(root, ".venv");
    const hash = hashPyproject(root);
    assert.equal(needsInstall({ venvDir, pyprojectHash: hash }), true, "no venv yet");
    fs.mkdirSync(path.dirname(venvPython(venvDir)), { recursive: true });
    fs.writeFileSync(venvPython(venvDir), "");
    assert.equal(needsInstall({ venvDir, pyprojectHash: hash }), true, "no stamp yet");
    writeStamp({ venvDir, pyprojectHash: hash });
    assert.equal(needsInstall({ venvDir, pyprojectHash: hash }), false, "unchanged pyproject");
    assert.equal(needsInstall({ venvDir, pyprojectHash: "0".repeat(64) }), true, "changed pyproject");
  });
});
