"""Command line for ``modal-sandbox projects verify``: wires the real GitHub, deploy-app and config-store seams."""

from __future__ import annotations

import argparse
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sandbox.app_deploy import deploy_app
from sandbox.caddy_wildcard import resolve_apps_base_domain
from sandbox.config import (
    parse_env_file,
    resolve_factory_credentials,
    resolve_factory_root,
)
from sandbox.config_store import CentralConfigStore
from sandbox import host_key
from sandbox.host_config._registry import FACTORY_REPOSITORY_SANDBOX_ENV
from sandbox.host_key import HostKeyError
from sandbox.infra_deploy import resolve_vps_ssh_config
from sandbox.projects._checkout import fetch_full_checkout
from sandbox.projects._gate import run_command
from sandbox.projects._github import get_default_branch_revision
from sandbox.projects._manifest import ProjectManifestStore, validate_repo_name
from sandbox.projects._receipts import InventoryReceiptStore
from sandbox.projects._redact import scrub
from sandbox.projects._remote_store import open_project_record_store
from sandbox.projects._registry import load_registry
from sandbox.projects._sandbox_guard import inside_sandbox
from sandbox.projects._verify import VerifyDeps, verify_project
from sandbox.projects._verify_report import VerifyFailure, render_report
from sandbox.staging_env import read_staging_env


def add_verify_parser(commands: Any) -> None:
    parser = commands.add_parser(
        "verify",
        help="Check a project's merged default-branch commit, deploy it, and record its verified features.",
        description=(
            "Check out the head of the project's default branch, run the common gate (install with the project's own "
            "package manager and lockfile, typecheck and production build), confirm the payload files match their "
            "package versions, report the Clean-Room Run as skipped while frozen by ADR 0144, deploy to the Staging "
            "Environment with deploy-app, and read "
            "/api/health. Only if all of that passes does it record each feature's installed version and the verified "
            "commit in the Project Feature Manifest. It needs the Factory Host's deploy credentials. It may run on an "
            "operator machine, a Factory Host, or a sandbox launched for the factory repository; project sandboxes "
            "are refused. With no feature, it verifies every factory package the project has installed."
        ),
    )
    parser.add_argument("repo", help="Bare GitHub repository name in GH_ORG_NAME.")
    parser.add_argument(
        "features",
        nargs="*",
        metavar="feature",
        help="Features to verify and record (default: every factory package the project has installed).",
    )
    parser.add_argument(
        "--org",
        default=None,
        help="GitHub organization hosting the repository and config store.",
    )
    parser.add_argument("--token", default=None, help="GitHub token (defaults to GH_TOKEN).")


def check_deploy_environment(
    environ: Mapping[str, str] | None = None,
    factory_root: Path | None = None,
    *,
    owner: str | None = None,
    repo: str | None = None,
    token: str | None = None,
    staging_reader=read_staging_env,
) -> None:
    """Require deploy access and refuse project sandboxes while permitting factory-repository sandboxes."""
    environ = os.environ if environ is None else environ
    if inside_sandbox(environ) and environ.get(FACTORY_REPOSITORY_SANDBOX_ENV) != "1":
        raise VerifyFailure(
            "preflight",
            "verify deploys with the Factory Host's credentials. Project sandboxes are "
            "refused; run verify on your operator machine or Factory Host. A sandbox "
            "launched for the factory repository may run verify.",
        )
    root = factory_root or resolve_factory_root()
    dotenv = parse_env_file(root / ".env") if (root / ".env").is_file() else {}
    try:
        resolve_factory_credentials(repo_root=root, env=dotenv, mutate_environ=True)
        ssh_config = resolve_vps_ssh_config(dotenv=dotenv)
        resolve_apps_base_domain(dotenv=dotenv)
        host_key.ensure_known_hosts(ssh_config)  # stop now, not after the gate, when the Factory Host key is not pinned
    except (ValueError, OSError, HostKeyError) as exc:
        raise VerifyFailure(
            "preflight",
            f"verify deploys, so it needs the Factory Host's deploy credentials: {exc}",
        ) from None
    if owner and repo and token:
        try:
            staging_reader(CentralConfigStore(owner, token), repo)
        except Exception as exc:  # noqa: BLE001 - preserve the reader's value-free diagnosis
            raise VerifyFailure("preflight", scrub(str(exc), (token,))) from None


def build_deps(owner: str, repo: str, token: str) -> VerifyDeps:
    return VerifyDeps(
        preflight=lambda: check_deploy_environment(owner=owner, repo=repo, token=token),
        head=lambda: get_default_branch_revision(owner, repo, token),
        fetch=lambda commit, dest: fetch_full_checkout(owner, repo, commit, token, dest),
        run=run_command,
        registry=load_registry(),
        manifests=ProjectManifestStore(open_project_record_store()),
        deploy=deploy_app,
        receipts=InventoryReceiptStore(),
        secrets=(token,),
    )


def run_verify(
    args: argparse.Namespace,
    credentials: Callable[[], tuple[str, str]],
    *,
    deps: VerifyDeps | None = None,
) -> int:
    repo = validate_repo_name(args.repo)
    owner, token = credentials()
    deps = deps or build_deps(owner, repo, token)
    report = verify_project(owner, repo, list(args.features), deps=deps)
    print(render_report(report))
    return report.exit_code
