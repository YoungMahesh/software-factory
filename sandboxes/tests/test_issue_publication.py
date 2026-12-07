"""Issue-page required checks, PR publication, and completion-comment receipts."""

from __future__ import annotations

import json

from sandbox.automations import AutomationStore
from sandbox.automations._models import Run

from issue_publication_support import (
    BASE,
    CANDIDATE,
    CommentServer,
    issue_run,
    task,
)


def setup(tmp_path, *, authorized=True, server=None):
    store = AutomationStore(tmp_path / "factory.db")
    store.create_task(task())
    labels = ["bug"] if authorized else ["ready-for-agent", "bug"]
    server = server or CommentServer(issue_labels=labels)
    run, issue = issue_run(store, authorized=authorized, labels=labels)
    return store, run, issue, server, server.github(store)


def test_issue_page_publication_references_issue_and_posts_one_completion_comment(
    tmp_path,
):
    store, run, issue, server, github = setup(tmp_path)

    published = github.prepare_publication(
        run, tmp_path / "change.bundle", BASE, "Implemented the fix", "[]"
    )

    assert published["state"] == "published"
    assert published["pr_url"] == "https://github.com/acme/widgets/pull/31"
    body = server.pulls[0]["body"]
    assert "Refs #9" in body and "Closes #9" not in body

    checks = [{"command": ["pytest", "-q"], "exit_code": 0}]
    comment = github.publish_completion_comment(
        run, "Implemented the fix", checks, pr_url=published["pr_url"]
    )

    assert comment["state"] == "commented"
    assert comment["comment_url"].endswith("#issuecomment-501")
    assert len(server.comments) == 1
    comment_body = server.comments[0]["body"]
    assert "Implemented the fix" in comment_body
    assert "pytest -q" in comment_body
    assert published["pr_url"] in comment_body
    assert "Closes #9" not in comment_body
    assert not [call for call in server.calls if call[0] == "PATCH"]
    assert server.issue["state"] == "open"

    again = github.publish_completion_comment(
        run, "Implemented the fix", checks, pr_url=published["pr_url"]
    )
    assert again["comment_url"] == comment["comment_url"]
    assert len(server.comments) == 1
    assert (
        store.get_comment_receipt(run.publication_id or run.id)["state"] == "commented"
    )


def test_inbox_issue_publication_keeps_the_existing_close_policy(tmp_path):
    _store, run, _issue, server, github = setup(tmp_path, authorized=False)

    published = github.prepare_publication(
        run, tmp_path / "change.bundle", BASE, "Implemented the fix", "[]"
    )

    assert published["state"] == "published"
    body = server.pulls[0]["body"]
    assert "Closes #9" in body and "Refs #9" not in body


def test_ambiguous_pr_post_is_reconciled_to_one_pr(tmp_path):
    server = CommentServer(pr_post_status=503, pr_creates_on_error=True)
    store, run, _issue, _server, github = setup(tmp_path, server=server)

    published = github.prepare_publication(
        run, tmp_path / "change.bundle", BASE, "Implemented the fix", "[]"
    )

    assert published["state"] == "published"
    assert len(server.pulls) == 1
    assert (
        len(
            [
                call
                for call in server.calls
                if call == ("POST", "/repos/acme/widgets/pulls")
            ]
        )
        == 1
    )
    receipt = store.get_receipt(run.id)
    assert receipt["state"] == "published" and receipt["pr_url"] == published["pr_url"]


def test_ambiguous_comment_post_is_reconciled_without_a_second_comment(tmp_path):
    server = CommentServer(comment_post_status=503, comment_creates_on_error=True)
    store, run, _issue, _server, github = setup(tmp_path, server=server)
    published = github.prepare_publication(
        run, tmp_path / "change.bundle", BASE, "Implemented the fix", "[]"
    )

    first = github.publish_completion_comment(
        run, "Implemented the fix", [], pr_url=published["pr_url"]
    )
    second = github.publish_completion_comment(
        run, "Implemented the fix", [], pr_url=published["pr_url"]
    )
    refreshed = github.publish_completion_comment(
        run, "Implemented the fix", [], pr_url=published["pr_url"]
    )

    assert first["state"] == second["state"] == refreshed["state"] == "commented"
    assert len(server.comments) == 1
    assert (
        len(
            [
                call
                for call in server.calls
                if call == ("POST", "/repos/acme/widgets/issues/9/comments")
            ]
        )
        == 1
    )


def test_comment_failure_after_a_confirmed_pr_keeps_the_pr_link(tmp_path):
    server = CommentServer(comment_post_status=500)
    store, run, _issue, _server, github = setup(tmp_path, server=server)
    published = github.prepare_publication(
        run, tmp_path / "change.bundle", BASE, "Implemented the fix", "[]"
    )

    failed = github.publish_completion_comment(
        run, "Implemented the fix", [], pr_url=published["pr_url"]
    )

    assert failed["state"] == "needs_verification"
    assert store.get_receipt(run.id)["pr_url"] == published["pr_url"]
    assert store.get_comment_receipt(run.id)["state"] == "needs_verification"


def test_resumed_run_inherits_the_publication_identity(tmp_path):
    store, original, issue, _server, _github = setup(tmp_path)
    store.update_run(
        original.id,
        status="partial",
        pr_url="https://github.com/acme/widgets/pull/31",
        verification=[{"command": ["pytest"], "exit_code": 0}],
    )

    resumed, existing, proposal = store.claim_issue_run(
        task(),
        issue,
        source="resume",
        resume_of=original.id,
        source_session_id=original.source_session_id,
        issue_authorized=True,
        verification_context=original.verification_context,
    )

    assert resumed is not None and existing is None and proposal is None
    assert resumed.publication_id == (original.publication_id or original.id)
    assert resumed.source_session_id == original.source_session_id
    assert resumed.issue_authorized is True
    assert isinstance(json.loads(resumed.model_dump_json()), dict)
    assert Run.model_validate_json(resumed.model_dump_json()).status == "queued"


class CheckContainer:
    def __init__(self, *, failed=False, children=None):
        self.failed = failed
        self.children = children or []

    def stage(self, _image, argv, **_kwargs):
        from types import SimpleNamespace

        code = 1 if self.failed and argv == ["fail"] else 0
        return SimpleNamespace(returncode=code, stdout="", stderr="")

    def threads(self):
        return {"threads": self.children}


def executor_for(tmp_path, store, server):
    from types import SimpleNamespace

    from sandbox.automation_runtime import RuntimeExecutor

    value = RuntimeExecutor.__new__(RuntimeExecutor)
    value.store = store
    value.factory_store = SimpleNamespace(root_dir=tmp_path)
    value.github_factory = lambda *_args: server.github(store)
    value.clock = lambda: 0
    value.sleep = lambda _seconds: None
    value._persist = lambda run, _fence, **updates: store.update_run(run.id, **updates)
    value._check = lambda *_args: None
    value._quiesce = lambda *_args: None
    value._bundle = lambda *_args: tmp_path / "change.bundle"
    value._remaining = lambda _run: 30
    value._load_meta = lambda *_args: {}
    return value


def final(commands):
    return {
        "decision": "implement",
        "summary": "Implemented the reviewed Issue",
        "verification_commands": commands,
    }


def projection(commands):
    return {
        "turnItems": [
            {
                "type": "assistant_message",
                "runId": "t3-1",
                "text": json.dumps(final(commands)),
            }
        ]
    }


def test_failed_required_check_blocks_publication_with_a_visible_stage(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)

    result = value._complete(
        task(),
        run,
        1,
        CheckContainer(failed=True),
        None,
        github,
        BASE,
        projection([["fail"]]),
        "t3-1",
    )

    assert result["status"] == "failed"
    persisted = store.get_run(run.id)
    assert persisted.verification == [{"command": ["fail"], "exit_code": 1}]
    assert persisted.failed_stage == "checking"
    assert "Required check failed" in persisted.error
    assert server.pulls == []
    assert server.comments == []


def test_active_delegated_children_block_publication(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)
    value._remaining = lambda _run: 0
    children = [
        {
            "id": "child-1",
            "lineage": {
                "parentThreadId": "thread-1",
                "relationshipToParent": "subagent",
            },
            "status": "running",
        }
    ]
    value._load_meta = lambda *_args: {"thread_id": "thread-1"}

    result = value._complete(
        task(),
        run,
        1,
        CheckContainer(children=children),
        None,
        github,
        BASE,
        projection([["pass"]]),
        "t3-1",
    )

    assert result["status"] == "needs_verification"
    assert "still active" in store.get_run(run.id).error
    assert server.pulls == []


def test_partial_comment_failure_resumes_only_the_missing_comment(tmp_path):
    server = CommentServer(comment_post_status=500)
    store, run, _issue, _server, github = setup(tmp_path, server=server)
    value = executor_for(tmp_path, store, server)

    partial = value._complete(
        task(),
        run,
        1,
        CheckContainer(),
        None,
        github,
        BASE,
        projection([["pass"]]),
        "t3-1",
    )

    assert partial["status"] == "partial"
    persisted = store.get_run(run.id)
    assert persisted.pr_url == "https://github.com/acme/widgets/pull/31"
    assert persisted.comment_state == "needs_verification"
    assert persisted.failed_stage == "commenting"
    assert "Resume to post only the comment" in persisted.error
    assert len(server.pulls) == 1 and server.comments == []

    server.comment_post_status = 201
    resumed, _existing, _proposal = store.claim_issue_run(
        task(),
        run.issue,
        source="resume",
        resume_of=run.id,
        source_session_id=run.source_session_id,
        issue_authorized=True,
        verification_context=run.verification_context,
        publication_id=run.publication_id or run.id,
        allow_open_proposal=True,
    )
    from sandbox.automation_runtime._reconcile import reconcile_original

    completed = reconcile_original(value, resumed, 1)

    assert completed["status"] == "completed"
    assert store.get_run(run.id).status == "completed"
    assert store.get_run(run.id).comment_url.endswith("#issuecomment-501")
    assert store.get_run(resumed.id).comment_state == "commented"
    assert len(server.comments) == 1
    assert (
        len([row for row in server.calls if row == ("POST", "/repos/acme/widgets/pulls")])
        == 1
    )

    # A crash after the comment receipt but before the original status write is
    # repaired by reconciliation, still without a second comment.
    store.update_run(run.id, status="partial")
    again = reconcile_original(value, resumed, 1)
    assert again is not None
    assert store.get_run(run.id).status == "completed"
    assert len(server.comments) == 1


def test_existing_comment_marker_is_reconciled_without_posting(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    published = github.prepare_publication(
        run, tmp_path / "change.bundle", BASE, "Implemented the fix", "[]"
    )
    marker = github._comment_marker(
        "task", run.publication_id or run.id, run.issue
    )
    server.comments.append(
        {
            "id": 700,
            "body": f"{marker}\nAlready posted before the restart.",
            "html_url": (
                "https://github.com/acme/widgets/issues/9#issuecomment-700"
            ),
        }
    )

    result = github.publish_completion_comment(
        run, "Implemented the fix", [], pr_url=published["pr_url"]
    )

    assert result["state"] == "commented"
    assert result["comment_url"].endswith("#issuecomment-700")
    assert len(server.comments) == 1
    assert (
        len(
            [
                call
                for call in server.calls
                if call == ("POST", "/repos/acme/widgets/issues/9/comments")
            ]
        )
        == 0
    )


def test_unintegrated_failed_delegated_work_blocks_publication(tmp_path):
    store, run, _issue, server, github = setup(tmp_path)
    value = executor_for(tmp_path, store, server)
    children = [
        {
            "id": "child-1",
            "lineage": {
                "parentThreadId": "thread-1",
                "relationshipToParent": "subagent",
            },
            "status": "failed",
        }
    ]
    value._load_meta = lambda *_args: {"thread_id": "thread-1"}

    result = value._complete(
        task(),
        run,
        1,
        CheckContainer(children=children),
        None,
        github,
        BASE,
        projection([["pass"]]),
        "t3-1",
    )

    assert result["status"] == "failed"
    assert "did not complete or integrate" in store.get_run(run.id).error
    assert server.pulls == []
