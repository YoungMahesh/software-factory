"""Unit tests for durable operator decisions (`decisions/<id>.yml`) and CAS store transitions."""

from __future__ import annotations

import hashlib
import pytest
import yaml

from sandbox.config_store import ConfigStoreHTTPError, StoredFile
from sandbox.decisions import (
    DECISION_SCHEMA_VERSION,
    DecisionConflictError,
    DecisionEvidence,
    DecisionIntegrityError,
    DecisionLeakCheck,
    DecisionNotFoundError,
    DecisionStateError,
    DecisionStore,
    DecisionValidationError,
    assert_no_secrets,
    compute_text_sha256,
    parse_decision,
    validate_decision_id,
)


class LocalConfigStore:
    """In-memory Central Config Store stub preserving CAS SHA checks and file directory listings."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[str, bytes]] = {}
        self.seq = 0
        self.conflict_once: str | None = None

    def read(self, path: str) -> StoredFile | None:
        item = self.files.get(path)
        return StoredFile(path=path, sha=item[0], content=item[1]) if item else None

    def write(self, path: str, content: bytes, message: str, *, expected_sha: str | None = None) -> StoredFile:
        del message
        current = self.files.get(path)
        if self.conflict_once == path:
            self.conflict_once = None
            raw = yaml.safe_load(content.decode("utf-8"))
            raw["state"] = "declined"
            raw["answered_at"] = "2026-12-06T00:00:00Z"
            self.files[path] = ("concurrent-sha", yaml.safe_dump(raw, sort_keys=False).encode("utf-8"))
            raise ConfigStoreHTTPError(409, {"message": "conflict"}, path)
        if current is None and expected_sha is not None:
            raise ConfigStoreHTTPError(409, {"message": "missing file for update"}, path)
        if current is not None and expected_sha is None:
            raise ConfigStoreHTTPError(422, {"message": "sha wasn't supplied"}, path)
        if current is not None and expected_sha != current[0]:
            raise ConfigStoreHTTPError(409, {"message": "sha mismatch"}, path)
        self.seq += 1
        sha = f"sha-{self.seq}"
        self.files[path] = (sha, content)
        return StoredFile(path=path, sha=sha, content=content)

    def list_directory(self, path: str) -> list[dict[str, str]]:
        prefix = path.rstrip("/") + "/"
        entries = []
        seen: set[str] = set()
        for full in sorted(self.files):
            if not full.startswith(prefix):
                continue
            rest = full[len(prefix):]
            name = rest.split("/", 1)[0]
            if name in seen:
                continue
            seen.add(name)
            entries.append({"name": name, "type": "dir" if "/" in rest else "file"})
        return entries


def test_secret_exclusion_rejects_secret_keys_patterns_and_known_secrets() -> None:
    with pytest.raises(DecisionValidationError, match="cannot hold credential values"):
        assert_no_secrets({"api_key": "harmless-label"})
    with pytest.raises(DecisionValidationError, match="cannot contain a credential or secret value"):
        assert_no_secrets({"exact_text": "AGE-SECRET-KEY-1234567890ABCDEFGHIJKLMNOPQRST"})
    with pytest.raises(DecisionValidationError, match="cannot contain a credential or secret value"):
        assert_no_secrets({"exact_text": "postgres://user:supersecret@db.internal:5432/app"})
    with pytest.raises(DecisionValidationError, match="cannot contain a credential or secret value"):
        assert_no_secrets({"exact_text": "token=runtime-top-secret"}, known_secrets=("runtime-top-secret",))


def test_create_reuse_pending_and_approve_with_sha256_check() -> None:
    cfg = LocalConfigStore()
    store = DecisionStore(cfg)
    text = "Adopt features for example-service:\n- database"

    created = store.create(
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt database",
        exact_text=text,
        evidence=[DecisionEvidence(label="Scan", detail="pg in src/db.ts")],
        details={"features": ["web", "database"], "signup_emails": []},
    )
    assert created.state == "pending"
    assert created.sha256 == compute_text_sha256(text)
    assert created.text_matches_sha256

    reused = store.create(
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt database",
        exact_text=text,
        details={"features": ["web", "database"]},
    )
    assert reused.id == created.id

    with pytest.raises(DecisionIntegrityError, match="sha256"):
        store.answer(created.id, decision="approved", expected_sha256="f" * 64)

    approved = store.answer(
        created.id,
        decision="approved",
        expected_sha256=created.sha256,
        answered_by="operator",
        answer_payload={"features": ["web", "database"]},
        note="Looks right",
    )
    assert approved.state == "approved"
    assert approved.answered_by == "operator"
    assert approved.answer == {"features": ["web", "database"], "decision": "approved", "note": "Looks right"}

    with pytest.raises(DecisionStateError, match="already approved"):
        store.answer(created.id, decision="declined", expected_sha256=created.sha256)

    found = store.require_approved(
        created.id,
        expected_kind="project-feature-adoption",
        expected_repo="example-service",
        expected_text=text,
        expected_sha256=created.sha256,
    )
    assert found.id == created.id


def test_tampered_yaml_detected_on_read_and_refused_on_answer_and_require() -> None:
    cfg = LocalConfigStore()
    store = DecisionStore(cfg)
    created = store.create(
        kind="host-key-pin",
        subject="factory.example",
        title="Pin SSH host key",
        exact_text="Pin ed25519 fingerprint SHA256:abc",
    )
    path = store.path(created.id)
    raw = yaml.safe_load(cfg.read(path).content.decode("utf-8"))
    raw["exact_text"] = "Pin DIFFERENT fingerprint!"
    cfg.files[path] = ("tampered-sha", yaml.safe_dump(raw, sort_keys=False).encode("utf-8"))

    _, parsed = store.read(created.id)
    assert parsed is not None
    assert not parsed.text_matches_sha256
    assert parsed.sha256 == hashlib.sha256(b"Pin ed25519 fingerprint SHA256:abc").hexdigest()

    with pytest.raises(DecisionIntegrityError, match="no longer matches|does not match"):
        store.answer(created.id, decision="approved")


def test_absorption_proposal_blocks_approval_without_passing_leak_check() -> None:
    cfg = LocalConfigStore()
    store = DecisionStore(cfg)
    blocked = store.create(
        kind="absorption-proposal",
        subject="example-service/prop-1",
        repo="example-service",
        title="File absorption proposal",
        exact_text="Propose pattern X",
        leak_check=DecisionLeakCheck(passed=False, refusals=("Secret token literal",)),
    )
    with pytest.raises(DecisionStateError, match="leak check"):
        store.answer(blocked.id, decision="approved", expected_sha256=blocked.sha256)

    declined = store.answer(blocked.id, decision="declined", expected_sha256=blocked.sha256)
    assert declined.state == "declined"


def test_concurrent_answer_raises_conflict_and_list_orders_pending_first() -> None:
    cfg = LocalConfigStore()
    store = DecisionStore(cfg)
    d1 = store.create(kind="deploy-approval", subject="web", title="Deploy v1", exact_text="Deploy v1")
    d2 = store.create(kind="deploy-approval", subject="api", title="Deploy v2", exact_text="Deploy v2")
    store.answer(d1.id, decision="approved", expected_sha256=d1.sha256)

    listed = store.list_all()
    assert [item.id for item in listed] == [d2.id, d1.id]

    path = store.path(d2.id)
    cfg.conflict_once = path
    with pytest.raises(DecisionConflictError, match="already answered"):
        store.answer(d2.id, decision="approved", expected_sha256=d2.sha256)

    with pytest.raises(DecisionNotFoundError):
        store.require_approved("missing-decision")

    with pytest.raises(DecisionValidationError):
        validate_decision_id("../bad")

    assert DECISION_SCHEMA_VERSION == 1
    assert parse_decision(cfg.read(path).content).state == "declined"
