"""Factory Settings record: Writing Model, Default Repository and the editable Scratchpad texts (ADR 0123, 0128)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from sandbox.agent_config._core import load_default

SEED_REPOSITORY = "software-factory"
_SINGLETON = "factory_settings"
WORK_ON_ISSUES_MAX_LENGTH = 20_000
# Smaller than the template cap: the whole Improve request (prompt, draft, answers and repository
# templates) must fit the Writing Model's 32,000-character input limit.
ISSUE_IMPROVEMENT_PROMPT_MAX_LENGTH = 8_000


def _default_writing_entry() -> str:
    return load_default()["writing_model"]["selected"]

_PROMPT_DEFAULTS = load_default()["prompts"]
DEFAULT_WORK_ON_ISSUES_TEMPLATE = _PROMPT_DEFAULTS["work_on_issues_template"]
DEFAULT_ISSUE_IMPROVEMENT_PROMPT = _PROMPT_DEFAULTS["issue_improvement_prompt"]


class FactorySettings(BaseModel):
    """One record; ``default_repository_set`` separates "never configured" from "cleared"."""

    model_config = ConfigDict(extra="ignore")
    writing_model: str = Field(default_factory=_default_writing_entry)
    default_repository: str | None = None
    default_repository_set: bool = False
    # None follows DEFAULT_WORK_ON_ISSUES_TEMPLATE, so improvements to the default reach it.
    work_on_issues_template: str | None = None
    # None follows DEFAULT_ISSUE_IMPROVEMENT_PROMPT for the same reason.
    issue_improvement_prompt: str | None = None
    updated_at: str | None = None


def effective_default_repository(settings: FactorySettings, org: str | None) -> str | None:
    """The saved repository, or the seeded ``<org>/software-factory`` until an operator saves."""
    if settings.default_repository_set:
        return settings.default_repository
    return f"{org}/{SEED_REPOSITORY}" if org else None


def effective_work_on_issues_template(settings: FactorySettings) -> str:
    """The saved Work on Issues Template, or the built-in default."""
    return settings.work_on_issues_template or DEFAULT_WORK_ON_ISSUES_TEMPLATE


def _normalized(text: str, default: str, name: str, limit: int) -> str | None:
    """Validate an edited text; text identical to the built-in default is stored as "use the default"."""
    if not text.strip():
        raise ValueError(f"The {name} cannot be empty")
    if len(text) > limit:
        raise ValueError(f"The {name} is longer than {limit} characters")
    return None if text.strip() == default.strip() else text


def normalized_work_on_issues_template(text: str) -> str | None:
    return _normalized(text, DEFAULT_WORK_ON_ISSUES_TEMPLATE, "Work on Issues Template", WORK_ON_ISSUES_MAX_LENGTH)


def effective_issue_improvement_prompt(settings: FactorySettings) -> str:
    """The saved Issue Improvement Prompt, or the built-in default."""
    return settings.issue_improvement_prompt or DEFAULT_ISSUE_IMPROVEMENT_PROMPT


def normalized_issue_improvement_prompt(text: str) -> str | None:
    return _normalized(text, DEFAULT_ISSUE_IMPROVEMENT_PROMPT, "Issue Improvement Prompt",
                       ISSUE_IMPROVEMENT_PROMPT_MAX_LENGTH)


class FactorySettingsMixin:
    """Single-record persistence on the Factory State Store; last write wins."""

    def get_factory_settings(self) -> FactorySettings:
        with self._tx(read_only=True) as conn:
            record = self._db_get_singleton(conn, _SINGLETON, FactorySettings) or FactorySettings()
        # This compatibility record remains a migration/export source; runtime consumers
        # resolve moved settings through get_agent_config().
        writing_ids = {entry["id"] for entry in load_default()["models"]["writing"]}
        if record.writing_model not in writing_ids:
            record = record.model_copy(update={"writing_model": _default_writing_entry()})
        return record

    def save_factory_settings(
        self, writing_model: str, default_repository: str | None,
        work_on_issues_template: str | None = None, issue_improvement_prompt: str | None = None,
    ) -> FactorySettings:
        """Replace the record. A None template or prompt means the built-in default."""
        catalog_ids = {entry["id"] for entry in self.get_agent_config()[0]["models"]["writing"]}
        if writing_model not in catalog_ids:
            raise ValueError(f"Unknown Writing Model '{writing_model}'")
        if work_on_issues_template is not None:
            work_on_issues_template = normalized_work_on_issues_template(work_on_issues_template)
        if issue_improvement_prompt is not None:
            issue_improvement_prompt = normalized_issue_improvement_prompt(issue_improvement_prompt)
        stamp = datetime.now(timezone.utc).isoformat()
        record = FactorySettings(
            writing_model=writing_model, default_repository=default_repository or None,
            default_repository_set=True, work_on_issues_template=work_on_issues_template,
            issue_improvement_prompt=issue_improvement_prompt, updated_at=stamp,
        )
        with self._tx() as conn:
            self._db_put_singleton(conn, _SINGLETON, record, updated_at=stamp)
        from sandbox.agent_config._core import load_default
        prompts = load_default()["prompts"]
        self.save_agent_config({
            "writing_model": {"selected": writing_model},
            "prompts": {
                "work_on_issues_template": work_on_issues_template or prompts["work_on_issues_template"],
                "issue_improvement_prompt": issue_improvement_prompt or prompts["issue_improvement_prompt"],
            },
        })
        return record

    def modify_factory_settings(self, transform: Callable[[FactorySettings], FactorySettings]) -> FactorySettings:
        """Replace the record with ``transform(current)`` in one transaction; a Settings Import uses it."""
        with self._tx() as conn:
            current = self._db_get_singleton(conn, _SINGLETON, FactorySettings) or FactorySettings()
            record = transform(current).model_copy(update={"updated_at": datetime.now(timezone.utc).isoformat()})
            self._db_put_singleton(conn, _SINGLETON, record, updated_at=record.updated_at)
        from sandbox.agent_config._core import load_default
        prompts = load_default()["prompts"]
        self.save_agent_config({
            "writing_model": {"selected": record.writing_model},
            "prompts": {
                "work_on_issues_template": record.work_on_issues_template or prompts["work_on_issues_template"],
                "issue_improvement_prompt": record.issue_improvement_prompt or prompts["issue_improvement_prompt"],
            },
        })
        return record
