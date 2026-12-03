"""Pins today's deploy job behavior per kind before the kinds become one declared table (ADR 0151).

Each kind is exercised through its current per-kind store methods. The pinned values are the stored JSON of a
fresh record, the conflict and missing-record messages, claim semantics, and dispatch-failure behavior.
"""

from __future__ import annotations

import json
import re

import pytest

from sandbox.dashboard_self_deploy import DashboardDeployConflictError
from sandbox.deployments._state import DeploymentState
from sandbox.docs_deploy import DocsDeployConflictError
from sandbox.resources_deploy import ResourcesDeployConflictError

MISSING_ID = "dash-000000000000"

FRESH_JSON = {
    "dashboard": {
        "subdir": "dashboard-deploys",
        "prefix": "dash-",
        "fields": {
            "target": "apex",
            "status": "queued",
            "current_label": "Queued production deploy (App Base Domain)",
            "target_url": None,
            "commit_short": None,
            "commit": None,
            "previous_commit": None,
            "previous_config_secret": None,
            "config_secret": None,
            "backend_verified": False,
            "dashboard_only": False,
            "retry_of": None,
            "control_plane_url": None,
            "logs": [],
            "error": None,
            "recovery_required": False,
            "recovery_command": None,
        },
    },
    "docs": {
        "subdir": "docs-deploys",
        "prefix": "docs-",
        "fields": {
            "status": "queued",
            "current_label": "Queued documentation deploy (Cloudflare Pages)",
            "target_url": None,
            "project_name": None,
            "branch": None,
            "commit": None,
            "commit_short": None,
            "logs": [],
            "error": None,
            "config_secret": None,
            "recovery_required": False,
            "recovery_command": None,
        },
    },
    "resources": {
        "subdir": "resources-deploys",
        "prefix": "res-",
        "fields": {
            "status": "queued",
            "current_label": "Queued Resources Dashboard deployment",
            "target_url": None,
            "commit": None,
            "commit_short": None,
            "logs": [],
            "error": None,
            "config_secret": None,
            "recovery_required": False,
            "recovery_command": None,
        },
    },
}

MISSING_LABEL = {
    "dashboard": "Dashboard deploy",
    "docs": "Documentation deploy",
    "resources": "Resources Dashboard deploy",
}

CONFLICT_CLASS = {
    "dashboard": DashboardDeployConflictError,
    "docs": DocsDeployConflictError,
    "resources": ResourcesDeployConflictError,
}

_TIMESTAMPS = {"created_at", "updated_at"}


def _create(store: DeploymentState, kind: str):
    return {
        "dashboard": store.jobs("dashboard").create,
        "docs": store.jobs("docs").create,
        "resources": store.jobs("resources").create,
    }[kind]()


def _get(store: DeploymentState, kind: str, deploy_id: str):
    return {
        "dashboard": store.jobs("dashboard").get,
        "docs": store.jobs("docs").get,
        "resources": store.jobs("resources").get,
    }[kind](deploy_id)


def _update(store: DeploymentState, kind: str, deploy_id: str, **fields):
    return {
        "dashboard": store.jobs("dashboard").update,
        "docs": store.jobs("docs").update,
        "resources": store.jobs("resources").update,
    }[kind](deploy_id, **fields)


def _claim(store: DeploymentState, kind: str, deploy_id: str, owner: str) -> bool:
    return {
        "dashboard": store.jobs("dashboard").claim,
        "docs": store.jobs("docs").claim,
        "resources": store.jobs("resources").claim,
    }[kind](deploy_id, owner)


@pytest.fixture
def store(tmp_path):
    return DeploymentState(root_dir=tmp_path / "state")


@pytest.mark.parametrize("kind", ["dashboard", "docs", "resources"])
def test_fresh_record_json_is_pinned(store, kind):
    record = _create(store, kind)
    path = store.root_dir / FRESH_JSON[kind]["subdir"] / f"{record.deploy_id}.json"
    stored = json.loads(path.read_text())
    assert record.deploy_id.startswith(FRESH_JSON[kind]["prefix"])
    assert len(record.deploy_id) == len(FRESH_JSON[kind]["prefix"]) + 12
    assert set(stored) == set(FRESH_JSON[kind]["fields"]) | _TIMESTAMPS | {"deploy_id"}
    assert {k: v for k, v in stored.items() if k not in _TIMESTAMPS | {"deploy_id"}} == FRESH_JSON[kind]["fields"]
    assert stored["deploy_id"] == record.deploy_id


@pytest.mark.parametrize("kind", ["dashboard", "docs", "resources"])
def test_second_create_while_queued_names_the_kind(store, kind):
    first = _create(store, kind)
    if kind == "dashboard":
        message = f"Deployment '{first.deploy_id}' is still queued; no automatic stale takeover."
    elif kind == "docs":
        message = f"Documentation deployment '{first.deploy_id}' is already queued."
    else:
        message = f"Resources Dashboard deployment '{first.deploy_id}' is already queued."
    with pytest.raises(CONFLICT_CLASS[kind], match=re.escape(message)) as exc:
        _create(store, kind)
    assert str(exc.value) == message


@pytest.mark.parametrize("kind", ["dashboard", "docs", "resources"])
def test_missing_record_is_none_on_get_and_keyerror_on_update(store, kind):
    assert _get(store, kind, MISSING_ID) is None
    with pytest.raises(KeyError, match=re.escape(f"{MISSING_LABEL[kind]} '{MISSING_ID}' not found.")):
        _update(store, kind, MISSING_ID, status="failed")


@pytest.mark.parametrize("kind", ["dashboard", "docs", "resources"])
def test_claim_succeeds_once_for_a_queued_record(store, kind):
    record = _create(store, kind)
    assert _claim(store, kind, record.deploy_id, "first") is True
    assert _claim(store, kind, record.deploy_id, "second") is False
    assert _get(store, kind, record.deploy_id).status == "queued"


@pytest.mark.parametrize("kind", ["dashboard", "docs", "resources"])
def test_claim_refuses_missing_and_non_queued_records(store, kind):
    assert _claim(store, kind, MISSING_ID, "owner") is False
    record = _create(store, kind)
    _update(store, kind, record.deploy_id, status="ready")
    assert _claim(store, kind, record.deploy_id, "owner") is False


@pytest.mark.parametrize("kind", ["dashboard", "resources"])
def test_fail_dispatch_fails_only_a_queued_unclaimed_record(store, kind):
    fail = store.jobs("dashboard").fail_dispatch if kind == "dashboard" else store.jobs("resources").fail_dispatch

    queued = _create(store, kind)
    failed = fail(queued.deploy_id)
    assert failed.status == "failed"
    assert failed.error == "Worker could not be dispatched"

    claimed = _create(store, kind)
    _update(store, kind, claimed.deploy_id, status="ready")
    assert fail(claimed.deploy_id).status == "ready"

    claimed_queued = _create(store, kind)
    assert _claim(store, kind, claimed_queued.deploy_id, "owner") is True
    unchanged = fail(claimed_queued.deploy_id)
    assert unchanged.status == "queued"
    assert unchanged.error is None


@pytest.mark.parametrize("kind", ["dashboard", "docs", "resources"])
def test_log_appends_are_bounded_to_the_last_200_lines(store, kind):
    record = _create(store, kind)
    _update(store, kind, record.deploy_id, append_logs=[f"line {i}" for i in range(205)])
    logs = _get(store, kind, record.deploy_id).logs
    assert len(logs) == 200
    assert logs[0] == "line 5"
    assert logs[-1] == "line 204"
