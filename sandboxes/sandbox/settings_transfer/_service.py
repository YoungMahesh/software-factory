"""Deep interface: export the settings, preview a file against this host, apply selected sections."""

import logging
from collections.abc import Callable

from sandbox.host_config import HostConfig

from . import _factory, _format, _host, _orchestration, _quota
from ._plan import InvalidFile, SectionPlan, require_object

logger = logging.getLogger(__name__)
# Order of the sections in a file, a preview, and the dashboard.
SECTION_IDS = (_host.ID, _factory.ID, _orchestration.ID, _quota.ID)


class SettingsTransfer:
    def __init__(self, store=None, config: HostConfig | None = None):
        if store is None:
            from sandbox.apps._store import get_default_store
            store = get_default_store()
        self.store = store
        self.config = config or HostConfig(store)

    def _planners(self) -> dict[str, Callable[[dict], SectionPlan]]:
        return {
            _host.ID: lambda incoming: _host.plan(self.config, incoming),
            _factory.ID: lambda incoming: _factory.plan(self.store, incoming),
            _orchestration.ID: lambda incoming: _orchestration.plan(self.store, incoming),
            _quota.ID: lambda incoming: _quota.plan(self.store, incoming),
        }

    def export(self) -> dict:
        """Settings only. Nothing here reads ``host_credentials``, so no credential can be in the file."""
        return _format.build({
            _host.ID: _host.export(self.config),
            _factory.ID: _factory.export(self.store),
            _orchestration.ID: _orchestration.export(self.store),
            _quota.ID: _quota.export(self.store),
        })

    def _plans(self, document, selected: list[str] | None = None) -> tuple[list[SectionPlan], list[str]]:
        sections = _format.read(document)
        planners = self._planners()
        labels = {_host.ID: _host.LABEL, _factory.ID: _factory.LABEL,
                  _orchestration.ID: _orchestration.LABEL, _quota.ID: _quota.LABEL}
        wanted = [name for name in SECTION_IDS if name in sections and (selected is None or name in selected)]
        plans = [planners[name](require_object(labels[name], sections[name])) for name in wanted]
        return plans, [name for name in sections if name not in planners]

    def preview(self, document) -> dict:
        plans, ignored = self._plans(document)
        return {"schema_version": _format.SCHEMA_VERSION, "sections": [plan.view() for plan in plans], "ignored_sections": ignored}

    def apply(self, document, selected: list[str]) -> dict:
        unknown = [name for name in selected if name not in SECTION_IDS]
        if unknown or not selected:
            raise InvalidFile("Select at least one section of the file to import.")
        plans, _ = self._plans(document, selected)
        missing = [name for name in selected if name not in {plan.id for plan in plans}]
        if missing:
            raise InvalidFile("The file does not contain a section you selected.")
        results = []
        for plan in plans:
            outcome = "unchanged"
            if plan.apply is not None:
                try:
                    plan.apply()
                    outcome = "applied"
                except Exception:
                    # Each section is one transaction, so a failure leaves this section as it was.
                    logger.exception("Settings import failed for section %s", plan.id)
                    outcome = "failed"
            results.append({**plan.view(), "outcome": outcome})
        return {"sections": results}
