"""Contracts for deploying the Factory Host's persistent T3 Code Server."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from sandbox import t3_host_deploy
from sandbox.infra_deploy import VpsSshConfig

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "sandboxes" / "t3-host" / "docker-compose.prod.yml"


def _config() -> VpsSshConfig:
    return VpsSshConfig(host="host.example", user="root", port=22, key_path=Path("/key"), remote_dir="/root")


def test_compose_keeps_the_host_state_private_and_reachable_on_the_internal_network():
    compose = yaml.safe_load(COMPOSE.read_text())
    service = compose["services"]["t3-host"]

    assert "ports" not in service
    assert service["networks"] == ["dbhost-network"]
    assert compose["networks"]["dbhost-network"]["external"] is True
    assert "./state:/state" in service["volumes"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in service["volumes"]
    assert (
        service["environment"]["T3_HOST_PUBLIC_URL"]
        == "https://t3.${APPS_BASE_DOMAIN:?set APPS_BASE_DOMAIN}"
    )


def test_deploy_writes_the_pinned_image_and_wires_the_host_route():
    with (
        patch.dict(os.environ, {"APPS_BASE_DOMAIN": "apps.example"}),
        patch.object(t3_host_deploy, "check_ssh_connection", return_value=(True, "ok")),
        patch.object(t3_host_deploy, "check_remote_docker", return_value=(True, "ok")),
        patch.object(t3_host_deploy, "caddy_preflight", return_value=None),
        patch.object(t3_host_deploy, "_sync_sources", return_value=True) as sync,
        patch.object(
            t3_host_deploy, "_write_remote_b64", return_value=(True, "ok")
        ) as write_env,
        patch.object(
            t3_host_deploy.subprocess, "run", return_value=SimpleNamespace(returncode=0)
        ) as run,
        patch.object(
            t3_host_deploy, "ensure_app_caddy_route", return_value=(True, "routed")
        ) as route,
        patch.object(
            t3_host_deploy,
            "_resolve_image",
            return_value="ghcr.io/acme/t3-host:sha-abc",
        ),
    ):
        code = t3_host_deploy.deploy_t3_host(
            _config(),
            factory_root=ROOT,
            dotenv={"APPS_BASE_DOMAIN": "apps.example"},
            log_cb=lambda _message: None,
        )

    assert code == 0
    sync.assert_called_once()
    assert "T3_HOST_IMAGE=ghcr.io/acme/t3-host:sha-abc" in write_env.call_args.args[2]
    assert "T3_HOST_PUBLIC_URL=https://t3.apps.example" in write_env.call_args.args[2]
    assert "docker compose -p t3-host" in run.call_args.args[0][-1]
    route.assert_called_once_with(
        _config(), "t3-host", "t3.apps.example", "t3-host:3775"
    )
