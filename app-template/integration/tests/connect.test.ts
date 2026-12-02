// End-to-end check of the prebuilt factory packages, repeating the spike of
// ADR 0137 and closing two gaps it listed: TLS with RESOURCE_PLANE_CA_CERT, and
// a Docker image built with the packages installed from tarballs.
//
// Needs Docker and network access (npm registry, Docker Hub). Where Docker is
// missing the suite is skipped with the reason in its name; set
// REQUIRE_DOCKER_INTEGRATION=1 (CI does) to fail instead of skipping.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import {
  APP_TEMPLATE,
  PACKAGES,
  dockerAvailable,
  freePort,
  getHealth,
  removeDir,
  run,
  startStandalone,
  tryRun,
  waitFor,
} from "./helpers.js";
import { PostgresContainer, generateTls } from "./postgres.js";

const hasDocker = dockerAvailable();
if (!hasDocker && process.env.REQUIRE_DOCKER_INTEGRATION === "1") {
  throw new Error("REQUIRE_DOCKER_INTEGRATION=1 but Docker is not available");
}
const skipReason = "skipped: Docker is not available";

const FIXTURE = path.join(import.meta.dirname, "../fixtures/consumer");
const ASSERT_PREBUILT = path.join(APP_TEMPLATE, "scripts/assert-prebuilt.mjs");
const SUFFIX = Math.random().toString(36).slice(2, 8);
const NETWORK = `sf-it-net-${SUFFIX}`;
const IMAGE = `sf-it-consumer:${SUFFIX}`;
const TLS_ALIAS = "tls-db";

describe.skipIf(!hasDocker)(
  `factory packages in a fresh Next app against PostgreSQL 16${hasDocker ? "" : ` (${skipReason})`}`,
  () => {
    let work: string;
    let consumer: string;
    const tarballs: Record<"web" | "db", string> = { web: "", db: "" };
    let plain: PostgresContainer;
    let secure: PostgresContainer;
    let caPath: string;
    const containers: string[] = [];

    beforeAll(() => {
      work = fs.mkdtempSync(path.join(os.tmpdir(), "sf-integration-"));
      consumer = path.join(work, "my-app");
    });

    afterAll(() => {
      for (const name of containers) tryRun("docker", ["rm", "-f", name]);
      tryRun("docker", ["network", "rm", NETWORK]);
      tryRun("docker", ["rmi", "-f", IMAGE]);
      removeDir(work);
    });

    it("packs each package with prebuilt output only", () => {
      const packDir = path.join(work, "packs");
      fs.mkdirSync(packDir);
      for (const name of ["web", "db"] as const) {
        const cwd = path.join(PACKAGES, name);
        run("pnpm", ["install", "--frozen-lockfile", "--ignore-workspace"], { cwd });
        // `prepack` builds, so the tarball always carries fresh output.
        run("pnpm", ["pack", "--pack-destination", packDir], { cwd });
        const found = fs.readdirSync(packDir).find((f) => f.includes(`-${name}-`));
        expect(found, `tarball for ${name}`).toBeTruthy();
        tarballs[name] = path.join(packDir, found!);
        run("node", [ASSERT_PREBUILT, tarballs[name]]);
      }
      const dbFiles = run("tar", ["-tzf", tarballs.db]);
      expect(dbFiles).toMatch(/package\/migrations\/.+\/migration\.sql/);
    });

    it("rejects a tarball that ships TypeScript source", () => {
      const staging = path.join(work, "bad/package/dist");
      fs.mkdirSync(staging, { recursive: true });
      fs.writeFileSync(path.join(staging, "index.js"), "");
      fs.writeFileSync(path.join(staging, "index.d.ts"), "");
      fs.writeFileSync(path.join(staging, "index.ts"), "");
      fs.writeFileSync(path.join(work, "bad/package/package.json"), "{}");
      const tarball = path.join(work, "bad.tgz");
      run("tar", ["-czf", tarball, "-C", path.join(work, "bad"), "package"]);
      const result = tryRun("node", [ASSERT_PREBUILT, tarball]);
      expect(result.status).toBe(1);
      expect(result.output).toContain("TypeScript source in package: package/dist/index.ts");
    });

    it("installs the tarballs under @repo/* aliases and builds the app", () => {
      fs.cpSync(FIXTURE, consumer, { recursive: true });
      fs.copyFileSync(tarballs.web, path.join(consumer, "vendor/web.tgz"));
      fs.copyFileSync(tarballs.db, path.join(consumer, "vendor/db.tgz"));
      run("pnpm", ["install", "--ignore-workspace"], { cwd: consumer });

      // The aliases resolve to the factory packages, with no TypeScript source.
      for (const [alias, pkg] of [["web", "@software-factory/web"], ["db", "@software-factory/db"]]) {
        const installed = path.join(consumer, "node_modules/@repo", alias);
        const manifest = JSON.parse(fs.readFileSync(path.join(installed, "package.json"), "utf8"));
        expect(manifest.name).toBe(pkg);
        expect(fs.existsSync(path.join(installed, "src"))).toBe(false);
      }

      run("pnpm", ["exec", "next", "build"], {
        cwd: consumer,
        env: { NEXT_TELEMETRY_DISABLED: "1", NODE_ENV: "production" },
      });
      expect(fs.existsSync(path.join(consumer, ".next/standalone/server.js"))).toBe(true);
      // Standalone output does not include static assets; the health route needs none.
    });

    it("applies factory migrations first, then the project's, and is idempotent", async () => {
      run("docker", ["network", "create", NETWORK]);
      containers.push(`sf-it-plain-${SUFFIX}`);
      plain = await PostgresContainer.start({ name: `sf-it-plain-${SUFFIX}`, network: NETWORK });
      expect(plain.query("show server_version_num").startsWith("16")).toBe(true);

      const env = { DATABASE_URL: plain.url() };
      const first = run("node", ["scripts/migrate.mjs"], { cwd: consumer, env });
      expect(first).toContain("migrations applied");
      const again = run("node", ["scripts/migrate.mjs"], { cwd: consumer, env });
      expect(again).toContain("migrations applied");

      // Factory schema exists; project table is in the project's own schema.
      expect(plain.query("select count(*) from pg_namespace where nspname = 'factory'")).toBe("1");
      expect(plain.query("select count(*) from information_schema.tables where table_schema = 'public' and table_name = 'notes'")).toBe("1");
      // Each factory folder has its own tracking table in `drizzle`, never in `factory`.
      expect(plain.query("select count(*) from drizzle.__factory_db_migrations")).toBe("1");
      expect(plain.query("select count(*) from drizzle.__drizzle_migrations")).toBe("1");
      expect(plain.query("select count(*) from information_schema.tables where table_schema = 'factory'")).toBe("0");
    });

    it("answers 200 with checks.database ok, then 200 degraded while the database is stopped", async () => {
      const server = await startStandalone(consumer, { DATABASE_URL: plain.url() });
      try {
        const up = await getHealth(server.port);
        expect(up.status).toBe(200);
        expect(up.body.status).toBe("ok");
        expect(up.body.checks).toEqual({ database: "ok" });
        expect(typeof up.body.uptime).toBe("number");
        expect(up.body.environment).toBe("production");

        plain.stop();
        const down = await getHealth(server.port);
        expect(down.status).toBe(200);
        expect(down.body.status).toBe("degraded");
        expect(down.body.checks).toEqual({ database: "unavailable" });

        // A dropped connection must not crash the server, and it recovers.
        await plain.restart();
        const recovered = await waitFor("health to recover", async () => {
          const health = await getHealth(server.port);
          return health.body.checks.database === "ok" ? health : undefined;
        });
        expect(recovered.status).toBe(200);
        expect(recovered.body.status).toBe("ok");
      } finally {
        await server.stop();
      }
    });

    it("connects over TLS with RESOURCE_PLANE_CA_CERT and refuses an untrusted CA", async () => {
      const tls = generateTls(path.join(work, "tls"), ["localhost", "127.0.0.1", TLS_ALIAS]);
      caPath = tls.caPath;
      containers.push(`sf-it-tls-${SUFFIX}`);
      secure = await PostgresContainer.start({
        name: `sf-it-tls-${SUFFIX}`,
        network: NETWORK,
        networkAlias: TLS_ALIAS,
        tls,
      });
      expect(secure.query("show ssl")).toBe("on");

      const url = secure.url("?sslmode=verify-full");
      const env = { DATABASE_URL: url, RESOURCE_PLANE_CA_CERT: caPath };
      expect(run("node", ["scripts/migrate.mjs"], { cwd: consumer, env })).toContain("migrations applied");
      expect(secure.query("select count(*) from drizzle.__factory_db_migrations")).toBe("1");

      const trusted = await startStandalone(consumer, env);
      try {
        const health = await getHealth(trusted.port);
        expect(health.status).toBe(200);
        expect(health.body.checks).toEqual({ database: "ok" });
      } finally {
        await trusted.stop();
      }

      // Without the CA the self-signed server certificate must not be trusted.
      const untrusted = await startStandalone(consumer, { DATABASE_URL: url });
      try {
        const health = await getHealth(untrusted.port);
        expect(health.status).toBe(200);
        expect(health.body.status).toBe("degraded");
        expect(health.body.checks).toEqual({ database: "unavailable" });
      } finally {
        await untrusted.stop();
      }

      // A missing CA file is an error, not a silent fallback.
      const missing = tryRun("node", ["scripts/migrate.mjs"], {
        cwd: consumer,
        env: { DATABASE_URL: url, RESOURCE_PLANE_CA_CERT: path.join(work, "missing.crt") },
      });
      expect(missing.status).not.toBe(0);
      expect(missing.output).toContain("RESOURCE_PLANE_CA_CERT");
    });

    it("builds the consumer in Docker from the tarballs and runs it against the TLS database", async () => {
      run("docker", ["build", "--tag", IMAGE, consumer], { env: { DOCKER_BUILDKIT: "1" } });

      const name = `sf-it-app-${SUFFIX}`;
      containers.push(name);
      const port = await freePort();
      run("docker", [
        "run", "-d", "--name", name, "--network", NETWORK,
        "-p", `127.0.0.1:${port}:3000`,
        // The same layout deploy-app uses: the CA staged at /app/.certs/ca.crt.
        "-v", `${path.dirname(caPath)}:/app/.certs:ro`,
        "-e", "RESOURCE_PLANE_CA_CERT=/app/.certs/ca.crt",
        "-e", `DATABASE_URL=postgres://postgres:postgres@${TLS_ALIAS}:5432/app?sslmode=verify-full`,
        IMAGE,
      ]);
      const health = await waitFor("the container to report database ok", async () => {
        try {
          const result = await getHealth(port);
          return result.body.checks.database === "ok" ? result : undefined;
        } catch {
          return undefined;
        }
      }, 90_000);
      expect(health.status).toBe(200);
      expect(health.body.status).toBe("ok");

      // The container's own health check fails on HTTP errors only, so a
      // stopped database must leave it answering 200.
      secure.stop();
      const degraded = await getHealth(port);
      expect(degraded.status).toBe(200);
      expect(degraded.body.status).toBe("degraded");
    });
  },
);
