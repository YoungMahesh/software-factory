"""`projects detect`: evidence from declared-and-imported libraries, stale and behind entries."""

from __future__ import annotations

import json

import pytest
from projects_support import (
    AUTH_PROJECT,
    DATABASE_PROJECT,
    ROOT,
    SHA,
    STORAGE_PROJECT,
    MemoryConfigStore,
    package_json,
    write_tree,
)
from sandbox.projects import ProjectManifestStore, parse_manifest, serialize_manifest
from sandbox.projects._cli import main as projects_main
from sandbox.projects._detect import build_report
from sandbox.projects._github import RemoteProjectRevision
from sandbox.projects._registry import load_registry, parse_registry
from sandbox.projects._scan import imported_packages, scan_checkout

REGISTRY = load_registry(ROOT / "app-template")


def detect(tmp_path, files, entries=None, registry=REGISTRY):
    used = scan_checkout(write_tree(tmp_path / "checkout", files))
    manifest = None
    if entries is not None:
        manifest = parse_manifest(serialize_manifest(entries))
    return build_report(repository="org/my-app", default_branch="main", commit=SHA,
                        manifest=manifest, registry=registry, used=used)


def entry(version="1.0.0"):
    return {"version": version, "verified_commit": SHA}


@pytest.mark.parametrize("files, feature, library", [
    (DATABASE_PROJECT, "database", "pg"),
    (AUTH_PROJECT, "auth", "better-auth"),
    (STORAGE_PROJECT, "object-storage", "@aws-sdk/client-s3"),
])
def test_declared_and_imported_client_library_evidences_the_service(tmp_path, files, feature, library):
    report = detect(tmp_path, files)
    assert [service.feature for service in report.services] == [feature]
    assert library in report.services[0].libraries
    assert report.services[0].adopted is False
    assert report.adopted == () and report.stale == () and report.unrecognized_libraries == ()


def test_each_service_is_reported_once_when_a_project_uses_all_three(tmp_path):
    files = {
        "package.json": package_json("pg", "better-auth", "@aws-sdk/client-s3"),
        "src/a.ts": "import 'pg'; import 'better-auth'; const s3 = require('@aws-sdk/client-s3');",
    }
    assert [s.feature for s in detect(tmp_path, files).services] == ["auth", "database", "object-storage"]


def test_placeholders_compose_services_and_unused_dependencies_are_not_evidence(tmp_path):
    report = detect(tmp_path, {
        "package.json": package_json("next", "pg", "better-auth", "@aws-sdk/client-s3"),
        ".env.example": "DATABASE_URL=postgres://localhost/db\nS3_BUCKET=bucket\nBETTER_AUTH_SECRET=x\n",
        "docker-compose.yml": "services:\n  db:\n    image: postgres:16\n  minio:\n    image: minio/minio\n",
        "src/page.tsx": "export default function Page() { return null }\n",
    })
    assert report.services == ()


def test_imports_in_test_source_comments_or_without_declaration_are_not_evidence(tmp_path):
    report = detect(tmp_path, {
        "package.json": package_json("pg", dev=("better-auth",)),
        "src/db.test.ts": "import { Pool } from 'pg';\n",
        "src/auth.spec.ts": "import 'better-auth';\n",
        "tests/helpers.ts": "import 'pg';\n",
        "__tests__/db.ts": "import 'pg';\n",
        "vitest.config.ts": "import 'pg';\n",
        "src/legacy.ts": "// import { Pool } from 'pg';\n/* const s = require('pg') */\nexport {};\n",
        "src/s3.ts": "import { S3Client } from '@aws-sdk/client-s3';\n",
        "node_modules/pg/index.js": "require('pg')\n",
    })
    assert report.services == ()


def test_library_is_evidence_when_declared_in_an_ancestor_package_json(tmp_path):
    report = detect(tmp_path, {
        "package.json": package_json("pg"),
        "apps/api/package.json": package_json("express"),
        "apps/api/src/db.ts": "import pg from 'pg';\n",
        "apps/worker/src/db.ts": "import 'drizzle-orm';\n",
    })
    assert [s.feature for s in report.services] == ["database"]
    assert report.services[0].files == ("apps/api/src/db.ts",)


def test_unrecognized_database_like_library_is_reported_not_counted(tmp_path):
    report = detect(tmp_path, {
        "package.json": package_json("mongoose", "lodash", "redis"),
        "src/db.ts": "import mongoose from 'mongoose';\nimport _ from 'lodash';\n",
    })
    assert report.services == ()
    assert [(u.library, u.suggested_feature) for u in report.unrecognized_libraries] == [("mongoose", "database")]


def test_adopted_features_stale_and_behind_entries(tmp_path):
    registry = parse_registry(json.dumps({"schemaVersion": 1, "features": {
        "web": {"version": "1.2.0", "package": "@scope/web", "libraries": []},
        "styling": {"version": "1.0.0", "package": "@scope/styling", "libraries": []},
        "auth": {"version": "1.0.0", "package": "@scope/auth", "libraries": ["better-auth"]},
        "database": {"version": "1.0.0", "package": "@scope/db", "libraries": ["pg"]},
        "object-storage": {"version": "1.0.0", "package": "@scope/storage", "libraries": ["minio"]},
    }}))
    report = detect(tmp_path, DATABASE_PROJECT, {
        "web": entry("1.1.0"), "database": entry(), "auth": entry(),
    }, registry)
    assert [a["feature"] for a in report.adopted] == ["web", "database", "auth"]
    assert [(b["feature"], b["recorded"], b["latest"]) for b in report.behind] == [("web", "1.1.0", "1.2.0")]
    assert [s["feature"] for s in report.stale] == ["auth"]
    assert report.services[0].adopted is True
    # Features the project never adopted are never reported behind or stale.
    assert "styling" not in {a["feature"] for a in report.adopted} and "object-storage" not in {
        item["feature"] for item in (*report.behind, *report.stale)}


def test_an_adopted_feature_is_still_evidenced_by_its_factory_package_import(tmp_path):
    report = detect(tmp_path, {
        "package.json": json.dumps({"dependencies": {"@repo/auth": "npm:@scope/auth@1.0.0"}}),
        "src/auth.ts": "export { handlers } from '@repo/auth/handlers';\n",
    }, {"auth": entry()})
    assert report.stale == ()
    assert report.services[0].libraries == ("@repo/auth",)
    assert report.unrecognized_libraries == ()


def test_legacy_and_unknown_entries_are_reported_without_stale_or_behind(tmp_path):
    report = detect(tmp_path, {"package.json": package_json()}, {"app-template": entry(), "teleporter": entry()})
    assert report.legacy_entries == ("app-template",)
    assert report.unknown_entries == ("teleporter",)
    assert report.adopted == report.stale == report.behind == ()


def test_unconnected_repository_is_reported_with_its_evidence(tmp_path):
    report = detect(tmp_path, DATABASE_PROJECT)
    assert report.connected is False


@pytest.mark.parametrize("source, expected", [
    ("import a from 'a'; import { b } from '@s/b/deep'; import './local'; import 'node:fs';", {"a", "@s/b"}),
    ("const c = require('c/sub'); const d = await import('d');", {"c", "d"}),
    ("export * from 'e'; export { x } from \"f\";\nimport type { T } from 'g';", {"e", "f", "g"}),
    ("import { @/x } from '@/lib/x'; import '#alias/y'; import '~/z';", set()),
    ("const url = 'https://x.dev/'; // import 'h'\nimport 'i';", {"i"}),
])
def test_import_extraction(source, expected):
    assert imported_packages(source) == expected


def _run_cli(monkeypatch, capsys, store, files, tmp_path, args=("--json",)):
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("GH_ORG_NAME", "factory-org")
    monkeypatch.setattr("sandbox.projects._cli.ProjectManifestStore", lambda _s: ProjectManifestStore(store))
    monkeypatch.setattr("sandbox.projects._cli.load_registry", lambda: REGISTRY)
    monkeypatch.setattr("sandbox.projects._cli.get_default_branch_revision",
                        lambda *a, **k: RemoteProjectRevision("main", SHA))
    seen = {}

    def fetch(owner, repo, commit, token, dest):
        seen.update(owner=owner, repo=repo, commit=commit, token=token)
        write_tree(dest, files)

    monkeypatch.setattr("sandbox.projects._cli.fetch_default_branch_checkout", fetch)
    status = projects_main(["detect", "my-app", *args])
    return status, capsys.readouterr().out, seen


def test_detect_command_prints_json_and_writes_nothing(monkeypatch, capsys, tmp_path):
    store = MemoryConfigStore()
    ProjectManifestStore(store).register("my-app")
    store.writes.clear()
    status, out, seen = _run_cli(monkeypatch, capsys, store, DATABASE_PROJECT, tmp_path)
    data = json.loads(out)
    assert status == 0
    assert seen == {"owner": "factory-org", "repo": "my-app", "commit": SHA, "token": "secret"}
    assert data["repository"] == "factory-org/my-app" and data["connected"] is True
    assert data["services"][0]["feature"] == "database"
    assert data["services"][0]["files"] == ["src/db.ts"]
    assert store.writes == []


def test_detect_command_text_output_names_services_and_follow_ups(monkeypatch, capsys, tmp_path):
    store = MemoryConfigStore()
    manager = ProjectManifestStore(store)
    manager.register("my-app")
    manager.set_feature("my-app", "auth", {"version": "1.0.0", "verified_commit": SHA})
    manager.set_feature("my-app", "app-template", {"version": "1.0.0", "verified_commit": SHA})
    status, out, _ = _run_cli(monkeypatch, capsys, store, DATABASE_PROJECT, tmp_path, args=())
    assert status == 0
    assert "database (not adopted): drizzle-orm, pg" in out
    assert "Stale entries" in out and "auth 1.0.0" in out
    assert "migrate-manifests" in out


def test_detect_command_refuses_a_repository_without_commits(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("GH_ORG_NAME", "factory-org")
    monkeypatch.setattr("sandbox.projects._cli.ProjectManifestStore", lambda _s: ProjectManifestStore(MemoryConfigStore()))
    monkeypatch.setattr("sandbox.projects._cli.load_registry", lambda: REGISTRY)
    monkeypatch.setattr("sandbox.projects._cli.get_default_branch_revision",
                        lambda *a, **k: RemoteProjectRevision("main", None))
    assert projects_main(["detect", "my-app"]) == 1
    assert "no commits" in capsys.readouterr().err
