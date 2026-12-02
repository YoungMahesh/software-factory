"""Default-branch checkout for detection: only package manifests and source are kept, nothing escapes."""

from __future__ import annotations

import io
import tarfile

import pytest
from projects_support import ROOT, SHA, package_json, tarball
from sandbox.projects._checkout import extract_sources, fetch_default_branch_checkout
from sandbox.projects._github import ProjectGitHubError
from sandbox.projects._registry import (
    FeatureRegistryError,
    load_registry,
    parse_registry,
)
from sandbox.projects._scan import scan_checkout


def test_checkout_keeps_manifests_and_non_test_source_only(tmp_path):
    calls = []

    def download(owner, repo, commit, token):
        calls.append((owner, repo, commit, token))
        return tarball({
            "package.json": package_json("pg"),
            "src/db.ts": "import 'pg';\n",
            "src/db.test.ts": "import 'pg';\n",
            "README.md": "docs\n",
            ".env": "DATABASE_URL=secret\n",
            "node_modules/pg/index.js": "x\n",
            "tests/helper.ts": "x\n",
        })

    dest = fetch_default_branch_checkout("org", "my-app", SHA, "tok", tmp_path / "out", download)
    assert calls == [("org", "my-app", SHA, "tok")]
    kept = sorted(path.relative_to(dest).as_posix() for path in dest.rglob("*") if path.is_file())
    assert kept == ["package.json", "src/db.ts"]
    assert list(scan_checkout(dest)) == ["pg"]


def test_archive_members_cannot_escape_the_destination(tmp_path):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
        for name in ("top/../../escape.ts", "top/ok.ts"):
            info = tarfile.TarInfo(name)
            info.size = 1
            bundle.addfile(info, io.BytesIO(b"x"))
    extract_sources(buffer.getvalue(), tmp_path / "out")
    assert not (tmp_path / "escape.ts").exists()
    assert (tmp_path / "out" / "ok.ts").exists()


def test_unreadable_archive_is_reported(tmp_path):
    with pytest.raises(ProjectGitHubError):
        extract_sources(b"not a tarball", tmp_path)


def test_repository_registry_lists_the_recognized_libraries_for_each_detectable_service():
    registry = load_registry(ROOT / "app-template")
    assert {feature.feature_id for feature in registry.detectable()} == {"auth", "database", "object-storage"}
    assert registry.features["database"].alias == "@repo/db"
    assert registry.features["web"].alias == "@repo/web"
    assert registry.features["mobile"].alias is None


def test_malformed_registry_is_rejected():
    for content in ("{", '{"features": {}}', '{"features": {"web": {}}}'):
        with pytest.raises(FeatureRegistryError):
            parse_registry(content)
