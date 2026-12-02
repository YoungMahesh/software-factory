import { fileURLToPath } from "node:url";

/**
 * The migration folder this package ships, in the shape `runMigrations` of the
 * `database` feature takes. Its tracking table is
 * `drizzle.__factory_auth_migrations`, so a project that never passes it never
 * gets the authentication tables.
 */
export const authMigrations: { name: string; folder: string } = {
  name: "auth",
  folder: fileURLToPath(new URL("../migrations", import.meta.url)),
};
