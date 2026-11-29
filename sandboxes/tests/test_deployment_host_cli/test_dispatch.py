from __future__ import annotations

from sandbox.deployments._ghcr import build_stack_images
from sandbox.deployment_cli._cli import _parser
from sandbox.deployment_cli._infra import _render_host_env
from sandbox.config import parse_env_file


def test_deployment_backend_stack_uses_pinned_api_and_worker_images() -> None:
    images = build_stack_images("deployment-backend", "a" * 40, owner="YoungMahesh", repo="software-factory")
    assert images == {
        "DEPLOYMENT_BACKEND_API_IMAGE": "ghcr.io/youngmahesh/software-factory-deployment-backend-api:sha-" + "a" * 40,
        "DEPLOYMENT_BACKEND_WORKER_IMAGE": "ghcr.io/youngmahesh/software-factory-deployment-backend-worker:sha-" + "a" * 40,
    }


def test_operator_cli_accepts_local_dir_and_backup_archive() -> None:
    args = _parser().parse_args(["--local-dir", "/tmp/deployment", "backup", "/tmp/backup.tar.age", "--recipient", "age1example"])
    assert args.command == "backup"
    assert str(args.local_dir) == "/tmp/deployment"
    assert str(args.archive) == "/tmp/backup.tar.age"


def test_recovery_cli_requires_verified_outcome() -> None:
    args = _parser().parse_args(["recover", "docs", "docs-123", "--outcome", "published"])
    assert (args.kind, args.job_id, args.outcome) == ("docs", "docs-123", "published")


def test_bootstrap_environment_contains_real_shared_auth_and_pinned_images() -> None:
    images = build_stack_images("deployment-backend", "a" * 40, owner="YoungMahesh", repo="software-factory")
    raw = _render_host_env({"WEB_UI_USERNAME": "factory", "WEB_UI_PASSWORD": "strong secret"}, images)
    values = parse_env_file(raw)
    assert values["WEB_UI_PASSWORD"] == "strong secret"
    assert values["DEPLOYMENT_BACKEND_API_IMAGE"].endswith("sha-" + "a" * 40)
    assert "replace-with" not in raw
    dollar_env = _render_host_env({"WEB_UI_USERNAME": "factory", "WEB_UI_PASSWORD": "a$b"}, images)
    assert 'WEB_UI_PASSWORD="a$$b"' in dollar_env
