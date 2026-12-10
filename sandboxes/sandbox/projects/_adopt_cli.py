"""`projects preview`, `projects approve`, and `projects import`: the guided skill's Project API steps."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from sandbox.apps._store import get_default_store
from sandbox.config_store import CentralConfigStore, ConfigStoreError
from sandbox.decisions import DecisionStore
from sandbox.projects._manifest import ProjectManifestStore, validate_repo_name
from sandbox.projects._remote_store import (
    RemoteProjectRecordStore,
    open_project_record_store,
)
from sandbox.projects._route_helpers import (
    ProjectAdoptionPayload,
    build_adoption_preview,
)


def add_adopt_parsers(commands: Any) -> None:
    preview = commands.add_parser(
        "preview",
        help="Show the exact adoption text and sha256 without writing anything.",
    )
    preview.add_argument("repo", help="Bare GitHub repository name in GH_ORG_NAME.")
    preview.add_argument("--feature", action="append", default=[], dest="features")
    preview.add_argument(
        "--signup-email", action="append", default=[], dest="signup_emails"
    )
    preview.add_argument(
        "--signup-open",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Open sign-up (default) or close it to the allowlist.",
    )
    preview.add_argument(
        "--json", action="store_true", help="Print the preview as JSON."
    )
    preview.add_argument(
        "--org", default=None, help="GitHub organization hosting the repository."
    )
    preview.add_argument(
        "--token", default=None, help="GitHub token (defaults to GH_TOKEN)."
    )

    approve = commands.add_parser(
        "approve",
        help="Record the operator's exact-text approval, then optionally stop before provisioning.",
    )
    approve.add_argument("repo", help="Bare GitHub repository name in GH_ORG_NAME.")
    approve.add_argument("--feature", action="append", default=[], dest="features")
    approve.add_argument(
        "--signup-email", action="append", default=[], dest="signup_emails"
    )
    approve.add_argument(
        "--signup-open",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Open sign-up (default) or close it to the allowlist.",
    )
    approve.add_argument(
        "--sha", required=True, help="The sha256 printed by `projects preview`."
    )
    approve.add_argument(
        "--pending", action="store_true", help="Save the decision without approving it."
    )
    approve.add_argument(
        "--json", action="store_true", help="Print the decision as JSON."
    )
    approve.add_argument(
        "--org", default=None, help="GitHub organization hosting the repository."
    )
    approve.add_argument(
        "--token", default=None, help="GitHub token (defaults to GH_TOKEN)."
    )

    import_records = commands.add_parser(
        "import",
        help="Import project records and environments from the Central Config Store into the Factory Host Project Store.",
    )
    import_records.add_argument(
        "--org", default=None, help="GitHub organization hosting the config store."
    )
    import_records.add_argument(
        "--token", default=None, help="GitHub token (defaults to GH_TOKEN)."
    )


def _payload(args: argparse.Namespace) -> ProjectAdoptionPayload:
    return ProjectAdoptionPayload(
        features=list(args.features),
        signup_emails=list(args.signup_emails),
        signup_open=args.signup_open,
    )


def _local_preview(repo: str, payload: ProjectAdoptionPayload, owner: str):
    manifests = ProjectManifestStore(open_project_record_store())
    stored, manifest = manifests.read(repo)
    if stored is None or manifest is None:
        raise ValueError(f"Project '{repo}' is not connected.")
    return build_adoption_preview(
        owner=owner, repo=repo, manifest_features=manifest.features, payload=payload
    )


def run_preview(args: argparse.Namespace, owner: str, token: str) -> int:
    del token
    repo = validate_repo_name(args.repo)
    records = open_project_record_store()
    if isinstance(records, RemoteProjectRecordStore):
        result = records.api(
            "POST",
            f"/api/projects/{repo}/decisions/preview",
            _payload(args).model_dump(),
        )
    else:
        plan, exact_text, sha, resources = _local_preview(repo, _payload(args), owner)
        result = {
            "repo": repo,
            "requested_features": list(plan.requested_features),
            "dependencies": list(plan.dependencies),
            "all_features": list(plan.all_features),
            "provisionable_features": list(plan.provisionable_features),
            "unverified_features": list(plan.unverified_features),
            "signup_emails": list(plan.signup_emails),
            "signup_open": not (
                args.signup_open is False
                or (args.signup_open is None and bool(args.signup_emails))
            ),
            "resources": resources,
            "exact_text": exact_text,
            "sha256": sha,
        }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(result.get("exact_text", ""))
        print(f"sha256: {result.get('sha256', '')}")
    return 0


def run_approve(args: argparse.Namespace, owner: str, token: str) -> int:
    del token
    repo = validate_repo_name(args.repo)
    records = open_project_record_store()
    if isinstance(records, RemoteProjectRecordStore):
        created = records.api(
            "POST",
            f"/api/projects/{repo}/decisions",
            _payload(args).model_dump(),
        )
        decision_id = str(created["id"])
        if created.get("sha256") != args.sha:
            raise ValueError(
                "The preview text changed; run `projects preview` again and review the new sha256."
            )
        if not args.pending:
            created = records.api(
                "POST",
                f"/api/decisions/{decision_id}/answer",
                {"decision": "approved", "expected_sha256": args.sha},
            )
    else:
        manifests = ProjectManifestStore(records)
        stored, manifest = manifests.read(repo)
        if stored is None or manifest is None:
            raise ValueError(f"Project '{repo}' is not connected.")
        plan, exact_text, sha, resources = build_adoption_preview(
            owner=owner,
            repo=repo,
            manifest_features=manifest.features,
            payload=_payload(args),
        )
        if sha != args.sha:
            raise ValueError(
                "The preview text changed; run `projects preview` again and review the new sha256."
            )
        decisions = DecisionStore(get_default_store().database)
        created_record = decisions.create(
            kind="project-feature-adoption",
            subject=repo,
            repo=repo,
            title=f"Adopt Factory Features for {repo}",
            exact_text=exact_text,
            details={
                "features": list(plan.all_features),
                "requested_features": list(plan.requested_features),
                "dependencies": list(plan.dependencies),
                "provisionable_features": list(plan.provisionable_features),
                "signup_emails": list(plan.signup_emails),
                "signup_open": not (
                    args.signup_open is False
                    or (args.signup_open is None and bool(args.signup_emails))
                ),
                "resources": resources,
            },
        )
        decision_id = created_record.id
        if not args.pending:
            decisions.answer(
                decision_id,
                decision="approved",
                expected_sha256=args.sha,
                answer_payload=dict(created_record.details),
            )
        created = {
            "id": decision_id,
            "state": "pending" if args.pending else "approved",
        }
    if args.json:
        print(json.dumps(created, indent=2))
    else:
        print(f"Decision {decision_id} is {'pending' if args.pending else 'approved'}.")
        if not args.pending:
            print(
                f"Next: modal-sandbox projects provision {repo} --decision {decision_id} --confirm {args.sha}"
            )
    return 0


def run_import(owner: str, token: str) -> int:
    records = open_project_record_store()
    try:
        if isinstance(records, RemoteProjectRecordStore):
            result = records.api("POST", "/api/project-records/import")
        else:
            report = records.import_from(CentralConfigStore(owner, token))
            result = {
                "imported": report.imported,
                "skipped": report.skipped,
                "conflicts": list(report.conflicts),
            }
    except (ConfigStoreError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(
        f"Imported {result.get('imported', 0)}, skipped {result.get('skipped', 0)}, "
        f"conflicts {len(result.get('conflicts') or [])}."
    )
    for path in result.get("conflicts") or ():
        print(f"  conflict: {path}", file=sys.stderr)
    return 0 if not result.get("conflicts") else 1
