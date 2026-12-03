# Clean-Room Run fixture

A tiny stand-in for a project that has the `web` and `database` features, used by
`test_projects/test_clean_room_docker.py` to drive the real Clean-Room Run with Docker. It carries what the
factory does not write (the project's own files): a `Dockerfile` with the `builder` and `runner` targets the
Portable Core's compose file expects, a pnpm workspace with an `apps/web` `db:migrate` script, `.env.example`
and a small Node server. The test copies the shipped `docker-compose.yml` (web payload) and
`docker-compose.db.yml` (db payload) beside these files, so a change to either is exercised here.

The server answers `/api/health` with `checks.database` `ok` only when it can open a TCP connection to the host
and port of `DATABASE_URL`, and `migrate.mjs` fails the same way, so the throwaway PostgreSQL has to be reachable
by its service name `database`. It uses no packages: nothing is installed from a registry.
