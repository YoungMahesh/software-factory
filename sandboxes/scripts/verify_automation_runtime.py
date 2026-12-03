"""Exercise the pinned T3 binary in an offline Docker runtime with protocol fixtures."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sandbox.automation_runtime import inspect_attempt
from sandbox.automation_runtime._dispatch import dispatch

ROOT = Path(__file__).resolve().parents[2]
CONTROL = "/opt/factory-verification/control.mjs"
PROVIDERS = {"codex": "factory-probe", "claudeAgent": "claude-haiku-5-5", "antigravity": "gemini-4-hydrogen"}


class VerificationError(RuntimeError):
    pass


def execute(arguments: list[str], *, data: dict | None = None, timeout: int = 30) -> str:
    result = subprocess.run(arguments, input=json.dumps(data) if data is not None else None,
                            capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        # Fixtures carry no real credentials. Never print the server's pairing output.
        raise VerificationError(f"Verification command exited {result.returncode}: {result.stderr[-1500:]}")
    return result.stdout


def verify(image: str) -> dict:
    name = "factory-automation-verify-" + uuid4().hex[:12]
    deadline = time.monotonic() + 180

    def docker(*arguments: str, data: dict | None = None) -> str:
        return execute(["docker", *arguments], data=data)

    def call(**request) -> dict:
        return json.loads(docker("exec", "-i", name, "node", CONTROL, data=request))

    def tool(name: str, **arguments) -> dict:
        return call(tool=name, arguments=arguments)

    def ready() -> dict:
        while time.monotonic() < deadline:
            try:
                capabilities = tool("orchestrator_capabilities")
                available = {row["providerInstanceId"] for row in capabilities["providers"]
                             if row["canRunChildTask"]}
                if set(PROVIDERS) <= available and "holding" in available:
                    return capabilities
            except (VerificationError, ValueError, KeyError):
                pass
            time.sleep(0.5)
        raise VerificationError("Offline runtime did not make all fixture Providers ready")

    def projection(thread_id: str) -> dict:
        return call(rpc="orchestration.getThreadProjection", payload={"threadId": thread_id})

    def wait(thread_id: str, run_id: str, *, active=False) -> dict:
        while time.monotonic() < deadline:
            result = projection(thread_id)
            outcome = inspect_attempt(result, run_id)
            if (active and outcome.status == "running") or outcome.terminal:
                return result
            time.sleep(0.2)
        raise VerificationError("Offline attempt exceeded the shared verification deadline")

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise VerificationError(message)

    try:
        docker("run", "-d", "--name", name, "--network", "none", "--cpus", "1",
               "--memory", "1g", "--pids-limit", "128", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--entrypoint", "node", image,
               "/opt/factory-verification/bootstrap.mjs")
        ready()
        docker("exec", name, "t3", "project", "add", "/workspace", "--base-dir", "/state/t3")
        projects = tool("t3_project_list", limit=10)["projects"]
        project_id = next(row["id"] for row in projects if row["workspaceRoot"] == "/workspace")
        controller = SimpleNamespace(control=call, projection=projection)
        run = SimpleNamespace(id=uuid4().hex, task_id="offline-verification")
        thread_id, primary_run = dispatch(controller, run, 0, project_id, "automation-proof",
            {"instanceId": "codex", "model": PROVIDERS["codex"]},
            "Original goal: preserve existing work through a quota handoff.", lambda *_: None)
        result = wait(thread_id, primary_run)
        outcome = inspect_attempt(result, primary_run)
        require(outcome.quota_exhausted, "Primary failure was not typed usage_limit")
        for index, provider in enumerate(("claudeAgent", "antigravity"), 1):
            _, attempt_id = dispatch(controller, run, index, project_id, "automation-proof",
                {"instanceId": provider, "model": PROVIDERS[provider]},
                "Worker checkpoint. Original goal: preserve existing work through a quota handoff. "
                "The primary attempt edited automation-proof.txt before exhausting quota. "
                "Inspect that file and continue without discarding its contents.", lambda *_: None)
            result = wait(thread_id, attempt_id)
            require(inspect_attempt(result, attempt_id).status == "completed",
                    f"{provider} did not complete the continuation")
            require(any(row["targetRunId"] == attempt_id and row["status"] == "ready"
                        for row in result["contextHandoffs"]), "T3 did not record a ready handoff")
        expected = "edit-before-quota\nclaude-continued-after-quota\nantigravity-continued-after-quota\n"
        require(docker("exec", name, "cat", "/workspace/automation-proof.txt") == expected,
                "Provider switching lost or duplicated workspace edits")
        for provider in ("claude", "antigravity"):
            supplied = docker("exec", name, "cat", f"/state/{provider}-input.json")
            require("Worker checkpoint" in supplied and "Original goal" in supplied,
                    "Successor did not receive the worker's portable checkpoint")
        docker("restart", name)
        ready()
        require(projection(thread_id)["runs"][-1]["status"] == "completed", "Restart lost run history")
        require(docker("exec", name, "cat", "/workspace/automation-proof.txt") == expected,
                "Restart lost workspace edits")
        _, held_id = dispatch(controller, run, 3, project_id, "automation-proof",
            {"instanceId": "holding", "model": "factory-probe"},
            "Hold for cancellation verification.", lambda *_: None)
        result = wait(thread_id, held_id, active=True)
        require(inspect_attempt(result, held_id).status == "running", "Fixture was not interruptible")
        call(rpc="orchestration.dispatchCommand", payload={"type": "run.interrupt",
             "commandId": str(uuid4()), "threadId": thread_id, "runId": held_id})
        result = wait(thread_id, held_id)
        require(inspect_attempt(result, held_id).status == "interrupted", "Interrupt was not terminal")
        return {"t3_version": docker("exec", name, "t3", "--version").strip(),
                "network": "none", "real_provider_requests": 0,
                "fixture_drivers": list(PROVIDERS), "typed_quota_failure": True,
                "same_thread_handoff": True, "owner_runtime_mode_verified": True, "workspace_preserved": True,
                "worker_checkpoint_received": True, "restart_preserved": True,
                "cancellation_confirmed": True,
                "live_provider_authentication_verified": False}
    finally:
        # Remove only this invocation's container, including on assertion or startup failure.
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="factory-automation-verification:local")
    parser.add_argument("--build", action="store_true", help="Build the offline verification image first")
    args = parser.parse_args()
    try:
        if args.build:
            execute(["docker", "build", "--target", "verification", "-t", args.image,
                     "-f", str(ROOT / "sandboxes/automation-runtime/Dockerfile"), str(ROOT)], timeout=600)
        print(json.dumps(verify(args.image), indent=2))
        return 0
    except (VerificationError, subprocess.TimeoutExpired, OSError, ValueError) as exc:
        print(f"Automation runtime verification failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
