"""Command line for ``modal-sandbox projects provision``. It prints names and statuses, never values."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from sandbox.config_store import CentralConfigStore, ConfigStoreError
from sandbox.decisions import DecisionError, DecisionStore
from sandbox.projects._manifest import ProjectManifestStore, validate_repo_name
from sandbox.projects._provision import (
    PROVISIONABLE_FEATURES,
    ProvisionError,
    ProvisionReport,
    normalize_signup_emails,
    provision_project,
)
from sandbox.projects._remote_store import (
    RemoteProjectRecordStore,
    open_project_record_store,
)
from sandbox.staging_env import STAGING_ENV_NAME


def add_provision_parser(commands: Any) -> None:
    parser = commands.add_parser(
        "provision",
        help="Create a connected project's Resource Plane resources and record their Staging Credentials.",
        description=(
            f"Create the resources a connected project needs in a Resource Plane Project named after the repository, "
            f"and write their credentials to {STAGING_ENV_NAME} in the Central Config Store (never to a local .env). "
            "Running it again returns the existing resources and leaves existing values unchanged unless asked."
        ),
    )
    parser.add_argument("repo", help="Bare GitHub repository name in GH_ORG_NAME.")
    parser.add_argument(
        "features",
        nargs="*",
        metavar="feature",
        help=f"Features to provision: {', '.join(PROVISIONABLE_FEATURES)}.",
    )
    parser.add_argument(
        "--decision",
        default=None,
        metavar="DECISION_ID",
        help="Approved decision record ID in decisions/<id>.yml authorizing provisioning.",
    )
    parser.add_argument(
        "--confirm",
        default=None,
        metavar="SHA256",
        help="Optional sha256 digest that must match the decision's exact text.",
    )
    parser.add_argument(
        "--signup-email",
        action="append",
        default=[],
        dest="signup_emails",
        metavar="EMAIL",
        help="Email allowed to sign up when sign-up is closed (repeatable); written to SIGNUP_ALLOWLIST.",
    )
    parser.add_argument(
        "--signup-open",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Open sign-up for any email in staging (default for new auth: open; an existing "
        "setting is preserved). Use --no-signup-open with --signup-email to restrict it.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help=f"Replace existing {STAGING_ENV_NAME} values for the keys this run provisions (not BETTER_AUTH_SECRET).",
    )
    parser.add_argument(
        "--rotate-auth-secret",
        action="store_true",
        help="Generate a new BETTER_AUTH_SECRET, replacing the existing one (signs everyone out).",
    )
    parser.add_argument(
        "--org",
        default=None,
        help="GitHub organization hosting the repository and config store.",
    )
    parser.add_argument("--token", default=None, help="GitHub token (defaults to GH_TOKEN).")
    parser.set_defaults(provision_parser=parser)


def format_report(report: ProvisionReport) -> list[str]:
    lines = [f"Resource Plane Project: {report.resource_plane_project}"]
    lines += [f"  {r.kind} {r.name}: {'created' if r.created else 'already existed'}" for r in report.resources]
    merge = report.merge
    for label, keys in (("added", merge.added), ("replaced", merge.replaced)):
        if keys:
            lines.append(f"{STAGING_ENV_NAME} {label}: {', '.join(keys)}")
    if merge.kept:
        lines.append(
            f"{STAGING_ENV_NAME} kept existing values for: {', '.join(merge.kept)} (pass --overwrite to replace)"
        )
    lines.append(
        f"Wrote {STAGING_ENV_NAME} to the Central Config Store."
        if report.wrote_staging_env
        else f"{STAGING_ENV_NAME} already up to date; nothing written."
    )
    return lines


def _resolve_from_decision(
    args: argparse.Namespace,
    *,
    owner: str,
    token: str,
    decision_store: DecisionStore | None,
    record_store: Any | None = None,
) -> tuple[list[str], list[str]] | None:
    repo = validate_repo_name(args.repo)
    ds = decision_store or DecisionStore(record_store or CentralConfigStore(owner, token))
    decision = ds.require_approved(
        args.decision,
        expected_kind="project-feature-adoption",
        expected_repo=repo,
        expected_sha256=getattr(args, "confirm", None),
    )
    payload = decision.answer or decision.details or {}
    approved_features = [str(f).strip() for f in (payload.get("features") or ()) if str(f).strip()]
    approved_emails = [str(e).strip() for e in (payload.get("signup_emails") or ()) if str(e).strip()]
    if args.features:
        cli_features = list(dict.fromkeys(f.strip() for f in args.features if f.strip()))
        allowed_provisionable = [f for f in approved_features if f in PROVISIONABLE_FEATURES]
        if set(cli_features) != set(approved_features) and set(cli_features) != set(allowed_provisionable):
            raise ProvisionError(f"Requested features do not match approved decision '{decision.id}'.")
    if args.signup_emails:
        if normalize_signup_emails(args.signup_emails) != normalize_signup_emails(approved_emails):
            raise ProvisionError(f"Requested --signup-email values do not match approved decision '{decision.id}'.")
    plan_features = [f for f in approved_features if f in PROVISIONABLE_FEATURES]
    if not plan_features:
        return None
    return plan_features, approved_emails


def _format_api_report(result: dict[str, Any]) -> list[str]:
    lines = [f"Resource Plane Project: {result.get('resource_plane_project') or result.get('repo')}"]
    for resource in result.get("resources") or ():
        state = "created" if resource.get("created") else "already existed"
        lines.append(f"  {resource.get('kind')} {resource.get('name')}: {state}")
    for key in ("added_keys", "replaced_keys"):
        values = result.get(key) or []
        if values:
            lines.append(f"{STAGING_ENV_NAME} {key.removesuffix('_keys')}: {', '.join(values)}")
    kept = result.get("kept_keys") or []
    if kept:
        lines.append(f"{STAGING_ENV_NAME} kept existing values for: {', '.join(kept)} (pass --overwrite to replace)")
    lines.append(
        f"Wrote {STAGING_ENV_NAME} to the Central Config Store."
        if result.get("wrote_staging_env")
        else f"{STAGING_ENV_NAME} already up to date; nothing written."
    )
    return lines


def _remote_provision(store: RemoteProjectRecordStore, args: argparse.Namespace, *, repo: str) -> int:
    decision_id = getattr(args, "decision", None)
    if decision_id:
        result = store.api(
            "POST",
            f"/api/projects/{repo}/provision",
            {
                "decision_id": decision_id,
                "expected_sha256": getattr(args, "confirm", None),
                "overwrite": args.overwrite,
                "rotate_auth_secret": args.rotate_auth_secret,
            },
        )
    else:
        result = store.api(
            "POST",
            f"/api/projects/{repo}/provision-direct",
            {
                "features": list(args.features),
                "signup_emails": list(args.signup_emails),
                "signup_open": getattr(args, "signup_open", None),
                "overwrite": args.overwrite,
                "rotate_auth_secret": args.rotate_auth_secret,
            },
        )
    print("\n".join(_format_api_report(result)))
    return 0


def run_provision(args: argparse.Namespace, owner: str, token: str, **overrides: Any) -> int:
    decision_store = overrides.pop("decision_store", None)
    record_store = overrides.pop("record_store", None)
    decision_id = getattr(args, "decision", None)
    confirm = getattr(args, "confirm", None)
    if not args.features and not decision_id:
        parser = getattr(args, "provision_parser", None)
        if parser is not None:
            parser.error("provide at least one feature or --decision <id>.")
        raise SystemExit(2)
    try:
        if record_store is None and decision_store is None:
            try:
                record_store = open_project_record_store()
            except ConfigStoreError:
                record_store = None
        if isinstance(record_store, RemoteProjectRecordStore) and decision_store is None:
            return _remote_provision(record_store, args, repo=validate_repo_name(args.repo))
        if decision_id:
            resolved = _resolve_from_decision(
                args,
                owner=owner,
                token=token,
                decision_store=decision_store,
                record_store=record_store,
            )
            if resolved is None:
                print(
                    f"Approved decision {decision_id} has no Resource Plane features to provision; {STAGING_ENV_NAME} unchanged."
                )
                return 0
            features, signup_emails = resolved
        else:
            if confirm:
                raise ProvisionError("--confirm requires --decision.")
            features, signup_emails = list(args.features), list(args.signup_emails)
        report = provision_project(
            args.repo,
            features,
            owner=owner,
            token=token,
            signup_emails=signup_emails,
            signup_open=getattr(args, "signup_open", None),
            overwrite=args.overwrite,
            rotate_auth_secret=args.rotate_auth_secret,
            store=CentralConfigStore(owner, token),
            manifests=ProjectManifestStore(record_store) if record_store is not None else None,
            **overrides,
        )
    except (
        ProvisionError,
        DecisionError,
        ConfigStoreError,
        ValueError,
        RuntimeError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print("\n".join(format_report(report)))
    return 0
