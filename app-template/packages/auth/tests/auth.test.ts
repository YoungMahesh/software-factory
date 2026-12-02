// Sign-up, sign-in and the allowlist against a real PostgreSQL 16 container.
// Needs Docker; without it the suite is skipped, unless
// REQUIRE_DOCKER_INTEGRATION=1 (CI sets it), which fails instead.
import fs from "node:fs";
import path from "node:path";
import { defineRelations } from "drizzle-orm";
import { drizzle } from "drizzle-orm/node-postgres";
import { migrate } from "drizzle-orm/node-postgres/migrator";
import { Pool } from "pg";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import {
  SIGNUP_CLOSED_MESSAGE,
  authMigrations,
  authSchema,
  createAuth,
  toNextJsHandler,
} from "../src/index.js";
import { PostgresContainer, dockerAvailable } from "./postgres.js";

const hasDocker = dockerAvailable();
if (!hasDocker && process.env.REQUIRE_DOCKER_INTEGRATION === "1") {
  throw new Error("REQUIRE_DOCKER_INTEGRATION=1 but Docker is not available");
}

const ORIGIN = "http://localhost:3000";
const PASSWORD = "correct horse battery staple";

function post(pathname: string, body: unknown, headers: Record<string, string> = {}) {
  return new Request(`${ORIGIN}/api/auth${pathname}`, {
    method: "POST",
    headers: { "content-type": "application/json", origin: ORIGIN, ...headers },
    body: JSON.stringify(body),
  });
}

describe("migration folder", () => {
  it("is named auth and creates the factory schema idempotently", () => {
    expect(authMigrations.name).toBe("auth");
    const sql = fs
      .readdirSync(authMigrations.folder)
      .map((entry) => path.join(authMigrations.folder, entry, "migration.sql"))
      .filter((file) => fs.existsSync(file))
      .map((file) => fs.readFileSync(file, "utf8"))
      .join("\n");
    // The database feature creates the schema first, so this must not fail then.
    expect(sql).toContain('CREATE SCHEMA IF NOT EXISTS "factory"');
    expect(sql).not.toMatch(/CREATE SCHEMA "factory"/);
    for (const table of ["user", "session", "account", "verification"]) {
      expect(sql).toContain(`CREATE TABLE "factory"."${table}"`);
    }
  });
});

describe.skipIf(!hasDocker)(
  `auth against PostgreSQL 16${hasDocker ? "" : " (skipped: Docker is not available)"}`,
  () => {
    let postgres: PostgresContainer;
    let pool: Pool;
    let db: ReturnType<typeof makeDb>;
    const env: NodeJS.ProcessEnv = {
      NODE_ENV: "test",
      BETTER_AUTH_SECRET: "test-secret-test-secret-test-secret-123",
      NEXT_PUBLIC_APP_URL: ORIGIN,
      SIGNUP_ALLOWLIST: "me@example.com, Friend@Example.com",
    };

    function makeDb(client: Pool) {
      return drizzle({ client, relations: defineRelations(authSchema) });
    }

    beforeAll(async () => {
      postgres = await PostgresContainer.start();
      pool = new Pool({ connectionString: postgres.url() });
      db = makeDb(pool);
    });

    afterAll(async () => {
      await pool?.end();
      postgres?.remove();
    });

    it("runs on PostgreSQL 16", () => {
      expect(postgres.query("show server_version_num").startsWith("16")).toBe(true);
    });

    it("applies on its own and is idempotent, tracked outside the factory schema", async () => {
      for (let run = 0; run < 2; run++) {
        await migrate(db, {
          migrationsFolder: authMigrations.folder,
          migrationsSchema: "drizzle",
          migrationsTable: "__factory_auth_migrations",
        });
      }
      expect(
        postgres.query(
          "select string_agg(table_name, ',' order by table_name) from information_schema.tables where table_schema = 'factory'",
        ),
      ).toBe("account,session,user,verification");
      expect(postgres.query("select count(*) from drizzle.__factory_auth_migrations")).toBe("1");
      expect(
        postgres.query("select count(*) from information_schema.tables where table_name = 'user' and table_schema <> 'factory'"),
      ).toBe("0");
    });

    it("lets an allowlisted email sign up, in any letter case, and stores it in the factory schema", async () => {
      const auth = createAuth({ db, env });
      const response = await auth.handler(
        post("/sign-up/email", { email: "ME@Example.com", password: PASSWORD, name: "Me" }),
      );
      expect(response.status).toBe(200);
      const body = await response.json();
      expect(body.user.email).toBe("me@example.com");
      expect(response.headers.get("set-cookie")).toContain("session_token");

      expect(postgres.query(`select count(*) from factory."user" where email = 'me@example.com'`)).toBe("1");
      // The password is stored as a hash on the account, never in the clear.
      const stored = postgres.query(`select password from factory.account limit 1`);
      expect(stored).not.toBe("");
      expect(stored).not.toContain(PASSWORD);
    });

    it("refuses any other email with 403 Sign-up is closed and stores nothing", async () => {
      const auth = createAuth({ db, env });
      const response = await auth.handler(
        post("/sign-up/email", { email: "stranger@example.com", password: PASSWORD, name: "Stranger" }),
      );
      expect(response.status).toBe(403);
      expect((await response.json()).message).toBe(SIGNUP_CLOSED_MESSAGE);
      expect(SIGNUP_CLOSED_MESSAGE).toBe("Sign-up is closed");
      expect(postgres.query(`select count(*) from factory."user" where email = 'stranger@example.com'`)).toBe("0");
    });

    it("does not reveal whether a refused email already has an account", async () => {
      const auth = createAuth({ db, env: { ...env, SIGNUP_ALLOWLIST: "someone-else@example.com" } });
      const response = await auth.handler(
        post("/sign-up/email", { email: "me@example.com", password: PASSWORD, name: "Me" }),
      );
      expect(response.status).toBe(403);
    });

    it("refuses every sign-up when the allowlist is empty or missing", async () => {
      for (const SIGNUP_ALLOWLIST of ["", "  , ", undefined]) {
        const auth = createAuth({ db, env: { ...env, SIGNUP_ALLOWLIST } });
        const response = await auth.handler(
          post("/sign-up/email", { email: "me@example.com", password: PASSWORD, name: "Me" }),
        );
        expect(response.status).toBe(403);
        expect((await response.json()).message).toBe("Sign-up is closed");
      }
    });

    it("reads the allowlist on each sign-up, without a rebuild", async () => {
      const live: NodeJS.ProcessEnv = { ...env, SIGNUP_ALLOWLIST: "" };
      const auth = createAuth({ db, env: live });
      const attempt = () =>
        auth.handler(post("/sign-up/email", { email: "late@example.com", password: PASSWORD, name: "Late" }));
      expect((await attempt()).status).toBe(403);
      live.SIGNUP_ALLOWLIST = "late@example.com";
      expect((await attempt()).status).toBe(200);
    });

    it("signs in with the right password and returns a session", async () => {
      const auth = createAuth({ db, env });
      const signIn = await auth.handler(post("/sign-in/email", { email: "me@example.com", password: PASSWORD }));
      expect(signIn.status).toBe(200);
      const cookie = (signIn.headers.get("set-cookie") ?? "").split(";")[0];
      expect(cookie).toContain("session_token");

      const session = await auth.handler(
        new Request(`${ORIGIN}/api/auth/get-session`, { headers: { cookie } }),
      );
      expect(session.status).toBe(200);
      expect((await session.json()).user.email).toBe("me@example.com");
    });

    it("rejects a wrong password", async () => {
      const auth = createAuth({ db, env });
      const response = await auth.handler(post("/sign-in/email", { email: "me@example.com", password: "wrong password!!" }));
      expect(response.status).toBe(401);
    });

    it("still signs an existing account in after it leaves the allowlist", async () => {
      const auth = createAuth({ db, env: { ...env, SIGNUP_ALLOWLIST: "" } });
      const response = await auth.handler(post("/sign-in/email", { email: "me@example.com", password: PASSWORD }));
      expect(response.status).toBe(200);
    });

    it("also refuses a user created by any other path, through the database hook", async () => {
      const auth = createAuth({ db, env });
      const { internalAdapter } = await auth.$context;
      await expect(
        internalAdapter.createUser({ email: "sneaky@example.com", name: "Sneaky", emailVerified: true }, { method: "magic-link" }),
      ).rejects.toMatchObject({ statusCode: 403 });
      expect(postgres.query(`select count(*) from factory."user" where email = 'sneaky@example.com'`)).toBe("0");
    });

    it("serves the same behavior through the Next.js handler helper", async () => {
      const { POST, GET } = toNextJsHandler(createAuth({ db, env }));
      expect(typeof GET).toBe("function");
      const closed = await POST(post("/sign-up/email", { email: "nobody@example.com", password: PASSWORD, name: "No" }));
      expect(closed.status).toBe(403);
      const open = await POST(post("/sign-in/email", { email: "me@example.com", password: PASSWORD }));
      expect(open.status).toBe(200);
    });
  },
);

describe("createAuth configuration", () => {
  const db = {} as Parameters<typeof createAuth>[0]["db"];

  it("requires BETTER_AUTH_SECRET in production", () => {
    expect(() => createAuth({ db, env: { NODE_ENV: "production" } })).toThrow(/BETTER_AUTH_SECRET/);
  });

  it("does not need the secret while next build evaluates modules, or outside production", () => {
    expect(() =>
      createAuth({ db, env: { NODE_ENV: "production", NEXT_PHASE: "phase-production-build" } }),
    ).not.toThrow();
    expect(() => createAuth({ db, env: { NODE_ENV: "development" } })).not.toThrow();
    expect(() => createAuth({ db, env: {} })).not.toThrow();
  });
});
