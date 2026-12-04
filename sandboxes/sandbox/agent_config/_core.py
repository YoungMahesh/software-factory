"""Built-in Default loading, validation, and section resolution."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import yaml
from pydantic import ValidationError

from ._models import REGISTRY, SECTION_MODELS

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "shared" / "agent-config.yaml"


class _UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that refuses silent duplicate mapping keys."""


def _construct_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError("while constructing a mapping", node.start_mark,
                f"duplicate key {key!r}", key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def section_hash(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def load_default() -> dict[str, dict[str, Any]]:
    data = yaml.load(DEFAULT_PATH.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    return validate_document(data)


def parse_yaml(text: str):
    return yaml.load(text, Loader=_UniqueKeyLoader)


def _validate_providers(data: dict[str, Any]) -> None:
    from sandbox.providers import ids

    known = set(ids())
    subagents = data.get("subagents", {})
    for role_name, role in subagents.get("roles", {}).items():
        entries = [role.get("delegate", {})] + role.get("fallback", [])
        for entry in entries:
            if entry.get("provider") not in known:
                raise ValueError(f"subagents.roles.{role_name}: unknown provider {entry.get('provider')!r}")
    for index, rule in enumerate(data.get("fallback", {}).get("rules", [])):
        if rule.get("provider") not in known:
            raise ValueError(f"fallback.rules.{index}: unknown provider {rule.get('provider')!r}")


def _validate_secret_refs(value: Any, path: str = "opencode") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"headers", "env", "environment"}:
                values = child if isinstance(child, list) else child.values() if isinstance(child, dict) else [child]
                for secret in values:
                    if isinstance(secret, str) and not re.fullmatch(r"\{env:[A-Za-z_][A-Za-z0-9_]*\}", secret):
                        raise ValueError(f"{path}.{key}: secret values must use {{env:NAME}} references")
            _validate_secret_refs(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _validate_secret_refs(child, f"{path}.{index}")


def validate_document(data: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(data, dict):
        raise ValueError("document: expected a mapping")
    unknown = set(data) - set(SECTION_MODELS)
    if unknown:
        raise ValueError(f"document: unknown section {sorted(unknown)[0]!r}")
    result = {}
    errors = []
    for section in REGISTRY:
        if section.name not in data:
            errors.append(f"{section.name}: section is required")
            continue
        try:
            result[section.name] = SECTION_MODELS[section.name].model_validate(data[section.name]).model_dump(mode="json")
        except ValidationError as exc:
            for error in exc.errors():
                path = ".".join(str(part) for part in error["loc"])
                errors.append(f"{section.name}.{path}: {error['msg']}")
    if errors:
        raise ValueError("\n".join(errors))
    _validate_providers(result)
    _validate_secret_refs(result["opencode"])
    writing_ids = [entry["id"] for entry in result["models"]["writing"]]
    if len(writing_ids) != len(set(writing_ids)):
        raise ValueError("models.writing: entry IDs must be unique")
    if result["writing_model"]["selected"] not in writing_ids:
        raise ValueError("writing_model.selected: must name a catalog entry")
    return result


def resolve(default: dict[str, dict[str, Any]], stored: dict[str, Any] | None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    stored = stored or {}
    effective, states = {}, {}
    for name, built_in in default.items():
        record = stored.get(name)
        customized = bool(record)
        effective[name] = record["content"] if customized else built_in
        states[name] = {
            "state": "customized" if customized else "following",
            "default_changed": customized and record["default_hash"] != section_hash(built_in),
        }
    return effective, states


def custom_record(content: dict[str, Any], default: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if canonical(content) == canonical(default):
        return None
    if existing and canonical(existing["content"]) == canonical(content):
        # An unchanged section keeps its recorded default hash and saved-at, so saving some other
        # section (or the whole document in the raw editor) never clears a "default changed" flag.
        return existing
    return {"content": content, "default_hash": section_hash(default), "saved_at": datetime.now(timezone.utc).isoformat()}


def yaml_text(document: dict[str, Any]) -> str:
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True, default_flow_style=False)
