"""Read a Decision from the Factory Backend for CLI commands (ADR 0158 amendment)."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from sandbox.config import (
    resolve_factory_endpoint,
    resolve_factory_root,
    resolve_web_ui_credentials,
)

from ._models import (
    DecisionError,
    DecisionEvidence,
    DecisionLeakCheck,
    DecisionNotFoundError,
    DecisionValidationError,
    PendingDecision,
)
from ._store import require_approved_record


def _required(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DecisionValidationError(f"Factory Backend Decision has no '{key}'.")
    return value


def decision_from_view(payload: dict[str, Any]) -> PendingDecision:
    """Build the local record shape from `GET /api/decisions/{id}`."""
    evidence_raw = payload.get("evidence") or []
    if not isinstance(evidence_raw, list):
        raise DecisionValidationError(
            "Factory Backend Decision 'evidence' must be a list."
        )
    evidence = tuple(
        DecisionEvidence(
            label=str(item["label"]),
            detail=item.get("detail"),
            url=item.get("url"),
        )
        for item in evidence_raw
        if isinstance(item, dict) and item.get("label")
    )
    leak_raw = payload.get("leak_check")
    leak_check = None
    if isinstance(leak_raw, dict):
        leak_check = DecisionLeakCheck(
            passed=bool(leak_raw.get("passed")),
            refusals=tuple(str(item) for item in leak_raw.get("refusals") or ()),
            warnings=tuple(str(item) for item in leak_raw.get("warnings") or ()),
            notes=tuple(str(item) for item in leak_raw.get("notes") or ()),
        )
    answer = payload.get("answer")
    details = payload.get("details")
    return PendingDecision(
        id=_required(payload, "id"),
        kind=_required(payload, "kind"),
        subject=_required(payload, "subject"),
        repo=payload.get("repo") if isinstance(payload.get("repo"), str) else None,
        title=_required(payload, "title"),
        exact_text=_required(payload, "exact_text"),
        sha256=_required(payload, "sha256"),
        who_may_answer=_required(payload, "who_may_answer"),
        state=_required(payload, "state"),
        created_at=_required(payload, "created_at"),
        answered_at=payload.get("answered_at")
        if isinstance(payload.get("answered_at"), str)
        else None,
        answered_by=payload.get("answered_by")
        if isinstance(payload.get("answered_by"), str)
        else None,
        answer=answer if isinstance(answer, dict) else None,
        evidence=evidence,
        leak_check=leak_check,
        details=details if isinstance(details, dict) else {},
    )


def _credentials() -> tuple[str, str]:
    values = resolve_web_ui_credentials(repo_root=resolve_factory_root(), enforce=False)
    user = values.get("WEB_UI_USERNAME")
    password = values.get("WEB_UI_PASSWORD")
    if not user or not password:
        raise DecisionError(
            "Factory Backend requests require WEB_UI_USERNAME and WEB_UI_PASSWORD "
            "in the environment or factory-root .env."
        )
    return user, password


def fetch_decision(
    decision_id: str,
    *,
    endpoint_url: str | None = None,
    username: str | None = None,
    password: str | None = None,
    timeout: float = 30.0,
) -> PendingDecision:
    """Read one Decision through the Factory Backend, never through a local file."""
    base = (endpoint_url or resolve_factory_endpoint()).rstrip("/")
    if not base:
        raise DecisionError(
            "The Factory Backend URL is not configured. Set APPS_BASE_DOMAIN or "
            "MODAL_SANDBOX_ENDPOINT_URL."
        )
    user, secret = (username, password) if username and password else _credentials()
    auth = base64.b64encode(f"{user}:{secret}".encode("utf-8")).decode("utf-8")
    request = urllib.request.Request(
        f"{base}/api/decisions/{urllib.parse.quote(decision_id, safe='')}",
        headers={"Accept": "application/json", "Authorization": f"Basic {auth}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            message = json.loads(detail).get("detail", detail)
        except (json.JSONDecodeError, AttributeError):
            message = detail
        if exc.code == 404:
            raise DecisionNotFoundError(
                message or f"Decision '{decision_id}' was not found."
            ) from None
        if exc.code in (401, 403):
            raise DecisionError(
                "The Factory Backend rejected the request; check WEB_UI_USERNAME and WEB_UI_PASSWORD."
            ) from None
        raise DecisionError(f"Factory Backend error ({exc.code}): {message}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DecisionError(f"Failed to reach the Factory Backend: {exc}") from None
    if not isinstance(payload, dict):
        raise DecisionValidationError(
            "Factory Backend Decision response must be a JSON object."
        )
    return decision_from_view(payload)


class ApiDecisionReader:
    """The CLI's read path: fetch the record, then apply the one shared approval rule."""

    def __init__(
        self,
        *,
        endpoint_url: str | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout: float = 30.0,
    ):
        self.endpoint_url = endpoint_url
        self.username = username
        self.password = password
        self.timeout = timeout

    def require_approved(
        self,
        decision_id: str,
        *,
        expected_kind: str | None = None,
        expected_repo: str | None = None,
        expected_text: str | None = None,
        expected_sha256: str | None = None,
    ) -> PendingDecision:
        record = fetch_decision(
            decision_id,
            endpoint_url=self.endpoint_url,
            username=self.username,
            password=self.password,
            timeout=self.timeout,
        )
        return require_approved_record(
            record,
            expected_kind=expected_kind,
            expected_repo=expected_repo,
            expected_text=expected_text,
            expected_sha256=expected_sha256,
        )


def default_decision_reader() -> ApiDecisionReader:
    return ApiDecisionReader()


__all__ = [
    "ApiDecisionReader",
    "decision_from_view",
    "default_decision_reader",
    "fetch_decision",
]
