"""CLI tests for `--decision` consumption in `projects provision` and `projects compare file`."""

from __future__ import annotations

import io
import tarfile

import pytest

from sandbox.config_store import StoredFile
from sandbox.decisions import DecisionLeakCheck, DecisionStore
from sandbox.projects import _cli as projects_cli
from sandbox.projects._comparison import AreaFinding, ComparisonReport, Proposal
from sandbox.projects._comparison_store import ComparisonStore
from sandbox.projects._compare_cli import run_compare
from sandbox.projects._filing import FilingDeps
from sandbox.projects._leak_guard import GuardSources
from sandbox.projects._leak_secrets import SecretValues
from sandbox.projects._manifest import ProjectManifestStore
from sandbox.projects._provision import ProvisionReport, ResourceOutcome
from sandbox.projects._provision_cli import run_provision
from sandbox.staging_env import MergeResult


class MemoryConfig:
    """In-memory Central Config Store stub supporting manifests and comparison reports."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[str, bytes]] = {}
        self.seq = 0

    def read(self, path: str) -> StoredFile | None:
        item = self.files.get(path)
        return StoredFile(path=path, sha=item[0], content=item[1]) if item else None

    def write(self, path: str, content: bytes, message: str, *, expected_sha: str | None = None) -> StoredFile:
        del message, expected_sha
        self.seq += 1
        sha = f"s-{self.seq}"
        self.files[path] = (sha, content)
        return StoredFile(path=path, sha=sha, content=content)

    def list_directory(self, path: str) -> list[dict[str, str]]:
        prefix = path.rstrip("/") + "/"
        seen: set[str] = set()
        out: list[dict[str, str]] = []
        for full in sorted(self.files):
            if not full.startswith(prefix):
                continue
            rest = full[len(prefix):]
            name = rest.split("/", 1)[0]
            if name in seen:
                continue
            seen.add(name)
            out.append({"name": name, "type": "dir" if "/" in rest else "file"})
        return out


def test_provision_cli_requires_features_or_decision_before_credentials(capsys) -> None:
    parser = projects_cli.create_parser()
    with pytest.raises(SystemExit) as exc:
        args = parser.parse_args(["provision", "example-service"])
        run_provision(args, "example-org", "tok")
    assert exc.value.code == 2
    assert "provide at least one feature or --decision" in capsys.readouterr().err


def test_provision_cli_uses_approved_decision_and_refuses_unapproved(
    monkeypatch, capsys, tmp_path
) -> None:
    cfg = MemoryConfig()
    decisions = DecisionStore(tmp_path / "factory.db")
    dec = decisions.create(
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt auth + db",
        exact_text="Adopt auth + database for example-service",
        details={"features": ["web", "database", "auth"], "signup_emails": ["operator@example.com"]},
    )

    parser = projects_cli.create_parser()
    pending_args = parser.parse_args(["provision", "example-service", "--decision", dec.id])
    assert run_provision(pending_args, "example-org", "tok", decision_store=decisions) == 1
    assert "operator approval is required" in capsys.readouterr().err

    decisions.answer(
        dec.id,
        decision="approved",
        expected_sha256=dec.sha256,
        answer_payload={"features": ["web", "database", "auth"], "signup_emails": ["operator@example.com"]},
    )

    calls: list[tuple[str, list[str], list[str]]] = []

    def _fake_provision(repo, features, **kwargs):
        calls.append((repo, list(features), list(kwargs.get("signup_emails") or ())))
        return ProvisionReport(
            repo=repo,
            resource_plane_project=repo,
            resources=(ResourceOutcome(feature="database", kind="postgres", name=f"{repo}-db", created=True),),
            merge=MergeResult(values={"DATABASE_URL": "s"}, added=("DATABASE_URL",), kept=(), replaced=()),
            wrote_staging_env=True,
        )

    from sandbox.projects import _provision_cli
    monkeypatch.setattr(_provision_cli, "provision_project", _fake_provision)

    ok_args = parser.parse_args(["provision", "example-service", "--decision", dec.id, "--confirm", dec.sha256])
    assert run_provision(ok_args, "example-org", "tok", decision_store=decisions) == 0
    assert calls == [("example-service", ["database", "auth"], ["operator@example.com"])]
    assert "Resource Plane Project: example-service" in capsys.readouterr().out


def test_compare_file_consumes_approved_decision_record(capsys, tmp_path) -> None:
    cfg = MemoryConfig()
    ProjectManifestStore(cfg).register("example-service")
    comparisons = ComparisonStore(cfg)
    comparisons.save(
        "example-service",
        ComparisonReport(
            compared_commit="c" * 40,
            areas=(AreaFinding(area="auth", verdict="project-better", reason="sessions ok"),),
            proposals=(
                Proposal(
                    id="auth-revoke-active-sessions-on-password-change",
                    area="auth",
                    title="Revoke active sessions on password change",
                    criterion="safer-default",
                    evidence="Old sessions remain active.",
                    generality="Applies generally.",
                ),
            ),
        ),
    )

    from sandbox.projects._proposal_issue import compose_issue, filing_repository
    from sandbox.projects._registry import load_registry

    registry = load_registry()
    repository = filing_repository(registry)
    proposal = comparisons.read("example-service")[1].view().proposals[0]
    issue = compose_issue(proposal, repository)

    decisions = DecisionStore(tmp_path / "factory.db")
    dec = decisions.create(
        kind="absorption-proposal",
        subject="example-service/auth-revoke-active-sessions-on-password-change",
        repo="example-service",
        title="File absorption proposal",
        exact_text=issue.text,
        leak_check=DecisionLeakCheck(passed=True),
    )

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo("repo/README.md")
        data = b"clean file\n"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    archive_bytes = buf.getvalue()

    parser = projects_cli.create_parser()
    filed_links: list[str] = []
    deps = FilingDeps(
        sources=GuardSources(
            project=lambda: ("c" * 40, archive_bytes),
            factory=lambda: archive_bytes,
            secrets=lambda: SecretValues(),
        ),
        create_issue=lambda target_repo, title, body, labels: filed_links.append(
            f"https://github.com/{target_repo}/issues/999"
        )
        or filed_links[-1],
    )

    unapproved_args = parser.parse_args(
        ["compare", "file", "example-service", "auth-revoke-active-sessions-on-password-change", "--decision", dec.id]
    )
    assert run_compare(
        unapproved_args, lambda: ("example-org", "tok"), store=comparisons, filing=deps, environ={},
        decisions=decisions,
    ) == 1
    assert "operator approval is required" in capsys.readouterr().err
    assert filed_links == []

    decisions.answer(dec.id, decision="approved", expected_sha256=dec.sha256)
    approved_args = parser.parse_args(
        ["compare", "file", "example-service", "auth-revoke-active-sessions-on-password-change", "--decision", dec.id]
    )
    assert run_compare(
        approved_args, lambda: ("example-org", "tok"), store=comparisons, filing=deps, environ={},
        decisions=decisions,
    ) == 0
    assert filed_links == [f"https://github.com/{repository}/issues/999"]
    assert (
        comparisons.read("example-service")[1].decisions["auth-revoke-active-sessions-on-password-change"].status
        == "filed"
    )
