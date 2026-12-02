"""Command line for ``modal-sandbox projects provision``. It prints names and statuses, never values."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from sandbox.projects._provision import (
    PROVISIONABLE_FEATURES,
    ProvisionError,
    ProvisionReport,
    provision_project,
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
    parser.add_argument("features", nargs="+", metavar="feature",
                        help=f"Features to provision: {', '.join(PROVISIONABLE_FEATURES)}.")
    parser.add_argument("--signup-email", action="append", default=[], dest="signup_emails", metavar="EMAIL",
                        help="Email allowed to sign up (repeatable). Required for auth; written to SIGNUP_ALLOWLIST.")
    parser.add_argument("--overwrite", action="store_true",
                        help=f"Replace existing {STAGING_ENV_NAME} values for the keys this run provisions "
                             "(not BETTER_AUTH_SECRET).")
    parser.add_argument("--rotate-auth-secret", action="store_true",
                        help="Generate a new BETTER_AUTH_SECRET, replacing the existing one (signs everyone out).")
    parser.add_argument("--org", default=None, help="GitHub organization hosting the repository and config store.")
    parser.add_argument("--token", default=None, help="GitHub token (defaults to GH_TOKEN).")


def format_report(report: ProvisionReport) -> list[str]:
    lines = [f"Resource Plane Project: {report.resource_plane_project}"]
    lines += [f"  {r.kind} {r.name}: {'created' if r.created else 'already existed'}" for r in report.resources]
    merge = report.merge
    for label, keys in (("added", merge.added), ("replaced", merge.replaced)):
        if keys:
            lines.append(f"{STAGING_ENV_NAME} {label}: {', '.join(keys)}")
    if merge.kept:
        lines.append(f"{STAGING_ENV_NAME} kept existing values for: {', '.join(merge.kept)} (pass --overwrite to replace)")
    lines.append(f"Wrote {STAGING_ENV_NAME} to the Central Config Store." if report.wrote_staging_env
                 else f"{STAGING_ENV_NAME} already up to date; nothing written.")
    return lines


def run_provision(args: argparse.Namespace, owner: str, token: str, **overrides: Any) -> int:
    try:
        report = provision_project(
            args.repo, args.features, owner=owner, token=token, signup_emails=args.signup_emails,
            overwrite=args.overwrite, rotate_auth_secret=args.rotate_auth_secret, **overrides,
        )
    except (ProvisionError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print("\n".join(format_report(report)))
    return 0
