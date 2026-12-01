// Child process management for the Local Factory.
import { spawn } from "node:child_process";

/** Starts a child in its own process group (so `pnpm -> next -> node` stops together) with prefixed output. */
export function startManaged({ name, command, args, cwd, env, write = (line) => process.stdout.write(`${line}\n`) }) {
  const child = spawn(command, args, { cwd, env, stdio: ["ignore", "pipe", "pipe"], detached: process.platform !== "win32" });
  const state = { name, child, exited: false, code: null, signal: null };
  const pipe = (stream) => {
    let buffer = "";
    stream.setEncoding("utf8");
    stream.on("data", (chunk) => {
      buffer += chunk;
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() ?? "";
      for (const line of lines) write(`[${name}] ${line}`);
    });
    stream.on("end", () => {
      if (buffer) write(`[${name}] ${buffer}`);
    });
  };
  pipe(child.stdout);
  pipe(child.stderr);
  state.done = new Promise((resolve) => {
    child.on("error", (error) => {
      write(`[${name}] failed to start: ${error.message}`);
      state.exited = true;
      state.code = 1;
      resolve(state);
    });
    child.on("exit", (code, signal) => {
      state.exited = true;
      state.code = code;
      state.signal = signal;
      resolve(state);
    });
  });
  return state;
}

function signalGroup(state, signal) {
  if (state.exited || !state.child.pid) return;
  try {
    process.kill(process.platform === "win32" ? state.child.pid : -state.child.pid, signal);
  } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
}

/** SIGTERM every group, wait up to `graceMs`, then SIGKILL what is left. Only touches PIDs this runner started. */
export async function stopAll(states, { graceMs = 10_000 } = {}) {
  for (const state of states) signalGroup(state, "SIGTERM");
  const timer = new Promise((resolve) => setTimeout(resolve, graceMs, "timeout"));
  const result = await Promise.race([Promise.all(states.map((s) => s.done)), timer]);
  if (result === "timeout") {
    for (const state of states) signalGroup(state, "SIGKILL");
    await Promise.all(states.map((s) => s.done));
  }
}

/** Polls `url` until it answers 200, a child dies, or the deadline passes. */
export async function waitForHealth(url, { timeoutMs = 120_000, intervalMs = 500, fetchImpl = fetch, watch = [] } = {}) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "no response";
  while (Date.now() < deadline) {
    const dead = watch.find((state) => state.exited);
    if (dead) throw new Error(`${dead.name} exited (${dead.signal ?? `code ${dead.code}`}) before ${url} answered.`);
    try {
      const response = await fetchImpl(url, { signal: AbortSignal.timeout(2_000) });
      if (response.status === 200) return;
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error.cause?.code ?? error.message;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new Error(`${url} did not answer 200 within ${Math.round(timeoutMs / 1000)}s (${lastError}).`);
}
