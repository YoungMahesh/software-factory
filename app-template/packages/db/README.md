# @software-factory/db

The `database` Factory Feature of Software Factory: connection settings from `DATABASE_URL` and `RESOURCE_PLANE_CA_CERT`, a Drizzle client on node-postgres, the `factory` Postgres schema with its migrations, a health check and the migration runner. The package is prebuilt: compiled JavaScript, type declarations and migrations only.

```ts
import { createDb, databaseCheck, runMigrations } from "@repo/db"; // alias for @software-factory/db
```

Regenerate the factory migrations with `pnpm db:generate` inside `app-template/packages/db`. See [`app-template/README.md`](../../README.md) and ADR 0139.
