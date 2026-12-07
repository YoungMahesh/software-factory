"""Independent verification and idempotent publication for one Automation Run."""

from __future__ import annotations

import json

from ._attempt_support import log
from ._state import verification_tail


def verify_and_publish(executor, task, run, fence, container, github, base, final):
    """Run required checks before the trusted publisher may create a PR."""
    summary = str(final.get("summary", ""))[:1000]
    commands = final.get("verification_commands") or []
    executor._persist(run, fence, status="checking")
    verification = []
    for argv in commands:
        executor._check(run, fence)
        result = container.stage(
            task.image_digest,
            argv,
            timeout=executor._remaining(run),
            check_cancel=lambda: executor._check(run, fence),
        )
        verification.append({"command": argv, "exit_code": result.returncode})
        log(
            executor,
            run,
            fence,
            f"Verification {' '.join(argv)} exited {result.returncode}",
        )
        if result.returncode:
            tail = verification_tail(result)
            if tail:
                log(executor, run, fence, f"Verification output tail: {tail}")
            return executor._finish(
                run,
                fence,
                "failed",
                summary=summary,
                error="Independent verification failed; no pull request was created",
            )
    bundle = executor._bundle(container, task.image_digest, run, fence, base)
    if not bundle:
        return executor._finish(
            run,
            fence,
            "no_change",
            summary=summary or "Verification passed with no changes",
        )
    executor._persist(run, fence, status="publishing")
    executor._check(run, fence)
    receipt = github.prepare_publication(
        run,
        bundle,
        base,
        summary or f"Automation: {task.name}",
        json.dumps(verification, separators=(",", ":")),
        guard=lambda: executor._check(run, fence),
    )
    state = receipt.get("state")
    if state == "published":
        return executor._finish(
            run, fence, "completed", summary=summary, pr_url=receipt.get("pr_url")
        )
    if state == "open_pr":
        return executor._finish(
            run,
            fence,
            "skipped",
            summary="An automation pull request is already open",
            pr_url=receipt.get("pr_url"),
        )
    if state == "previously_closed":
        return executor._finish(
            run,
            fence,
            "needs_decision",
            summary="A prior proposal for this change was closed",
        )
    if state == "needs_decision":
        return executor._finish(
            run,
            fence,
            "needs_decision",
            summary=receipt.get("detail") or "Selected issue needs operator review",
        )
    if state == "needs_verification":
        return executor._finish(
            run,
            fence,
            "needs_verification",
            error="Publication response is uncertain; reconcile before retrying",
        )
    return executor._finish(
        run, fence, "failed", error="Publication did not produce a verified result"
    )
