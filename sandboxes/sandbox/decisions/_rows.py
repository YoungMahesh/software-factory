"""Row shape, JSON encoding, secret checks, and legacy import validation for `decisions`."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ._models import (
    DECISION_KINDS,
    DECISION_STATES,
    DecisionEvidence,
    DecisionIntegrityError,
    DecisionLeakCheck,
    DecisionValidationError,
    PendingDecision,
    assert_no_secrets,
)

COLUMNS = (
    "id, kind, subject, repo, title, exact_text, sha256, who_may_answer, state, "
    "created_at, answered_at, answered_by, answer_json, evidence_json, leak_check_json, details_json"
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions(
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  subject TEXT NOT NULL,
  repo TEXT,
  title TEXT NOT NULL,
  exact_text TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  who_may_answer TEXT NOT NULL,
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  answered_at TEXT,
  answered_by TEXT,
  answer_json TEXT,
  evidence_json TEXT NOT NULL DEFAULT '[]',
  leak_check_json TEXT,
  details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS decisions_state_created ON decisions(state, created_at);
CREATE INDEX IF NOT EXISTS decisions_repo ON decisions(repo);
CREATE INDEX IF NOT EXISTS decisions_kind ON decisions(kind);
"""


def json_text(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _load(text: str | None, default: Any) -> Any:
    return json.loads(text) if text else default


def evidence_json(
    evidence: tuple[DecisionEvidence, ...] | list[DecisionEvidence],
) -> str:
    return json_text(
        [
            {
                key: value
                for key, value in (
                    ("label", item.label),
                    ("detail", item.detail),
                    ("url", item.url),
                )
                if value is not None
            }
            for item in evidence
        ]
    )


def leak_json(leak_check: DecisionLeakCheck | None) -> str | None:
    if leak_check is None:
        return None
    return json_text(
        {
            "passed": leak_check.passed,
            "refusals": list(leak_check.refusals),
            "warnings": list(leak_check.warnings),
            "notes": list(leak_check.notes),
        }
    )


def row_to_record(row: sqlite3.Row) -> PendingDecision:
    raw_evidence = _load(row["evidence_json"], [])
    evidence = tuple(
        DecisionEvidence(
            label=str(item["label"]),
            detail=item.get("detail"),
            url=item.get("url"),
        )
        for item in raw_evidence
        if isinstance(item, dict) and item.get("label")
    )
    raw_leak = _load(row["leak_check_json"], None)
    leak_check = None
    if isinstance(raw_leak, dict):
        leak_check = DecisionLeakCheck(
            passed=bool(raw_leak.get("passed")),
            refusals=tuple(str(item) for item in raw_leak.get("refusals") or ()),
            warnings=tuple(str(item) for item in raw_leak.get("warnings") or ()),
            notes=tuple(str(item) for item in raw_leak.get("notes") or ()),
        )
    answer = _load(row["answer_json"], None)
    details = _load(row["details_json"], {})
    return PendingDecision(
        id=row["id"],
        kind=row["kind"],
        subject=row["subject"],
        repo=row["repo"],
        title=row["title"],
        exact_text=row["exact_text"],
        sha256=row["sha256"],
        who_may_answer=row["who_may_answer"],
        state=row["state"],
        created_at=row["created_at"],
        answered_at=row["answered_at"],
        answered_by=row["answered_by"],
        answer=answer if isinstance(answer, dict) else None,
        evidence=evidence,
        leak_check=leak_check,
        details=details if isinstance(details, dict) else {},
    )


def assert_record_secrets(
    record: PendingDecision, known_secrets: tuple[str, ...] = ()
) -> None:
    assert_no_secrets(
        {
            "title": record.title,
            "exact_text": record.exact_text,
            "answer": record.answer,
            "details": record.details,
            "evidence": [
                {"label": item.label, "detail": item.detail, "url": item.url}
                for item in record.evidence
            ],
        },
        known_secrets=known_secrets,
    )


def validate_import(record: PendingDecision) -> None:
    from ._models import validate_decision_id

    validate_decision_id(record.id)
    if record.kind not in DECISION_KINDS:
        raise DecisionValidationError(f"Unsupported decision kind {record.kind!r}.")
    if record.state not in DECISION_STATES:
        raise DecisionValidationError(f"Unsupported decision state {record.state!r}.")
    for name in (
        "subject",
        "title",
        "exact_text",
        "sha256",
        "who_may_answer",
        "created_at",
    ):
        if not str(getattr(record, name) or "").strip():
            raise DecisionValidationError(
                f"Decision '{record.id}' requires non-empty '{name}'."
            )
    if not record.text_matches_sha256:
        raise DecisionIntegrityError(
            f"Decision '{record.id}' exact text does not match its recorded sha256."
        )
    if record.state == "pending" and (record.answered_at or record.answered_by):
        raise DecisionValidationError(
            f"Pending decision '{record.id}' cannot carry answer metadata."
        )
    if record.state != "pending" and not record.answered_at:
        raise DecisionValidationError(
            f"Answered decision '{record.id}' requires 'answered_at'."
        )
    assert_record_secrets(record)
