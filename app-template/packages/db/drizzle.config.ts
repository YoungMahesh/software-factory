import { defineConfig } from "drizzle-kit";

/**
 * Development-only: generates the factory migrations shipped in `migrations/`.
 * The tracking table lives in the `drizzle` schema and never in `factory`:
 * Drizzle creates the tracking schema before the first migration runs, and the
 * first migration is what creates `factory`.
 */
export default defineConfig({
  dialect: "postgresql",
  schema: "./src/schema.ts",
  out: "./migrations",
  migrations: { schema: "drizzle", table: "__factory_db_migrations" },
});
