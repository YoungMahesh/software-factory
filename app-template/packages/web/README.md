# @software-factory/web

The `web` Factory Feature of Software Factory: the health handler and the shared types. The package is prebuilt: compiled JavaScript and type declarations only.

```ts
import { createHealthHandler } from "@repo/web"; // alias for @software-factory/web

export const GET = createHealthHandler({ database: async () => "ok" });
```

`GET /api/health` always answers HTTP 200. `status` is `degraded` when any check is `unavailable`. See [`app-template/README.md`](../../README.md) and ADR 0139.

## Payload files

The package ships the files a project cannot import, in `payload/`. A file `payload/<path>` is copied to `<path>` in the project by `modal-sandbox projects sync <repo>`, which reads the installed package in `node_modules` and never runs on install ([ADR 0137](../../../docs/adr/0137-factory-services-are-delivered-as-prebuilt-packages.md)). They are factory-owned: the project never edits them, and `sync --check` fails when one differs.

| File | Contents |
| --- | --- |
| `Dockerfile` | Multi-stage Next standalone build with pnpm 12 and `pnpm install --frozen-lockfile`; the `builder` stage is what the `migrate` service runs |
| `.dockerignore` | Keeps `node_modules`, build output, `.env*` and `.certs` out of the image |
| `docker-compose.yml` | The `web` service and the `migrate` profile service that runs the web workspace's `db:migrate` script (`deploy-app` runs `docker compose --profile migrate run --rm migrate` before starting `web`) |
| `pnpm-workspace.yaml` | Workspace globs and the pnpm 12 build policy (`allowBuilds`) |

They assume the workspace layout of the App Template: the web app in `apps/web` (selected by path, so its package name is the project's own), a committed `pnpm-lock.yaml`, `output: "standalone"` in its Next config, and a `db:migrate` script when the project uses a database. Per-project values come from environment variables only: `APP_CONTAINER_NAME`, `NEXT_PUBLIC_APP_URL`, `EXPO_PUBLIC_API_URL` and the project's `.env`.
