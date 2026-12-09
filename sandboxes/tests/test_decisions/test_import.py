"""One-time import of legacy `decisions/*.yml` into factory.db (ADR 0158 amendment)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from sandbox.apps._store import FactoryStateStore
from sandbox.config_store import StoredFile
from sandbox.decisions import PendingDecision, compute_text_sha256, serialize_decision
from sandbox.state_cli import _import_decisions


class MemoryConfig:
    def __init__(self, files: dict[str, bytes]):
        self.files = files

    def list_directory(self, path: str) -> list[dict[str, str]]:
        prefix = path.rstrip("/") + "/"
        return [
            {"name": name[len(prefix) :], "type": "file"}
            for name in sorted(self.files)
            if name.startswith(prefix)
        ]

    def read(self, path: str) -> StoredFile | None:
        content = self.files.get(path)
        return StoredFile(path=path, sha="sha", content=content) if content else None


def _record() -> PendingDecision:
    text = "Adopt database for example-service"
    return PendingDecision(
        id="adoption-example-service-1a2b3c4d",
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt database",
        exact_text=text,
        sha256=compute_text_sha256(text),
        who_may_answer="operator",
        state="approved",
        created_at="2026-12-01T00:00:00+00:00",
        answered_at="2026-12-01T00:05:00+00:00",
        answered_by="operator",
        answer={"decision": "approved", "features": ["database"]},
    )


def _setup(monkeypatch, tmp_path, memory: MemoryConfig):
    monkeypatch.setattr(
        "sandbox.config_store.CentralConfigStore", lambda owner, token: memory
    )
    monkeypatch.setattr("sandbox.env_store.resolve_gh_org", lambda: "example-org")
    monkeypatch.setattr("sandbox.env_store.resolve_gh_token", lambda: "token")
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    return store, SimpleNamespace(org=None, token=None)


def test_import_preserves_the_record_and_is_idempotent(
    monkeypatch, tmp_path, capsys
) -> None:
    record = _record()
    memory = MemoryConfig(
        {"decisions/adoption-example-service-1a2b3c4d.yml": serialize_decision(record)}
    )
    store, args = _setup(monkeypatch, tmp_path, memory)

    assert _import_decisions(store, args) == 0
    assert "Imported 1 Decision(s)" in capsys.readouterr().out
    assert _import_decisions(store, args) == 0
    assert "Imported 0 Decision(s)" in capsys.readouterr().out

    from sandbox.decisions import DecisionStore

    assert DecisionStore(store.database).read(record.id) == record


def test_import_reports_a_conflict_instead_of_overwriting(
    monkeypatch, tmp_path, capsys
) -> None:
    record = _record()
    memory = MemoryConfig(
        {"decisions/adoption-example-service-1a2b3c4d.yml": serialize_decision(record)}
    )
    store, args = _setup(monkeypatch, tmp_path, memory)
    assert _import_decisions(store, args) == 0
    capsys.readouterr()

    memory.files["decisions/adoption-example-service-1a2b3c4d.yml"] = (
        serialize_decision(replace(record, title="Changed title"))
    )
    assert _import_decisions(store, args) == 1
    assert "Conflict" in capsys.readouterr().err
