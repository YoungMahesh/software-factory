"""The registry of generated blocks."""

from __future__ import annotations

from typing import get_args

from pydantic import BaseModel
from sandbox.host_config._docs import render_host_config_keys
from sandbox.launch_options import render_launch_options_table
from sandbox.agent_config._models import REGISTRY

from ._blocks import Generator

# Register a block by adding an entry, for example:
#   Generator("docs/reference/environment.md", "env-keys", render_env_keys),
# where render_env_keys() returns the Markdown body (no markers) for that block.


def render_orchestration_sections() -> str:
    """Render the Orchestration Spec section and field catalog from its schema registry."""
    lines = ["| Section | Field | Description |", "| --- | --- | --- |"]

    def nested_models(annotation):
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            yield annotation
        for argument in get_args(annotation):
            yield from nested_models(argument)

    def fields(model, prefix=""):
        for name, field in model.model_fields.items():
            path = f"{prefix}.{name}" if prefix else name
            label = name.replace("_", " ")
            description = field.description or f"Configured {label} value."
            yield path, description
            for nested in nested_models(field.annotation):
                yield from fields(nested, path + ".*")

    for section in REGISTRY:
        for path, description in fields(section.model):
            lines.append(f"| **{section.title}** (`{section.name}`) | `{path}` | {description} |")
    return "\n".join(lines)


GENERATORS: tuple[Generator, ...] = (
    Generator("docs/reference/environment.md", "host-config-keys", render_host_config_keys),
    Generator("docs/guides/cli.md", "launch-options", render_launch_options_table),
    Generator("docs/guides/ai-tooling.md", "orchestration-sections", render_orchestration_sections),
)
