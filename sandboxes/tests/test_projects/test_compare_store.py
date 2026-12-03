"""Conditional writes, conflicts and remembered decisions of the stored Comparison."""

from __future__ import annotations

import pytest
import yaml
from compare_support import (
    AUTH_ID,
    COMPARISON_PATH,
    MANIFEST_PATH,
    REPO,
    WEB_ID,
    connected_store,
    make_report,
    proposal,
)
from projects_support import MemoryConfigStore
from sandbox.config_store import ConfigStoreHTTPError
from sandbox.projects._comparison import (
    ComparisonBusyError,
    ComparisonConflictError,
    ComparisonError,
    DecisionRefusedError,
    parse_report,
)
from sandbox.projects._comparison_store import ComparisonStore, Decision, parse_stored

FILED_URL = "https://github.com/example-org/software-factory/issues/42"


def report(**changes):
    return parse_report(make_report(**changes))


def stored(memory):
    return parse_stored(memory.files[COMPARISON_PATH].content)


def test_save_writes_only_the_comparison_file_next_to_the_manifest():
    memory, comparisons = connected_store()
    manifest = memory.files[MANIFEST_PATH]
    comparisons.save(REPO, report())
    assert memory.writes == [COMPARISON_PATH]
    assert memory.files[MANIFEST_PATH] == manifest
    assert stored(memory).latest == report() and stored(memory).decisions == {}
    data = yaml.safe_load(memory.files[COMPARISON_PATH].content)
    assert set(data) == {"schema_version", "latest", "decisions"} and "status" not in str(data["latest"])


def test_saving_for_a_project_that_is_not_connected_writes_nothing():
    memory = MemoryConfigStore()
    with pytest.raises(ComparisonError, match="not connected"):
        ComparisonStore(memory).save(REPO, report())
    assert memory.files == {} and memory.writes == []


def test_saving_the_same_report_again_writes_nothing():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    assert comparisons.save(REPO, report()) is None
    assert memory.writes == [COMPARISON_PATH]


def test_a_later_comparison_replaces_latest():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    later = report(compared_commit="c" * 40, proposals=[proposal(title="Another practice")])
    comparisons.save(REPO, later)
    assert stored(memory).latest == later


def test_a_declined_proposal_is_refused_with_the_reason_and_the_file_is_unchanged():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "declined")
    before = memory.files[COMPARISON_PATH]
    with pytest.raises(DecisionRefusedError, match=f"{AUTH_ID}.*declined.*not asked about again"):
        comparisons.save(REPO, report(compared_commit="c" * 40))
    assert memory.files[COMPARISON_PATH] == before


def test_a_deferred_proposal_may_be_proposed_again_and_keeps_its_decision():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "deferred")
    comparisons.save(REPO, report(compared_commit="c" * 40))
    assert stored(memory).decisions == {AUTH_ID: Decision("deferred")}
    assert stored(memory).view().proposals[0].status == "deferred"


def test_a_decision_survives_a_later_comparison_that_leaves_the_proposal_out():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "declined")
    comparisons.save(REPO, report(compared_commit="c" * 40, proposals=[proposal(area="web", title="Other idea")]))
    assert stored(memory).decisions == {AUTH_ID: Decision("declined")}
    with pytest.raises(DecisionRefusedError):
        comparisons.save(REPO, report())


def test_a_filed_proposal_is_not_proposed_again():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "filed", FILED_URL)
    before = memory.files[COMPARISON_PATH]
    with pytest.raises(DecisionRefusedError, match=f"already filed as {FILED_URL}"):
        comparisons.save(REPO, report(compared_commit="c" * 40))
    assert memory.files[COMPARISON_PATH] == before


def test_all_remembered_decisions_are_named_in_one_refusal():
    _, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "declined")
    comparisons.record_decision(REPO, WEB_ID, "filed", FILED_URL)
    with pytest.raises(DecisionRefusedError) as caught:
        comparisons.save(REPO, report(compared_commit="c" * 40))
    assert AUTH_ID in str(caught.value) and WEB_ID in str(caught.value)


def test_a_comparison_saved_by_someone_else_is_a_conflict_and_not_overwritten():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    other = report(compared_commit="d" * 40)
    original_write = memory.write

    def racing_write(path, content, message, *, expected_sha=None):
        memory.write = original_write
        ComparisonStore(memory).save(REPO, other)
        return original_write(path, content, message, expected_sha=expected_sha)

    memory.write = racing_write
    with pytest.raises(ComparisonConflictError, match="saved by someone else"):
        comparisons.save(REPO, report(compared_commit="c" * 40))
    assert stored(memory).latest == other


def test_two_first_saves_racing_conflict_instead_of_overwriting():
    memory, comparisons = connected_store()
    other = report(compared_commit="d" * 40)
    original_write = memory.write

    def racing_write(path, content, message, *, expected_sha=None):
        memory.write = original_write
        ComparisonStore(memory).save(REPO, other)
        return original_write(path, content, message, expected_sha=expected_sha)

    memory.write = racing_write
    with pytest.raises(ComparisonConflictError):
        comparisons.save(REPO, report())
    assert stored(memory).latest == other


def test_a_decision_recorded_during_a_save_is_honored_on_the_retry():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    original_write = memory.write

    def racing_write(path, content, message, *, expected_sha=None):
        memory.write = original_write
        ComparisonStore(memory).record_decision(REPO, AUTH_ID, "declined")
        return original_write(path, content, message, expected_sha=expected_sha)

    memory.write = racing_write
    with pytest.raises(DecisionRefusedError, match=AUTH_ID):
        comparisons.save(REPO, report(compared_commit="c" * 40))
    assert stored(memory).decisions == {AUTH_ID: Decision("declined")}
    assert stored(memory).latest == report()


def test_a_decision_recorded_during_a_save_of_other_proposals_is_merged():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    original_write = memory.write

    def racing_write(path, content, message, *, expected_sha=None):
        memory.write = original_write
        ComparisonStore(memory).record_decision(REPO, WEB_ID, "deferred")
        return original_write(path, content, message, expected_sha=expected_sha)

    memory.write = racing_write
    later = report(compared_commit="c" * 40, proposals=[proposal()])
    comparisons.save(REPO, later)
    assert stored(memory).latest == later and stored(memory).decisions == {WEB_ID: Decision("deferred")}


def test_a_file_that_keeps_changing_is_busy_and_unchanged():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    before = memory.files[COMPARISON_PATH]

    def always_stale(path, content, message, *, expected_sha=None):
        raise ConfigStoreHTTPError(409, {"message": "sha mismatch"}, path)

    memory.write = always_stale
    with pytest.raises(ComparisonBusyError):
        comparisons.save(REPO, report(compared_commit="c" * 40), attempts=2)
    assert memory.files[COMPARISON_PATH] == before


def test_other_write_errors_propagate_and_leave_the_file_unchanged():
    memory, comparisons = connected_store()

    def outage(path, content, message, *, expected_sha=None):
        raise ConfigStoreHTTPError(503, {"message": "unavailable"}, path)

    memory.write = outage
    with pytest.raises(ConfigStoreHTTPError):
        comparisons.save(REPO, report())
    assert COMPARISON_PATH not in memory.files


def test_decide_records_declined_and_deferred_and_may_change_between_them():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "declined")
    assert comparisons.record_decision(REPO, AUTH_ID, "declined") is None
    comparisons.record_decision(REPO, AUTH_ID, "deferred")
    assert stored(memory).decisions == {AUTH_ID: Decision("deferred")}
    assert stored(memory).latest == report()


def test_decide_refuses_unknown_proposals_and_a_missing_comparison_without_writing():
    memory, comparisons = connected_store()
    with pytest.raises(ComparisonError, match="No Comparison is saved"):
        comparisons.record_decision(REPO, AUTH_ID, "declined")
    comparisons.save(REPO, report())
    before = memory.files[COMPARISON_PATH]
    with pytest.raises(ComparisonError, match="not a proposal"):
        comparisons.record_decision(REPO, "auth-typo", "declined")
    assert memory.files[COMPARISON_PATH] == before


def test_a_filed_proposal_and_a_declined_one_cannot_be_filed_or_changed_silently():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    comparisons.record_decision(REPO, AUTH_ID, "declined")
    comparisons.record_decision(REPO, WEB_ID, "filed", FILED_URL)
    before = memory.files[COMPARISON_PATH]
    with pytest.raises(DecisionRefusedError, match="Reopen it"):
        comparisons.record_decision(REPO, AUTH_ID, "filed", FILED_URL)
    with pytest.raises(DecisionRefusedError, match="already filed"):
        comparisons.record_decision(REPO, WEB_ID, "declined")
    assert memory.files[COMPARISON_PATH] == before
    assert comparisons.record_decision(REPO, WEB_ID, "filed", FILED_URL) is None


@pytest.mark.parametrize(("status", "url"), [
    ("filed", None), ("filed", "https://example.com/issues/1"), ("declined", FILED_URL), ("draft", None),
])
def test_a_decision_needs_a_valid_status_and_a_public_issue_url_only_when_filed(status, url):
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    with pytest.raises(ComparisonError):
        comparisons.record_decision(REPO, AUTH_ID, status, url)
    assert stored(memory).decisions == {}


def test_a_decision_changed_by_someone_else_during_decide_is_a_conflict():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    original_write = memory.write

    def racing_write(path, content, message, *, expected_sha=None):
        memory.write = original_write
        ComparisonStore(memory).record_decision(REPO, AUTH_ID, "deferred")
        return original_write(path, content, message, expected_sha=expected_sha)

    memory.write = racing_write
    with pytest.raises(ComparisonConflictError):
        comparisons.record_decision(REPO, AUTH_ID, "declined")
    assert stored(memory).decisions == {AUTH_ID: Decision("deferred")}


def test_a_decision_on_another_proposal_during_decide_is_merged():
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    original_write = memory.write

    def racing_write(path, content, message, *, expected_sha=None):
        memory.write = original_write
        ComparisonStore(memory).record_decision(REPO, WEB_ID, "declined")
        return original_write(path, content, message, expected_sha=expected_sha)

    memory.write = racing_write
    comparisons.record_decision(REPO, AUTH_ID, "declined")
    assert stored(memory).decisions == {AUTH_ID: Decision("declined"), WEB_ID: Decision("declined")}


@pytest.mark.parametrize("content", [
    b"latest: {}\n",
    b"schema_version: 2\nlatest: {}\n",
    b"schema_version: 1\nlatest: {}\n",
    b"schema_version: 1\nlatest: {compared_commit: abc, areas: [], proposals: []}\n",
    b"schema_version: 1\nextra: 1\nlatest: {}\n",
    b"{not yaml",
])
def test_a_malformed_stored_file_is_refused(content):
    with pytest.raises(ComparisonError):
        parse_stored(content)


@pytest.mark.parametrize("decision", [
    "{status: filed}", "{status: declined, issue_url: 'https://github.com/o/r/issues/1'}", "{status: maybe}", "declined",
])
def test_a_malformed_decision_in_the_stored_file_is_refused(decision):
    memory, comparisons = connected_store()
    comparisons.save(REPO, report())
    content = memory.files[COMPARISON_PATH].content.decode().replace("decisions: {}", f"decisions:\n  {AUTH_ID}: {decision}")
    with pytest.raises(ComparisonError, match="invalid decision"):
        parse_stored(content.encode())
