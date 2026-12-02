# @software-factory/db

The `database` Factory Feature of Software Factory: connection settings from `DATABASE_URL` and `RESOURCE_PLANE_CA_CERT`, a Drizzle client on node-postgres, the `factory` Postgres schema with its migrations, a health check and the migration runner. The package is prebuilt: compiled JavaScript, type declarations and migrations only.

```ts
import { createDb, databaseCheck, runMigrations } from "@repo/db"; // alias for @software-factory/db
```

Regenerate the factory migrations with `pnpm db:generate` inside `app-template/packages/db`. See [`app-template/README.md`](../../README.md) and ADR 0139.

## Payload files

`payload/` holds the files a project needs for the database and cannot import. `modal-sandbox projects sync <repo>` copies each `payload/<path>` to `<path>` in the project from the installed package, never on install ([ADR 0137](../../../docs/adr/0137-factory-services-are-delivered-as-prebuilt-packages.md)). They are factory-owned and never edited by hand; `sync --check` fails when one differs.

| File | Contents |
| --- | --- |
| `apps/web/drizzle.config.ts` | Drizzle Kit configuration for the project's own tables: schema `apps/web/db/schema.ts`, migrations in `apps/web/drizzle`, connection from `resolveDatabaseConfig()`. It is a `.ts` file that is copied and never imported, so `scripts/assert-prebuilt.mjs` allows it under `payload/` only |
| `docker-compose.db.yml` | Local PostgreSQL 16 (`postgres:16-alpine`, the Resource Plane's major version) on `127.0.0.1:5432` with the credentials of the default `DATABASE_URL`: `docker compose -f docker-compose.db.yml up -d --wait`. `DATABASE_LOCAL_PORT` and `DATABASE_CONTAINER_NAME` override the port and container name |
