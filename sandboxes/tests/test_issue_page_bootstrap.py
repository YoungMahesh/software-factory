"""The Issue-page implementation bootstrap hands its checkout to the container user."""

from types import SimpleNamespace

from sandbox.automation_runtime import RuntimeExecutor, _execute

BASE = "a" * 40


class Container:
    def __init__(self):
        self.workspace = "/tmp/workspace"
        self.name = "factory-automation-test"
        self.state = "/tmp/state"
        self.calls = []

    def prepare(self):
        pass

    def inspect(self):
        return None

    def make_accessible(self):
        self.calls.append("make_accessible")

    def stage(self, _image, argv, **_kwargs):
        self.calls.append(("stage", argv))
        return SimpleNamespace(returncode=1)


class Github:
    deadline = None

    def __init__(self, *_args):
        pass

    def open_pr_guard(self, *_args, **_kwargs):
        return None

    def prepare_checkout(self, *_args, **_kwargs):
        return BASE


class Checker:
    def __init__(self, *_args):
        pass

    def preflight(self, *_args, **_kwargs):
        return {"readiness": {"ready": True}}


def test_issue_page_bootstrap_hands_workspace_to_the_container_user_before_install(
    tmp_path, monkeypatch
):
    container = Container()
    value = RuntimeExecutor(
        SimpleNamespace(root_dir=tmp_path),
        SimpleNamespace(),
        docker_factory=lambda *_args: container,
        github_factory=Github,
        checker_factory=Checker,
    )
    value._check = lambda *_args: None
    value._persist = lambda *_args, **_kwargs: None
    value._load_meta = lambda *_args: {}
    value._save_meta = lambda *_args: None
    value._finish = lambda _run, _fence, status, **values: {"status": status, **values}
    value._branch = lambda _run: "branch"
    value._remaining = lambda _run: 1000
    monkeypatch.setattr(_execute, "stage_task_inputs", lambda *_args, **_kwargs: None)

    task = SimpleNamespace(
        readiness=SimpleNamespace(ready=True),
        image_digest="sha256:" + "b" * 64,
        issue_labels=[],
        branch=None,
    )
    run = SimpleNamespace(
        id="1" * 32,
        resume_of=None,
        issue=None,
        issue_authorized=True,
        source_session_id=None,
        base_commit=None,
        status="running",
        branch=None,
        deadline_at=None,
    )

    outcome = value.execute(task, run, fence=7)

    assert outcome["status"] == "failed"
    assert "make_accessible" in container.calls
    assert container.calls.index("make_accessible") < container.calls.index(
        (
            "stage",
            ["repo-bootstrap", "--directory", "/workspace", "--include", "python"],
        )
    )
