"""This repository's GitHub workflows are manual-dispatch only (ADR 0179)."""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def _triggers(path: Path) -> dict:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    triggers = workflow.get(True) or workflow.get("on")
    if isinstance(triggers, str):
        return {triggers: None}
    return triggers or {}


def test_every_workflow_is_manual_dispatch_only() -> None:
    paths = sorted([*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])
    assert paths, "expected at least one workflow"
    for path in paths:
        assert set(_triggers(path)) == {"workflow_dispatch"}, (
            f"{path.name} has an automatic trigger; every workflow must use only "
            "workflow_dispatch (ADR 0179)"
        )


def test_the_release_workflow_takes_the_tag_as_an_input() -> None:
    triggers = _triggers(WORKFLOWS / "app-template-release.yml")
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"tag"}
    assert inputs["tag"]["required"] is True
