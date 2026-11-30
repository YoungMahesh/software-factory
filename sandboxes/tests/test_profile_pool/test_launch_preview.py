"""The preview and the fenced claim use the same selection for both providers."""

from concurrent.futures import ThreadPoolExecutor
import json

import pytest

from profile_pool_support import OWNER, UNKNOWN
from sandbox.profile_pool import ProfilePreviewChanged


def test_preview_prefers_saved_login_without_claiming_or_leasing(pool):
    pool.volume("C").files[pool.pool.adapter.auth_file] = b"saved"
    preview = pool.pool.preview_for_sandbox({})
    assert (preview.label, preview.saved_login, preview.account) == ("C", True, None)
    assert all(OWNER not in volume.files for volume in pool.volumes.values())
    assert all(row["attempt"] is None for row in pool.status()["profiles"])
    selected = pool.pool.claim_for_sandbox({}, name="new", app="app", expected=preview)
    assert selected["label"] == preview.label


def test_preview_and_claim_exclude_b_login_holds_and_unknown_claims(pool):
    pool.volume("B").files[pool.pool.adapter.auth_file] = b"saved"
    pool.begin("A")
    assert pool.pool.preview_for_sandbox({}).label == "C"
    pool.write_owner(pool.volume("C"), {"name": "maybe", "app": "app", "id": "sb-unknown"})
    pool.backend.sandboxes["maybe"] = UNKNOWN
    preview = pool.pool.preview_for_sandbox({})
    assert preview.label is None and preview.configured
    assert pool.pool.claim_for_sandbox({}, name="new", app="app", expected=preview) is None


def test_a_concurrent_launch_rejects_stale_review_without_claiming_another_profile(pool):
    preview = pool.pool.preview_for_sandbox({})

    def launch(name):
        try:
            return pool.pool.claim_for_sandbox({}, name=name, app="app", expected=preview)
        except ProfilePreviewChanged:
            return None

    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(launch, ["first", "second"]))
    assert sum(result is not None for result in results) == 1
    assert OWNER not in pool.volume("C").files


@pytest.mark.parametrize("scope", [{"profile": "two"}, {"testing": True}])
def test_scope_changes_require_another_review(pool, scope):
    preview = pool.pool.preview_for_sandbox({})
    with pytest.raises(ProfilePreviewChanged, match="Review"):
        pool.pool.claim_for_sandbox(scope, name="new", app="app", expected=preview)
    assert all(OWNER not in volume.files for volume in pool.volumes.values())


def test_changed_saved_sign_in_requires_review_even_when_label_is_the_same(pool):
    preview = pool.pool.preview_for_sandbox({})
    pool.volume().files[pool.pool.adapter.auth_file] = b"saved"
    with pytest.raises(ProfilePreviewChanged):
        pool.pool.claim_for_sandbox({}, name="new", app="app", expected=preview)
    assert OWNER not in pool.volume().files


def test_unknown_account_metadata_is_optional_and_never_exposes_credentials(pool):
    attempt = pool.begin("A")
    hold = pool.hold(attempt["attempt"]["id"])
    if pool.provider == "codex":
        hold.publish(b'{"tokens":{"access_token":"secret-credential","refresh_token":"refresh"}}', "person@example.com")
    else:
        hold.claim_complete()
        hold.publish(b"secret-credential", b"{}", "person@example.com")
    preview = pool.pool.preview_for_sandbox({})
    assert preview.account == "person@example.com"
    assert "secret-credential" not in preview.model_dump_json()
    attempt = pool.begin("A")
    hold = pool.hold(attempt["attempt"]["id"])
    if pool.provider == "codex":
        hold.publish(b'{"tokens":{"access_token":"new-secret","refresh_token":"refresh"}}', "person@example.com")
    else:
        hold.claim_complete()
        hold.publish(b"new-secret", b"{}", "person@example.com")
    with pytest.raises(ProfilePreviewChanged):
        pool.pool.claim_for_sandbox({}, name="new", app="app", expected=preview)


def test_unconfigured_pool_needs_manual_sign_in_and_creates_no_volumes(pool, monkeypatch):
    monkeypatch.delenv(pool.pool.adapter.prefix_env)
    preview = pool.pool.preview_for_sandbox({})
    assert not preview.configured and preview.label is None and not preview.saved_login
    assert pool.volumes == {}


def test_becoming_available_after_a_manual_sign_in_preview_requires_review(pool):
    pool.claim("first")
    pool.claim("second")
    preview = pool.pool.preview_for_sandbox({})
    assert preview.label is None
    del pool.volume().files[OWNER]
    with pytest.raises(ProfilePreviewChanged):
        pool.pool.claim_for_sandbox({}, name="new", app="app", expected=preview)
    assert json.loads(pool.volume("C").files[OWNER])["name"] == "second"
