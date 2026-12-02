// Applies the factory's migrations first and then the project's own (ADR 0139).
// The project's migrations are generated into ./drizzle by `pnpm db:generate`.
import fs from "node:fs";
import path from "node:path";
import { authMigrations } from "@repo/auth";
import { createDb, dbMigrations, runMigrations } from "@repo/db";

// DATABASE_URL and the rest come from the environment; fall back to the
// workspace .env files for a Local Environment run.
for (const file of [".env", "../../.env"]) {
  if (fs.existsSync(file) && typeof process.loadEnvFile === "function") process.loadEnvFile(file);
}

const projectMigrationsFolder = path.resolve("drizzle");
const db = createDb({});
try {
  await runMigrations(db, {
    factoryMigrations: [dbMigrations, authMigrations],
    ...(fs.existsSync(projectMigrationsFolder) ? { projectMigrationsFolder } : {}),
  });
  console.log("migrations applied");
} finally {
  await db.$client.end();
}
