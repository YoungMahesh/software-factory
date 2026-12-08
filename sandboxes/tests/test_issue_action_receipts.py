"""The active-session reload includes durable reviewed-action receipts."""

import pytest

from issue_actions_support import (
    GitHubFixture,
    action,
    baseline_for,
    client_for,
    ready_session,
    remote_with_main,
    service_for,
)


@pytest.fixture
def baseline(tmp_path):
    remote, work, first = remote_with_main(tmp_path)
    return baseline_for(tmp_path, remote), work, first


def test_active_session_reload_includes_the_durable_action_receipt(tmp_path, baseline):
    adapter, _work, _first = baseline
    fixture = GitHubFixture()
    service, store = service_for(tmp_path, fixture, baseline=adapter)
    client = client_for(service)
    session = ready_session(client, store, fixture, baseline=adapter)

    response = action(client, session, {"action": "update", "title": "Reloaded body"})

    assert response.status_code == 200, response.text
    active = client.get(
        "/api/issue-workspace/sessions",
        params={"repo": "acme/widgets", "number": 9},
    )
    assert active.status_code == 200, active.text
    reloaded = active.json()
    assert reloaded["id"] == session["id"]
    assert reloaded["action_receipts"][-1]["state"] == "update_applied"
