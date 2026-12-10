# Web health glue template — Feature Version 1.1.1

Checked against the `@software-factory/web` 1.1.1 export and the integration consumer fixture. Version 1.1.0 changed one contract: the payload `docker-compose.yml` is portable (see below). Version 1.1.1 changes no contract: the handler's default per-check timeout is 3000 ms (see below). The glue file is the 1.0.0 one. Merge resource checks from the database and object-storage templates as those features are adopted.

```ts
// apps/web/app/api/health/route.ts
import { createHealthHandler } from "@repo/web";

export const dynamic = "force-dynamic";
export const GET = createHealthHandler({});
```

The handler returns HTTP 200 with a health response. Resource checks belong in its options; verification requires every provisioned service check to report `ok`.

## The check timeout (1.1.1, issue #263)

Each check gets `timeoutMs`, default 3000 ms (5000 in `1.0.0` and `1.1.0`), and the checks run in parallel, so the handler answers within the slowest check, never more than the timeout. A check that throws, rejects or is still running at the timeout is `unavailable`, and the response is still HTTP 200 with `status: "degraded"`. The default is below the `timeout: 5s` of the container health check in the payload `docker-compose.yml`: with equal timeouts, a dependency that hung for the full time (a database host that cannot be reached) made the probe fail, and five failed probes marked the container `unhealthy`. Keep the glue as `createHealthHandler({ ... })` without `timeoutMs`; if the project must override it, keep it below the probe's timeout. A project on `web` 1.0.0 or 1.1.0 should upgrade to 1.1.1 for this reason alone: change the dependency URL, run `pnpm install` and deploy.

## The portable `docker-compose.yml` and the Host Overlay (ADR 0144)

`sync` writes the `web` payload files, including `docker-compose.yml`, which runs on any Docker host: the `web` service and the `migrate` profile service, every per-project value read from environment variables, no external network, no certificate mount, no container name, and `web` published on `127.0.0.1:${WEB_PORT:-3000}` only (loopback, so the clone opens at `http://127.0.0.1:3000`). Do not add the Factory Host's parts to it. `modal-sandbox deploy-app` adds them at deploy time with its own Host Overlay (`docker-compose.factory-host.yml`, written beside the project's files on the host and never committed): the `dbhost-network` network, the `.certs` mount, `RESOURCE_PLANE_CA_CERT`, the container name, and the removal of the published port. Nothing in the project's glue or `.env` changes for it.

To run the project locally in Docker with the database feature's local PostgreSQL, set `DATABASE_URL=postgres://postgres:postgres@database:5432/app` in `.env` (the service name `database`, not `localhost`) and run both files as one Compose project, as the header of `docker-compose.yml` says: `docker compose -f docker-compose.yml -f docker-compose.db.yml up -d --build --wait`.

A project that already has its own `docker-compose.yml` is compared at Project Adoption (step 2) before `sync` replaces it. A project on `web` 1.0.0 keeps deploying unchanged: its compose file already declares the network and the mount, and the overlay repeats the same names.
