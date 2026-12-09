"""Repository-owned required checks gate issue-page publication."""

from __future__ import annotations

from issue_publication_support import (
    BASE,
    CheckContainer,
    declared_task,
    executor_for,
    projection,
    setup,
)


def test_failed_required_check_blocks_publication_with_a_visible_stage(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)

    result = value._complete(
        declared_task([["fail"]]),
        run,
        1,
        CheckContainer(failed=True),
        None,
        github,
        BASE,
        projection([["true"]]),
        "t3-1",
    )

    assert result["status"] == "failed"
    persisted = store.get_run(run.id)
    assert persisted.verification == [
        {"command": ["fail"], "exit_code": 1, "source": "repository"}
    ]
    assert persisted.failed_stage == "checking"
    assert "Required check failed" in persisted.error
    assert server.pulls == []
    assert server.comments == []


def test_declared_passing_check_permits_publication(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)

    result = value._complete(
        declared_task([["pass"]]),
        run,
        1,
        CheckContainer(),
        None,
        github,
        BASE,
        projection([["true"]]),
        "t3-1",
    )

    assert result["status"] == "completed"
    assert len(server.pulls) == 1
    assert store.get_run(run.id).verification == [
        {"command": ["pass"], "exit_code": 0, "source": "repository"}
    ]


def test_agent_supplied_passing_command_cannot_bypass_a_failing_declared_check(
    tmp_path,
):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)

    result = value._complete(
        declared_task([["fail"]]),
        run,
        1,
        CheckContainer(failed=True),
        None,
        github,
        BASE,
        projection([["true"]]),
        "t3-1",
    )

    assert result["status"] == "failed"
    assert server.pulls == []
    assert store.get_run(run.id).verification == [
        {"command": ["fail"], "exit_code": 1, "source": "repository"}
    ]


def test_missing_declared_checks_fails_the_publication_gate(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)

    result = value._complete(
        declared_task([]),
        run,
        1,
        CheckContainer(),
        None,
        github,
        BASE,
        projection([["true"]]),
        "t3-1",
    )

    assert result["status"] == "failed"
    assert "declare no required checks" in store.get_run(run.id).error
    assert server.pulls == []
    assert server.comments == []


from test_automation_executor import (  # noqa: E402
    BASE as EXECUTOR_BASE,
    Container as ExecutorContainer,
    Credentials as ExecutorCredentials,
    GitHub as ExecutorGitHub,
    executor as executor_plain,
    projection as executor_projection,
    run as executor_run,
    task as executor_task,
)


def test_saved_task_declared_checks_are_repository_owned_and_ignore_agent_commands(tmp_path):
    value, container = executor_plain(), ExecutorContainer([executor_projection("completed", text='{"decision":"implement","summary":"Done","verification_commands":[["agent-check"]]}')])
    github = ExecutorGitHub()
    value._save_meta = lambda *_args: None
    value._load_meta = lambda *_args: {"attempts": []}
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    value._quiesce = lambda *_args: None
    value._bundle = lambda *_args: tmp_path / "bundle"
    configured = executor_task().model_copy(update={"required_checks": [["repo-check"]]})

    outcome = value._complete(configured, executor_run(), 7, container, ExecutorCredentials(), github,
                              EXECUTOR_BASE, container.projections[0], "t3-1")

    assert outcome["status"] == "completed"
    assert github.calls == 1
    assert ("stage", ["repo-check"]) in container.calls
    assert ("stage", ["agent-check"]) not in container.calls
