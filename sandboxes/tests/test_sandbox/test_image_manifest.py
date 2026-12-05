"""The image manifest is the one authority for the Shared Base Image (ADR 0162)."""

from __future__ import annotations

import re
import tomllib
from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from shared.image._manifest import MANIFEST_PATH, Manifest
from shared.image._versions import VERSION_CONTEXT
from shared.yaml_loader import load_yaml_file, load_yaml_text

SANDBOXES = Path(__file__).resolve().parents[2]
REPO = SANDBOXES.parent
TEMPLATE_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def _manifest_data() -> dict:
    return deepcopy(load_yaml_file(MANIFEST_PATH))


def test_the_shipped_manifest_is_version_one():
    data = _manifest_data()
    assert data["version"] == 1
    assert Manifest.model_validate(data).version == 1


def test_a_duplicate_yaml_key_is_rejected():
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate key 'base'"):
        load_yaml_text("base: {}\nbase: {}\n")


def test_an_unknown_manifest_field_is_rejected():
    data = _manifest_data()
    data["base"]["unexpected"] = True
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        Manifest.model_validate(data)


def test_a_tool_source_must_exist():
    data = _manifest_data()
    data["base"]["tools"][0]["source"] = "shared/does-not-exist.sh"
    with pytest.raises(ValidationError, match="source not found"):
        Manifest.model_validate(data)


def test_an_unknown_version_reference_is_rejected():
    data = _manifest_data()
    data["base"]["install"][0]["major"] = "no_such_version"
    with pytest.raises(ValidationError, match="unknown version 'no_such_version'"):
        Manifest.model_validate(data)


def test_duplicate_layer_ids_are_rejected():
    data = _manifest_data()
    data["layers"][1]["id"] = data["layers"][0]["id"]
    with pytest.raises(ValidationError, match="duplicate layer id"):
        Manifest.model_validate(data)


def _template_commands(value) -> list[str]:
    if isinstance(value, dict):
        commands = [value["command"]] if value.get("kind") == "template" else []
        return commands + [
            text for child in value.values() for text in _template_commands(child)
        ]
    if isinstance(value, list):
        return [text for child in value for text in _template_commands(child)]
    return []


def test_every_template_placeholder_has_a_value():
    names = {
        name
        for command in _template_commands(_manifest_data())
        for name in TEMPLATE_RE.findall(command)
    }
    assert names
    assert names <= set(VERSION_CONTEXT)


def test_the_manifest_ships_with_the_package():
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert "*.yaml" in pyproject["tool"]["setuptools"]["package-data"]["shared.image"]
