// Generated Basic Auth login of the Local Factory (ADR 0131, decision 2).
import crypto from "node:crypto";
import fs from "node:fs";
import { loginPath } from "./data-dir.mjs";

export function generateLogin(randomBytes = crypto.randomBytes) {
  return {
    username: `factory-${randomBytes(3).toString("hex")}`,
    password: randomBytes(18).toString("base64url"),
  };
}

function readStored(file) {
  let parsed;
  try {
    parsed = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw new Error(`Cannot read ${file}: ${error.message}. Delete it to generate a new login.`);
  }
  const ok = parsed && typeof parsed.username === "string" && typeof parsed.password === "string";
  if (!ok || !parsed.username || !parsed.password) {
    throw new Error(`${file} is not a valid login file. Delete it to generate a new login.`);
  }
  return { username: parsed.username, password: parsed.password };
}

function writeStored(file, login) {
  fs.writeFileSync(file, `${JSON.stringify(login, null, 2)}\n`, { mode: 0o600 });
  if (process.platform !== "win32") fs.chmodSync(file, 0o600);
}

/**
 * Returns the login for this run. A stored pair is created on first run (0600) and
 * reused afterwards; `WEB_UI_USERNAME` and `WEB_UI_PASSWORD` in the environment override it
 * without being written to disk.
 */
export function resolveLogin({ env = process.env, dataDir, randomBytes }) {
  const file = loginPath(dataDir);
  const envUser = (env.WEB_UI_USERNAME ?? "").trim();
  const envPass = env.WEB_UI_PASSWORD ?? "";
  if (envUser && envPass) {
    return { username: envUser, password: envPass, source: "environment", file: null };
  }
  let stored = readStored(file);
  let source = "saved";
  if (!stored) {
    stored = generateLogin(randomBytes);
    writeStored(file, stored);
    source = "generated";
  }
  return {
    username: envUser || stored.username,
    password: envPass || stored.password,
    source: envUser || envPass ? "environment+saved" : source,
    file,
  };
}
