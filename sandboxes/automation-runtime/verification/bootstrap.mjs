import fs from "node:fs";
import { execFileSync, spawn } from "node:child_process";

const base = "/state/t3";
fs.mkdirSync(`${base}/userdata`, { recursive: true });
const config = (home) => ({
  setupMode: "existing", binaryPath: "/opt/factory-verification/codex.mjs", homePath: home,
});
fs.mkdirSync("/state/primary", { recursive: true });
fs.mkdirSync("/state/successor", { recursive: true });
const disabled = Object.fromEntries(
  ["claudeAgent", "antigravity", "opencode", "cursor", "grok", "fx", "kiro", "muse", "pi"]
    .map((driver) => [driver, { driver, enabled: false }]),
);
fs.writeFileSync(`${base}/userdata/settings.json`, JSON.stringify({
  autoResumeLimitedThreads: false, snoozeLimitedThreads: false,
  continueThreadsAfterServerUpdate: false,
  defaultModelSelection: { instanceId: "codex", model: "factory-probe" },
  providerInstances: {
    ...disabled,
    codex: { driver: "codex", enabled: true, usageAccess: "allowed", config: config("/state/primary") },
    claudeAgent: { driver: "claudeAgent", enabled: true, usageAccess: "allowed", config: {
      binaryPath: "/opt/factory-verification/claude.mjs", homePath: "/state/claude",
    } },
    antigravity: { driver: "antigravity", enabled: true, config: {
      binaryPath: "/opt/factory-verification/agy", authMethod: "gemini-api-key",
      apiKey: "factory-offline-fixture-not-a-real-key",
    } },
    holding: { driver: "codex", enabled: true, usageAccess: "allowed", config: config("/state/holding"),
      environment: [{ name: "FACTORY_PROBE_MODE", value: "hold" }] },
    successor: { driver: "codex", enabled: true, usageAccess: "allowed", config: config("/state/successor"),
      environment: [{ name: "FACTORY_PROBE_MODE", value: "success" }] },
  },
}));
if (!fs.existsSync("/workspace/.git")) {
  execFileSync("git", ["init", "-b", "automation-proof"], { stdio: "ignore" });
  execFileSync("git", ["-c", "user.name=Factory verification", "-c", "user.email=verification@example.invalid",
    "commit", "--allow-empty", "-m", "Verification baseline"], { stdio: "ignore" });
}
const server = spawn("t3", ["serve", "--base-dir", base, "--host", "127.0.0.1",
  "--port", "3775", "/workspace"], { stdio: "inherit" });
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => server.kill(signal));
server.on("exit", (code) => process.exit(code ?? 1));
