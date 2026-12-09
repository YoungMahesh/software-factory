// A project synced from the factory packages (ADR 0137 decision 3, ADR 0138 step 4).
//
// The packages are packed, installed into a project that owns none of the
// factory's files, and `modal-sandbox projects sync` copies their payload in:
// the Dockerfile, the compose files, the workspace file and the Drizzle config.
// The project is then built and run with those files only, on a Docker host that
// is not the Factory Host: the payload `docker-compose.yml` (its `migrate` and
// `web` services) together with the database package's `docker-compose.db.yml`
// as one Compose project, exactly as the header of the compose file says.
//
// Needs Docker, network access, and Python with the factory's dependencies
// (`pip install .` at the repository root). Where Docker is missing the suite is
// skipped with the reason in its name; REQUIRE_DOCKER_INTEGRATION=1 (CI does)
// fails instead.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import {
  APP_TEMPLATE,
  dockerAvailable,
  freePort,
  packPackage,
  removeDir,
  run,
  tryRun,
  waitFor,
} from "./helpers.js";

const hasDocker = dockerAvailable();
if (!hasDocker && process.env.REQUIRE_DOCKER_INTEGRATION === "1") {
  throw new Error("REQUIRE_DOCKER_INTEGRATION=1 but Docker is not available");
}

const REPO = path.resolve(APP_TEMPLATE, "..");
const FIXTURE = path.join(import.meta.dirname, "../fixtures/synced");
const ASSERT_PREBUILT = path.join(APP_TEMPLATE, "scripts/assert-prebuilt.mjs");
const PYTHON = process.env.SF_PYTHON ?? "python3";
// Pinned to this checkout: a `sandbox` package installed elsewhere must not win.
const PYTHON_ENV = { PYTHONPATH: path.join(REPO, "sandboxes"), APP_TEMPLATE_DIR: APP_TEMPLATE };
const hasPython = tryRun(PYTHON, ["-c", "import sandbox.projects._cli"], { env: PYTHON_ENV }).status === 0;
if (hasDocker && !hasPython && process.env.REQUIRE_DOCKER_INTEGRATION === "1") {
  throw new Error(`REQUIRE_DOCKER_INTEGRATION=1 but ${PYTHON} cannot import the factory's sandbox package`);
}
const skipReason = !hasDocker ? "skipped: Docker is not available" : !hasPython ? "skipped: Python cannot import the factory's sandbox package" : "";

const SUFFIX = Math.random().toString(36).slice(2, 8);
const DB_CONTAINER = `sf-it-localdb-${SUFFIX}`;
const PROJECT = `sf-it-synced-${SUFFIX}`;
const HOST_CONTAINER = `sf-it-synced-host-${SUFFIX}`;
const HOST_NETWORK = "dbhost-network";
const WEB_PAYLOAD = ["Dockerfile", ".dockerignore", "docker-compose.yml", "pnpm-workspace.yaml", ".github/workflows/factory-image.yml"];
const DATABASE_PAYLOAD = ["apps/web/drizzle.config.ts", "docker-compose.db.yml"];

describe.skipIf(!hasDocker || !hasPython)(
  `a project synced from the factory packages builds with the payload files and passes health${skipReason ? ` (${skipReason})` : ""}`,
  () => {
    let work: string;
    let project: string;
    let webDir: string;
    let env: NodeJS.ProcessEnv;
    let createdHostNetwork = false;
    let webPort: number;
    // The portable compose file and the local database's, one Compose project: they share a network.
    const compose = ["compose", "-p", PROJECT, "-f", "docker-compose.yml", "-f", "docker-compose.db.yml"];
    const webContainer = () => run("docker", [...compose, "ps", "-q", "web"], { cwd: project, env }).trim();
    const tarballs: Record<"web" | "db", string> = { web: "", db: "" };

    // `compose up --wait` says only "unhealthy": on failure, say what the containers printed and how each health check ended.
    const up = (composeArgs: string[], upArgs: string[], options: { cwd: string; env: NodeJS.ProcessEnv }) => {
      const result = tryRun("docker", [...composeArgs, "up", "-d", "--wait", "--wait-timeout", "120", ...upArgs], options);
      if (result.status === 0) return;
      const logs = tryRun("docker", [...composeArgs, "logs", "--no-color", "--tail", "100"], options).output;
      const ids = tryRun("docker", [...composeArgs, "ps", "-aq"], options).output.split("\n").filter(Boolean);
      const health = ids
        .map((id) => tryRun("docker", ["inspect", "--format", "{{.Name}} {{.State.Status}} {{json .State.Health}}", id]).output.trim())
        .join("\n");
      throw new Error(`docker ${composeArgs.join(" ")} up failed (${result.status}):\n${result.output.slice(-2000)}\n--- logs ---\n${logs}\n--- health ---\n${health}`);
    };

    const sync = (...args: string[]) =>
      tryRun(PYTHON, ["-m", "sandbox.main", "projects", "sync", "my-app", "--dir", project, ...args], { env: PYTHON_ENV });
    const dbQuery = (sql: string) =>
      run("docker", ["exec", DB_CONTAINER, "psql", "-U", "postgres", "-d", "app", "-tAc", sql]).trim();

    beforeAll(async () => {
      work = fs.mkdtempSync(path.join(os.tmpdir(), "sf-synced-"));
      project = path.join(work, "my-app");
      webDir = path.join(project, "apps/web");
      const dbPort = await freePort();
      webPort = await freePort();
      env = { DATABASE_LOCAL_PORT: String(dbPort), DATABASE_CONTAINER_NAME: DB_CONTAINER, WEB_PORT: String(webPort) };
    });

    afterAll(() => {
      if (project && fs.existsSync(path.join(project, "docker-compose.yml")) && fs.existsSync(path.join(project, "docker-compose.db.yml"))) {
        tryRun("docker", [...compose, "--profile", "migrate", "down", "--rmi", "local", "--volumes", "--remove-orphans"], { cwd: project, env });
      }
      if (createdHostNetwork) tryRun("docker", ["network", "rm", HOST_NETWORK]);
      removeDir(work);
    });

    it("packs the web and database packages with their payload files and no TypeScript source elsewhere", () => {
      const packDir = path.join(work, "packs");
      for (const name of ["web", "db"] as const) {
        tarballs[name] = packPackage(name, packDir);
        run("node", [ASSERT_PREBUILT, tarballs[name]]);
      }
      const web = run("tar", ["-tzf", tarballs.web]);
      for (const file of WEB_PAYLOAD) expect(web).toContain(`package/payload/${file}`);
      const db = run("tar", ["-tzf", tarballs.db]);
      for (const file of DATABASE_PAYLOAD) expect(db).toContain(`package/payload/${file}`);
      // The Drizzle config is a .ts file: allowed under payload/, rejected anywhere else.
      expect(db).toMatch(/package\/payload\/apps\/web\/drizzle\.config\.ts/);
      expect(db.split("\n").filter((entry) => /(?<!\.d)\.ts$/.test(entry) && !entry.startsWith("package/payload/"))).toEqual([]);
    });

    it("installs the packages into a project that owns none of the factory's files", () => {
      fs.cpSync(FIXTURE, project, { recursive: true });
      fs.copyFileSync(tarballs.web, path.join(project, "vendor/web.tgz"));
      fs.copyFileSync(tarballs.db, path.join(project, "vendor/db.tgz"));
      for (const file of [...WEB_PAYLOAD.filter((f) => f !== "pnpm-workspace.yaml"), ...DATABASE_PAYLOAD]) {
        expect(fs.existsSync(path.join(project, file)), file).toBe(false);
      }
      // The project's own workspace file has no build policy yet, so no build scripts run.
      run("pnpm", ["install", "--ignore-scripts"], { cwd: project });
      const installed = path.join(webDir, "node_modules/@repo/web");
      expect(JSON.parse(fs.readFileSync(path.join(installed, "package.json"), "utf8")).name).toBe("@software-factory/web");
      expect(fs.existsSync(path.join(installed, "payload/Dockerfile"))).toBe(true);
    });

    it("sync --check lists what differs, sync copies it, and a second sync changes nothing", () => {
      const before = sync("--check");
      expect(before.status).toBe(1);
      for (const file of ["Dockerfile", ".dockerignore", "docker-compose.yml", ".github/workflows/factory-image.yml", "apps/web/drizzle.config.ts", "docker-compose.db.yml"]) {
        expect(before.output).toMatch(new RegExp(`missing\\s+${file.replace(".", "\\.")} `));
      }
      // The project's own workspace file has no Factory-owned header: it is not the factory's, so sync stops at it (ADR 0144).
      expect(before.output).toMatch(/not-factory\s+pnpm-workspace\.yaml \(web\)/);
      expect(fs.existsSync(path.join(project, "Dockerfile"))).toBe(false);

      const refused = sync();
      expect(refused.status).toBe(1);
      expect(refused.output).toContain("--overwrite pnpm-workspace.yaml");
      expect(fs.readFileSync(path.join(project, "pnpm-workspace.yaml"), "utf8")).not.toContain("Factory-owned");

      const first = sync("--overwrite", "pnpm-workspace.yaml");
      expect(first.status, first.output).toBe(0);
      expect(first.output).toContain("Synced 7 of 7 payload files.");
      expect(first.output).toMatch(/overwritten\s+pnpm-workspace\.yaml \(web\)/);
      // Every web payload file now opens with the header that makes the next sync recognize it as the factory's.
      for (const file of WEB_PAYLOAD) expect(fs.readFileSync(path.join(project, file), "utf8"), file).toContain("Factory-owned");

      const mtimes = Object.fromEntries([...WEB_PAYLOAD, ...DATABASE_PAYLOAD].map((f) => [f, fs.statSync(path.join(project, f)).mtimeMs]));
      const second = sync();
      expect(second.status).toBe(0);
      expect(second.output).toContain("nothing changed");
      for (const [file, mtime] of Object.entries(mtimes)) expect(fs.statSync(path.join(project, file)).mtimeMs, file).toBe(mtime);

      const after = sync("--check");
      expect(after.status).toBe(0);
      expect(after.output).toContain("All 7 payload files match their package versions.");
      // Every copied file is byte-identical to the package's.
      for (const [feature, files] of [["web", WEB_PAYLOAD], ["db", DATABASE_PAYLOAD]] as const) {
        for (const file of files) {
          expect(fs.readFileSync(path.join(project, file)).equals(fs.readFileSync(path.join(PACKAGES_DIR, feature, "payload", file))), file).toBe(true);
        }
      }
    });

    it("reinstalls under the synced workspace file and generates no migration with the synced Drizzle config", () => {
      run("pnpm", ["install"], { cwd: project });
      const generated = run("pnpm", ["exec", "drizzle-kit", "generate"], { cwd: webDir });
      expect(generated).toMatch(/nothing to migrate|No schema changes/i);
    });

    it("starts the local PostgreSQL 16 of the database package's payload", async () => {
      up(compose, ["database"], { cwd: project, env });
      expect(dbQuery("show server_version_num").startsWith("16")).toBe(true);
      // The credentials are the db package's default DATABASE_URL.
      expect(dbQuery("select current_user || '/' || current_database()")).toBe("postgres/app");
      expect(run("docker", ["port", DB_CONTAINER, "5432"])).toContain(`127.0.0.1:${env.DATABASE_LOCAL_PORT}`);
    });

    it("runs the payload compose file with no overlay and no network of the Factory Host", () => {
      // The header of docker-compose.yml: `database` is the host name that reaches the local database from a container.
      fs.writeFileSync(
        path.join(project, ".env"),
        "DATABASE_URL=postgres://postgres:postgres@database:5432/app\nNEXT_PUBLIC_APP_URL=http://localhost:3000\n",
      );
      const config = run("docker", [...compose, "--profile", "migrate", "config"], { cwd: project, env });
      for (const hostOnly of ["dbhost-network", ".certs", "RESOURCE_PLANE_CA_CERT"]) expect(config).not.toContain(hostOnly);
    });

    it("builds with the payload Dockerfile, applies migrations with the migrate service and serves health ok", async () => {

      run("docker", [...compose, "build", "web"], { cwd: project, env: { ...env, DOCKER_BUILDKIT: "1" } });
      const migrated = run("docker", [...compose, "--profile", "migrate", "run", "--rm", "migrate"], { cwd: project, env });
      expect(migrated).toContain("migrations applied");
      // The factory's migrations first, then the project's own.
      expect(dbQuery("select count(*) from drizzle.__factory_db_migrations")).toBe("1");
      expect(dbQuery("select count(*) from information_schema.tables where table_schema = 'public' and table_name = 'notes'")).toBe("1");
      expect(dbQuery("select count(*) from pg_namespace where nspname = 'factory'")).toBe("1");

      up(compose, [], { cwd: project, env });
      const web = webContainer();
      expect(web).not.toBe("");
      const health = await waitFor("the container to report the database ok", () => {
        const result = tryRun("docker", ["exec", web, "curl", "-fsS", "http://127.0.0.1:3000/api/health"]);
        if (result.status !== 0) return undefined;
        const body = JSON.parse(result.output);
        return body.checks?.database === "ok" ? body : undefined;
      }, 90_000);
      expect(health.status).toBe("ok");
      expect(health.checks).toEqual({ database: "ok" });
      expect(health.environment).toBe("production");
      // The portable file publishes the port on the loopback address only, at WEB_PORT: a clone opens in a browser.
      expect(run("docker", ["port", web, "3000"])).toContain(`127.0.0.1:${webPort}`);
      expect(run("docker", ["port", web, "3000"])).not.toContain("0.0.0.0");
      const fromHost = await waitFor("the published port to answer", async () => {
        const response = await fetch(`http://127.0.0.1:${webPort}/api/health`).catch(() => undefined);
        return response?.ok ? response : undefined;
      }, 30_000);
      expect(fromHost.status).toBe(200);

      // The container's own health check fails on HTTP errors only: a stopped database leaves it answering 200.
      run("docker", ["stop", DB_CONTAINER]);
      const degraded = tryRun("docker", ["exec", web, "curl", "-fsS", "http://127.0.0.1:3000/api/health"]);
      expect(degraded.status, degraded.output).toBe(0);
      expect(JSON.parse(degraded.output)).toMatchObject({ status: "degraded", checks: { database: "unavailable" } });
    });

    it("runs the same project on the Factory Host's network with the Host Overlay and nothing else changed", async () => {
      // What `deploy-app` writes beside the project's files on the host, taken from the factory's own template.
      const overlay = run(PYTHON, ["-c", "import sys; from sandbox.app_deploy._compose import HOST_OVERLAY; sys.stdout.write(HOST_OVERLAY)"], { env: PYTHON_ENV });
      fs.writeFileSync(path.join(project, "docker-compose.factory-host.yml"), overlay);
      fs.mkdirSync(path.join(project, ".certs"));
      fs.writeFileSync(path.join(project, ".certs/ca.crt"), "not a real certificate\n");
      if (tryRun("docker", ["network", "inspect", HOST_NETWORK]).status !== 0) {
        run("docker", ["network", "create", HOST_NETWORK]);
        createdHostNetwork = true;
      }
      const host = ["compose", "-p", `${PROJECT}-host`, "-f", "docker-compose.yml", "-f", "docker-compose.factory-host.yml"];
      const hostEnv = { ...env, APP_CONTAINER_NAME: HOST_CONTAINER };
      // On the Factory Host the database is reached over the external network. Without one on it, `database` is
      // unresolvable there, the health route waits its full 5 s for the database check, and that equals the container
      // health check's own 5 s timeout: every probe times out and `up --wait` reports the container unhealthy
      // (this is how a slow resolver failed this test in CI). So put the local PostgreSQL on that network too.
      run("docker", ["start", DB_CONTAINER]);
      run("docker", ["network", "connect", "--alias", "database", HOST_NETWORK, DB_CONTAINER]);
      try {
        up(host, ["web"], { cwd: project, env: hostEnv });
        const inspected = JSON.parse(run("docker", ["inspect", HOST_CONTAINER]))[0];
        expect(Object.keys(inspected.NetworkSettings.Networks)).toEqual([HOST_NETWORK]);
        // The overlay removes the published port, although WEB_PORT is set: Hosted Apps share the machine.
        expect(tryRun("docker", ["port", HOST_CONTAINER]).output.trim()).toBe("");
        expect(inspected.Config.Env).toContain("RESOURCE_PLANE_CA_CERT=/app/.certs/ca.crt");
        expect(inspected.Mounts.map((m: { Destination: string; RW: boolean }) => [m.Destination, m.RW])).toEqual([["/app/.certs", false]]);
        expect(run("docker", ["exec", HOST_CONTAINER, "cat", "/app/.certs/ca.crt"])).toContain("not a real certificate");
        // The database is reached across the external network: the overlay's network is the one that connects them.
        const health = await waitFor("the overlay run to report the database ok", () => {
          const result = tryRun("docker", ["exec", HOST_CONTAINER, "curl", "-fsS", "--max-time", "10", "http://127.0.0.1:3000/api/health"]);
          if (result.status !== 0) return undefined;
          const body = JSON.parse(result.output);
          return body.checks?.database === "ok" ? body : undefined;
        }, 60_000);
        expect(health.environment).toBe("production");
      } finally {
        tryRun("docker", ["network", "disconnect", "--force", HOST_NETWORK, DB_CONTAINER]);
        tryRun("docker", [...host, "down", "--rmi", "local", "--volumes", "--remove-orphans"], { cwd: project, env: hostEnv });
        fs.rmSync(path.join(project, "docker-compose.factory-host.yml"), { force: true });
        fs.rmSync(path.join(project, ".certs"), { recursive: true, force: true });
      }
    });

    it("sync --check then reports an edited payload file and a missing one, and sync restores both", () => {
      fs.appendFileSync(path.join(project, "Dockerfile"), "RUN echo edited\n");
      fs.rmSync(path.join(project, "apps/web/drizzle.config.ts"));
      const drifted = sync("--check");
      expect(drifted.status).toBe(1);
      expect(drifted.output).toMatch(/differs\s+Dockerfile \(web\)/);
      expect(drifted.output).toMatch(/missing\s+apps\/web\/drizzle\.config\.ts \(database\)/);
      expect(drifted.output).toContain("2 of 7 payload files differ");

      const restored = sync();
      expect(restored.status, restored.output).toBe(0);
      expect(restored.output).toMatch(/updated\s+Dockerfile \(web\)/);
      expect(restored.output).toMatch(/added\s+apps\/web\/drizzle\.config\.ts \(database\)/);
      expect(sync("--check").status).toBe(0);
    });
  },
);

const PACKAGES_DIR = path.join(APP_TEMPLATE, "packages");
