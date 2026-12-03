"""The startup stages of the Launch Options in the order ``startup.sh`` runs them (ADR 0150 decision 5)."""

from __future__ import annotations

from pathlib import Path

from shared.image import LOCAL_STARTUP_STAGES_DIR

from ._option import LaunchOption, UnconditionalEffect
from ._stages import STARTUP_PHASES, Stage
from ._table import LAUNCH_OPTIONS, UNCONDITIONAL_EFFECTS
from ._validate import validate_stage_files


def startup_stages() -> list[tuple[Stage, LaunchOption | UnconditionalEffect]]:
    """Every declared stage with its owner: phases in order, then by rank within a phase."""
    phase_order = {phase.name: index for index, phase in enumerate(STARTUP_PHASES)}
    stages = [(stage, option) for option in LAUNCH_OPTIONS for stage in option.stage]
    stages.extend((stage, effect) for effect in UNCONDITIONAL_EFFECTS for stage in effect.stage)
    return sorted(stages, key=lambda item: (phase_order[item[0].phase], item[0].rank))


def startup_stage_files(stages_dir: Path = LOCAL_STARTUP_STAGES_DIR) -> list[Path]:
    """The stage scripts in the order ``startup.sh`` sources them."""
    return [stages_dir / stage.path for stage, _ in startup_stages()]


def check_stage_files(stages_dir: Path = LOCAL_STARTUP_STAGES_DIR) -> None:
    """Raises ValueError unless ``stages_dir`` holds exactly the stage scripts the table declares."""
    stages = [*LAUNCH_OPTIONS, *UNCONDITIONAL_EFFECTS]
    validate_stage_files(stages, stages_dir)
