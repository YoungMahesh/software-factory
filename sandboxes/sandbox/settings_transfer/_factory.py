"""The Factory Settings record: Writing Model, Default Repository, Work on Issues Template, Issue Improvement Prompt."""

import os

from shared.writing_model import DEFAULT_ENTRY, ENTRIES

from sandbox.writing_model import FactorySettings
from sandbox.writing_model._settings import normalized_issue_improvement_prompt, normalized_work_on_issues_template

from ._plan import FieldChange, SectionPlan, Skipped, change_of

ID = "factory_settings"
LABEL = "Writing Model, Default Repository and prompts"

_FIELDS = (
    ("writing_model", "Writing Model"),
    ("default_repository", "Default Repository"),
    ("work_on_issues_template", "Work on Issues Template"),
    ("issue_improvement_prompt", "Issue Improvement Prompt"),
)
_KNOWN = {name for name, _ in _FIELDS}
NOT_IN_CATALOG = (
    "This repository is not in this Factory's Repository Catalog. "
    "Connect GitHub and refresh the Repository Catalog, then import again."
)


def export(store) -> dict:
    """The saved record. ``None`` for a prompt means "follow the built-in default"; an unsaved repository is omitted."""
    saved = store.get_factory_settings()
    section = {
        "writing_model": saved.writing_model,
        "work_on_issues_template": saved.work_on_issues_template,
        "issue_improvement_prompt": saved.issue_improvement_prompt,
    }
    if saved.default_repository_set:
        section["default_repository"] = saved.default_repository
    return section


def _repository(store, value) -> str | None:
    """The catalog's spelling of ``value``; raises ``ValueError`` with the reason when it cannot be used."""
    if not isinstance(value, str):
        raise ValueError("The repository must be written as owner/name.")
    from sandbox.apps._github_repos import normalize_repo_spec

    try:
        full, _, _ = normalize_repo_spec(value)
    except ValueError:
        raise ValueError("The repository must be written as owner/name.") from None
    match = next((repo for repo in store.get_repo_catalog().repos if repo.full_name.lower() == full.lower()), None)
    if match is None:
        raise ValueError(NOT_IN_CATALOG)
    return match.full_name


def _text(value, normalize) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("The value must be text.")
    return normalize(value)


def _sign_in_warning(store, entry_id: str) -> str | None:
    """A Writing Model is applied even when its provider has no Sign-in here, so this only warns."""
    from sandbox.writing_model._catalog import writing_model_options

    option = next((o for o in writing_model_options(os.environ, store, entry_id) if o.id == entry_id), None)
    if option is None:
        return f"{ENTRIES[entry_id]['label']} is not offered on this Factory until its provider is configured."
    return None if option.issues_ready else f"{option.label}: {option.issues_detail}."


def _view(record: FactorySettings) -> dict:
    values = {name: getattr(record, name) for name, _ in _FIELDS}
    if not record.default_repository_set:
        del values["default_repository"]
    return values


def plan(store, incoming: dict) -> SectionPlan:
    current = store.get_factory_settings()
    skipped = [Skipped(name, "This Factory does not know this setting.") for name in incoming if name not in _KNOWN]
    keep: set[str] = set()
    values: dict = {}

    entry = incoming.get("writing_model", DEFAULT_ENTRY)
    if isinstance(entry, str) and entry in ENTRIES:
        values["writing_model"] = entry
    else:
        skipped.append(Skipped("Writing Model", "This Factory does not offer that Writing Model."))
        keep.add("writing_model")
    if "default_repository" not in incoming:
        values["default_repository"] = None
        values["default_repository_set"] = False
    elif incoming["default_repository"] in (None, ""):
        values["default_repository"], values["default_repository_set"] = None, True
    else:
        try:
            values["default_repository"], values["default_repository_set"] = _repository(store, incoming["default_repository"]), True
        except ValueError as exc:
            skipped.append(Skipped("Default Repository", str(exc)))
            keep.add("default_repository")
    for name, normalize in (("work_on_issues_template", normalized_work_on_issues_template),
                            ("issue_improvement_prompt", normalized_issue_improvement_prompt)):
        try:
            values[name] = _text(incoming.get(name), normalize)
        except ValueError as exc:
            skipped.append(Skipped(dict(_FIELDS)[name], str(exc)))
            keep.add(name)

    def build(base: FactorySettings) -> FactorySettings:
        # A skipped field keeps whatever this host already has; everything else is replaced.
        held = {name: getattr(base, name) for name in keep}
        if "default_repository" in keep:
            held["default_repository_set"] = base.default_repository_set
        return FactorySettings(**(values | held))

    target = build(current)
    before, after = _view(current), _view(target)
    fields = [
        FieldChange(name, label, before.get(name), after.get(name),
                    change_of(before.get(name), after.get(name), has_current=name in before, has_incoming=name in after))
        for name, label in _FIELDS if name in before or name in after
    ]
    status = "unchanged" if before == after else ("changed" if current.updated_at else "new")
    result = SectionPlan(ID, LABEL, status, fields=fields, skipped=skipped)
    if "writing_model" in values and (warning := _sign_in_warning(store, values["writing_model"])):
        result.warnings.append(warning)
    if status != "unchanged":
        result.apply = lambda: store.modify_factory_settings(build)
    return result
