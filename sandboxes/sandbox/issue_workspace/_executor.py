"""Durable host-side verification session executor (analysis only, never publication)."""

from __future__ import annotations

import time
from datetime import datetime

from sandbox.automation_runtime._attempt_support import quota_identity
from sandbox.automation_runtime._credentials import (
    OrchestrationSpecUnavailable,
    RuntimeCredentials,
)
from sandbox.automation_runtime._dispatch import (
    dispatch,
    ensure_project,
    wait_t3_ready,
)
from sandbox.automation_runtime._docker import DockerError, RunContainer
from sandbox.automation_runtime._images import ImageChecker
from sandbox.automation_runtime._outcome import RuntimeProtocolError, inspect_attempt
from sandbox.automation_runtime._state import (
    save_meta,
    stage_task_inputs,
    verification_tail,
)
from sandbox.automations._models import Run, now_iso

from ._baseline import GitBaseline
from ._models import SessionConflict, VerificationSession
from ._verification import build_prompt, parse_result, verification_task


class _Stopped(RuntimeError):
    def __init__(self, state: str, detail: str):
        self.state, self.detail = state, detail


class _FailedDuring(RuntimeError):
    def __init__(self, stage: str, detail: str):
        self.stage, self.detail = stage, detail


def _host_token() -> str | None:
    from sandbox.host_config import github_token

    return github_token()


class VerificationExecutor:
    """Prepare latest main, run one selected model, and persist findings without publishing."""

    def __init__(
        self,
        factory_store,
        store,
        *,
        docker_factory=RunContainer,
        credentials_factory=RuntimeCredentials,
        checker_factory=ImageChecker,
        baseline_factory=None,
        clock=time.time,
        sleep=time.sleep,
        poll_seconds=1,
    ):
        self.factory_store, self.store = factory_store, store
        self.docker_factory = docker_factory
        self.credentials_factory = credentials_factory
        self.checker_factory = checker_factory
        self.baseline_factory = baseline_factory or (
            lambda root: GitBaseline(root, token_resolver=_host_token)
        )
        self.clock, self.sleep, self.poll_seconds = clock, sleep, poll_seconds

    def execute(self, session: VerificationSession, *, fence: int) -> dict:
        container = self.docker_factory(self.factory_store.root_dir, session.id)
        container.prepare()
        context = None
        closed = False
        phase = "preparation"
        try:
            self._check(session, fence)
            task = verification_task(session)
            checker = self.checker_factory(self.factory_store.root_dir)
            checked = checker.check(task)
            readiness = checked.get("readiness") or {}
            image = checked.get("image_digest")
            if not readiness.get("ready") or not image:
                return self._discard_and_finish(
                    container,
                    session,
                    fence,
                    "failed",
                    error=preparation_detail(readiness),
                    failure_stage="preparation",
                )
            preflight = checker.preflight(task, image)
            if not (preflight.get("readiness") or {}).get("ready"):
                return self._discard_and_finish(
                    container, session, fence, "failed",
                    error=preparation_detail(preflight.get("readiness") or {}),
                    failure_stage="preparation",
                )
            self._persist(session, fence, state="preparing", image_digest=image)
            self._check(session, fence)

            try:
                baseline = self.baseline_factory(self.factory_store.root_dir).prepare(
                    session.repo, container.workspace
                )
            except Exception as error:
                return self._discard_and_finish(
                    container,
                    session,
                    fence,
                    "failed",
                    error=_preparation_message(error),
                    failure_stage="preparation",
                )
            self._persist(session, fence, baseline=baseline, error=None)
            session = session.model_copy(update={"baseline": baseline})
            self._check(session, fence)
            container.make_accessible()

            bootstrapped = container.stage(
                image,
                ["repo-bootstrap", "--directory", "/workspace"],
                timeout=min(900, self._remaining(session)),
                check_cancel=lambda: self._check(session, fence),
            )
            if bootstrapped.returncode:
                tail = verification_tail(bootstrapped)
                return self._discard_and_finish(
                    container,
                    session,
                    fence,
                    "failed",
                    error="Repository dependency preparation failed"
                    + (f": {tail}" if tail else ""),
                    failure_stage="preparation",
                )
            self._check(session, fence)
            stage_task_inputs(task, container)

            try:
                context = self.credentials_factory(
                    self.factory_store,
                    task,
                    session.id,
                    container.state,
                    self._remaining(session),
                )
                credentials = context.__enter__()
            except OrchestrationSpecUnavailable:
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "needs_decision",
                    error="The Factory Backend cannot supply the effective Orchestration Spec",
                )
            if credentials.unavailable:
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "needs_decision",
                    error="The selected Provider Sign-in is unavailable; choose another Sign-in",
                )
            if quota_identity(credentials, session.model) in set(
                getattr(credentials, "exhausted_quotas", ())
            ):
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "quota_blocked",
                    error="The selected Provider quota is blocked until it resets",
                )
            try:
                selection = credentials.selection(session.model)
            except Exception:
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "needs_decision",
                    error="The selected Provider Sign-in could not be staged",
                )

            container.start(image)
            phase = "execution"
            wait_t3_ready(
                container,
                lambda: self._check(session, fence),
                lambda: self._remaining(session),
                self.sleep,
            )
            project = ensure_project(container)
            run = Run(
                id=session.id,
                task_id=task.id,
                task_revision=1,
                source="manual",
                status="preparing",
                deadline_at=session.deadline_at,
            )
            thread_id, t3_run = dispatch(
                container,
                run,
                0,
                project,
                None,
                selection,
                build_prompt(session),
                self._save_meta,
            )
            self._persist(session, fence, state="verifying")
            projection = self._wait(session, fence, container, thread_id, t3_run)
            outcome = inspect_attempt(projection, t3_run)
            if outcome.quota_exhausted:
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "quota_blocked",
                    error="The selected Provider quota was exhausted; no model was substituted",
                )
            if outcome.status == "cancelled":
                closed = self._discard(container, context)
                return self._finish(
                    session, fence, "cancelled", error="Verification was cancelled"
                )
            if outcome.status != "completed":
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "failed",
                    failure_stage="execution",
                    error="The verification attempt did not complete successfully",
                )
            try:
                findings = parse_result(projection, t3_run)
            except ValueError as error:
                closed = self._discard(container, context)
                return self._finish(
                    session,
                    fence,
                    "failed",
                    failure_stage="execution",
                    error=str(error),
                )
            closed = self._discard(container, context)
            state = "awaiting_answers" if findings.questions else "ready"
            return self._finish(
                session,
                fence,
                state,
                findings=findings,
                questions=[question.model_dump() for question in findings.questions],
                verified_at=now_iso(),
            )
        except SessionConflict:
            raise
        except _Stopped as stop:
            closed = self._discard(container, context)
            return self._finish(session, fence, stop.state, error=stop.detail)
        except _FailedDuring as error:
            closed = self._discard(container, context)
            return self._finish(
                session, fence, "failed", failure_stage=error.stage, error=error.detail
            )
        except (DockerError, RuntimeProtocolError, ValueError, OSError) as error:
            closed = self._discard(container, context)
            return self._finish(
                session,
                fence,
                "failed",
                failure_stage=phase,
                error=f"Verification runtime failed: {type(error).__name__}: {error}"[
                    :2000
                ],
            )
        finally:
            if not closed:
                try:
                    self._discard(container, context)
                except Exception:
                    pass

    def _wait(self, session, fence, container, thread_id, t3_run):
        while True:
            try:
                self._check(session, fence)
            except _Stopped:
                raise
            projection = container.projection(thread_id)
            outcome = inspect_attempt(projection, t3_run)
            if outcome.needs_input:
                raise _FailedDuring(
                    "execution",
                    "The verification model requested interactive input; answers are not enabled",
                )
            if outcome.terminal:
                return projection
            self.sleep(min(self.poll_seconds, max(0.05, self._remaining(session))))

    def _discard_and_finish(self, container, session, fence, state, **updates):
        self._discard(container, None)
        return self._finish(session, fence, state, **updates)

    def _discard(self, container, context) -> bool:
        try:
            container.stop()
        except Exception:
            if context is not None and hasattr(context, "retain_reservations"):
                context.retain_reservations()
            raise
        if context is not None:
            try:
                context.save()
            finally:
                context.__exit__(None, None, None)
        try:
            container.remove()
        except Exception:
            pass
        return True

    def _check(self, session, fence):
        current = self.store.get(session.id)
        if current is None:
            raise _Stopped("failed", "Verification session disappeared")
        if current.state == "cancelled":
            raise _Stopped("cancelled", "Verification session was cancelled")
        if self.clock() >= self._deadline(session):
            raise _Stopped("failed", "Verification session deadline expired")
        self.store.assert_fence(session.id, fence)

    def _persist(self, session, fence, **updates):
        self.store.update_session(session.id, fence=fence, **updates)

    def _finish(self, session, fence, state, **updates):
        if state in {"ready", "failed", "cancelled"}:
            updates.setdefault("finished_at", now_iso())
        self.store.update_session(session.id, fence=fence, state=state, **updates)
        return {"state": state, **updates}

    def _remaining(self, session):
        return max(1, int(self._deadline(session) - self.clock()))

    @staticmethod
    def _deadline(session):
        return (
            datetime.fromisoformat(session.deadline_at).timestamp()
            if session.deadline_at
            else float("inf")
        )

    _save_meta = staticmethod(save_meta)


def preparation_detail(readiness: dict) -> str:
    detail = str(readiness.get("detail") or "Runtime image preparation failed")
    failed = [
        check.get("name")
        for check in readiness.get("checks", [])
        if isinstance(check, dict) and not check.get("ok")
    ]
    return (
        f"Preparation failed for {', '.join(failed)}: {detail}" if failed else detail
    )[:2000]


def _preparation_message(error: Exception) -> str:
    text = str(error).strip() or type(error).__name__
    return f"Latest main preparation failed: {text}"[:2000]
