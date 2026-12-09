"""Composition root for dashboard Automation APIs and the host worker."""

from __future__ import annotations

from pathlib import Path
import threading

from sandbox.apps._store import get_default_store
from sandbox.automations import AutomationService, AutomationStore
from sandbox.automations._github import AutomationGitHub
from sandbox.host_signins import HostSignInStore, HostSignIns
from sandbox.issue_workspace import IssueWorkspaceService, IssueWorkspaceStore
from sandbox.providers import pool_ids
from ._checks import RuntimeCheckQueue


def _service(
    factory_store,
    store: AutomationStore,
    signins: HostSignInStore,
    checks: RuntimeCheckQueue,
) -> AutomationService:
    catalog = factory_store.get_repo_catalog(reload=False)
    sign_in_service = HostSignIns(signins)

    def ready(provider: str, sign_in_id: str) -> bool:
        if provider in pool_ids():
            entry = sign_in_service.get(sign_in_id)
            return bool(entry and entry["provider"] == provider and entry["ready"])
        if provider == "antigravity":
            from sandbox.antigravity import host_profiles

            try:
                profiles = host_profiles(factory_store)
                return any(
                    item.account_id == sign_in_id and item.signed_in
                    for _, item in profiles
                )
            except Exception:
                return False
        if provider == "opencode":
            if sign_in_id != "opencode":
                return False
            from sandbox.opencode import SignInService

            try:
                view = SignInService(factory_store).view().get("sign_in") or {}
                return view.get("status") == "signed_in"
            except Exception:
                return False
        return False

    return AutomationService(
        store,
        repo_catalog=catalog,
        allowed_org=catalog.org,
        checker=checks.enqueue,
        sign_in_ready=ready,
        model_catalog=lambda: factory_store.get_agent_config()[0]["t3"]["models"],
        github=AutomationGitHub(factory_store, store),
    )


class AutomationComposition:
    """The stores that share one FactoryDatabase; request-scoped services reuse them."""

    def __init__(self, factory_store):
        self.factory_store = factory_store
        self.database = factory_store.database
        self.store = AutomationStore(self.database)
        self.signins = HostSignInStore(self.database)
        self.checks = RuntimeCheckQueue(self.database, automations=self.store)
        self.verification = IssueWorkspaceStore(self.database, automations=self.store)

    def service(self) -> AutomationService:
        return _service(self.factory_store, self.store, self.signins, self.checks)

    def verification_service(self) -> IssueWorkspaceService:
        automation = self.service()
        return IssueWorkspaceService(
            automation.repo_catalog,
            automation.allowed_org,
            automation.github,
            store=self.verification,
            model_catalog=automation.model_catalog,
            sign_in_ready=automation.sign_in_ready,
        )


_COMPOSITIONS: dict[Path, AutomationComposition] = {}
_COMPOSITIONS_LOCK = threading.Lock()


def _composition(factory_store) -> AutomationComposition:
    database = factory_store.database
    key = database.path.resolve()
    with _COMPOSITIONS_LOCK:
        composition = _COMPOSITIONS.get(key)
        if composition is None or composition.database is not database:
            composition = AutomationComposition(factory_store)
            _COMPOSITIONS[key] = composition
        return composition


def automation_store(factory_store) -> AutomationStore:
    return AutomationStore(factory_store.database)


def host_signin_store(factory_store=None) -> HostSignInStore:
    return _composition(factory_store or get_default_store()).signins


def automation_service(factory_store=None) -> AutomationService:
    return _composition(factory_store or get_default_store()).service()


def issue_workspace_service(factory_store=None) -> IssueWorkspaceService:
    return _composition(factory_store or get_default_store()).verification_service()


def make_service(
    factory_store, store: AutomationStore | None = None
) -> AutomationService:
    if store is None:
        return _composition(factory_store).service()
    return _service(
        factory_store,
        store,
        HostSignInStore(store.database),
        RuntimeCheckQueue(store.database, automations=store),
    )


def make_runtime_executor(factory_store, store):
    """Import Docker/T3 implementation only in the worker process."""
    from sandbox.automation_runtime._execute import RuntimeExecutor

    return RuntimeExecutor(factory_store, store)


def make_verification_executor(factory_store, store):
    """Compose Issue Verification execution without importing Docker in API tests."""
    from sandbox.issue_workspace._executor import VerificationExecutor

    return VerificationExecutor(factory_store, store)
