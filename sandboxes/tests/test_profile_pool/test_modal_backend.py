"""The Modal adapter of the PoolBackend seam, exercised only against mocks of the Modal SDK."""

import json
from unittest.mock import MagicMock, patch

import modal
import pytest

from sandbox.profile_pool import ModalBackend
from profile_pool_support import ABSENT, FINISHED, MISMATCHED, RUNNING, UNKNOWN

OWNER = {"name": "fixture", "app": "repo", "id": "sb-unit-test"}


def sandbox(tag=None, running=True):
    box = MagicMock()
    box.get_tags.return_value = {tag: "fixture"} if tag else {}
    box.poll.return_value = None if running else 0
    return box


def liveness(owner=OWNER, tag="codex_attempt", **options):
    return ModalBackend().sandbox_liveness(owner, client="client", environment="dev", tag=tag, **options)


@pytest.mark.parametrize("provider", ["codex", "claude"])
@pytest.mark.parametrize("lookup, expected", [
    ("missing", ABSENT), ("running", RUNNING), ("terminated", FINISHED), ("mismatched", MISMATCHED), ("offline", UNKNOWN),
])
def test_an_invalid_recorded_id_falls_back_to_the_verified_sandbox_name(provider, lookup, expected):
    tag = f"{provider}_attempt"
    failure = {"missing": modal.exception.NotFoundError("missing"), "offline": modal.exception.Error("offline")}
    found = sandbox(None if lookup == "mismatched" else tag, running=lookup == "running")
    with (
        patch("modal.Sandbox.from_id", side_effect=modal.exception.InvalidError("invalid ID")),
        patch("modal.Sandbox.from_name", return_value=found, side_effect=failure.get(lookup)) as by_name,
    ):
        assert liveness(tag=tag) == expected
    by_name.assert_called_with("repo", "fixture", include_terminated=True, client="client", environment_name="dev")


def test_a_failed_id_lookup_never_falls_back_to_the_name():
    with (
        patch("modal.Sandbox.from_id", side_effect=modal.exception.Error("access unavailable")),
        patch("modal.Sandbox.from_name") as by_name,
    ):
        assert liveness() == UNKNOWN
    by_name.assert_not_called()


@pytest.mark.parametrize("running, expected", [(True, RUNNING), (False, FINISHED)])
def test_a_resolved_id_reports_whether_its_sandbox_is_running(running, expected):
    with patch("modal.Sandbox.from_id", return_value=sandbox(running=running)) as by_id:
        assert liveness() == expected
    by_id.assert_called_once_with("sb-unit-test", client="client")


def test_an_id_that_no_longer_resolves_is_absent():
    with patch("modal.Sandbox.from_id", side_effect=modal.exception.NotFoundError("gone")):
        assert liveness() == ABSENT


def test_a_sandbox_tagged_by_the_other_provider_is_not_this_claim():
    pending = {"name": "fixture", "app": "repo", "id": None}
    with patch("modal.Sandbox.from_name", return_value=sandbox("claude_attempt")):
        assert liveness(pending, tag="codex_attempt") == MISMATCHED
        assert liveness(pending, tag="claude_attempt") == RUNNING


def test_a_poll_failure_is_unknown():
    box = sandbox()
    box.poll.side_effect = modal.exception.Error("offline")
    with patch("modal.Sandbox.from_id", return_value=box):
        assert liveness() == UNKNOWN


def test_a_malformed_claim_is_unknown():
    assert liveness({"app": "repo"}) == UNKNOWN


def test_volumes_open_by_name_in_the_requested_workspace():
    with patch("modal.Volume.from_name") as from_name:
        ModalBackend().open_volume("pool-a", client="client", environment="dev", create=True)
        ModalBackend().open_volume("pool-b", client=None, environment=None)
    assert from_name.call_args_list[0].args == ("pool-a",)
    assert from_name.call_args_list[0].kwargs == {"version": 2, "create_if_missing": True, "client": "client", "environment_name": "dev"}
    assert from_name.call_args_list[1].kwargs == {"version": 2, "create_if_missing": False, "client": None}


def test_scope_resolves_one_configured_modal_profile():
    config = {"one": {"environment": "dev"}, "two": {}}
    with (
        patch("sandbox.profiles.load_profiles_config", return_value=config),
        patch("sandbox.profiles.get_active_profile_name", return_value="one"),
        patch("sandbox.profiles.get_client_for_profile", side_effect=lambda name: f"client-{name}"),
        patch.dict("os.environ", {"MODAL_ENVIRONMENT": "main"}),
    ):
        backend = ModalBackend()
        assert backend.resolve_scope(None) == ("one", "dev", "client-one")
        assert backend.resolve_scope("two") == ("two", "main", "client-two")
        for bad in ("all", "unknown"):
            with pytest.raises(ValueError, match="Choose one configured Modal Profile"):
                backend.resolve_scope(bad)
