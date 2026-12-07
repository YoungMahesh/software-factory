"""Schema, validation, secret-exclusion guard, and SHA-256 integrity for `decisions/<id>.yml` (ADR 0158)."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import yaml

DECISION_SCHEMA_VERSION = 1
DECISION_KINDS: tuple[str, ...] = (
    "project-feature-adoption",
    "absorption-proposal",
    "host-key-pin",
    "credential-refresh",
    "verification-risk",
    "deploy-approval",
)
DECISION_STATES: tuple[str, ...] = ("pending", "approved", "declined")

_DECISION_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SECRET_KEY_PARTS = (
    "password", "passwd", "secret", "token", "private_key", "access_key", "secret_key",
    "api_key", "database_url", "connection_string", "age_key", "credential",
)
_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AGE-SECRET-KEY-[A-Z0-9]{20,}"),
    re.compile(r"ENC\[AES\d+_GCM,"),
    re.compile(r"\bsops:\s*\n", re.MULTILINE),
    re.compile(r"://[^/\s:@]+:[^/\s@]+@"),
    re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{12,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
)
_ALLOWED_KEYS = {
    "schema_version", "id", "kind", "subject", "repo", "title", "exact_text", "sha256",
    "who_may_answer", "state", "created_at", "answered_at", "answered_by", "answer",
    "evidence", "leak_check", "details",
}


class DecisionError(ValueError):
    """Base error for durable operator decision records."""


class DecisionNotFoundError(DecisionError):
    """Raised when a decision record does not exist."""


class DecisionValidationError(DecisionError):
    """Raised when a decision record or input breaks the schema or contains a secret."""


class DecisionStateError(DecisionError):
    """Raised when a transition is illegal (for example answering an already-answered decision)."""


class DecisionIntegrityError(DecisionError):
    """Raised when the decision text or sha256 does not match what was approved."""


class DecisionConflictError(DecisionError):
    """Raised on concurrent modification in the Central Config Store."""


class DecisionBusyError(DecisionError):
    """Raised when repeated compare-and-swap retries collide."""


@dataclass(frozen=True)
class DecisionEvidence:
    label: str
    detail: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class DecisionLeakCheck:
    passed: bool
    refusals: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PendingDecision:
    id: str
    kind: str
    subject: str
    title: str
    exact_text: str
    sha256: str
    who_may_answer: str
    state: str
    created_at: str
    repo: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None
    answer: dict[str, Any] | None = None
    evidence: tuple[DecisionEvidence, ...] = ()
    leak_check: DecisionLeakCheck | None = None
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def text_matches_sha256(self) -> bool:
        """True only when the stored `exact_text` hashes to `sha256`."""
        return bool(_SHA256.fullmatch(self.sha256.lower())) and hmac.compare_digest(
            compute_text_sha256(self.exact_text), self.sha256.lower()
        )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_text_sha256(exact_text: str) -> str:
    return hashlib.sha256(exact_text.encode("utf-8")).hexdigest()


def validate_decision_id(decision_id: str) -> str:
    clean = (decision_id or "").strip()
    if not _DECISION_ID.fullmatch(clean) or clean in (".", ".."):
        raise DecisionValidationError("Decision id must use lowercase letters, digits, '.', '_' or '-' only.")
    return clean


def _validate_evidence_url(url: str | None) -> str | None:
    if url is None:
        return None
    clean = url.strip()
    if not clean:
        return None
    parsed = urlsplit(clean)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise DecisionValidationError("Decision evidence URLs must be http or https URLs.")
    return clean


def _check_text_for_secrets(text: str, *, where: str, known_secrets: tuple[str, ...] = ()) -> None:
    for pattern in _SECRET_VALUE_PATTERNS:
        if pattern.search(text):
            raise DecisionValidationError(f"Decision record {where} cannot contain a credential or secret value.")
    for secret in known_secrets:
        if secret and len(secret) >= 6 and secret in text:
            raise DecisionValidationError(f"Decision record {where} cannot contain a credential or secret value.")


def assert_no_secrets(value: Any, *, where: str = "record", known_secrets: tuple[str, ...] = ()) -> None:
    """Reject credential-like keys or secret value patterns before writing to Central Config Store."""
    if isinstance(value, str):
        _check_text_for_secrets(value, where=where, known_secrets=known_secrets)
        return
    if isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            assert_no_secrets(item, where=f"{where}[{idx}]", known_secrets=known_secrets)
        return
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key).lower()
            if any(part in key_text for part in _SECRET_KEY_PARTS) and child not in (None, "", [], {}):
                raise DecisionValidationError(
                    f"Decision record field '{where}.{key}' cannot hold credential values."
                )
            assert_no_secrets(child, where=f"{where}.{key}", known_secrets=known_secrets)


def _parse_evidence(raw: Any) -> tuple[DecisionEvidence, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise DecisionValidationError("Decision 'evidence' must be a list.")
    items: list[DecisionEvidence] = []
    for entry in raw:
        if not isinstance(entry, dict) or not isinstance(entry.get("label"), str) or not entry["label"].strip():
            raise DecisionValidationError("Each decision evidence item requires a non-empty 'label'.")
        detail = entry.get("detail")
        if detail is not None and not isinstance(detail, str):
            raise DecisionValidationError("Decision evidence 'detail' must be a string.")
        url = entry.get("url")
        if url is not None and not isinstance(url, str):
            raise DecisionValidationError("Decision evidence 'url' must be a string.")
        items.append(DecisionEvidence(
            label=entry["label"].strip(),
            detail=detail.strip() if isinstance(detail, str) and detail.strip() else None,
            url=_validate_evidence_url(url),
        ))
    return tuple(items)


def _parse_leak_check(raw: Any) -> DecisionLeakCheck | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or type(raw.get("passed")) is not bool:
        raise DecisionValidationError("Decision 'leak_check' must be a mapping with boolean 'passed'.")
    return DecisionLeakCheck(
        passed=raw["passed"],
        refusals=tuple(str(item) for item in (raw.get("refusals") or ())),
        warnings=tuple(str(item) for item in (raw.get("warnings") or ())),
        notes=tuple(str(item) for item in (raw.get("notes") or ())),
    )


def parse_decision(content: bytes) -> PendingDecision:
    try:
        raw = yaml.safe_load(content.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise DecisionValidationError(f"Decision record is not valid UTF-8 YAML: {exc}") from exc
    if not isinstance(raw, dict) or type(raw.get("schema_version")) is not int or raw["schema_version"] != DECISION_SCHEMA_VERSION:
        raise DecisionValidationError(f"Decision record must use schema_version: {DECISION_SCHEMA_VERSION}.")
    unknown = set(raw) - _ALLOWED_KEYS
    if unknown:
        raise DecisionValidationError(f"Decision record has unknown fields: {', '.join(sorted(unknown))}.")
    decision_id = validate_decision_id(str(raw.get("id") or ""))
    kind = raw.get("kind")
    if kind not in DECISION_KINDS:
        raise DecisionValidationError(f"Decision '{decision_id}' has unsupported kind {kind!r}.")
    state = raw.get("state")
    if state not in DECISION_STATES:
        raise DecisionValidationError(f"Decision '{decision_id}' has invalid state {state!r}.")
    for required in ("subject", "title", "exact_text", "sha256", "who_may_answer", "created_at"):
        val = raw.get(required)
        if not isinstance(val, str) or not val.strip():
            raise DecisionValidationError(f"Decision '{decision_id}' requires non-empty string '{required}'.")
    sha = raw["sha256"].strip().lower()
    if not _SHA256.fullmatch(sha):
        raise DecisionValidationError(f"Decision '{decision_id}' has malformed sha256.")
    repo = raw.get("repo")
    if repo is not None:
        from sandbox.projects._manifest import ProjectManifestError, validate_repo_name
        try:
            repo = validate_repo_name(str(repo))
        except ProjectManifestError as exc:
            raise DecisionValidationError(str(exc)) from None
    answered_at = raw.get("answered_at")
    answered_by = raw.get("answered_by")
    if state == "pending" and (answered_at is not None or answered_by is not None):
        raise DecisionValidationError(f"Pending decision '{decision_id}' cannot already carry answer metadata.")
    if state != "pending" and (not isinstance(answered_at, str) or not answered_at.strip()):
        raise DecisionValidationError(f"Answered decision '{decision_id}' requires 'answered_at'.")
    answer = raw.get("answer")
    if answer is not None and not isinstance(answer, dict):
        raise DecisionValidationError(f"Decision '{decision_id}' 'answer' must be a mapping.")
    details = raw.get("details") or {}
    if not isinstance(details, dict):
        raise DecisionValidationError(f"Decision '{decision_id}' 'details' must be a mapping.")
    evidence = _parse_evidence(raw.get("evidence"))
    leak_check = _parse_leak_check(raw.get("leak_check"))
    assert_no_secrets({
        "title": raw["title"],
        "exact_text": raw["exact_text"],
        "answer": answer,
        "details": details,
        "evidence": [{"label": item.label, "detail": item.detail, "url": item.url} for item in evidence],
    })
    return PendingDecision(
        id=decision_id,
        kind=kind,
        subject=raw["subject"].strip(),
        repo=repo,
        title=raw["title"].strip(),
        exact_text=raw["exact_text"],
        sha256=sha,
        who_may_answer=raw["who_may_answer"].strip(),
        state=state,
        created_at=raw["created_at"].strip(),
        answered_at=answered_at.strip() if isinstance(answered_at, str) else None,
        answered_by=answered_by.strip() if isinstance(answered_by, str) and answered_by.strip() else None,
        answer=answer,
        evidence=evidence,
        leak_check=leak_check,
        details=details,
    )


def serialize_decision(decision: PendingDecision, *, known_secrets: tuple[str, ...] = ()) -> bytes:
    assert_no_secrets(
        {
            "title": decision.title,
            "exact_text": decision.exact_text,
            "answer": decision.answer,
            "details": decision.details,
            "evidence": [
                {"label": item.label, "detail": item.detail, "url": item.url}
                for item in decision.evidence
            ],
        },
        known_secrets=known_secrets,
    )
    payload: dict[str, Any] = {
        "schema_version": DECISION_SCHEMA_VERSION,
        "id": decision.id,
        "kind": decision.kind,
        "subject": decision.subject,
        **({"repo": decision.repo} if decision.repo else {}),
        "title": decision.title,
        "exact_text": decision.exact_text,
        "sha256": decision.sha256,
        "who_may_answer": decision.who_may_answer,
        "state": decision.state,
        "created_at": decision.created_at,
    }
    if decision.answered_at is not None:
        payload["answered_at"] = decision.answered_at
    if decision.answered_by is not None:
        payload["answered_by"] = decision.answered_by
    if decision.answer is not None:
        payload["answer"] = decision.answer
    if decision.evidence:
        payload["evidence"] = [
            {k: v for k, v in (("label", item.label), ("detail", item.detail), ("url", item.url)) if v is not None}
            for item in decision.evidence
        ]
    if decision.leak_check is not None:
        payload["leak_check"] = {
            "passed": decision.leak_check.passed,
            "refusals": list(decision.leak_check.refusals),
            "warnings": list(decision.leak_check.warnings),
            "notes": list(decision.leak_check.notes),
        }
    if decision.details:
        payload["details"] = decision.details
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True).encode("utf-8")
