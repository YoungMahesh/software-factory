"""What `projects verify` found, and how it is shown: progress and a closing per-feature result."""

from __future__ import annotations

from dataclasses import dataclass

from sandbox.projects._gate import StepResult

ACK_FLAG = "--acknowledge-test-failures"


class VerifyFailure(Exception):
    """A stage failed, so nothing is recorded. `stage` names it; the message is safe to print."""

    def __init__(self, stage: str, message: str, details: dict[str, str] | None = None):
        super().__init__(message)
        self.stage = stage
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class FeatureResult:
    feature_id: str
    version: str | None
    # "recorded", "already recorded", "not recorded" or "pending retry"
    status: str
    detail: str = ""


@dataclass(frozen=True)
class VerifyReport:
    repository: str
    default_branch: str | None
    commit: str | None
    features: tuple[FeatureResult, ...]
    steps: tuple[StepResult, ...] = ()
    failed_stage: str | None = None
    message: str | None = None
    url: str | None = None
    acknowledged_test_failures: bool = False
    receipts: tuple[str, ...] = ()

    @property
    def tests_failed(self) -> bool:
        return any(step.name == "tests" and step.status == "failed" for step in self.steps)

    @property
    def exit_code(self) -> int:
        if self.receipts:
            return 2
        return 0 if self.failed_stage is None else 1


def render_report(report: VerifyReport) -> str:
    """The closing block of the output: the flag if it was used, the failure if any, then one line per feature."""
    where = f"{report.repository} @ {report.commit[:12]} ({report.default_branch})" if report.commit else report.repository
    lines = [f"Verification of {where}"]
    for step in report.steps:
        first = step.detail.splitlines()[0] if step.detail else ""
        lines.append(f"  {step.name:<10} {step.status.upper():<8} {first}".rstrip())
    if report.acknowledged_test_failures:
        lines.append(f"  {ACK_FLAG} was passed: "
                     + ("the project's tests FAILED and were acknowledged as pre-existing failures."
                        if report.tests_failed else "it was not needed; the project's tests did not fail."))
    if report.failed_stage:
        lines.append(f"FAILED at {report.failed_stage}: {report.message}")
        lines.append("The Project Feature Manifest was not changed." if not report.receipts
                     else "The write did not complete; see the retry commands below.")
    if report.url:
        lines.append(f"Staging Environment: {report.url}")
    for receipt in report.receipts:
        lines.append(f"Retry only that update with: modal-sandbox projects retry {receipt}")
    lines.append("Per-feature result:")
    lines += [f"  {f.feature_id:<16} {f.status.upper():<16}" + (f" {f.version}" if f.version else "")
              + (f"  {f.detail}" if f.detail else "") for f in report.features] or ["  (no feature was recorded: the run stopped before any were selected)"]
    return "\n".join(lines)
