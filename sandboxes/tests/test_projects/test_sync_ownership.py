"""`projects sync` never silently replaces a project's own file (ADR 0144 decision 4)."""

from __future__ import annotations

import hashlib
import json
import subprocess

import pytest
from projects_support import ROOT, write_tree
from sandbox.projects._cli import main as projects_main
from sandbox.projects._ownership import LEGACY_DIGESTS, has_factory_header, is_factory_file
from sandbox.projects._registry import load_registry, parse_registry
from sandbox.projects._sync import ProjectOwnedFilesError, SyncError, sync_project
from test_sync import HEADER, PAYLOADS, REGISTRY, REGISTRY_JSON, install, project_with, tree

COMPOSE_WITH_OWN_SERVICE = "services:\n  web:\n    image: my-app\n  worker:\n    image: my-app-worker\n    command: run-jobs\n"
FACTORY_DOCKERFILE = PAYLOADS["web"]["Dockerfile"]
FACTORY_COMPOSE = PAYLOADS["web"]["docker-compose.yml"]
DRIZZLE = "apps/web/drizzle.config.ts"


@pytest.fixture
def template_dir(tmp_path, monkeypatch):
    directory = tmp_path / "template"
    write_tree(directory, {"features.json": json.dumps(REGISTRY_JSON)})
    monkeypatch.setenv("APP_TEMPLATE_DIR", str(directory))
    return directory


def cli(project, *extra):
    return projects_main(["sync", "my-app", "--dir", str(project), *extra])


# --- the three cases ---------------------------------------------------------------------------------------------


def test_an_existing_file_identical_to_the_factorys_is_left_alone(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": FACTORY_DOCKERFILE})
    before = (project / "Dockerfile").stat().st_mtime_ns
    report = sync_project(project, REGISTRY)
    assert {c.path: c.status for c in report.changes}["Dockerfile"] == "same"
    assert (project / "Dockerfile").stat().st_mtime_ns == before


def test_a_differing_file_with_the_factory_header_is_a_normal_upgrade(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": HEADER + "FROM node:18\n", DRIZZLE: "// Factory-owned\nexport default 1;\n"})
    report = sync_project(project, REGISTRY)
    assert {c.path: c.status for c in report.changes}["Dockerfile"] == "updated"
    assert (project / "Dockerfile").read_text() == FACTORY_DOCKERFILE
    assert (project / DRIZZLE).read_text() == PAYLOADS["db"][DRIZZLE]


def test_a_differing_file_without_the_header_is_refused_by_name_and_nothing_is_written(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": "FROM my-own-base\n"})
    snapshot = tree(project)
    with pytest.raises(ProjectOwnedFilesError) as refusal:
        sync_project(project, REGISTRY)
    assert refusal.value.paths == ("Dockerfile",) and isinstance(refusal.value, SyncError)
    assert tree(project) == snapshot
    assert not (project / "docker-compose.yml").exists()


def test_a_mixed_run_writes_nothing_even_for_the_files_that_would_be_fine(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": HEADER + "FROM node:18\n",  # factory's older copy: would be updated
                         "docker-compose.yml": COMPOSE_WITH_OWN_SERVICE})  # project's own: refused
    snapshot = tree(project)
    with pytest.raises(ProjectOwnedFilesError) as refusal:
        sync_project(project, REGISTRY)
    assert refusal.value.paths == ("docker-compose.yml",)
    assert tree(project) == snapshot, "the updatable Dockerfile and the missing drizzle config were not written"
    assert not (project / DRIZZLE).exists()


def test_a_project_symlink_at_a_payload_path_is_the_projects_own_and_is_refused(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"mine.Dockerfile": "FROM scratch\n"})
    (project / "Dockerfile").symlink_to("mine.Dockerfile")
    with pytest.raises(ProjectOwnedFilesError):
        sync_project(project, REGISTRY)
    assert (project / "Dockerfile").is_symlink()


# --- --overwrite -------------------------------------------------------------------------------------------------


def test_overwrite_replaces_only_the_named_file(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": "FROM my-own-base\n", "docker-compose.yml": COMPOSE_WITH_OWN_SERVICE})
    with pytest.raises(ProjectOwnedFilesError) as refusal:
        sync_project(project, REGISTRY, overwrite=["Dockerfile"])
    assert refusal.value.paths == ("docker-compose.yml",)
    assert (project / "Dockerfile").read_text() == "FROM my-own-base\n", "a refused run wrote nothing"
    report = sync_project(project, REGISTRY, overwrite=["Dockerfile", "./docker-compose.yml"])
    assert {c.path: c.status for c in report.changes}["Dockerfile"] == "overwritten"
    assert (project / "Dockerfile").read_text() == FACTORY_DOCKERFILE
    assert (project / "docker-compose.yml").read_text() == FACTORY_COMPOSE


def test_overwrite_of_a_path_that_is_not_a_payload_file_is_an_error_and_writes_nothing(tmp_path):
    project = project_with(tmp_path)
    with pytest.raises(SyncError, match="--overwrite names README.md, which is not a payload file"):
        sync_project(project, REGISTRY, overwrite=["README.md"])
    with pytest.raises(SyncError, match="must stay inside the project"):
        sync_project(project, REGISTRY, overwrite=["../outside"])
    assert not (project / "Dockerfile").exists()


def test_overwrite_naming_a_file_that_is_fine_changes_nothing_extra(tmp_path):
    project = project_with(tmp_path)
    report = sync_project(project, REGISTRY, overwrite=["Dockerfile"])
    assert {c.path: c.status for c in report.changes}["Dockerfile"] == "added"


# --- the digests of released headerless files --------------------------------------------------------------------

# `web` 1.0.0 shipped these two without a header; the bodies are copied from the tag `app-template/web/v1.0.0`.
LEGACY_BODIES = {
    ".dockerignore": (".git\n.gitignore\nnode_modules\n**/node_modules\n.next\n**/.next\n.expo\n**/.expo\n"
                      "apps/mobile/android\napps/mobile/ios\n.env\n.env.*\n!.env.example\n.certs\n"),
    "pnpm-workspace.yaml": (
        "packages:\n  - 'apps/*'\n  - 'packages/*'\n\n"
        "# pnpm 12 reads build-script approval from allowBuilds (it replaced\n"
        "# onlyBuiltDependencies and ignoredBuiltDependencies) and fails an install that\n"
        "# leaves a dependency's build script undecided.\nallowBuilds:\n  esbuild: true\n  sharp: false\n"
        "  unrs-resolver: false\n"),
}


def released_text(tag: str, path: str) -> bytes | None:
    probe = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}"],
                           capture_output=True, check=False)
    if probe.returncode:
        return None
    shown = subprocess.run(["git", "-C", str(ROOT), "show", f"{tag}:{path}"], capture_output=True, check=False)
    return shown.stdout if shown.returncode == 0 else None


def test_the_digest_table_matches_the_released_files_when_the_repository_has_the_tags():
    checked = 0
    for path, digests in LEGACY_DIGESTS.items():
        body = released_text("app-template/web/v1.0.0", f"app-template/packages/web/payload/{path}")
        if body is None:
            continue
        assert hashlib.sha256(body).hexdigest() in digests, f"{path}: table digest differs from the released file"
        assert not has_factory_header(body), f"{path} had a header in its release, so it needs no digest"
        checked += 1
    if not checked:
        pytest.skip("tag app-template/web/v1.0.0 is not in this clone (shallow clone or no tags)")


def test_every_released_payload_file_without_a_header_is_in_the_digest_table():
    """The table covers every headerless file of every released package, not only `web` 1.0.0."""
    tags = subprocess.run(["git", "-C", str(ROOT), "tag", "--list", "app-template/*/v*"], capture_output=True,
                          text=True, check=False).stdout.split()
    if not tags:
        pytest.skip("no app-template/<feature>/v* tags in this clone")
    for tag in tags:
        listing = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "-r", "--name-only", tag, "--", "app-template/packages"],
                                 capture_output=True, text=True, check=False).stdout.split()
        for full in (name for name in listing if "/payload/" in name):
            path = full.split("/payload/", 1)[1]
            body = released_text(tag, full)
            assert body is not None
            if not has_factory_header(body):
                assert hashlib.sha256(body).hexdigest() in LEGACY_DIGESTS.get(path, frozenset()), f"{tag}: {path}"


def test_the_fixture_bodies_hash_to_the_digest_table_without_git():
    """Holds in a shallow clone too: the table is exactly the released files, and they have no header."""
    assert set(LEGACY_BODIES) == set(LEGACY_DIGESTS)
    for path, body in LEGACY_BODIES.items():
        assert hashlib.sha256(body.encode()).hexdigest() in LEGACY_DIGESTS[path]
        assert not has_factory_header(body.encode()) and is_factory_file(path, body.encode())


def test_the_fixture_bodies_equal_the_released_files_when_the_repository_has_the_tags():
    for path, body in LEGACY_BODIES.items():
        released = released_text("app-template/web/v1.0.0", f"app-template/packages/web/payload/{path}")
        if released is None:
            pytest.skip("tag app-template/web/v1.0.0 is not in this clone (shallow clone or no tags)")
        assert released == body.encode()


def test_a_digest_only_matches_its_own_path():
    assert not is_factory_file("Dockerfile", LEGACY_BODIES[".dockerignore"].encode())
    assert not is_factory_file("pnpm-workspace.yaml", LEGACY_BODIES[".dockerignore"].encode())


def test_the_repositorys_current_payload_files_are_each_headed_or_a_known_released_version():
    template = ROOT / "app-template"
    for feature in load_registry(template).features.values():
        if feature.source is None:
            continue
        for path in feature.payload:
            data = (template / feature.source / "payload" / path).read_bytes()
            assert is_factory_file(path, data), f"{feature.feature_id}: {path} has no Factory-owned header"


@pytest.mark.parametrize("path", sorted(LEGACY_BODIES))
def test_a_project_synced_before_the_headers_existed_is_not_blocked(tmp_path, path):
    """The released headerless file is recognized as the factory's; the same file edited is the project's own."""
    new = HEADER + "new content\n"
    project = project_with(tmp_path, database=False)
    install(project, "web", {"Dockerfile": FACTORY_DOCKERFILE, path: new})
    registry = parse_registry(json.dumps({"features": {"web": {
        "package": "@software-factory/web", "version": "1.0.0", "payload": ["Dockerfile", path]}}}))
    write_tree(project, {path: LEGACY_BODIES[path]})
    assert {c.path: c.status for c in sync_project(project, registry, check=True).changes}[path] == "differs"
    assert {c.path: c.status for c in sync_project(project, registry).changes}[path] == "updated"
    assert (project / path).read_text() == new
    write_tree(project, {path: LEGACY_BODIES[path] + "my-own-line\n"})
    with pytest.raises(ProjectOwnedFilesError):
        sync_project(project, registry)
    assert (project / path).read_text() == LEGACY_BODIES[path] + "my-own-line\n"


@pytest.mark.parametrize("data, expected", [
    (b"# Factory-owned (ADR 0137): synced\n# more\nFROM x\n", True),
    (b"# Local PostgreSQL.\n# Factory-owned: synced\nservices: {}\n", True),
    (b"// Factory-owned (ADR 0137)\nexport default {};\n", True),
    (b"\xef\xbb\xbf# Factory-owned\nx\n", True),
    (b"services: {}\n# Factory-owned\n", False),
    (b"\n# Factory-owned\n", False),
    (b"# my own compose file\nservices: {}\n", False),
    (b"FROM scratch\n", False),
    (b"", False),
    (b"\xff\xfe\x00binary", False),
])
def test_the_header_is_a_leading_comment_block_that_says_factory_owned(data, expected):
    assert has_factory_header(data) is expected


# --- --check and the command line --------------------------------------------------------------------------------


def test_check_reports_a_project_own_file_as_not_factory_and_changes_nothing(tmp_path):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": "FROM my-own-base\n", "docker-compose.yml": HEADER + "old\n"})
    snapshot = tree(project)
    report = sync_project(project, REGISTRY, check=True)
    assert {c.path: c.status for c in report.changes} == {
        "Dockerfile": "not-factory", "docker-compose.yml": "differs", DRIZZLE: "missing"}
    assert [c.path for c in report.not_factory] == ["Dockerfile"]
    assert tree(project) == snapshot


def test_cli_check_names_the_not_factory_file_apart_from_a_differing_one(tmp_path, template_dir, capsys):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": "FROM my-own-base\n", "docker-compose.yml": HEADER + "old\n"})
    assert cli(project, "--check") == 1
    out = capsys.readouterr().out
    assert "not-factory Dockerfile (web)" in out and "differs     docker-compose.yml (web)" in out
    assert "1 of them are not the factory's" in out and "--overwrite <path>" in out
    assert (project / "Dockerfile").read_text() == "FROM my-own-base\n"


def test_cli_check_with_overwrite_is_an_error(tmp_path, template_dir, capsys):
    project = project_with(tmp_path)
    assert cli(project, "--check", "--overwrite", "Dockerfile") == 1
    assert "--overwrite does nothing with --check" in capsys.readouterr().err


def test_cli_refusal_names_each_file_prints_what_to_do_and_exits_one(tmp_path, template_dir, capsys):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": "FROM my-own-base\n", "docker-compose.yml": COMPOSE_WITH_OWN_SERVICE})
    snapshot = tree(project)
    assert cli(project) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    err = captured.err
    assert "stopped before writing anything" in err and "  Dockerfile\n" in err and "  docker-compose.yml\n" in err
    assert "Move the project's own content into its own file, then run sync again" in err
    assert "modal-sandbox projects sync my-app --overwrite Dockerfile --overwrite docker-compose.yml" in err
    assert tree(project) == snapshot


def test_cli_overwrite_flag_is_repeatable_and_replaces_the_named_files(tmp_path, template_dir, capsys):
    project = project_with(tmp_path)
    write_tree(project, {"Dockerfile": "FROM my-own-base\n", "docker-compose.yml": COMPOSE_WITH_OWN_SERVICE})
    assert cli(project, "--overwrite", "Dockerfile", "--overwrite", "docker-compose.yml") == 0
    out = capsys.readouterr().out
    assert "overwritten Dockerfile (web)" in out and "overwritten docker-compose.yml (web)" in out
    assert (project / "Dockerfile").read_text() == FACTORY_DOCKERFILE
    assert cli(project, "--check") == 0


# --- the incident ------------------------------------------------------------------------------------------------


def test_an_existing_compose_file_with_the_projects_own_service_is_refused_and_left_untouched(tmp_path, template_dir, capsys):
    """The first connected project had its own docker-compose.yml with an extra service; sync replaced it silently."""
    project = project_with(tmp_path)
    compose = project / "docker-compose.yml"
    compose.write_bytes(COMPOSE_WITH_OWN_SERVICE.encode())
    original = compose.read_bytes()
    assert cli(project) == 1
    assert "docker-compose.yml" in capsys.readouterr().err
    assert compose.read_bytes() == original and b"worker" in original
    assert not (project / "Dockerfile").exists() and not (project / DRIZZLE).exists()
