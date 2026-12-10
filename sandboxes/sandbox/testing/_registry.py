"""Typed declarations for the backend's supported testing journey."""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Prerequisite:
    """One readiness fact. `action` is a dashboard link ({"label", "href"}) or guidance text ({"label", "guidance"})."""

    key: str
    detail: str
    action: dict | None = None


@dataclass(frozen=True)
class Suite:
    id: str
    label: str
    live: bool
    prerequisites: tuple[str, ...]
    required_stages: tuple[str, ...]
    required_artifacts: tuple[str, ...]


@dataclass(frozen=True)
class Component:
    id: str
    label: str
    suites: tuple[Suite, ...]


PREREQUISITES = {
    "opencode_sign_in": Prerequisite(
        "opencode_sign_in",
        "Provider Sign-in opencode is signed in",
        {"label": "Open provider Sign-ins", "href": "/providers"},
    ),
    "github_access": Prerequisite(
        "github_access",
        "GitHub token is configured for the fixture",
        {"label": "Open Settings", "href": "/settings"},
    ),
    "fixture_repository": Prerequisite(
        "fixture_repository",
        "Fixture repository is in the Repository Catalog",
        {"label": "Fixture setup", "guidance": "Create or reset the fixture repository named in the Factory Dashboard README, then refresh the Repository Catalog."},
    ),
    "testing_worker": Prerequisite(
        "testing_worker",
        "Testing worker claimed within the last 60 seconds",
        {"label": "Testing worker", "guidance": "Start the Testing Worker on the Factory Host or Local Factory (see the Factory Dashboard README)."},
    ),
    "runner_image": Prerequisite(
        "runner_image",
        "Testing worker reported its runner image identity",
        {"label": "Testing runner image", "guidance": "Run the Testing Worker from the prepared testing runner image."},
    ),
}
COMPONENTS = (Component("automations", "Automations", (Suite("live-issues", "Live Issues", True, tuple(PREREQUISITES), ("prepare-fixture", "create-issue", "start-services", "runtime-ready", "local-factory-ready", "browser-journey", "subagent-evidence", "publication-evidence", "independent-check", "reload-evidence"), ("video.mp4",)),)),)
if set(COMPONENTS[0].suites[0].prerequisites) != set(PREREQUISITES):
    raise ValueError("Suite prerequisites must reference declared keys")


def registry():
    return [asdict(component) for component in COMPONENTS]
