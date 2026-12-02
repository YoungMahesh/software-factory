import { defineConfig } from "drizzle-kit";

/**
 * Development-only: generates the authentication migrations shipped in
 * `migrations/`. The tracking table lives in the `drizzle` schema and never in
 * `factory`, as for the database feature. After generating the first
 * migration, make its `CREATE SCHEMA` idempotent (`IF NOT EXISTS`): the
 * `database` feature creates `factory` first, and this folder must also apply
 * on its own.
 */
export default defineConfig({
  dialect: "postgresql",
  schema: "./src/schema.ts",
  out: "./migrations",
  migrations: { schema: "drizzle", table: "__factory_auth_migrations" },
});
