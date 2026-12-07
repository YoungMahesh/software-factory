"""Central Config Store persistence for durable operator decisions (`decisions/<id>.yml`)."""

from __future__ import annotations

import hmac
import re
import uuid
from dataclasses import replace
from typing import Any

from sandbox.config_store import CentralConfigStore, ConfigStoreHTTPError, StoredFile
from sandbox.decisions._models import (
    DECISION_KINDS,
    DecisionBusyError,
    DecisionConflictError,
    DecisionEvidence,
    DecisionIntegrityError,
    DecisionLeakCheck,
    DecisionNotFoundError,
    DecisionStateError,
    DecisionValidationError,
    PendingDecision,
    compute_text_sha256,
    parse_decision,
    serialize_decision,
    utc_now_iso,
    validate_decision_id,
)

_SLUG = re.compile(r"[^a-z0-9]+")


def _slug_prefix(kind: str, subject: str) -> str:
    raw = _SLUG.sub("-", f"{kind.split('-', 1)[0]}-{subject}".lower()).strip("-")
    return (raw[:40].strip("-") or "decision")


class DecisionStore:
    """Reads, creates, and appends answers to `decisions/<id>.yml` with CAS writes."""

    def __init__(self, store: CentralConfigStore):
        self.store = store

    @staticmethod
    def path(decision_id: str) -> str:
        return f"decisions/{validate_decision_id(decision_id)}.yml"

    def read(self, decision_id: str) -> tuple[StoredFile | None, PendingDecision | None]:
        stored = self.store.read(self.path(decision_id))
        return stored, parse_decision(stored.content) if stored else None

    def list_all(
        self,
        *,
        state: str | None = None,
        repo: str | None = None,
        kind: str | None = None,
    ) -> list[PendingDecision]:
        entries = self.store.list_directory("decisions")
        decisions: list[PendingDecision] = []
        for entry in entries:
            name = str(entry.get("name") or "")
            if entry.get("type", "file") != "file" or not name.endswith(".yml"):
                continue
            decision_id = name[:-4]
            _, parsed = self.read(decision_id)
            if parsed is None:
                continue
            if state is not None and parsed.state != state:
                continue
            if repo is not None and parsed.repo != repo:
                continue
            if kind is not None and parsed.kind != kind:
                continue
            decisions.append(parsed)
        decisions.sort(key=lambda d: (0 if d.state == "pending" else 1, d.created_at, d.id), reverse=False)
        # Keep pending first, newest created_at first within each group.
        pending = sorted((d for d in decisions if d.state == "pending"), key=lambda d: (d.created_at, d.id), reverse=True)
        answered = sorted((d for d in decisions if d.state != "pending"), key=lambda d: (d.answered_at or d.created_at, d.id), reverse=True)
        return [*pending, *answered]

    def create(
        self,
        *,
        kind: str,
        subject: str,
        title: str,
        exact_text: str,
        repo: str | None = None,
        who_may_answer: str = "operator",
        evidence: tuple[DecisionEvidence, ...] | list[DecisionEvidence] = (),
        leak_check: DecisionLeakCheck | None = None,
        details: dict[str, Any] | None = None,
        decision_id: str | None = None,
        known_secrets: tuple[str, ...] = (),
        reuse_pending: bool = True,
    ) -> PendingDecision:
        if kind not in DECISION_KINDS:
            raise DecisionValidationError(f"Unsupported decision kind {kind!r}.")
        clean_subject = (subject or "").strip()
        clean_title = (title or "").strip()
        clean_who = (who_may_answer or "").strip()
        if not clean_subject or not clean_title or not exact_text.strip() or not clean_who:
            raise DecisionValidationError("Decision requires non-empty subject, title, exact_text, and who_may_answer.")
        clean_repo: str | None = None
        if repo is not None:
            from sandbox.projects._manifest import ProjectManifestError, validate_repo_name
            try:
                clean_repo = validate_repo_name(repo)
            except ProjectManifestError as exc:
                raise DecisionValidationError(str(exc)) from None

        sha = compute_text_sha256(exact_text)
        if reuse_pending and decision_id is None:
            for existing in self.list_all(state="pending", repo=clean_repo, kind=kind):
                if existing.subject == clean_subject and hmac.compare_digest(existing.sha256, sha):
                    return existing

        clean_id = validate_decision_id(
            decision_id or f"{_slug_prefix(kind, clean_subject)}-{uuid.uuid4().hex[:8]}"
        )
        record = PendingDecision(
            id=clean_id,
            kind=kind,
            subject=clean_subject,
            repo=clean_repo,
            title=clean_title[:200],
            exact_text=exact_text,
            sha256=sha,
            who_may_answer=clean_who,
            state="pending",
            created_at=utc_now_iso(),
            evidence=tuple(evidence),
            leak_check=leak_check,
            details=dict(details or {}),
        )
        body = serialize_decision(record, known_secrets=known_secrets)
        try:
            self.store.write(self.path(clean_id), body, f"Create pending decision {clean_id}")
        except ConfigStoreHTTPError as exc:
            if exc.creation_collision:
                raise DecisionConflictError(f"Decision '{clean_id}' already exists.") from exc
            raise
        return record

    def answer(
        self,
        decision_id: str,
        *,
        decision: str,
        expected_sha256: str | None = None,
        answered_by: str = "operator",
        answer_payload: dict[str, Any] | None = None,
        note: str | None = None,
        known_secrets: tuple[str, ...] = (),
        attempts: int = 5,
    ) -> PendingDecision:
        if decision not in ("approved", "declined"):
            raise DecisionValidationError("Decision answer must be 'approved' or 'declined'.")
        clean_id = validate_decision_id(decision_id)
        for _ in range(attempts):
            stored, current = self.read(clean_id)
            if stored is None or current is None:
                raise DecisionNotFoundError(f"Decision '{clean_id}' was not found.")
            if current.state != "pending":
                raise DecisionStateError(
                    f"Decision '{clean_id}' is already {current.state} and cannot be overwritten."
                )
            if not current.text_matches_sha256:
                raise DecisionIntegrityError(
                    f"Decision '{clean_id}' exact text does not match its recorded sha256."
                )
            if expected_sha256 is not None and not hmac.compare_digest(
                expected_sha256.strip().lower(), current.sha256.lower()
            ):
                raise DecisionIntegrityError(
                    f"Decision '{clean_id}' sha256 does not match the reviewed text."
                )
            if (
                current.kind == "absorption-proposal"
                and decision == "approved"
                and (current.leak_check is None or not current.leak_check.passed)
            ):
                raise DecisionStateError(
                    f"Absorption proposal '{clean_id}' cannot be approved until the leak check passes."
                )

            merged_answer: dict[str, Any] = dict(answer_payload or {})
            merged_answer["decision"] = decision
            if note and note.strip():
                merged_answer["note"] = note.strip()
            updated = replace(
                current,
                state=decision,
                answered_at=utc_now_iso(),
                answered_by=(answered_by or "operator").strip() or "operator",
                answer=merged_answer,
            )
            body = serialize_decision(updated, known_secrets=known_secrets)
            try:
                self.store.write(
                    self.path(clean_id),
                    body,
                    f"Record {decision} decision {clean_id}",
                    expected_sha=stored.sha,
                )
                return updated
            except ConfigStoreHTTPError as exc:
                if exc.status != 409 and not exc.creation_collision:
                    raise
                _, latest = self.read(clean_id)
                if latest and latest.state != "pending":
                    raise DecisionConflictError(
                        f"Decision '{clean_id}' was already answered by someone else."
                    ) from exc
        raise DecisionBusyError(f"Decision '{clean_id}' kept changing; retry shortly.")

    def require_approved(
        self,
        decision_id: str,
        *,
        expected_kind: str | None = None,
        expected_repo: str | None = None,
        expected_text: str | None = None,
        expected_sha256: str | None = None,
    ) -> PendingDecision:
        clean_id = validate_decision_id(decision_id)
        _, current = self.read(clean_id)
        if current is None:
            raise DecisionNotFoundError(f"Decision '{clean_id}' was not found.")
        if expected_kind is not None and current.kind != expected_kind:
            raise DecisionValidationError(
                f"Decision '{clean_id}' is kind '{current.kind}', expected '{expected_kind}'."
            )
        if expected_repo is not None and current.repo != expected_repo:
            raise DecisionValidationError(
                f"Decision '{clean_id}' belongs to '{current.repo}', not '{expected_repo}'."
            )
        if not current.text_matches_sha256:
            raise DecisionIntegrityError(
                f"Decision '{clean_id}' approval is invalid: exact text no longer matches its sha256."
            )
        if expected_sha256 is not None and not hmac.compare_digest(
            expected_sha256.strip().lower(), current.sha256.lower()
        ):
            raise DecisionIntegrityError(
                f"Decision '{clean_id}' sha256 does not match the confirmed digest."
            )
        if expected_text is not None:
            actual_sha = compute_text_sha256(expected_text)
            if not hmac.compare_digest(actual_sha, current.sha256.lower()) or expected_text != current.exact_text:
                raise DecisionIntegrityError(
                    f"Decision '{clean_id}' text changed after approval (sha256 mismatch)."
                )
        if current.state != "approved":
            raise DecisionStateError(
                f"Decision '{clean_id}' is {current.state}; operator approval is required first."
            )
        return current
