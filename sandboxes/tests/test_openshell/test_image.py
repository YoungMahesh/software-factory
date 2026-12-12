from __future__ import annotations

import tarfile
import io
from pathlib import Path

import yaml

from sandbox.openshell._image import build_context, dockerfile, image_tag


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
    assert "factory/shared/openshell-policy.yaml" in names
    assert "factory/shared/image/manifest.yaml" in names
    assert "factory/scripts/setup.sh" in names


def test_image_tag_is_stable_and_sorts_layers():
    assert image_tag("abc", ("t3_runtime", "browser")) == "software-factory-openshell:abc-browser-t3_runtime"
