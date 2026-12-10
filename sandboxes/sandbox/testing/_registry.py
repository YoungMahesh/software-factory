"""Typed declarations for the backend's supported testing journey."""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Prerequisite:
    key: str
    detail: str
    action: str | None = None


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
    "opencode_sign_in": Prerequisite("opencode_sign_in", "Provider Sign-in opencode is signed in", "/api/opencode-admin"),
    "github_access": Prerequisite("github_access", "GitHub token is configured for the fixture", "/api/host-config"),
    "fixture_repository": Prerequisite("fixture_repository", "Fixture repository is in the Repository Catalog", "/api/projects"),
    "testing_worker": Prerequisite("testing_worker", "Testing worker claimed within the last 60 seconds"),
    "runner_image": Prerequisite("runner_image", "Testing worker reported its runner image identity"),
}
COMPONENTS = (Component("automations", "Automations", (Suite("live-issues", "Live Issues", True, tuple(PREREQUISITES), ("prepare", "create_issue", "verify_issue", "cleanup"), ("video.mp4",)),)),)
if set(COMPONENTS[0].suites[0].prerequisites) != set(PREREQUISITES):
    raise ValueError("Suite prerequisites must reference declared keys")


def registry():
    return [asdict(component) for component in COMPONENTS]
