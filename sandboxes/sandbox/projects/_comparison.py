"""The Comparison Report (ADR 0142): its strict structure, the errors every comparison command raises, and ids.

A report is what the agent writes after comparing a project with the factory: the default-branch commit it looked
at, one finding per area that has a counterpart in the project, and at most five proposals. The report says nothing
about decisions. Whether a proposal is declined, deferred or filed is recorded by the tool (`_comparison_store`),
never by the report, so an agent's say-so is not the record (VISION principle 3).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

from sandbox.projects._comparison_areas import AREA_IDS

VERDICTS = ("same", "factory-better", "project-better", "differs-equal")
CRITERIA = ("removes-dependency", "safer-default", "tests", "contracts")
STATUSES = ("draft", "filed", "declined", "deferred")
MAX_PROPOSALS = 5
# Starting values (ADR 0142 decision 3 calls for a "short" reason and a general, evidenced proposal).
LIMITS = {"reason": 300, "area_evidence": 1000, "title": 80, "evidence": 2000, "generality": 600}
# A proposal only makes sense where the project's practice is better or equal to the factory's.
PROPOSAL_VERDICTS = ("project-better", "differs-equal")

_COMMIT = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_ISSUE_URL = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/[1-9][0-9]*$")
_AREA_KEYS = {"area", "verdict", "reason", "evidence"}
_PROPOSAL_KEYS = {"id", "area", "title", "criterion", "evidence", "generality", "status"}
_REPORT_KEYS = {"compared_commit", "areas", "proposals"}


class ComparisonError(ValueError):
    """A Comparison command was refused. The stored file is unchanged."""


class ComparisonInvalidError(ComparisonError):
    """The report breaks the format; `problems` lists every one of them."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Comparison Report is invalid:\n" + "\n".join(f"  - {problem}" for problem in problems))


class DecisionRefusedError(ComparisonError):
    """A remembered decision forbids the change."""


class ComparisonConflictError(ComparisonError):
    """The stored Comparison changed after it was read, so nothing was written."""


class ComparisonBusyError(ComparisonError):
    """Other writers kept changing the file, so a conditional write could not land. Retrying later is safe."""


@dataclass(frozen=True)
class AreaFinding:
    area: str
    verdict: str
    reason: str
    evidence: str | None = None


@dataclass(frozen=True)
class Proposal:
    id: str
    area: str
    title: str
    criterion: str
    evidence: str
    generality: str
    status: str = "draft"
    issue_url: str | None = None


@dataclass(frozen=True)
class ComparisonReport:
    compared_commit: str
    areas: tuple[AreaFinding, ...]
    proposals: tuple[Proposal, ...]

    def with_status(self, decisions: dict[str, Any]) -> ComparisonReport:
        """This report with each proposal's status and issue URL taken from the recorded decisions."""
        proposals = tuple(
            replace(p, status=d.status, issue_url=d.issue_url) if (d := decisions.get(p.id)) else p
            for p in self.proposals
        )
        return replace(self, proposals=proposals)


def proposal_id(area: str, title: str) -> str | None:
    """The stable id of a proposal: its area and a slug of its title. None when the title has no letters or digits."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48].strip("-")
    return f"{area}-{slug}" if slug else None


def valid_issue_url(url: object) -> bool:
    return isinstance(url, str) and bool(_ISSUE_URL.fullmatch(url))


def _text(problems: list[str], where: str, entry: dict, key: str, limit: int, *, required: bool = True) -> str | None:
    value = entry.get(key)
    if value is None:
        if required:
            problems.append(f"{where}: '{key}' is required.")
        return None
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where}: '{key}' must be a non-empty string.")
        return None
    value = value.strip()
    if len(value) > limit:
        problems.append(f"{where}: '{key}' is {len(value)} characters; the limit is {limit}.")
        return None
    return value


def _choice(problems: list[str], where: str, entry: dict, key: str, allowed: tuple[str, ...]) -> str | None:
    value = entry.get(key)
    if value not in allowed:
        problems.append(f"{where}: '{key}' must be one of {', '.join(allowed)}.")
        return None
    return value


def _entries(problems: list[str], raw: dict, key: str, keys: set[str]) -> list[tuple[str, dict]]:
    """The mapping entries of a list field, each checked against the keys it may carry."""
    items = raw.get(key)
    if not isinstance(items, list):
        problems.append(f"'{key}' must be a list.")
        return []
    entries = []
    for number, item in enumerate(items, 1):
        where = f"{key}[{number}]"
        if not isinstance(item, dict):
            problems.append(f"{where} must be a mapping.")
            continue
        for unknown in sorted(set(item) - keys, key=str):
            problems.append(f"{where}: unknown field {unknown!r}.")
        entries.append((where, item))
    return entries


def _finding(problems: list[str], where: str, item: dict, seen: set[str]) -> AreaFinding | None:
    area = _choice(problems, where, item, "area", AREA_IDS)
    verdict = _choice(problems, where, item, "verdict", VERDICTS)
    reason = _text(problems, where, item, "reason", LIMITS["reason"])
    evidence = _text(problems, where, item, "evidence", LIMITS["area_evidence"], required=False)
    if area in seen:
        problems.append(f"{where}: area '{area}' appears twice; give one finding per area.")
        return None
    if area:
        seen.add(area)
    if not (area and verdict and reason):
        return None
    return AreaFinding(area, verdict, reason, evidence)


def _proposal(problems: list[str], where: str, item: dict, verdicts: dict[str, str]) -> Proposal | None:
    area = _choice(problems, where, item, "area", AREA_IDS)
    title = _text(problems, where, item, "title", LIMITS["title"])
    criterion = _choice(problems, where, item, "criterion", CRITERIA)
    evidence = _text(problems, where, item, "evidence", LIMITS["evidence"])
    generality = _text(problems, where, item, "generality", LIMITS["generality"])
    if item.get("status", "draft") != "draft":
        problems.append(f"{where}: 'status' is recorded by the tool, not the report; leave it out or use 'draft' "
                        "(an operator decision is recorded with `projects compare decide`).")
    if area and verdicts.get(area) not in PROPOSAL_VERDICTS:
        problems.append(f"{where}: area '{area}' needs a finding with verdict {' or '.join(PROPOSAL_VERDICTS)} "
                        "before it can have a proposal.")
    derived = proposal_id(area, title) if area and title else None
    if area and title and derived is None:
        problems.append(f"{where}: 'title' needs letters or digits to derive the proposal id.")
    if derived and item.get("id", derived) != derived:
        problems.append(f"{where}: 'id' must be {derived!r}, derived from the area and title; leave it out.")
    if not (area and title and criterion and evidence and generality and derived):
        return None
    return Proposal(derived, area, title, criterion, evidence, generality)


def parse_report(raw: Any) -> ComparisonReport:
    """Validate a report (the agent's file, or the `latest` block of the stored file). Reports every problem at once."""
    if not isinstance(raw, dict):
        raise ComparisonInvalidError(["The report must be a mapping with compared_commit, areas and proposals."])
    problems: list[str] = [f"unknown field {key!r}." for key in sorted(set(raw) - _REPORT_KEYS, key=str)]
    commit = raw.get("compared_commit")
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        problems.append("'compared_commit' must be the full lowercase SHA of the default-branch commit that was compared.")
    seen: set[str] = set()
    findings = [f for where, item in _entries(problems, raw, "areas", _AREA_KEYS)
                if (f := _finding(problems, where, item, seen))]
    verdicts = {finding.area: finding.verdict for finding in findings}
    proposals = [p for where, item in _entries(problems, raw, "proposals", _PROPOSAL_KEYS)
                 if (p := _proposal(problems, where, item, verdicts))]
    ids = [p.id for p in proposals]
    problems += [f"proposal id '{pid}' appears twice." for pid in sorted({i for i in ids if ids.count(i) > 1})]
    if len(proposals) > MAX_PROPOSALS:
        problems.append(f"{len(proposals)} proposals; one Comparison files at most {MAX_PROPOSALS}. Keep the rest "
                        "as notes in the area findings.")
    if problems:
        raise ComparisonInvalidError(problems)
    return ComparisonReport(commit, tuple(findings), tuple(proposals))


def report_data(report: ComparisonReport) -> dict[str, Any]:
    """The report as stored (and as it is written): no status, which the decisions record."""
    return {
        "compared_commit": report.compared_commit,
        "areas": [{k: v for k, v in (("area", a.area), ("verdict", a.verdict), ("reason", a.reason),
                                     ("evidence", a.evidence)) if v is not None} for a in report.areas],
        "proposals": [{"id": p.id, "area": p.area, "title": p.title, "criterion": p.criterion,
                       "evidence": p.evidence, "generality": p.generality} for p in report.proposals],
    }


def view_data(report: ComparisonReport) -> dict[str, Any]:
    """The report for `show --json`: the stored fields plus each proposal's status and issue URL."""
    data = report_data(report)
    for entry, proposal in zip(data["proposals"], report.proposals, strict=True):
        entry["status"] = proposal.status
        if proposal.issue_url:
            entry["issue_url"] = proposal.issue_url
    return data
