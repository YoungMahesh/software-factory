"""The Comparison Report's strict structure and the fixed checklist of areas."""

from __future__ import annotations

import json

import pytest
from compare_support import AUTH_ID, COMMIT, REPORT, make_report, proposal
from projects_support import ROOT
from sandbox.projects._comparison import (
    CRITERIA,
    MAX_PROPOSALS,
    VERDICTS,
    ComparisonInvalidError,
    parse_report,
    proposal_id,
    report_data,
)
from sandbox.projects._comparison_areas import AREA_IDS, AREAS, areas_as_dicts
from sandbox.projects._registry import load_registry


def problems(raw) -> str:
    with pytest.raises(ComparisonInvalidError) as caught:
        parse_report(raw)
    return "\n".join(caught.value.problems)


def test_package_areas_match_the_packages_in_the_feature_registry():
    registry = json.loads((ROOT / "app-template/features.json").read_text(encoding="utf-8"))
    packages = {entry["package"].rsplit("/", 1)[-1] for entry in registry["features"].values() if entry["package"]}
    assert {area.area_id for area in AREAS if area.package_alias} == packages
    assert all(area.area_id == area.package_alias for area in AREAS if area.package_alias)


def test_areas_list_every_area_with_the_registry_package_and_version():
    registry = load_registry(ROOT / "app-template")
    rows = {row["area"]: row for row in areas_as_dicts(registry)}
    assert tuple(rows) == AREA_IDS == ("web", "db", "auth", "storage", "styling", "template", "payload", "skills",
                                       "docs", "tooling")
    assert rows["db"]["package"] == "@software-factory/db" and rows["db"]["version"] == registry.features["database"].version
    assert rows["storage"]["package"] == "@software-factory/storage"
    assert rows["tooling"]["package"] is None and rows["tooling"]["version"] is None
    assert all(row["covers"] for row in rows.values())


def test_a_valid_report_round_trips_without_status_and_with_derived_ids():
    report = parse_report(REPORT)
    assert report.proposals[0].id == AUTH_ID and report.proposals[0].status == "draft"
    assert parse_report(report_data(report)) == report
    assert all("status" not in entry for entry in report_data(report)["proposals"])
    assert report.areas[1].evidence is None


def test_an_area_without_a_counterpart_needs_no_finding_and_a_report_may_have_no_proposals():
    report = parse_report({"compared_commit": COMMIT, "areas": [], "proposals": []})
    assert report.areas == () and report.proposals == ()


@pytest.mark.parametrize(("raw", "expected"), [
    ("not a mapping", "must be a mapping"),
    (make_report(compared_commit="main"), "compared_commit"),
    (make_report(compared_commit="B" * 40), "compared_commit"),
    ({**REPORT, "notes": "x"}, "unknown field 'notes'"),
    ({"compared_commit": COMMIT, "areas": []}, "'proposals' must be a list"),
    (make_report(areas=[{"area": "billing", "verdict": "same", "reason": "x"}]), "'area' must be one of"),
    (make_report(areas=[{"area": "auth", "verdict": "better", "reason": "x"}]), "'verdict' must be one of"),
    (make_report(areas=[{"area": "auth", "verdict": "same"}]), "'reason' is required"),
    (make_report(areas=[{"area": "auth", "verdict": "same", "reason": "x" * 301}]), "limit is 300"),
    (make_report(areas=[{"area": "auth", "verdict": "same", "reason": "x", "note": "y"}]), "unknown field 'note'"),
    (make_report(areas=[REPORT["areas"][0], REPORT["areas"][0]]), "appears twice"),
    (make_report(areas=["auth"]), "must be a mapping"),
])
def test_report_and_area_errors_name_the_problem(raw, expected):
    assert expected in problems(raw)


@pytest.mark.parametrize(("change", "expected"), [
    ({"criterion": "faster"}, "'criterion' must be one of"),
    ({"generality": None}, "'generality' is required"),
    ({"generality": "   "}, "'generality' must be a non-empty string"),
    ({"evidence": ""}, "'evidence' must be a non-empty string"),
    ({"title": "x" * 81}, "limit is 80"),
    ({"title": "!!!"}, "needs letters or digits"),
    ({"id": "auth-something-else"}, f"'id' must be '{AUTH_ID}'"),
    ({"status": "declined"}, "recorded by the tool"),
    ({"status": "filed"}, "recorded by the tool"),
    ({"issue_url": "https://github.com/o/r/issues/1"}, "unknown field 'issue_url'"),
    ({"area": "docs"}, "needs a finding with verdict project-better or differs-equal"),
    ({"area": "tooling"}, "needs a finding"),
])
def test_proposal_errors_name_the_problem(change, expected):
    assert expected in problems(make_report(proposals=[proposal(**change)]))


def test_an_explicit_matching_id_and_a_draft_status_are_accepted():
    report = parse_report(make_report(proposals=[proposal(id=AUTH_ID, status="draft")]))
    assert report.proposals[0].id == AUTH_ID


def test_every_problem_is_reported_at_once():
    text = problems(make_report(compared_commit="x", proposals=[proposal(criterion="faster", generality=None)]))
    assert text.count("\n") >= 2 and "compared_commit" in text and "criterion" in text and "generality" in text


def test_a_title_repeated_in_one_area_is_a_duplicate_proposal():
    assert "appears twice" in problems(make_report(proposals=[proposal(), proposal(title="REVOKE sessions on password change!")]))


def test_more_than_five_proposals_are_refused_and_five_are_accepted():
    titles = [f"Practice number {n}" for n in range(MAX_PROPOSALS + 1)]
    many = [proposal(title=title) for title in titles]
    assert f"at most {MAX_PROPOSALS}" in problems(make_report(proposals=many))
    assert len(parse_report(make_report(proposals=many[:MAX_PROPOSALS])).proposals) == MAX_PROPOSALS


def test_proposal_ids_are_stable_and_bounded():
    assert proposal_id("auth", "Revoke sessions on password change") == AUTH_ID
    assert proposal_id("auth", "  Revoke   Sessions, on password change! ") == AUTH_ID
    assert proposal_id("web", "???") is None
    assert len(proposal_id("storage", "a" * 200)) <= len("storage-") + 48


def test_verdicts_and_criteria_are_the_fixed_sets_of_the_decision_record():
    assert VERDICTS == ("same", "factory-better", "project-better", "differs-equal")
    assert CRITERIA == ("removes-dependency", "safer-default", "tests", "contracts")
