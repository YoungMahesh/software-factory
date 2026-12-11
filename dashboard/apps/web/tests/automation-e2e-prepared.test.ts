// Prepared dashboard builds for Test Runs (ADR 0187). The build step is replaced by a stand-in that writes the standalone
// layout and rewrites the tracked files as Next.js does, so the name, reuse, pruning, locking and restore rules run for real.
import {describe, expect, it} from "vitest";
import {mkdir, mkdtemp, readdir, readFile, rm, writeFile} from "node:fs/promises";
import {existsSync} from "node:fs";
import os from "node:os";
import path from "node:path";
import {ensurePreparedDashboard, failureSummary, fingerprint, PreparedBuildError} from "../scripts/automation-e2e/prepared.mjs";

async function withRepo<T>(callback: (repoRoot: string) => Promise<T>): Promise<T> {
  const repoRoot = await mkdtemp(path.join(os.tmpdir(), "prepared-build-"));
  try {
    const app = path.join(repoRoot, "dashboard", "apps", "web");
    await mkdir(path.join(app, "app"), {recursive: true});
    await mkdir(path.join(app, "public"), {recursive: true});
    await mkdir(path.join(app, "node_modules", "next"), {recursive: true});
    await writeFile(path.join(app, "node_modules", "next", "package.json"), JSON.stringify({version: "16.3.4"}));
    await writeFile(path.join(app, "app", "page.tsx"), "export default function Page() { return null; }\n");
    await writeFile(path.join(app, "next.config.ts"), "export default {};\n");
    await writeFile(path.join(app, "tsconfig.json"), '{"include": [".next/types/**/*.ts"]}\n');
    await writeFile(path.join(app, "next-env.d.ts"), 'import "./.next/types/routes.d.ts";\n');
    await writeFile(path.join(app, "public", "favicon.ico"), "icon");
    await writeFile(path.join(repoRoot, "pnpm-lock.yaml"), "lockfileVersion: 9\n");
    return await callback(repoRoot);
  } finally {
    await rm(repoRoot, {recursive: true, force: true});
  }
}

/** Writes the layout `next build` leaves for a standalone output with a custom distDir, and rewrites the tracked files. */
function standInBuild(calls: string[] = [], {fail = false, withServer = true} = {}) {
  return async ({appDir, distDir}: {appDir: string; distDir: string}) => {
    calls.push(distDir);
    const dist = path.join(appDir, distDir);
    await mkdir(path.join(dist, "static", "chunks"), {recursive: true});
    await writeFile(path.join(dist, "static", "chunks", "app.js"), "console.log('app')");
    await writeFile(path.join(appDir, "next-env.d.ts"), `import "./${distDir}/types/routes.d.ts";\n`);
    await writeFile(path.join(appDir, "tsconfig.json"), `{"include": ["${distDir}/types/**/*.ts"]}\n`);
    if (fail) throw new PreparedBuildError("next build exited 1", "Type error in app/page.tsx");
    if (withServer) {
      const server = path.join(dist, "standalone", "dashboard", "apps", "web");
      await mkdir(server, {recursive: true});
      await writeFile(path.join(server, "server.js"), "// standalone server");
    }
  };
}

const quiet = {log: () => {}};

describe("prepared dashboard builds", () => {
  it("names the first failing lines of the build output and drops stack frames", () => {
    const output = "Compiling...\n\u2713 Compiled\nType error: Property NODE_ENV is missing\n    at check (file.ts:1)\nFailed to type check.\nerror TS2741 extra";
    expect(failureSummary(output)).toBe("Type error: Property NODE_ENV is missing | Failed to type check. | error TS2741 extra");
    expect(failureSummary("all good")).toBe("");
  });

  it("builds once and reuses that build while the inputs are unchanged", async () => {
    await withRepo(async (repoRoot) => {
      const calls: string[] = [];
      const first = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(calls), ...quiet});
      const second = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(calls), ...quiet});

      expect(first.status).toBe("built");
      expect(second).toMatchObject({status: "reused", key: first.key, durationMs: 0});
      expect(calls).toHaveLength(1);
      expect(existsSync(path.join(second.serverDir, "server.js"))).toBe(true);
      // The standalone server finds its static chunks and public files beside it, as the Factory Host image lays them out.
      expect(existsSync(path.join(second.serverDir, ".next-prepared", first.key, "static", "chunks", "app.js"))).toBe(true);
      expect(existsSync(path.join(second.serverDir, "public", "favicon.ico"))).toBe(true);
    });
  });

  it("gives a changed source file a new name and removes the build it replaces", async () => {
    await withRepo(async (repoRoot) => {
      const app = path.join(repoRoot, "dashboard", "apps", "web");
      const before = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet});
      await writeFile(path.join(app, "app", "page.tsx"), "export default function Page() { return 'changed'; }\n");
      const after = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet});

      expect(after.key).not.toBe(before.key);
      expect(after.status).toBe("built");
      expect(await readdir(path.join(app, ".next-prepared"))).toEqual([after.key]);
    });
  });

  it("ignores generated output, ignored dependencies and the lock when naming a build", async () => {
    await withRepo(async (repoRoot) => {
      const app = path.join(repoRoot, "dashboard", "apps", "web");
      const before = fingerprint({repoRoot, env: {}});
      await mkdir(path.join(app, ".next", "cache"), {recursive: true});
      await writeFile(path.join(app, ".next", "cache", "webpack.pack"), "generated");
      await mkdir(path.join(app, "node_modules", "left-pad"), {recursive: true});
      await writeFile(path.join(app, "node_modules", "left-pad", "index.js"), "module.exports = 1;");
      await mkdir(path.join(app, ".next-prepared", "older"), {recursive: true});
      await writeFile(path.join(app, ".next-prepared", "older", "BUILD_ID"), "old");
      expect(fingerprint({repoRoot, env: {}})).toEqual(before);
    });
  });

  it("gives a different name when a NEXT_PUBLIC value that the bundle compiles in changes", async () => {
    await withRepo(async (repoRoot) => {
      const plain = fingerprint({repoRoot, env: {}});
      const committed = fingerprint({repoRoot, env: {NEXT_PUBLIC_DASHBOARD_COMMIT: "abc123"}});
      const unrelated = fingerprint({repoRoot, env: {UNRELATED_SETTING: "value"}});
      expect(committed.key).not.toBe(plain.key);
      expect(unrelated.key).toBe(plain.key);
    });
  });

  it("restores the tracked files that the build rewrote, after a successful build", async () => {
    await withRepo(async (repoRoot) => {
      const app = path.join(repoRoot, "dashboard", "apps", "web");
      const envBefore = await readFile(path.join(app, "next-env.d.ts"), "utf8");
      const configBefore = await readFile(path.join(app, "tsconfig.json"), "utf8");
      await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet});
      expect(await readFile(path.join(app, "next-env.d.ts"), "utf8")).toBe(envBefore);
      expect(await readFile(path.join(app, "tsconfig.json"), "utf8")).toBe(configBefore);
    });
  });

  it("restores the tracked files and keeps no partial build when the build fails", async () => {
    await withRepo(async (repoRoot) => {
      const app = path.join(repoRoot, "dashboard", "apps", "web");
      const envBefore = await readFile(path.join(app, "next-env.d.ts"), "utf8");
      await expect(ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild([], {fail: true}), ...quiet})).rejects.toBeInstanceOf(PreparedBuildError);
      expect(await readFile(path.join(app, "next-env.d.ts"), "utf8")).toBe(envBefore);
      expect(existsSync(path.join(app, ".next-prepared")) ? await readdir(path.join(app, ".next-prepared")) : []).toEqual([]);
    });
  });

  it("refuses a build whose output has no standalone server, and keeps no partial build", async () => {
    await withRepo(async (repoRoot) => {
      await expect(ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild([], {withServer: false}), ...quiet})).rejects.toThrow(/no standalone apps\/web\/server\.js/);
      const app = path.join(repoRoot, "dashboard", "apps", "web");
      expect(await readdir(path.join(app, ".next-prepared"))).toEqual([]);
    });
  });

  it("refuses to build while another live process holds the checkout's build lock", async () => {
    await withRepo(async (repoRoot) => {
      const root = path.join(repoRoot, "dashboard", "apps", "web", ".next-prepared");
      await mkdir(root, {recursive: true});
      // The parent process is alive for as long as this test runs, so its lock is live.
      await writeFile(path.join(root, "build.lock"), `${process.ppid}\n`);
      await expect(ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet})).rejects.toThrow(/Another dashboard build is running/);
    });
  });

  it("takes over a build lock left by a process that no longer exists", async () => {
    await withRepo(async (repoRoot) => {
      const root = path.join(repoRoot, "dashboard", "apps", "web", ".next-prepared");
      await mkdir(root, {recursive: true});
      await writeFile(path.join(root, "build.lock"), "2147483646\n");
      const result = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet});
      expect(result.status).toBe("built");
      expect(existsSync(path.join(root, "build.lock"))).toBe(false);
    });
  });

  it("does not reuse a build whose marker names another input set", async () => {
    await withRepo(async (repoRoot) => {
      const built = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet});
      const markerPath = path.join(repoRoot, "dashboard", "apps", "web", ".next-prepared", built.key, "prepared.json");
      const tampered = JSON.parse(await readFile(markerPath, "utf8"));
      await writeFile(markerPath, JSON.stringify({...tampered, key: "0000000000000000"}));
      const rebuilt = await ensurePreparedDashboard({repoRoot, env: {}, build: standInBuild(), ...quiet});
      expect(rebuilt.status).toBe("built");
    });
  });
});
