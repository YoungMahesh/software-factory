"""The Clean-Room Run against real Docker: the shipped Portable Core's compose files and a small fixture app.

The compose files are copied from the web and db payloads, so a change to either is run here. Needs Docker with
the Compose plugin and network access (base images, `apk add curl`, Corepack). Like the app template's integration
suite, it is skipped where Docker is missing; REQUIRE_DOCKER_INTEGRATION=1 (CI does) fails instead. Every run's
containers, network, volumes and images are checked to be gone afterwards.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest
from sandbox.projects._clean_room import CleanRoomError, CleanRoomTools, run_clean_room
from sandbox.projects._health import await_health, fetch_health

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "sandboxes" / "tests" / "fixtures" / "clean_room_app"
WEB_COMPOSE = ROOT / "app-template" / "packages" / "web" / "payload" / "docker-compose.yml"
DATABASE_COMPOSE = ROOT / "app-template" / "packages" / "db" / "payload" / "docker-compose.db.yml"
FEATURES = ("web", "database")


def docker_works() -> bool:
    if shutil.which("docker") is None:
        return False
    return all(subprocess.run(argv, capture_output=True, check=False).returncode == 0
               for argv in (["docker", "info"], ["docker", "compose", "version"]))


HAS_DOCKER = docker_works()


@pytest.fixture(autouse=True)
def require_docker_or_skip():
    if HAS_DOCKER:
        return
    if os.environ.get("REQUIRE_DOCKER_INTEGRATION") == "1":
        pytest.fail("REQUIRE_DOCKER_INTEGRATION=1 but Docker (with the Compose plugin) is not available")
    pytest.skip("Docker is not available")


def docker_list(*args: str) -> list[str]:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=True)
    return [line for line in done.stdout.splitlines() if line.strip()]


def leftovers(project: str) -> dict[str, list[str]]:
    label = f"label=com.docker.compose.project={project}"
    return {
        "containers": docker_list("ps", "-a", "--filter", label, "--format", "{{.Names}}"),
        "networks": docker_list("network", "ls", "--filter", label, "--format", "{{.Name}}"),
        "volumes": docker_list("volume", "ls", "--filter", label, "--format", "{{.Name}}"),
        "images": docker_list("images", "--filter", label, "--format", "{{.Repository}}:{{.Tag}}"),
    }


@pytest.fixture
def project(tmp_path):
    """The fixture app with the shipped Portable Core beside it, and a unique Compose project name."""
    root = tmp_path / "my-app"
    shutil.copytree(FIXTURE, root)
    shutil.copy(WEB_COMPOSE, root / "docker-compose.yml")
    shutil.copy(DATABASE_COMPOSE, root / "docker-compose.db.yml")
    return root


def run(root: Path, compose_edit: tuple[str, str] | None = None) -> tuple[str, object]:
    """Run the clean room; return its Compose project name and the step, or the CleanRoomError it raised."""
    if compose_edit:
        compose = root / "docker-compose.yml"
        text = compose.read_text(encoding="utf-8")
        assert compose_edit[0] in text, compose_edit[0]
        compose.write_text(text.replace(compose_edit[0], compose_edit[1], 1), encoding="utf-8")
    name = f"sf-it-clean-room-{secrets.token_hex(3)}"
    tools = CleanRoomTools(name=lambda: name, health=lambda url, required: await_health(
        url, required, fetch=fetch_health, attempts=4, delay=1.0))
    try:
        return name, run_clean_room(root, FEATURES, tools, say=print)
    except CleanRoomError as error:
        return name, error


def test_the_shipped_portable_core_builds_migrates_starts_and_answers_health_then_everything_is_removed(project):
    name, outcome = run(project)
    assert not isinstance(outcome, CleanRoomError), outcome.message
    assert (outcome.name, outcome.status) == ("clean-room", "passed")
    assert "database migrated" in outcome.detail and "checks.database" in outcome.detail
    assert leftovers(name) == {"containers": [], "networks": [], "volumes": [], "images": []}


@pytest.mark.parametrize("edit, stage, evidence", [
    ("target: runner", "build", "nonexistent"),
    ('command: ["pnpm", "--filter", "./apps/web", "db:migrate"]', "migrate", "migrate-broke"),
    ("restart: unless-stopped", "start", "exited"),
    ("NODE_ENV: production", "health", "database=unavailable"),
])
def test_a_broken_portable_compose_file_fails_at_the_stage_that_it_breaks_and_leaves_nothing_behind(project, edit, stage, evidence):
    replacement = {
        "build": "target: nonexistent",
        "migrate": 'command: ["sh", "-c", "echo migrate-broke; exit 7"]',
        "start": 'restart: "no"\n    command: ["node", "-e", "process.exit(3)"]',
        "health": "NODE_ENV: production\n      DATABASE_URL: postgres://postgres:postgres@nowhere:5432/app",
    }[stage]
    name, outcome = run(project, (edit, replacement))
    assert isinstance(outcome, CleanRoomError), outcome
    assert outcome.stage == stage, outcome.message
    assert evidence in outcome.message
    assert leftovers(name) == {"containers": [], "networks": [], "volumes": [], "images": []}
