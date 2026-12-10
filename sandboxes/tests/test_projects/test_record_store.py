"""The host-owned Project Store keeps the file contract used by manifests, comparisons, and decisions."""

from __future__ import annotations

import pytest
from sandbox.config_store import ConfigStoreHTTPError, StoredFile
from sandbox.factory_db import FactoryDatabase
from sandbox.projects._comparison_store import ComparisonStore
from sandbox.projects._manifest import ProjectManifestStore
from sandbox.projects._record_store import ProjectRecordStore


def store(tmp_path) -> ProjectRecordStore:
    return ProjectRecordStore(FactoryDatabase(tmp_path / "factory.db"))


def test_read_write_and_compare_and_swap(tmp_path):
    records = store(tmp_path)
    assert records.read("projects/my-app/features.yml") is None

    created = records.write("projects/my-app/features.yml", b"one", "create")
    assert records.read("projects/my-app/features.yml").content == b"one"
    assert records.read("projects/my-app/features.yml").sha == created.sha

    with pytest.raises(ConfigStoreHTTPError) as collision:
        records.write("projects/my-app/features.yml", b"two", "create")
    assert collision.value.status == 409

    with pytest.raises(ConfigStoreHTTPError):
        records.write(
            "projects/my-app/features.yml", b"two", "stale", expected_sha="wrong"
        )

    records.write(
        "projects/my-app/features.yml", b"two", "update", expected_sha=created.sha
    )
    assert records.read("projects/my-app/features.yml").content == b"two"


def test_only_project_and_environment_paths_are_allowed(tmp_path):
    records = store(tmp_path)
    for path in (
        "caddy/default/Caddyfile",
        "../secret",
        "/projects/x",
    ):
        with pytest.raises(ValueError):
            records.read(path)
    records.write("env/my-app/default.env", b"ciphertext", "create")
    assert records.read("env/my-app/default.env").content == b"ciphertext"


def test_directory_listing_matches_the_old_store_shape(tmp_path):
    records = store(tmp_path)
    records.write("projects/my-app/features.yml", b"f", "create")
    records.write("projects/my-app/comparison.yml", b"c", "create")
    records.write("projects/other-app/features.yml", b"f", "create")

    assert records.list_directory("projects") == [
        {"name": "my-app", "type": "dir"},
        {"name": "other-app", "type": "dir"},
    ]
    assert records.list_directory("projects/my-app") == [
        {"name": "comparison.yml", "type": "file"},
        {"name": "features.yml", "type": "file"},
    ]


def test_existing_manifest_and_comparison_stores_run_over_the_host_store(tmp_path):
    records = store(tmp_path)
    manifests = ProjectManifestStore(records)
    manifests.register("my-app")
    manifests.set_feature(
        "my-app", "web", {"version": "1.0.0", "verified_commit": "a" * 40}
    )
    stored, parsed = manifests.read("my-app")
    assert stored is not None and parsed.features["web"]["version"] == "1.0.0"

    comparisons = ComparisonStore(records)
    assert comparisons.read("my-app") == (None, None)


class FakeConfigStore:
    def __init__(self, files: dict[str, bytes]):
        self.files = {
            path: StoredFile(path, content, f"sha-{index}")
            for index, (path, content) in enumerate(files.items())
        }
        self.directories: dict[str, list[dict]] = {
            "projects": [
                {"name": "my-app", "type": "dir"},
                {"name": "other-app", "type": "dir"},
            ],
        }

    def read(self, path):
        return self.files.get(path)

    def list_directory(self, path):
        return self.directories.get(path, [])


def test_import_is_idempotent_and_reports_conflicts(tmp_path):
    records = store(tmp_path)
    config = FakeConfigStore(
        {
            "projects/my-app/features.yml": b"features",
            "projects/my-app/comparison.yml": b"comparison",
            "projects/other-app/features.yml": b"other",
        }
    )

    first = records.import_from(config)
    assert first.imported == 3 and first.skipped == 0 and first.conflicts == ()
    second = records.import_from(config)
    assert second.imported == 0 and second.skipped == 3 and second.conflicts == ()

    config.files["projects/my-app/features.yml"] = StoredFile(
        "projects/my-app/features.yml", b"changed", "sha-changed"
    )
    third = records.import_from(config)
    assert third.conflicts == ("projects/my-app/features.yml",)
    assert records.read("projects/my-app/features.yml").content == b"features"


def test_import_copies_environment_ciphertext_and_never_overwrites_a_host_copy(tmp_path):
    records = store(tmp_path)
    records.write("env/my-app/default.env", b"host-copy", "create")

    class TreeConfigStore:
        def __init__(self):
            self.files = {
                "env/my-app/default.env": b"old-copy",
                "env/my-app/staging.env": b"SOPS_CIPHERTEXT",
                "env/my-app/env.map": b"default.env=.env\n",
            }

        def list_tree(self):
            return [{"path": path, "type": "blob"} for path in self.files]

        def list_directory(self, path):
            return []

        def read(self, path):
            content = self.files.get(path)
            return StoredFile(path, content, f"sha-{path}") if content is not None else None

    config = TreeConfigStore()
    report = records.import_from(config)
    assert report.imported == 2 and report.conflicts == ("env/my-app/default.env",)
    assert records.read("env/my-app/default.env").content == b"host-copy"
    assert records.read("env/my-app/staging.env").content == b"SOPS_CIPHERTEXT"
    assert records.read("env/my-app/env.map").content == b"default.env=.env\n"
