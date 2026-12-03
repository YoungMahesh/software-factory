"""Self-validation of the Launch Option table (ADR 0148 decision 3): a bad entry fails when the module loads."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from shared.image import OPTIONAL_LAYER_IDS

from ._hooks import HOOKS
from ._option import LaunchOption
from ._stages import STAGE_NAME, STARTUP_PHASES


def _unique(label: str, values: Sequence) -> None:
    seen: set = set()
    for value in values:
        if value in seen:
            raise ValueError(f"launch options: duplicate {label} {value!r}")
        seen.add(value)


def validate_options(options: Sequence[LaunchOption]) -> None:
    """Raises ValueError when names, flags or ranks repeat, or a referenced option, hook, phase or layer does not exist."""
    names = {option.name for option in options}
    _unique("name", [option.name for option in options])
    _unique("flag", [flag for option in options for flag in option.flags])
    _unique("match_rank", [option.match_rank for option in options if option.matched])
    _unique("tunnel rank", [option.tunnel.rank for option in options if option.tunnel])
    _validate_stages(options)
    _validate_image_layers(options)
    for option in options:
        if option.kind not in ("switch", "value"):
            raise ValueError(f"launch option {option.name!r}: kind must be 'switch' or 'value'")
        if not all(flag.startswith("--") for flag in option.flags):
            raise ValueError(f"launch option {option.name!r}: flags must start with '--'")
        if option.flag != "--" + option.name.replace("_", "-"):
            raise ValueError(f"launch option {option.name!r}: flag {option.flag!r} does not match its name")
        if not option.help or not option.doc:
            raise ValueError(f"launch option {option.name!r}: help text and doc are required")
        references = [
            *option.requires, *option.conflicts, *option.implies,
            *(var.option for var in option.env if var.option), *([option.tunnel.option] if option.tunnel else []),
        ]
        for reference in references:
            if reference not in names:
                raise ValueError(f"launch option {option.name!r} refers to unknown option {reference!r}")
        for var in option.env:
            if (var.value is None) == (var.option is None):
                raise ValueError(f"launch option {option.name!r}: env {var.name} needs a value or an option, not both")
        if option.hook is not None and option.hook not in HOOKS:
            raise ValueError(f"launch option {option.name!r} names unknown hook {option.hook!r}")
        if option.requires_error and not option.requires:
            raise ValueError(f"launch option {option.name!r}: requires_error without requires")


def _validate_stages(options: Sequence[LaunchOption]) -> None:
    phases = [phase.name for phase in STARTUP_PHASES]
    _unique("startup phase", phases)
    stages = [(option, stage) for option in options for stage in option.stage]
    for option, stage in stages:
        if stage.phase not in phases:
            raise ValueError(f"launch option {option.name!r}: stage {stage.name!r} is in unknown phase {stage.phase!r}")
        if not STAGE_NAME.fullmatch(stage.name) or not 0 <= stage.rank <= 99:
            raise ValueError(f"launch option {option.name!r}: bad stage name or rank {stage.name!r} {stage.rank!r}")
    _unique("stage rank in its phase", [(stage.phase, stage.rank) for _, stage in stages])
    _unique("stage name in its phase", [(stage.phase, stage.name) for _, stage in stages])
    for phase in phases:  # startup.sh refuses an empty phase, so a phase without a stage could never run
        if not any(stage.phase == phase for _, stage in stages):
            raise ValueError(f"startup phase {phase!r} has no stage")


def _validate_image_layers(options: Sequence[LaunchOption]) -> None:
    claimed = [layer for option in options for layer in option.image_layers]
    for layer in claimed:
        if layer not in OPTIONAL_LAYER_IDS:
            raise ValueError(f"launch options: unknown image layer {layer!r}")
    _unique("image layer owner", claimed)
    for layer in OPTIONAL_LAYER_IDS:
        if layer not in claimed:
            raise ValueError(f"launch options: image layer {layer!r} belongs to no option")


def validate_stage_files(options: Sequence[LaunchOption], stages_dir: Path) -> None:
    """Raises ValueError unless ``stages_dir`` holds exactly the stage scripts the options declare."""
    declared = {stage.path for option in options for stage in option.stage}
    for path in sorted(declared):
        if not (stages_dir / path).is_file():
            raise ValueError(f"startup stage script {path} is missing from {stages_dir}")
    found = {file.relative_to(stages_dir).as_posix() for file in stages_dir.rglob("*") if file.is_file()}
    if found - declared:
        raise ValueError(f"startup.d holds scripts no launch option declares: {sorted(found - declared)}")
