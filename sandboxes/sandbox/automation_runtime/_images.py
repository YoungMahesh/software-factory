"""Build and preflight revision-scoped automation runtime images."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from sandbox.providers import with_automation

_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_MAX_FILE = 256 * 1024
_MAX_CONTEXT = 1024 * 1024
_MAX_FILES = 100
_OUTPUT_LIMIT = 1200
_PROVIDERS = {row.id: row.automation.binary for row in with_automation()}


class ImageChecker:
    """Build a task extension and verify required tools in its isolated image.

    ``runner`` follows ``subprocess.run``'s argv/keyword interface. Docker is
    always called with argv arrays, and no host directory or credentials are
    mounted into a build or check container.
    """

    def __init__(self, root_dir: Path, *, base_image: str | None = None,
                 runner: Callable[..., Any] = subprocess.run):
        self.root_dir = Path(root_dir).resolve()
        self.base_image = base_image or os.environ.get(
            "FACTORY_AUTOMATION_BASE_IMAGE", "factory-automation-runtime:local"
        )
        if not isinstance(self.base_image, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]*", self.base_image):
            raise ValueError("FACTORY_AUTOMATION_BASE_IMAGE must be a single Docker image reference")
        self.runner = runner

    def check(self, task) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        image_digest = None
        try:
            task_id, revision = self._validate_identity(task)
            files = self._validate_files(getattr(task, "files", {}))
            extension = self._validate_dockerfile(getattr(task, "dockerfile", ""))
            base = self._docker(["image", "inspect", "--format", "{{.Id}}", self.base_image], timeout=30)
            base_digest = base["stdout"].strip()
            checks.append({"name": "base_image", "ok": base["ok"] and bool(_DIGEST.fullmatch(base_digest)),
                           "detail": f"Base image available: {base_digest}" if base["ok"] and _DIGEST.fullmatch(base_digest)
                           else f"Base image {self.base_image!r} is unavailable. Build the factory automation base image first."})
            if not checks[-1]["ok"]:
                return self._response(checks, checks[-1]["detail"])
            context = self._write_context(task_id, revision, files, extension)
            tag = f"factory-automation-task-{task_id}:r{revision}"
            build = self._docker(["build", "--force-rm", "-f", str(context / "Dockerfile"),
                                  "-t", tag, str(context)], timeout=900)
            checks.append(self._result_check("image_build", build))
            if not build["ok"]:
                return self._response(checks, "Runtime image build failed: " + build["detail"])

            inspect = self._docker(["image", "inspect", "--format", "{{.Id}}", tag], timeout=30)
            digest = inspect["stdout"].strip()
            if not inspect["ok"] or not _DIGEST.fullmatch(digest):
                checks.append(self._result_check("image_inspect", inspect, force_fail=True))
                return self._response(checks, "Built image could not be pinned to a valid sha256 image ID.")
            image_digest = digest
            checks.append({"name": "image_inspect", "ok": True, "detail": f"Image pinned: {digest}"})

            for name, command, expected in self._commands(task):
                outcome = self._run_tool(image_digest, command, expected)
                checks.append({"name": name, "ok": outcome["ok"], "detail": outcome["detail"]})
                if not outcome["ok"]:
                    return self._response(checks, f"Runtime preflight failed for {name}: {outcome['detail']}", image_digest)
            return self._response(checks, "Runtime image built and all required tools passed preflight.", image_digest)
        except Exception as exc:
            detail = self._sanitize(f"{type(exc).__name__}: {exc}")
            checks.append({"name": "image_check", "ok": False, "detail": detail})
            return self._response(checks, f"Runtime image check failed: {detail}", image_digest)

    @staticmethod
    def _validate_identity(task) -> tuple[str, int]:
        task_id = getattr(task, "id", None)
        revision = getattr(task, "revision", None)
        if not isinstance(task_id, str) or not _SLUG.fullmatch(task_id):
            raise ValueError("task.id must be a lowercase safe slug")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise ValueError("task.revision must be a positive integer")
        return task_id, revision

    def preflight(self, task, image: str) -> dict[str, Any]:
        """Check the immutable image again immediately before execution, without rebuilding."""
        if not _DIGEST.fullmatch(image):
            raise ValueError("Run image must be pinned")
        checks = []
        for name, command, expected in self._commands(task):
            result = self._run_tool(image, command, expected)
            checks.append({"name": name, **result})
            if not result["ok"]:
                break
        return self._response(checks, "Pre-run tool checks completed", image)

    @staticmethod
    def _validate_files(raw) -> dict[str, str]:
        if not isinstance(raw, dict) or len(raw) > _MAX_FILES:
            raise ValueError(f"task.files must be a mapping with at most {_MAX_FILES} files")
        result: dict[str, str] = {}
        total = 0
        for name, content in raw.items():
            if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
                raise ValueError("supporting file paths must be relative POSIX paths")
            path = PurePosixPath(name)
            if path.is_absolute() or any(part in {"", ".", ".."} for part in name.split("/")):
                raise ValueError(f"unsafe supporting file path: {name!r}")
            if any(part.casefold() == ".git" for part in path.parts) or name == "Dockerfile":
                raise ValueError(f"reserved supporting file path: {name!r}")
            if not isinstance(content, str):
                raise ValueError(f"supporting file {name!r} must contain text")
            size = len(content.encode("utf-8"))
            if size > _MAX_FILE:
                raise ValueError(f"supporting file {name!r} exceeds {_MAX_FILE} bytes")
            total += size
            if total > _MAX_CONTEXT:
                raise ValueError(f"supporting files exceed {_MAX_CONTEXT} bytes total")
            result[name] = content
        return result

    @staticmethod
    def _validate_dockerfile(extension) -> str:
        if not isinstance(extension, str) or len(extension.encode("utf-8")) > _MAX_FILE:
            raise ValueError("task.dockerfile must be text no larger than 256 KiB")
        if "\x00" in extension:
            raise ValueError("task.dockerfile contains a NUL byte")
        if re.search(r"^\s*#\s*escape\s*=", extension, re.IGNORECASE | re.MULTILINE):
            raise ValueError("task.dockerfile may not change Dockerfile escape syntax")
        if extension.rstrip().endswith("\\"):
            raise ValueError("task.dockerfile may not continue into the generated final USER instruction")
        if any(re.match(r"^\s*FROM(?:\s|$)", line, re.IGNORECASE) for line in extension.splitlines()
               if not line.lstrip().startswith("#")):
            raise ValueError("task.dockerfile is an extension and may not declare FROM")
        return extension.strip()

    def _write_context(self, task_id: str, revision: int, files: dict[str, str], extension: str) -> Path:
        context = self.root_dir / "automations" / "builds" / task_id / str(revision)
        for directory in (self.root_dir / "automations", self.root_dir / "automations" / "builds",
                          self.root_dir / "automations" / "builds" / task_id):
            directory.mkdir(exist_ok=True, mode=0o700)
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError("runtime build context parents must be private directories")
            directory.chmod(0o700)
        if context.is_symlink():
            raise ValueError("runtime build context may not be a symlink")
        if context.exists():
            shutil.rmtree(context)
        context.mkdir(mode=0o700)
        dockerfile = f"FROM {self.base_image}\n"
        if extension:
            dockerfile += extension + "\n"
        dockerfile += "USER 10001:10001\n"
        (context / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        for name, content in files.items():
            target = context.joinpath(*PurePosixPath(name).parts)
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            target.write_text(content, encoding="utf-8")
            target.chmod(0o600)
        (context / "Dockerfile").chmod(0o600)
        return context

    @staticmethod
    def _commands(task):
        commands = [("t3", ["t3", "--version"], None)]
        seen = {"t3"}
        for selection in getattr(task, "models", []) or []:
            provider = selection.get("provider") if isinstance(selection, dict) else getattr(selection, "provider", None)
            binary = _PROVIDERS.get(provider)
            if binary is None:
                raise ValueError(f"unsupported selected provider: {provider!r}")
            if binary and binary not in seen:
                commands.append((binary, [binary, "--version"], None))
                seen.add(binary)
        for requirement in getattr(task, "required_tools", []) or []:
            if isinstance(requirement, dict):
                name, command, expected = requirement.get("name"), requirement.get("command"), requirement.get("expected")
            else:
                name, command, expected = requirement.name, requirement.command, requirement.expected
            if not isinstance(name, str) or not name.strip():
                raise ValueError("required tool name must be nonempty text")
            if not isinstance(command, list) or not command or not all(isinstance(part, str) and part for part in command):
                raise ValueError(f"required tool {name!r} command must be a nonempty argv list")
            if expected is not None and not isinstance(expected, str):
                raise ValueError(f"required tool {name!r} expected text must be a string")
            commands.append((name, command, expected))
        return commands

    def _run_tool(self, image: str, command: list[str], expected: str | None) -> dict[str, Any]:
        container = "automation-preflight-" + uuid.uuid4().hex
        args = ["run", "--name", container, "--user", "10001:10001", "--network", "none",
                "--memory", "512m", "--cpus", "1", "--pids-limit", "128", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                "--tmpfs", "/home/automation:rw,nosuid,size=64m,uid=10001,gid=10001", "--tmpfs", "/state/t3:rw,nosuid,size=64m,uid=10001,gid=10001",
                "--entrypoint", command[0], image, *command[1:]]
        try:
            result = self._docker(args, timeout=45)
            output = (result["stdout"] + result["stderr"]).strip()
            ok = result["ok"] and (expected is None or expected in output)
            if result["ok"] and expected is not None and expected not in output:
                detail = self._sanitize(f"expected text {expected!r} was absent; output: {output}")
            elif not result["ok"]:
                detail = result["detail"]
            else:
                detail = self._sanitize(output) or "command succeeded"
            return {"ok": ok, "detail": detail}
        finally:
            self._docker(["rm", "-f", container], timeout=15, ignore_error=True)

    def _docker(self, args: list[str], *, timeout: int, ignore_error: bool = False) -> dict[str, Any]:
        try:
            result = self.runner(["docker", *args], capture_output=True, text=True, timeout=timeout, check=False)
            stdout = self._text(getattr(result, "stdout", ""))
            stderr = self._text(getattr(result, "stderr", ""))
            ok = getattr(result, "returncode", 1) == 0
            detail = self._clip(stderr or stdout or f"docker exited with status {getattr(result, 'returncode', 'unknown')}")
        except subprocess.TimeoutExpired as exc:
            stdout, stderr, ok = self._text(exc.stdout), self._text(exc.stderr), False
            detail = "Docker operation timed out" + (": " + self._clip(stderr or stdout) if stderr or stdout else "")
        except Exception as exc:  # runner and operating-system failures are readiness failures
            stdout, stderr, ok = "", "", False
            detail = f"Docker operation failed: {type(exc).__name__}: {exc}"
        if ignore_error:
            return {"ok": True, "stdout": stdout, "stderr": stderr, "detail": detail}
        return {"ok": ok, "stdout": stdout, "stderr": stderr, "detail": self._sanitize(detail)}

    def _sanitize(self, value: str) -> str:
        text = value.replace(str(self.root_dir), "<automation-root>")
        return self._clip(re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text))

    @staticmethod
    def _text(value) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value or "")

    @staticmethod
    def _clip(value: str) -> str:
        value = value.strip()
        return value if len(value) <= _OUTPUT_LIMIT else value[:_OUTPUT_LIMIT] + "…"

    @staticmethod
    def _result_check(name: str, result: dict[str, Any], *, force_fail: bool = False) -> dict[str, Any]:
        return {"name": name, "ok": result["ok"] and not force_fail, "detail": result["detail"]}

    @staticmethod
    def _response(checks: list[dict[str, Any]], detail: str, image_digest: str | None = None) -> dict[str, Any]:
        ready = bool(image_digest) and all(check.get("ok") for check in checks)
        return {"readiness": {"ready": ready, "detail": detail, "checks": checks}, "image_digest": image_digest if ready else None}
