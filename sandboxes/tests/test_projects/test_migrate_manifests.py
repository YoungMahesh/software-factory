"""`projects migrate-manifests`: app-template entries become feature entries from the release tag tree."""

from __future__ import annotations

import subprocess
from functools import partial

import pytest
from projects_support import ROOT, SHA, MemoryConfigStore, write_tree
from sandbox.config_store import StoredFile
from sandbox.projects import ProjectManifestStore, parse_manifest, serialize_manifest
from sandbox.projects._cli import main as projects_main
from sandbox.projects._legacy import (
    contained_features,
    migrate_manifests,
    tag_tree_paths,
)
from sandbox.projects._registry import load_registry

REGISTRY = load_registry(ROOT / "app-template")
RELEASE_1_0_0 = [
    "README.md", "VERSION", "base/Dockerfile", "base/package.json", "apps/web/base/src/app/page.tsx",
    "apps/web/overlay-db/src/db.ts", "apps/web/overlay-auth/src/auth.ts", "apps/mobile/base/app.json",
    "apps/mobile/overlay-auth/app.tsx", "packages/theme/src/index.ts", "packages/types/src/index.ts",
    "skills-starter/AGENTS.md", "skills.json",
]
ALL_BUT_STORAGE = ["web", "styling", "auth", "database", "mobile", "agent-skills"]
LEGACY = {"version": "1.0.0", "verified_commit": "b" * 40}


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def factory(tmp_path):
    """A factory repository with an immutable app-template/v1.0.0 tag and later, different content."""
    root = tmp_path / "factory"
    write_tree(root, {f"app-template/{path}": "x\n" for path in RELEASE_1_0_0})
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    git(root, "add", "app-template")
    git(root, "commit", "-m", "release 1.0.0")
    git(root, "tag", "app-template/v1.0.0")
    write_tree(root, {"app-template/packages/storage/package.json": "{}\n", "app-template/features.json": "{}\n"})
    git(root, "add", "app-template")
    git(root, "commit", "-m", "later work")
    return root


def put(store, repo, features):
    path = f"projects/{repo}/features.yml"
    store.files[path] = StoredFile(path, serialize_manifest(features), f"seed-{repo}-{len(store.files)}-{id(features)}")


def features_of(store, repo):
    return parse_manifest(store.files[f"projects/{repo}/features.yml"].content).features


def test_tag_tree_lists_the_release_content_not_later_commits(factory):
    paths = tag_tree_paths("app-template/v1.0.0", factory)
    assert "base/Dockerfile" in paths and "packages/storage/package.json" not in paths
    assert contained_features(paths, REGISTRY) == ALL_BUT_STORAGE


def test_missing_release_tag_fails_with_a_fetch_hint(factory):
    with pytest.raises(ValueError, match="Fetch the factory repository's tags"):
        tag_tree_paths("app-template/v9.9.9", factory)


def test_entry_becomes_one_entry_per_contained_feature_keeping_verified_commit(factory):
    store = MemoryConfigStore()
    put(store, "my-app", {"app-template": LEGACY})
    report = migrate_manifests(ProjectManifestStore(store), REGISTRY, read_tree=partial(tag_tree_paths, factory_root=factory))
    assert [(o.repo, o.status) for o in report.outcomes] == [("my-app", "migrated")]
    assert features_of(store, "my-app") == {
        feature: {"version": "1.0.0", "verified_commit": "b" * 40} for feature in ALL_BUT_STORAGE
    }
    assert "object-storage" not in features_of(store, "my-app")


def test_repeat_run_is_a_no_op_and_writes_nothing(factory):
    store = MemoryConfigStore()
    put(store, "my-app", {"app-template": LEGACY})
    manifests = ProjectManifestStore(store)
    read_tree = partial(tag_tree_paths, factory_root=factory)
    migrate_manifests(manifests, REGISTRY, read_tree=read_tree)
    after_first = dict(store.files)
    writes = len(store.writes)
    again = migrate_manifests(manifests, REGISTRY, read_tree=read_tree)
    assert [o.status for o in again.outcomes] == ["unchanged"]
    assert store.files == after_first and len(store.writes) == writes


def test_other_entries_and_other_projects_are_not_touched(factory):
    store = MemoryConfigStore()
    other = {"version": "1.0.0", "verified_commit": "c" * 40}
    put(store, "my-app", {"app-template": LEGACY, "object-storage": other, "database": {"version": "1.0.0", "verified_commit": "d" * 40}})
    put(store, "other-app", {"auth": other})
    put(store, "empty-app", {})
    untouched = {key: store.files[key] for key in ("projects/other-app/features.yml", "projects/empty-app/features.yml")}
    migrate_manifests(ProjectManifestStore(store), REGISTRY, read_tree=partial(tag_tree_paths, factory_root=factory))
    migrated = features_of(store, "my-app")
    assert migrated["object-storage"] == other
    assert migrated["database"]["verified_commit"] == "d" * 40  # an existing entry wins over the translation
    assert "app-template" not in migrated and migrated["web"]["verified_commit"] == "b" * 40
    assert {key: store.files[key] for key in untouched} == untouched
    assert store.writes == ["projects/my-app/features.yml"]


def test_named_repositories_limit_the_migration_and_dry_run_writes_nothing(factory):
    store = MemoryConfigStore()
    put(store, "my-app", {"app-template": LEGACY})
    put(store, "second-app", {"app-template": LEGACY})
    read_tree = partial(tag_tree_paths, factory_root=factory)
    dry = migrate_manifests(ProjectManifestStore(store), REGISTRY, repos=["my-app"], dry_run=True, read_tree=read_tree)
    assert dry.outcomes[0].added == tuple(ALL_BUT_STORAGE) and store.writes == []
    migrate_manifests(ProjectManifestStore(store), REGISTRY, repos=["my-app"], read_tree=read_tree)
    assert "app-template" not in features_of(store, "my-app")
    assert "app-template" in features_of(store, "second-app")


def test_an_untranslatable_entry_is_reported_and_other_projects_still_migrate(factory):
    store = MemoryConfigStore()
    put(store, "a-app", {"app-template": {"version": "9.9.9", "verified_commit": SHA}})
    put(store, "b-app", {"app-template": LEGACY})
    report = migrate_manifests(ProjectManifestStore(store), REGISTRY, read_tree=partial(tag_tree_paths, factory_root=factory))
    assert [o.status for o in report.outcomes] == ["error", "migrated"]
    assert report.failed and "app-template/v9.9.9" in report.outcomes[0].message
    assert "app-template" in features_of(store, "a-app")


def test_concurrent_edit_during_migration_is_merged_not_overwritten(factory):
    store = MemoryConfigStore()
    put(store, "my-app", {"app-template": LEGACY})
    manifests = ProjectManifestStore(store)
    original_write = store.write
    late = {"version": "1.0.0", "verified_commit": "e" * 40}

    def racing_write(path, content, message, *, expected_sha=None):
        store.write = original_write
        put(store, "my-app", {"app-template": LEGACY, "object-storage": late})
        return original_write(path, content, message, expected_sha=expected_sha)

    store.write = racing_write
    migrate_manifests(manifests, REGISTRY, read_tree=partial(tag_tree_paths, factory_root=factory))
    assert features_of(store, "my-app")["object-storage"] == late
    assert "app-template" not in features_of(store, "my-app")


def test_command_migrates_every_connected_project(factory, monkeypatch, capsys):
    store = MemoryConfigStore()
    put(store, "my-app", {"app-template": LEGACY})
    put(store, "plain-app", {})
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("GH_ORG_NAME", "factory-org")
    monkeypatch.setattr("sandbox.projects._cli.ProjectManifestStore", lambda _s: ProjectManifestStore(store))
    monkeypatch.setattr("sandbox.projects._cli.load_registry", lambda: REGISTRY)
    monkeypatch.setattr("sandbox.projects._legacy.resolve_factory_root", lambda: factory)
    assert projects_main(["migrate-manifests", "--dry-run"]) == 0
    assert store.writes == []
    assert projects_main(["migrate-manifests"]) == 0
    out = capsys.readouterr().out
    assert "my-app: migrated app-template into web, styling, auth, database, mobile, agent-skills" in out
    assert "plain-app: nothing to migrate" in out
    assert projects_main(["migrate-manifests"]) == 0
    assert store.writes == ["projects/my-app/features.yml"]


def test_command_exits_nonzero_when_a_repository_is_not_connected(monkeypatch, capsys):
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("GH_ORG_NAME", "factory-org")
    monkeypatch.setattr("sandbox.projects._cli.ProjectManifestStore", lambda _s: ProjectManifestStore(MemoryConfigStore()))
    monkeypatch.setattr("sandbox.projects._cli.load_registry", lambda: REGISTRY)
    assert projects_main(["migrate-manifests", "ghost-app"]) == 1
    assert "not a connected Factory Project" in capsys.readouterr().out
