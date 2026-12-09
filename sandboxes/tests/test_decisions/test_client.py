"""The CLI's Factory Backend read path for Decisions (ADR 0158 amendment)."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from sandbox.decisions import (
    ApiDecisionReader,
    DecisionNotFoundError,
    DecisionStateError,
    compute_text_sha256,
    decision_from_view,
    fetch_decision,
)


VIEW = {
    "id": "adopt-example-service-1a2b3c4d",
    "kind": "project-feature-adoption",
    "subject": "example-service",
    "repo": "example-service",
    "title": "Adopt database",
    "exact_text": "Adopt database for example-service",
    "sha256": compute_text_sha256("Adopt database for example-service"),
    "sha256_valid": True,
    "who_may_answer": "operator",
    "state": "approved",
    "created_at": "2026-12-01T00:00:00+00:00",
    "answered_at": "2026-12-01T00:05:00+00:00",
    "answered_by": "operator",
    "answer": {"decision": "approved", "features": ["database"]},
    "evidence": [{"label": "Scan", "detail": "pg in src/db.ts"}],
    "leak_check": None,
    "details": {"features": ["database"]},
}


class _Response:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def test_decision_from_view_keeps_the_record_and_digest() -> None:
    record = decision_from_view(VIEW)
    assert record.id == VIEW["id"]
    assert record.text_matches_sha256
    assert record.answer == {"decision": "approved", "features": ["database"]}


def test_fetch_decision_calls_the_backend_with_basic_auth(monkeypatch) -> None:
    captured: dict[str, str] = {}

    def fake_urlopen(request, timeout):
        del timeout
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization") or ""
        return _Response(VIEW)

    monkeypatch.setattr(
        "sandbox.decisions._client.urllib.request.urlopen", fake_urlopen
    )
    record = fetch_decision(
        VIEW["id"],
        endpoint_url="https://factory.example",
        username="operator",
        password="secret",
    )
    assert record.id == VIEW["id"]
    assert captured["url"] == f"https://factory.example/api/decisions/{VIEW['id']}"
    assert captured["auth"].startswith("Basic ")


def test_fetch_decision_maps_404(monkeypatch) -> None:
    def fake_urlopen(request, timeout):
        del request, timeout
        raise urllib.error.HTTPError(
            "https://factory.example/api/decisions/missing",
            404,
            "Not Found",
            {},
            io.BytesIO(b'{"detail":"Decision missing was not found."}'),
        )

    monkeypatch.setattr(
        "sandbox.decisions._client.urllib.request.urlopen", fake_urlopen
    )
    with pytest.raises(DecisionNotFoundError, match="Decision missing"):
        fetch_decision(
            "missing",
            endpoint_url="https://factory.example",
            username="u",
            password="p",
        )


def test_api_reader_refuses_a_pending_record(monkeypatch) -> None:
    pending = dict(
        VIEW, state="pending", answered_at=None, answered_by=None, answer=None
    )
    monkeypatch.setattr(
        "sandbox.decisions._client.fetch_decision",
        lambda *a, **kw: decision_from_view(pending),
    )
    with pytest.raises(DecisionStateError, match="operator approval is required"):
        ApiDecisionReader().require_approved(
            pending["id"],
            expected_kind="project-feature-adoption",
            expected_repo="example-service",
        )
