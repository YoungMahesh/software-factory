from __future__ import annotations

import tarfile
import io
from pathlib import Path

import yaml

from sandbox.openshell._image import (
    DEFAULT_LAYERS,
    build_context,
    dockerfile,
    environment_fingerprint,
    local_image_tag,
    policy_text,
    published_repository,
    published_tag,
)


def test_dockerfile_uses_the_shared_manifest_and_non_root_home():
    text = dockerfile(layers=("t3_opencode", "browser", "t3_runtime", "modal_tooling"))
    for expected in (
        "FROM ubuntu:24.04",
        "openssh-server",
        "t3-0.1.15-linux-x64.tar.gz",
        "@openai/codex@0.171.0",
        "/usr/local/bin/t3",
        "COPY factory /tmp/factory",
        "openshell-startup.sh",
        "ENV HOME=/sandbox",
        "USER 1000:1000",
        "install -D -m 0755 /tmp/factory/shared/t3-wrapper.sh /usr/local/bin/t3",
        "libatomic1",
    ):
        assert expected in text
    assert "USER root" not in text
    assert "/opt/t3/t3 browser setup" not in text


def test_openshell_startup_disables_chromes_sandbox():
    startup = Path(__file__).parents[2] / "shared" / "openshell-startup.sh"
    assert 'T3CODE_SERVER_BROWSER_SANDBOX="${T3CODE_SERVER_BROWSER_SANDBOX:-0}"' in startup.read_text()


def test_openshell_policy_allows_the_pty_devices_t3_needs():
    policy = yaml.safe_load((Path(__file__).parents[2] / "shared" / "openshell-policy.yaml").read_text())
    read_write = set(policy["filesystem_policy"]["read_write"])
    assert {"/dev/pts", "/dev/ptmx"} <= read_write


def test_dockerfile_puts_the_sandbox_user_in_the_tty_group():
    text = dockerfile(layers=("t3_runtime",))
    assert "usermod -aG tty ubuntu" in text


def test_build_context_carries_the_dockerfile_and_manifest_sources():
    payload = build_context(layers=("t3_runtime",))
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        names = set(archive.getnames())
    assert "Dockerfile" in names
    assert "factory/shared/startup.sh" in names
    assert "factory/shared/openshell-startup.sh" in names
    assert "factory/shared/openshell-policy.yaml" not in names
    assert "factory/shared/image/manifest.yaml" in names
    assert "factory/scripts/setup.sh" in names


def test_a_local_tag_is_named_by_the_registry_digest():
    assert local_image_tag("sha256:" + "ab" * 32) == "software-factory-openshell:" + "ab" * 32


def test_the_build_context_holds_no_bytecode_or_os_metadata():
    with tarfile.open(fileobj=io.BytesIO(build_context()), mode="r:gz") as archive:
        names = archive.getnames()
    assert not [name for name in names if "__pycache__" in name or name.endswith((".pyc", ".DS_Store"))]


def test_the_fingerprint_follows_content_and_permissions_and_ignores_bytecode(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    startup = shared / "openshell-startup.sh"
    startup.write_text("echo one\n", encoding="utf-8")
    startup.chmod(0o755)
    sources = ((shared, "shared"),)
    first = environment_fingerprint(sources=sources)

    (shared / "__pycache__").mkdir()
    (shared / "__pycache__" / "helper.cpython-312.pyc").write_bytes(b"bytecode")
    assert environment_fingerprint(sources=sources) == first

    startup.write_text("echo two\n", encoding="utf-8")
    changed = environment_fingerprint(sources=sources)
    assert changed != first

    startup.chmod(0o644)
    assert environment_fingerprint(sources=sources) != changed


def test_the_fingerprint_names_the_layer_set_so_a_modal_variant_is_a_different_image():
    assert environment_fingerprint(layers=DEFAULT_LAYERS) != environment_fingerprint(layers=(*DEFAULT_LAYERS, "modal_tooling"))
    assert environment_fingerprint() == environment_fingerprint(layers=DEFAULT_LAYERS)


def test_published_names_use_the_lowercase_owner_and_the_fingerprint():
    assert published_repository("Example-Owner") == "ghcr.io/example-owner/software-factory-openshell"
    tag = published_tag()
    assert tag == f"env-{environment_fingerprint()}"
    assert len(tag) == len("env-") + 64


def test_editing_the_runtime_policy_selects_no_new_image(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "openshell-startup.sh").write_text("echo start\n", encoding="utf-8")
    policy = shared / "openshell-policy.yaml"
    policy.write_text("version: 1\n", encoding="utf-8")
    sources = ((shared, "shared"),)
    first = environment_fingerprint(sources=sources)

    policy.write_text("version: 2\n", encoding="utf-8")

    assert environment_fingerprint(sources=sources) == first


def test_the_policy_is_the_shared_openshell_policy_file():
    shared_policy = Path(__file__).parents[2] / "shared" / "openshell-policy.yaml"
    assert policy_text() == shared_policy.read_text(encoding="utf-8")
