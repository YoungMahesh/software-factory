"""Injected Docker runner tests for task runtime image checks."""
from __future__ import annotations

from types import SimpleNamespace

from sandbox.automation_runtime._images import ImageChecker

BASE = "sha256:" + "a" * 64
IMAGE = "sha256:" + "b" * 64


class DockerRunner:
    def __init__(self, *, build_code=0, tool_code=0, tool_output="version 1.2", base_exists=True,
                 image_id=IMAGE):
        self.calls = []
        self.build_code = build_code
        self.tool_code = tool_code
        self.tool_output = tool_output
        self.base_exists = base_exists
        self.image_id = image_id

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if argv[1:3] == ["image", "inspect"]:
            if argv[-1] == "factory-automation-runtime:local":
                return SimpleNamespace(returncode=0 if self.base_exists else 1,
                                       stdout=BASE if self.base_exists else "", stderr="missing base")
            return SimpleNamespace(returncode=0, stdout=self.image_id, stderr="")
        if argv[1] == "build":
            return SimpleNamespace(returncode=self.build_code, stdout="build output", stderr="build error")
        if argv[1] == "run":
            return SimpleNamespace(returncode=self.tool_code, stdout=self.tool_output, stderr="")
        if argv[1:3] == ["rm", "-f"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="already removed")
        raise AssertionError(f"unexpected docker argv: {argv}")


def task(**changes):
    values = {"id": "weekly-task", "revision": 3, "files": {"instructions/extra.md": "hello"},
              "dockerfile": "USER root\nRUN echo extension\nUSER 10001", "required_tools": [],
              "models": []}
    values.update(changes)
    return SimpleNamespace(**values)


def test_builds_context_from_declared_files_and_pins_actual_image_id(tmp_path):
    runner = DockerRunner()
    result = ImageChecker(tmp_path, runner=runner).check(task())
    context = tmp_path / "automations/builds/weekly-task/3"
    assert result["readiness"]["ready"]
    assert result["image_digest"] == IMAGE
    assert sorted(path.relative_to(context).as_posix() for path in context.rglob("*")) == [
        "Dockerfile", "instructions", "instructions/extra.md"
    ]
    dockerfile = (context / "Dockerfile").read_text()
    assert dockerfile.startswith("FROM factory-automation-runtime:local\n")
    assert dockerfile.endswith("USER 10001:10001\n")
    build_call = next(call for call, _ in runner.calls if call[1] == "build")
    assert "--build-arg" not in build_call
    run_call = next(call for call, _ in runner.calls if call[1] == "run")
    assert "--network" in run_call and run_call[run_call.index("--network") + 1] == "none"
    assert "--user" in run_call and run_call[run_call.index("--user") + 1] == "10001:10001"
    assert any(call[1:3] == ["rm", "-f"] for call, _ in runner.calls)


def test_checks_t3_selected_provider_and_declared_tool(tmp_path):
    runner = DockerRunner(tool_output="tool version expected")
    selections = [SimpleNamespace(provider="codex"), SimpleNamespace(provider="claude"),
                  SimpleNamespace(provider="antigravity")]
    required = [SimpleNamespace(name="formatter", command=["ruff", "--version"], expected="expected")]
    result = ImageChecker(tmp_path, runner=runner).check(task(models=selections, required_tools=required))
    runs = [call for call, _ in runner.calls if call[1] == "run"]
    assert result["readiness"]["ready"]
    assert [runs[i][runs[i].index("--entrypoint") + 1] for i in range(5)] == [
        "t3", "codex", "claude", "antigravity", "ruff"
    ]


def test_missing_base_image_fails_with_operator_instruction(tmp_path):
    runner = DockerRunner(base_exists=False)
    result = ImageChecker(tmp_path, runner=runner).check(task())
    assert not result["readiness"]["ready"]
    assert result["image_digest"] is None
    assert "Build the factory automation base image first" in result["readiness"]["detail"]
    assert not any(call[1] == "build" for call, _ in runner.calls)


def test_build_failure_never_reports_ready(tmp_path):
    result = ImageChecker(tmp_path, runner=DockerRunner(build_code=1)).check(task())
    assert not result["readiness"]["ready"]
    assert result["image_digest"] is None
    assert "image build failed" in result["readiness"]["detail"].lower()


def test_tool_failure_cleans_up_container_and_never_reports_digest(tmp_path):
    runner = DockerRunner(tool_code=2, tool_output="failed")
    result = ImageChecker(tmp_path, runner=runner).check(task())
    assert not result["readiness"]["ready"]
    assert result["image_digest"] is None
    assert any(call[1:3] == ["rm", "-f"] for call, _ in runner.calls)


def test_expected_text_must_be_present(tmp_path):
    required = [SimpleNamespace(name="tool", command=["tool", "--version"], expected="v2")]
    result = ImageChecker(tmp_path, runner=DockerRunner(tool_output="v1")).check(task(required_tools=required))
    assert not result["readiness"]["ready"]
    assert "expected text 'v2' was absent" in result["readiness"]["checks"][-1]["detail"]


def test_invalid_digest_and_unsafe_paths_fail_closed(tmp_path):
    bad_digest = ImageChecker(tmp_path, runner=DockerRunner(image_id="factory-tag")).check(task())
    assert not bad_digest["readiness"]["ready"]
    for path in ("../escape", "/absolute", "a\\b", ".git/config", "folder/.GIT/config"):
        result = ImageChecker(tmp_path, runner=DockerRunner()).check(task(files={path: "x"}))
        assert not result["readiness"]["ready"]
        assert "path" in result["readiness"]["detail"]


def test_invalid_identity_and_from_extension_are_rejected_before_docker(tmp_path):
    runner = DockerRunner()
    unsafe_id = ImageChecker(tmp_path, runner=runner).check(task(id="../escape"))
    unsafe_from = ImageChecker(tmp_path, runner=runner).check(task(dockerfile="FROM attacker/image"))
    assert not unsafe_id["readiness"]["ready"]
    assert not unsafe_from["readiness"]["ready"]
    assert runner.calls == []


def test_timed_out_tool_always_requests_forced_container_cleanup(tmp_path):
    runner = DockerRunner()

    def timeout_tool(argv, **kwargs):
        if argv[1] == "run":
            import subprocess
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"], output="hung")
        return runner(argv, **kwargs)

    result = ImageChecker(tmp_path, runner=timeout_tool).check(task())
    assert not result["readiness"]["ready"]
    assert "timed out" in result["readiness"]["detail"]
    assert any(call[1:3] == ["rm", "-f"] for call, _ in runner.calls)
