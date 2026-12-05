"""YAML loading shared by the image manifest and the Orchestration Spec.

The SafeLoader refuses duplicate mapping keys instead of silently keeping the
last one. A duplicate key is almost always an editing mistake, and both files
are edited by hand.
"""

from pathlib import Path
from typing import Any

import yaml


class UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that refuses silent duplicate mapping keys."""


def _construct_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def load_yaml_text(text: str) -> Any:
    """Parses YAML text, rejecting duplicate mapping keys."""
    return yaml.load(text, Loader=UniqueKeyLoader)


def load_yaml_file(path: Path) -> Any:
    """Parses a YAML file, rejecting duplicate mapping keys."""
    return load_yaml_text(Path(path).read_text(encoding="utf-8"))
