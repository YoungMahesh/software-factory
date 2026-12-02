// A project synced from the factory packages (ADR 0137 decision 3, ADR 0138 step 4).
//
// The packages are packed, installed into a project that owns none of the
// factory's files, and `modal-sandbox projects sync` copies their payload in:
// the Dockerfile, the compose files, the workspace file and the Drizzle config.
// The project is then built and run with those files only: the local Postgres
// from the database package's payload, the payload Dockerfile, and the
// payload compose file's `migrate` and `web` services.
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
const DB_PROJECT = `sf-it-localdb-${SUFFIX}`;
const DB_CONTAINER = `sf-it-localdb-${SUFFIX}`;
const WEB_PROJECT = `sf-it-synced-${SUFFIX}`;
const WEB_CONTAINER = `sf-it-synced-web-${SUFFIX}`;
const WEB_PAYLOAD = ["Dockerfile", ".dockerignore", "docker-compose.yml", "pnpm-workspace.yaml"];
const DATABASE_PAYLOAD = ["apps/web/drizzle.config.ts", "docker-compose.db.yml"];

describe.skipIf(!hasDocker || !hasPython)(
  `a project synced from the factory packages builds with the payload files and passes health${skipReason ? ` (${skipReason})` : ""}`,
  () => {
    let work: string;
    let project: string;
    let webDir: string;
    let dbEnv: NodeJS.ProcessEnv;
    let webEnv: NodeJS.ProcessEnv;
    let composeWeb: string[];
    const tarballs: Record<"web" | "db", string> = { web: "", db: "" };

    const sync = (...args: string[]) =>
      tryRun(PYTHON, ["-m", "sandbox.main", "projects", "sync", "my-app", "--dir", project, ...args], { env: PYTHON_ENV });
    const dbQuery = (sql: string) =>
      run("docker", ["exec", DB_CONTAINER, "psql", "-U", "postgres", "-d", "app", "-tAc", sql]).trim();

    beforeAll(async () => {
      work = fs.mkdtempSync(path.join(os.tmpdir(), "sf-synced-"));
      project = path.join(work, "my-app");
      webDir = path.join(project, "apps/web");
      const dbPort = await freePort();
      dbEnv = { DATABASE_LOCAL_PORT: String(dbPort), DATABASE_CONTAINER_NAME: DB_CONTAINER };
      webEnv = { APP_CONTAINER_NAME: WEB_CONTAINER };
    });

    afterAll(() => {
      if (project && fs.existsSync(path.join(project, "docker-compose.yml"))) {
        tryRun("docker", [...composeWeb, "down", "--rmi", "local", "--volumes", "--remove-orphans"], { cwd: project, env: webEnv });
      }
      if (project && fs.existsSync(path.join(project, "docker-compose.db.yml"))) {
        tryRun("docker", ["compose", "-p", DB_PROJECT, "-f", "docker-compose.db.yml", "down", "--volumes"], { cwd: project, env: dbEnv });
      }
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
      for (const file of ["Dockerfile", ".dockerignore", "docker-compose.yml", "apps/web/drizzle.config.ts", "docker-compose.db.yml"]) {
        expect(before.output).toContain(`missing  ${file}`);
      }
      expect(before.output).toContain("differs  pnpm-workspace.yaml (web)");
      expect(fs.existsSync(path.join(project, "Dockerfile"))).toBe(false);

      const first = sync();
      expect(first.status, first.output).toBe(0);
      expect(first.output).toContain("Synced 6 of 6 payload files.");
      expect(first.output).toContain("updated  pnpm-workspace.yaml (web)");

      const mtimes = Object.fromEntries([...WEB_PAYLOAD, ...DATABASE_PAYLOAD].map((f) => [f, fs.statSync(path.join(project, f)).mtimeMs]));
      const second = sync();
      expect(second.status).toBe(0);
      expect(second.output).toContain("nothing changed");
      for (const [file, mtime] of Object.entries(mtimes)) expect(fs.statSync(path.join(project, file)).mtimeMs, file).toBe(mtime);

      const after = sync("--check");
      expect(after.status).toBe(0);
      expect(after.output).toContain("All 6 payload files match their package versions.");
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
      run("docker", ["compose", "-p", DB_PROJECT, "-f", "docker-compose.db.yml", "up", "-d", "--wait", "--wait-timeout", "120"], { cwd: project, env: dbEnv });
      expect(dbQuery("show server_version_num").startsWith("16")).toBe(true);
      // The credentials are the db package's default DATABASE_URL.
      expect(dbQuery("select current_user || '/' || current_database()")).toBe("postgres/app");
      expect(run("docker", ["port", DB_CONTAINER, "5432"])).toContain(`127.0.0.1:${dbEnv.DATABASE_LOCAL_PORT}`);
    });

    it("builds with the payload Dockerfile, applies migrations with the migrate service and serves health ok", async () => {
      // The payload compose file joins `dbhost-network`; here that name is the local database's network.
      fs.writeFileSync(
        path.join(work, "network.compose.yml"),
        `networks:\n  dbhost-network:\n    name: ${DB_PROJECT}_default\n`,
      );
      fs.writeFileSync(
        path.join(project, ".env"),
        "DATABASE_URL=postgres://postgres:postgres@database:5432/app\nNEXT_PUBLIC_APP_URL=http://localhost:3000\n",
      );
      composeWeb = ["compose", "-p", WEB_PROJECT, "-f", "docker-compose.yml", "-f", path.join(work, "network.compose.yml")];

      run("docker", [...composeWeb, "build", "web"], { cwd: project, env: { ...webEnv, DOCKER_BUILDKIT: "1" } });
      const migrated = run("docker", [...composeWeb, "--profile", "migrate", "run", "--rm", "migrate"], { cwd: project, env: webEnv });
      expect(migrated).toContain("migrations applied");
      // The factory's migrations first, then the project's own.
      expect(dbQuery("select count(*) from drizzle.__factory_db_migrations")).toBe("1");
      expect(dbQuery("select count(*) from information_schema.tables where table_schema = 'public' and table_name = 'notes'")).toBe("1");
      expect(dbQuery("select count(*) from pg_namespace where nspname = 'factory'")).toBe("1");

      run("docker", [...composeWeb, "up", "-d", "--wait", "--wait-timeout", "120", "web"], { cwd: project, env: webEnv });
      const health = await waitFor("the container to report the database ok", () => {
        const result = tryRun("docker", ["exec", WEB_CONTAINER, "curl", "-fsS", "http://127.0.0.1:3000/api/health"]);
        if (result.status !== 0) return undefined;
        const body = JSON.parse(result.output);
        return body.checks?.database === "ok" ? body : undefined;
      }, 90_000);
      expect(health.status).toBe("ok");
      expect(health.checks).toEqual({ database: "ok" });
      expect(health.environment).toBe("production");

      // The container's own health check fails on HTTP errors only: a stopped database leaves it answering 200.
      run("docker", ["stop", DB_CONTAINER]);
      const degraded = tryRun("docker", ["exec", WEB_CONTAINER, "curl", "-fsS", "http://127.0.0.1:3000/api/health"]);
      expect(degraded.status, degraded.output).toBe(0);
      expect(JSON.parse(degraded.output)).toMatchObject({ status: "degraded", checks: { database: "unavailable" } });
    });

    it("sync --check then reports an edited payload file and a missing one, and sync restores both", () => {
      fs.appendFileSync(path.join(project, "Dockerfile"), "RUN echo edited\n");
      fs.rmSync(path.join(project, "apps/web/drizzle.config.ts"));
      const drifted = sync("--check");
      expect(drifted.status).toBe(1);
      expect(drifted.output).toContain("differs  Dockerfile (web)");
      expect(drifted.output).toContain("missing  apps/web/drizzle.config.ts (database)");
      expect(drifted.output).toContain("2 of 6 payload files differ");

      const restored = sync();
      expect(restored.status, restored.output).toBe(0);
      expect(restored.output).toContain("updated  Dockerfile (web)");
      expect(restored.output).toContain("added    apps/web/drizzle.config.ts (database)");
      expect(sync("--check").status).toBe(0);
    });
  },
);

const PACKAGES_DIR = path.join(APP_TEMPLATE, "packages");
