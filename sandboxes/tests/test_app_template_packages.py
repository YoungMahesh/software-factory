"""Feature registry (app-template/features.json), package manifests and release workflow.

Spec: ADR 0135 (feature ids), ADR 0137 (prebuilt packages, release pipeline).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "app-template"
REGISTRY = json.loads((TEMPLATE / "features.json").read_text(encoding="utf-8"))
FEATURES: dict[str, dict] = REGISTRY["features"]
WORKFLOWS = REPO / ".github" / "workflows"

FEATURE_IDS = {"web", "styling", "auth", "database", "mobile", "agent-skills", "object-storage"}
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
PACKAGE_NAME = re.compile(r"^@[a-z0-9][a-z0-9-]*/[a-z][a-z0-9-]*$")
ENTRY_KEYS = {"package", "source", "version", "requires", "payload", "libraries"}


def test_registry_lists_exactly_the_feature_ids_of_adr_0135():
    assert REGISTRY["schemaVersion"] == 1
    assert set(FEATURES) == FEATURE_IDS


@pytest.mark.parametrize("feature_id", sorted(FEATURES))
def test_entry_schema(feature_id):
    entry = FEATURES[feature_id]
    assert set(entry) == ENTRY_KEYS
    assert SEMVER.match(entry["version"])
    assert entry["version"] == "1.0.0", "every feature starts at 1.0.0 (ADR 0139)"

    if entry["package"] is None:
        assert entry["source"] is None, "a feature without a package has no source directory"
    else:
        assert PACKAGE_NAME.match(entry["package"])
        assert re.fullmatch(r"packages/[a-z][a-z0-9-]*", entry["source"])

    for key in ("requires", "payload", "libraries"):
        assert isinstance(entry[key], list)
        assert all(isinstance(item, str) and item for item in entry[key])
        assert len(entry[key]) == len(set(entry[key])), f"{key} has duplicates"

    for path in entry["payload"]:
        parts = Path(path).parts
        assert not Path(path).is_absolute() and ".." not in parts, f"payload path must stay inside the project: {path}"


def test_package_names_and_sources_are_unique():
    packages = [e["package"] for e in FEATURES.values() if e["package"]]
    sources = [e["source"] for e in FEATURES.values() if e["source"]]
    assert len(packages) == len(set(packages))
    assert len(sources) == len(set(sources))
    assert len({name.split("/")[0] for name in packages}) == 1, "one npm scope for all packages"


def test_dependencies_resolve_and_are_acyclic():
    for feature_id, entry in FEATURES.items():
        assert feature_id not in entry["requires"]
        unknown = set(entry["requires"]) - set(FEATURES)
        assert not unknown, f"{feature_id} requires unknown features {unknown}"

    visiting: set[str] = set()
    done: set[str] = set()

    def visit(node: str) -> None:
        assert node not in visiting, f"dependency cycle through {node}"
        if node in done:
            return
        visiting.add(node)
        for dep in FEATURES[node]["requires"]:
            visit(dep)
        visiting.discard(node)
        done.add(node)

    for feature_id in FEATURES:
        visit(feature_id)


def test_contract_dependencies_of_adr_0135_and_0139():
    assert FEATURES["web"]["requires"] == []
    for feature_id in ("styling", "database", "mobile"):
        assert "web" in FEATURES[feature_id]["requires"]
    assert {"web", "database"} <= set(FEATURES["auth"]["requires"])


def _built_packages() -> list[tuple[str, dict]]:
    return [(fid, e) for fid, e in sorted(FEATURES.items()) if e["source"] and (TEMPLATE / e["source"] / "package.json").exists()]


def test_the_packages_of_this_slice_exist():
    assert {fid for fid, _ in _built_packages()} >= {"web", "database", "object-storage"}


@pytest.mark.parametrize("feature_id,entry", _built_packages())
def test_package_manifest_matches_registry_and_ships_prebuilt_output(feature_id, entry):
    manifest = json.loads((TEMPLATE / entry["source"] / "package.json").read_text(encoding="utf-8"))
    assert manifest["name"] == entry["package"]
    assert manifest["version"] == entry["version"]
    assert not manifest.get("private"), "a published package cannot be private"
    assert manifest["type"] == "module"
    assert manifest["files"] and "src" not in manifest["files"]
    assert "dist" in manifest["files"]
    assert manifest["scripts"]["prepack"], "prepack builds so a tarball is never stale"

    declared = json.dumps({k: manifest.get(k) for k in ("main", "types", "exports")})
    assert ".ts\"" not in declared.replace(".d.ts\"", ""), "entry points must be compiled output, not .ts source"
    assert "./src/" not in declared
    assert "./dist/" in declared

    config = json.loads((TEMPLATE / entry["source"] / "tsconfig.build.json").read_text(encoding="utf-8"))
    own = json.loads((TEMPLATE / entry["source"] / "tsconfig.json").read_text(encoding="utf-8"))
    assert own["compilerOptions"]["module"] == "NodeNext"
    assert own["compilerOptions"]["moduleResolution"] == "NodeNext"
    assert own["compilerOptions"]["declaration"] is True
    assert config["compilerOptions"]["outDir"] == "dist"


@pytest.mark.parametrize("feature_id,entry", _built_packages())
def test_package_source_uses_explicit_js_specifiers(feature_id, entry):
    relative_import = re.compile(r"""from\s+["'](\.{1,2}/[^"']+)["']""")
    for source in (TEMPLATE / entry["source"] / "src").rglob("*.ts"):
        for specifier in relative_import.findall(source.read_text(encoding="utf-8")):
            assert specifier.endswith(".js"), f"{source.relative_to(REPO)}: {specifier} needs an explicit .js specifier"


def test_object_storage_payload_is_shipped_and_pins_its_image():
    entry = FEATURES["object-storage"]
    package = TEMPLATE / entry["source"]
    manifest = json.loads((package / "package.json").read_text(encoding="utf-8"))
    assert "payload" in manifest["files"], "the payload folder must be in the tarball"
    assert entry["payload"], "the registry lists the files the sync command copies in"
    for path in entry["payload"]:
        assert (package / "payload" / path).is_file(), f"registry payload {path} is missing from payload/"
    compose = (package / "payload" / "docker-compose.storage.yml").read_text(encoding="utf-8")
    images = re.findall(r"^\s*image:\s*(\S+)", compose, flags=re.MULTILINE)
    assert images and all(re.fullmatch(r"[\w./-]+:\d+(\.\d+)*", image) for image in images), "pin an image tag, not latest"
    assert "latest" not in compose


def test_existing_template_and_create_app_are_untouched_by_the_new_packages():
    """create-app copies only theme and types, so the new packages never reach a scaffolded project."""
    scaffolder = (REPO / "sandboxes/sandbox/app_scaffolder/_template.py").read_text(encoding="utf-8")
    assert 'template_dir / "packages" / "theme"' in scaffolder
    assert 'template_dir / "packages" / "types"' in scaffolder
    assert '"packages" / "web"' not in scaffolder and '"packages" / "db"' not in scaffolder


# --- release workflow -----------------------------------------------------------------------


def _release() -> tuple[dict, str]:
    text = (WORKFLOWS / "app-template-release.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text), text


def test_release_workflow_triggers_only_on_package_tags():
    workflow, _ = _release()
    triggers = workflow.get(True) or workflow.get("on")
    assert set(triggers) == {"push"}, "tags only: no manual or branch trigger can publish"
    assert set(triggers["push"]) == {"tags"}
    (pattern,) = triggers["push"]["tags"]
    assert pattern.startswith("app-template/*/v")


def test_release_workflow_publishes_as_dry_run_unless_a_variable_enables_it():
    workflow, text = _release()
    steps = workflow["jobs"]["release"]["steps"]
    publish = [s for s in steps if "npm publish" in s.get("run", "")]
    assert len(publish) == 1, "exactly one publish step"
    script = publish[0]["run"]
    assert "--provenance" in script and "--access public" in script
    assert "--dry-run" in script
    assert publish[0]["env"]["PUBLISH_ENABLED"] == "${{ vars.APP_TEMPLATE_NPM_PUBLISH }}"
    # The dry-run flag is added in every case except the variable being exactly "true".
    assert '[[ "$PUBLISH_ENABLED" != "true" ]]' in script
    assert script.index("--dry-run") < script.index("npm publish")
    # Publishing stays disabled in this repository: nothing may set the variable to true.
    assert not re.search(r"APP_TEMPLATE_NPM_PUBLISH\s*[:=]\s*[\"']?true", text)
    uncommented = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert uncommented.count("npm publish") == 1


def test_release_workflow_builds_tests_and_asserts_prebuilt_before_publishing():
    workflow, _ = _release()
    runs = [s.get("run", "") for s in workflow["jobs"]["release"]["steps"]]
    joined = "\n".join(runs)
    order = [joined.index(marker) for marker in ("--frozen-lockfile", "typecheck", "pnpm test", "pnpm pack", "assert-prebuilt", "npm publish")]
    assert order == sorted(order)
    permissions = workflow["jobs"]["release"]["permissions"]
    assert permissions["id-token"] == "write" and permissions["contents"] == "read"
