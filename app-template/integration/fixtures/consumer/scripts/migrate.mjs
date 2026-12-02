// Applies the factory's migrations first and then the project's own.
import path from "node:path";
import { createDb, runMigrations } from "@repo/db";

const db = createDb({});
try {
  await runMigrations(db, {
    projectMigrationsFolder: path.resolve("drizzle"),
  });
  console.log("migrations applied");
} finally {
  await db.$client.end();
}
