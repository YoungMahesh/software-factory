// Factory-owned (ADR 0137): synced into the project by `modal-sandbox projects sync`,
// never edited by hand. The project's schema is apps/web/db/schema.ts and its
// migrations are generated into apps/web/drizzle; the factory's own tables and
// migrations ship in @repo/db (ADR 0139).
import { resolveDatabaseConfig } from "@repo/db";
import { defineConfig } from "drizzle-kit";

const { connectionString } = resolveDatabaseConfig();

export default defineConfig({
  schema: "./db/schema.ts",
  out: "./drizzle",
  dialect: "postgresql",
  dbCredentials: {
    url: connectionString,
  },
});
