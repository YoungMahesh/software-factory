# @software-factory/web

The `web` Factory Feature of Software Factory: the health handler and the shared types. The package is prebuilt: compiled JavaScript and type declarations only.

```ts
import { createHealthHandler } from "@repo/web"; // alias for @software-factory/web

export const GET = createHealthHandler({ database: async () => "ok" });
```

`GET /api/health` always answers HTTP 200. `status` is `degraded` when any check is `unavailable`. Each check gets `timeoutMs` (default 3000) and the checks run in parallel, so the worst case is the slowest check, never more than the timeout. The default is below the container health check's 5 s `timeout` in the payload `docker-compose.yml`, so a dependency that hangs makes the answer `degraded`, in time, instead of failing the probe; a test reads the compose value so the two cannot drift apart. See [`app-template/README.md`](../../README.md) and ADR 0139.

## Payload files

The package ships the files a project cannot import, in `payload/`. A file `payload/<path>` is copied to `<path>` in the project by `modal-sandbox projects sync <repo>`, which reads the installed package in `node_modules` and never runs on install ([ADR 0137](../../../docs/adr/0137-factory-services-are-delivered-as-prebuilt-packages.md)). They are factory-owned: the project never edits them, and `sync --check` fails when one differs.

| File | Contents |
| --- | --- |
| `Dockerfile` | Multi-stage Next standalone build with pnpm 12 and `pnpm install --frozen-lockfile`; the `builder` stage is what the `migrate` service runs |
| `.dockerignore` | Keeps `node_modules`, build output, `.env*` and `.certs` out of the image |
| `docker-compose.yml` | The portable compose file (since 1.1.0): the `web` service and the `migrate` profile service that runs the web workspace's `db:migrate` script. It runs on any Docker host and has no external network, no certificate mount and no container name, and it publishes `web` on `127.0.0.1:${WEB_PORT:-3000}` (loopback only, so open `http://127.0.0.1:3000`); its header says how to run it with the `database` feature's `docker-compose.db.yml` and which `DATABASE_URL` reaches that database. |
| `pnpm-workspace.yaml` | Workspace globs and the pnpm 12 build policy (`allowBuilds`) |
| `.github/workflows/factory-image.yml` | Builds and publishes the runner image to GHCR for pushes to the default branch; retains the newest 10 package versions. |

They assume the workspace layout of the App Template: the web app in `apps/web` (selected by path, so its package name is the project's own), a committed `pnpm-lock.yaml`, `output: "standalone"` in its Next config, and a `db:migrate` script when the project uses a database. The web image needs no public URL at build time: the browser auth client uses the page's own origin, while server runtime configuration comes from `.env`. The optional mobile app reads `EXPO_PUBLIC_API_URL` in its own Expo build. Every file starts with a "Factory-owned" header comment.

## The Host Overlay is not in this package

What only the Factory Host needs is the factory's own **Host Overlay**, `docker-compose.factory-host.yml`, a template in `sandboxes/sandbox/app_deploy/_compose.py`. `modal-sandbox deploy-app` writes it beside the project's files on the host and passes `-f docker-compose.yml -f docker-compose.factory-host.yml` to every compose command (build, the `migrate` run with `--profile migrate`, start, readiness and logs, `down`). It joins the external network `dbhost-network`, mounts `./.certs` and sets `RESOURCE_PLANE_CA_CERT`, names the container `APP_CONTAINER_NAME`, and removes the published port (`ports: !reset []`: several Hosted Apps share the machine, and Compose 2.24 or newer reads it, which only the Factory Host ever does). It is never committed to a project and holds no secret ([ADR 0144](../../../docs/adr/0144-a-factory-project-carries-a-portable-core-and-runs-without-the-factory.md)).

## Version 1.1.0

`1.1.0` splits the compose file of `1.0.0` (which declared `dbhost-network`, the `.certs` mount, `RESOURCE_PLANE_CA_CERT` and `container_name` inline) into the portable file above and the Host Overlay, and gives `.dockerignore` and `pnpm-workspace.yaml` a "Factory-owned" header. It is a minor release: no package export, contract name or payload file path changes, and a project that stays on the `1.0.0` compose file keeps deploying, because the overlay repeats names that Compose merges (`sandboxes/tests/test_app_host_overlay.py` proves the merged result is the same). To adopt it, change the dependency URL to the `1.1.0` tarball, run `pnpm install`, `modal-sandbox projects sync <repo> --dir .`, deploy and run `modal-sandbox projects verify <repo>`.

## Version 1.1.1

`1.1.1` lowers the health handler's default per-check timeout from 5000 to 3000 ms (`HealthHandlerOptions.timeoutMs` still overrides it). In `1.0.0` and `1.1.0` a dependency check that took the full 5 s (a database host that cannot be reached, say) made the handler answer after 5 s, the same time as the container health check's `timeout`, so the probe failed and five failed probes marked the container `unhealthy` (issue #263). Now the answer, still HTTP 200, `degraded`, with that check `unavailable`, arrives about 2 s before the probe gives up. It is a patch release: no export, contract name or payload file changes (the compose `timeout` stays `5s`). To adopt it, change the dependency URL to the `1.1.1` tarball, run `pnpm install` and deploy; `sync` has nothing new to copy.

## Version 1.2.0

`1.2.0` moves the web payload and integration consumer Dockerfiles to Node 24, matching the single Node major in `sandboxes/shared/image/manifest.yaml`, and removes `NEXT_PUBLIC_APP_URL` and `EXPO_PUBLIC_API_URL` from the web image build. The browser auth client uses Better Auth's same-origin default; the server still reads `NEXT_PUBLIC_APP_URL` at runtime. This is a minor release because the synced Dockerfile and Compose build contract changed. To adopt it, change the dependency URL to the `1.2.0` tarball, run `pnpm install`, `modal-sandbox projects sync <repo> --dir .`, then rebuild and deploy.

## Version 1.3.0

`1.3.0` adds the factory-owned Actions workflow that publishes one `runner` image per default-branch commit. The migration runner uses Next's bundled `@vercel/nft` tracer and explicitly includes the factory package's SQL migrations and the project's SQL folder. On a measured real app, the runner image is 334 MB uncompressed (80.9 MB from `docker save | gzip -1`), down from 1.15 GB (236.4 MB compressed with the same command) when all workspace dependencies were copied. The portable `migrate` service runs from that same runner target, applying factory migrations before project migrations. The workflow keeps the newest 10 images. The host deploy selects the commit-tagged image and, after readiness succeeds, removes unused image tags for that app while keeping the running image, the image that was running before the deploy, and every image used by a container. Removal failures only produce a warning. Use `modal-sandbox deploy-app --build-on-host` when CI or GHCR is unavailable. Rollback means deploying an earlier GitHub ref whose image is retained; the host keeps one previous image for a fast rollback. To adopt it, update the web dependency URL, install, and run `modal-sandbox projects sync <repo> --dir .`.
