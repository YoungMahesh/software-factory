"""Characterize the existing T3 release pins in both runtime images."""

from __future__ import annotations

import re
from pathlib import Path

from shared.image import T3_TAR_URL, T3_VERSION

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DOCKERFILE = ROOT / "sandboxes/automation-runtime/Dockerfile"


def test_current_t3_version_is_exported_by_the_sandbox_image():
    assert T3_VERSION == "0.1.11"
    assert T3_TAR_URL == (
        "https://github.com/pingdotgg/t3code/releases/download/v0.1.11/"
        "t3-0.1.11-linux-x64.tar.gz"
    )


def test_automation_runtime_checks_its_pinned_t3_release_checksum():
    dockerfile = RUNTIME_DOCKERFILE.read_text(encoding="utf-8")
    version = re.search(r"^ARG T3_VERSION=(.+)$", dockerfile, re.MULTILINE)
    checksum = re.search(r"^ARG T3_SHA256=(.+)$", dockerfile, re.MULTILINE)

    assert version is not None and version.group(1) == "0.1.11"
    assert checksum is not None
    assert checksum.group(1) == "2b691c07f5bcb5adea4a863d5324aae7db21bd6d82280cec7787836dcaa013e1"
    assert 't3-${T3_VERSION}-linux-x64.tar.gz' in dockerfile
    assert 'echo "${T3_SHA256}  /tmp/t3.tar.gz" | sha256sum -c -' in dockerfile
