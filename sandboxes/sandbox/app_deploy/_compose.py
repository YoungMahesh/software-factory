"""The Host Overlay: what only the Factory Host adds to a Hosted App's portable `docker-compose.yml` (ADR 0144).

The project's compose file runs on any Docker host. The overlay is the factory's own and is never committed to the
project: `deploy-app` writes it beside the project's files on the host and passes `-f docker-compose.yml -f <overlay>`
to every compose command it runs (build, the migrate run, the start, the readiness and log commands, the teardown).

It repeats what the `web` 1.0.0 compose file already declared inline (the network, the certificate mount and its path,
the container name), because Compose merges the same names without duplicating them. It also removes the loopback port
that the portable file publishes by default, since several Hosted Apps share the machine. A project still on 1.0.0 therefore
deploys with the same containers, mounts, environment and network as before.
"""

from __future__ import annotations

import base64
import shlex

HOST_OVERLAY_NAME = "docker-compose.factory-host.yml"
PROJECT_COMPOSE_NAME = "docker-compose.yml"
# The Factory Host's shared network, which Hosted Apps, the Host Ingress Proxy and the databases join.
HOST_NETWORK = "dbhost-network"

HOST_OVERLAY = f"""\
# Host Overlay (ADR 0144): written by `modal-sandbox deploy-app` beside the project's
# docker-compose.yml on the Factory Host and passed with -f to every compose command.
# Factory-owned and rewritten on every deploy: never committed to a project, holds no secret.
# Joins the Factory Host's shared network, mounts the Resource Plane CA certificate that
# `deploy-app` stages in ./.certs and names its path, and names the container that the
# Host Ingress Proxy routes to (APP_CONTAINER_NAME is set in the project's .env by `deploy-app`).
# The port the portable file publishes on loopback is removed here, because several Hosted Apps share one
# machine and the Host Ingress Proxy reaches the container by name on the network. `!reset` needs Docker
# Compose 2.24 or newer; it is read only on the Factory Host, because only `deploy-app` writes this file.
services:
  web:
    image: ${{APP_IMAGE:-${{APP_CONTAINER_NAME:-app-web}}:local}}
    container_name: ${{APP_CONTAINER_NAME:-app-web}}
    ports: !reset []
    environment:
      RESOURCE_PLANE_CA_CERT: /app/.certs/ca.crt
    volumes:
      - ./.certs:/app/.certs:ro
    networks:
      - {HOST_NETWORK}

  migrate:
    image: ${{APP_IMAGE:-${{APP_CONTAINER_NAME:-app-web}}:local}}
    environment:
      RESOURCE_PLANE_CA_CERT: /app/.certs/ca.crt
    volumes:
      - ./.certs:/app/.certs:ro
    networks:
      - {HOST_NETWORK}

networks:
  {HOST_NETWORK}:
    name: {HOST_NETWORK}
    external: true
"""


def compose_command(remote_dir: str, app_slug: str, *args: str) -> str:
    """Shell text that runs `docker compose` for a Hosted App in its directory, always with the project file and the overlay."""
    parts = [
        "docker", "compose", "-p", app_slug,
        "-f", PROJECT_COMPOSE_NAME, "-f", HOST_OVERLAY_NAME,
        *args,
    ]
    return f"cd {shlex.quote(remote_dir)} && " + " ".join(shlex.quote(part) for part in parts)


def install_overlay_script(remote_dir: str) -> str:
    """Shell text that writes the overlay into `remote_dir` atomically (mode 0644: it holds no secret)."""
    encoded = base64.b64encode(HOST_OVERLAY.encode("utf-8")).decode("ascii")
    target = shlex.quote(f"{remote_dir}/{HOST_OVERLAY_NAME}")
    temporary = shlex.quote(f"{remote_dir}/{HOST_OVERLAY_NAME}.tmp")
    return f"printf '%s' '{encoded}' | base64 -d > {temporary} && chmod 0644 {temporary} && mv {temporary} {target}"
