"""``projects verify``: check a project's merged default-branch commit and only then record its features.

ADR 0138 step 5, ADR 0135 decisions 2 and 4, ADR 0139 and ADR 0102. Every external seam is injected (`VerifyDeps`):
GitHub, the checkout, the project's commands, Docker, `deploy-app`, the health request and the manifest store. The
Clean-Room Run (ADR 0144) follows the gate and precedes the deploy. The manifest is written once, last, and only after every earlier stage passed and the default branch still points at the commit
that was checked, so a failure at any stage leaves it exactly as it was.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sandbox.app_deploy import AppDeployRequest, AppDeployResult
from sandbox.config_store import ConfigStoreError
from sandbox.projects._clean_room import CleanRoomError, CleanRoomTools, require_docker, run_clean_room
from sandbox.projects._gate import (
    GateError,
    Runner,
    StepResult,
    detect_package_manager,
    gate_environment,
    install_dependencies,
    run_checks,
)
from sandbox.projects._github import ProjectGitHubError, RemoteProjectRevision
from sandbox.projects._health import HEALTH_PATH, HealthOutcome, await_health, required_checks
from sandbox.projects._manifest import (
    FeatureConflictError,
    ManifestBusyError,
    ProjectManifestError,
    ProjectManifestStore,
)
from sandbox.projects._receipts import InventoryReceipt, InventoryReceiptStore
from sandbox.projects._redact import scrub
from sandbox.projects._registry import FeatureRegistry
from sandbox.projects._sync import SyncError, sync_project
from sandbox.projects._verify_features import FeatureTarget, check_request, select_targets
from sandbox.projects._verify_report import ACK_FLAG, FeatureResult, VerifyFailure, VerifyReport


@dataclass
class VerifyDeps:
    preflight: Callable[[], None]
    head: Callable[[], RemoteProjectRevision]
    fetch: Callable[[str, Path], object]
    run: Runner
    registry: FeatureRegistry
    manifests: ProjectManifestStore
    deploy: Callable[[AppDeployRequest], AppDeployResult]
    # Docker and the loopback health read of the Clean-Room Run. Required: a test that forgets it must not reach Docker.
    clean_room: CleanRoomTools
    health: Callable[[str, dict[str, str]], HealthOutcome] = await_health
    receipts: InventoryReceiptStore = field(default_factory=InventoryReceiptStore)
    say: Callable[[str], None] = print
    secrets: tuple[str, ...] = ()


@dataclass
class _State:
    """What a failure report needs to show about the run so far."""

    branch: str | None = None
    commit: str | None = None
    url: str | None = None
    steps: list[StepResult] = field(default_factory=list)
    targets: list[FeatureTarget] = field(default_factory=list)
    installed: frozenset[str] = frozenset()


def _require_head(deps: VerifyDeps, branch: str, commit: str, stage: str) -> None:
    try:
        now = deps.head()
    except ProjectGitHubError as exc:
        raise VerifyFailure(stage, f"Cannot confirm the default branch is unchanged: {scrub(str(exc), deps.secrets)}") from None
    if now.default_branch != branch or now.commit_sha != commit:
        moved = (now.commit_sha or "nothing")[:12]
        raise VerifyFailure(
            stage, f"The default branch {branch} moved from {commit[:12]} to {moved} (or was renamed) during "
                   "verification. Nothing was recorded; run verify again on the new head.")


def _gate(checkout: Path, home: Path, deps: VerifyDeps, state: _State, requested: list[str], ack: bool) -> None:
    """Install, payload check, typecheck, build and tests, in that order; selects the targets once install is done."""
    env = gate_environment(home)

    def step(result: StepResult) -> None:
        state.steps.append(result)
        deps.say(f"  {result.name:<10} {result.status.upper():<8} {result.detail.splitlines()[0] if result.detail else ''}".rstrip())

    try:
        manager = detect_package_manager(checkout)
        install_dependencies(checkout, manager, deps.run, env, step)
        sync = sync_project(checkout, deps.registry, check=True)
    except GateError as exc:
        raise VerifyFailure("gate", scrub(str(exc), deps.secrets)) from None
    except SyncError as exc:
        raise VerifyFailure("payload", str(exc)) from None
    if sync.differing:
        listed = ", ".join(f"{c.path} ({c.status})" for c in sync.differing[:10])
        step(StepResult("payload", "failed", f"{len(sync.differing)} of {len(sync.changes)} files differ"))
        raise VerifyFailure("payload", f"{len(sync.differing)} of {len(sync.changes)} payload files differ from their package "
                            f"version: {listed}. Run `modal-sandbox projects sync <repo>` on a branch, merge it, and verify again."
                            + (" Files marked not-factory are the project's own: move their content into its own file "
                               "first, or pass `--overwrite <path>` to sync." if sync.not_factory else ""))
    step(StepResult("payload", "passed", f"{len(sync.changes)} payload files match their package versions"))
    state.targets = select_targets(requested, sync.packages, deps.registry, checkout)
    state.installed = frozenset(package.feature_id for package in sync.packages)
    try:
        run_checks(checkout, manager, deps.run, env, step)
    except GateError as exc:
        raise VerifyFailure("gate", scrub(str(exc), deps.secrets)) from None
    tests = state.steps[-1]
    if tests.name == "tests" and tests.status == "failed" and not ack:
        raise VerifyFailure(
            "gate", "The project's own tests failed, which blocks recording. If they already failed before this change, "
                    f"pass {ACK_FLAG} to record anyway (the flag is printed in the result).\n" + scrub(tests.detail, deps.secrets))


def _clean_room(checkout: Path, deps: VerifyDeps, state: _State) -> None:
    """Run the project from its Portable Core alone, in Docker, with no factory credential. A failure stops verify."""
    deps.say("Running the project's Portable Core in Docker with no factory credential (the Clean-Room Run)...")
    try:
        result = run_clean_room(checkout, state.installed, deps.clean_room, say=deps.say, secrets_to_hide=deps.secrets)
    except CleanRoomError as exc:
        state.steps.append(StepResult("clean-room", "failed", f"{exc.stage}: {exc.message.splitlines()[0]}"))
        raise VerifyFailure("clean-room", f"The Clean-Room Run failed at its {exc.stage} stage. {scrub(exc.message, deps.secrets)}") from None
    state.steps.append(result)
    deps.say(f"  {result.name:<10} {result.status.upper():<8} {result.detail}")


def _record(deps: VerifyDeps, owner: str, repo: str, branch: str, commit: str, targets: list[FeatureTarget],
            before: dict[str, dict[str, Any]]) -> tuple[list[FeatureResult], tuple[str, ...], str | None]:
    """One conditional write of every target. Returns the results, retry receipt ids, and the error if it failed."""
    entries = {t.feature_id: {"version": t.version, "verified_commit": commit} for t in targets}
    expected = {t.feature_id: before.get(t.feature_id) for t in targets}
    try:
        deps.manifests.set_features(repo, entries, expected=expected)
    except FeatureConflictError as exc:
        raise VerifyFailure("record", f"{exc} Nothing was recorded; run verify again.") from None
    except (ConfigStoreError, ManifestBusyError, OSError) as exc:
        error = f"Central Config Store update failed: {scrub(str(exc), deps.secrets)}."
        ids: list[str] = []
        try:
            for target in targets:
                receipt = InventoryReceipt.create(
                    owner=owner, repo=repo, feature_id=target.feature_id, entry=entries[target.feature_id],
                    expected_feature=expected[target.feature_id], project_commit=commit, default_branch=branch)
                deps.receipts.save(receipt)
                ids.append(receipt.receipt_id)
        except OSError as save_error:
            ids = []
            error += f" The retry receipt could not be saved ({type(save_error).__name__}); run verify again."
        status = "pending retry" if ids else "not recorded"
        return [FeatureResult(t.feature_id, t.version, status) for t in targets], tuple(ids), error
    except ProjectManifestError as exc:
        raise VerifyFailure("record", str(exc)) from None
    return [FeatureResult(t.feature_id, t.version,
                          "already recorded" if before.get(t.feature_id) == entries[t.feature_id] else "recorded")
            for t in targets], (), None


def _deploy_and_read_health(owner: str, repo: str, branch: str, commit: str, deps: VerifyDeps, state: _State,
                            known: dict[str, dict[str, Any]]) -> None:
    ids = [t.feature_id for t in state.targets]
    _require_head(deps, branch, commit, "deploy")
    if "auth" not in ids and "auth" not in known:
        deps.say("Note: this project records no auth feature, so its Staging Environment is publicly reachable.")
    deps.say(f"Deploying {owner}/{repo} ({branch}) to the Staging Environment with deploy-app...")
    try:
        result = deps.deploy(AppDeployRequest(repo=f"{owner}/{repo}", branch=branch))
    except Exception as exc:  # noqa: BLE001 - deploy-app errors may echo remote output
        raise VerifyFailure("deploy", f"{type(exc).__name__}: {scrub(str(exc), deps.secrets)}") from None
    state.url = result.url
    state.steps.append(StepResult("deploy", "passed", result.url))
    deps.say(f"  deploy     PASSED   {result.url}")
    required = required_checks(ids)
    outcome = deps.health(result.url.rstrip("/") + HEALTH_PATH, required)
    if not outcome.passed:
        shown = ", ".join(f"{k}={v}" for k, v in sorted(outcome.checks.items())) or "none"
        state.steps.append(StepResult("health", "failed", f"checks: {shown}"))
        raise VerifyFailure(
            "health", f"{HEALTH_PATH} does not show the resources working. Checks reported: {shown}. If a resource "
                      "was never provisioned, run `modal-sandbox projects provision` for it.", outcome.failures)
    required_text = ", ".join(f"checks.{key}" for key in required.values()) or "no resource check required"
    state.steps.append(StepResult("health", "passed", required_text + (f" (status {outcome.status})" if outcome.status else "")))
    deps.say(f"  health     PASSED   {state.steps[-1].detail}")


def verify_project(owner: str, repo: str, requested: list[str], *, acknowledge_test_failures: bool,
                   deps: VerifyDeps) -> VerifyReport:
    """Run every stage in order and report what was recorded. An expected failure is a report, not an exception."""
    repository, state = f"{owner}/{repo}", _State()
    try:
        deps.preflight()
        try:
            require_docker(deps.clean_room)
        except CleanRoomError as exc:
            raise VerifyFailure("preflight", exc.message) from None
        wanted = check_request(requested, deps.registry)
        if acknowledge_test_failures:
            deps.say(f"{ACK_FLAG} is set: failing project tests will not block recording.")
        try:
            _, manifest = deps.manifests.read(repo)
            revision = deps.head()
        except (ConfigStoreError, ProjectManifestError, ProjectGitHubError) as exc:
            raise VerifyFailure("preflight", scrub(str(exc), deps.secrets)) from None
        if manifest is None:
            raise VerifyFailure("preflight", f"{repository} is not connected; run 'modal-sandbox projects connect {repo}' first.")
        if not revision.default_branch or not revision.commit_sha:
            raise VerifyFailure("preflight", f"{repository} has no commit on a default branch; there is nothing to verify.")
        branch, commit = revision.default_branch, revision.commit_sha
        state.branch, state.commit = branch, commit
        deps.say(f"Verifying {repository} at {commit[:12]}, the head of its default branch ({branch}).")
        with tempfile.TemporaryDirectory(prefix="factory-verify-") as scratch:
            checkout, home = Path(scratch) / "project", Path(scratch) / "home"
            home.mkdir()
            try:
                deps.fetch(commit, checkout)
            except ProjectGitHubError as exc:
                raise VerifyFailure("checkout", scrub(str(exc), deps.secrets)) from None
            _gate(checkout, home, deps, state, wanted, acknowledge_test_failures)
            _clean_room(checkout, deps, state)
        _deploy_and_read_health(owner, repo, branch, commit, deps, state, manifest.features)
        _require_head(deps, branch, commit, "record")
        features, receipts, error = _record(deps, owner, repo, branch, commit, state.targets, manifest.features)
    except VerifyFailure as failure:
        names = [t.feature_id for t in state.targets] or list(requested)
        features = [FeatureResult(name, None, "not recorded", failure.details.get(name, "")) for name in names]
        return VerifyReport(repository, state.branch, state.commit, tuple(features), tuple(state.steps),
                            failure.stage, failure.message, state.url, acknowledge_test_failures)
    if error:
        return VerifyReport(repository, branch, commit, tuple(features), tuple(state.steps), "record", error,
                            state.url, acknowledge_test_failures, receipts)
    return VerifyReport(repository, branch, commit, tuple(features), tuple(state.steps), None, None, state.url,
                        acknowledge_test_failures)
