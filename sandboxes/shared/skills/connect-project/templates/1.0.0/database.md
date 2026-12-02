# Database glue template — Feature Version 1.0.0

Checked against `@software-factory/db` exports and the integration consumer fixture. Adapt project paths while preserving these package contracts.

```ts
// apps/web/db/index.ts
import { createDb } from "@repo/db";

export const db = createDb({});
```

```ts
// apps/web/app/api/health/route.ts
import { databaseCheck } from "@repo/db";
import { createHealthHandler } from "@repo/web";
import { db } from "../../../db";

export const dynamic = "force-dynamic";
export const GET = createHealthHandler({ database: databaseCheck(db) });
```

The package exports `createDb`, `databaseCheck`, `dbMigrations`, and `runMigrations`. The synced Drizzle config targets the project's own schema and migration folder. Run factory migrations before project migrations with `runMigrations`; keep project tables and domain logic in the project's schema. The synced local compose file uses PostgreSQL 16, matching the Resource Plane major version.

```js
// scripts/migrate.mjs
import path from "node:path";
import { createDb, dbMigrations, runMigrations } from "@repo/db";

const db = createDb({});
try {
  await runMigrations(db, {
    factoryMigrations: [dbMigrations],
    projectMigrationsFolder: path.resolve("drizzle"),
  });
} finally {
  await db.$client.end();
}
```
