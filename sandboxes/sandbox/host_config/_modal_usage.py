"""What still uses a Modal Profile: the reasons its removal is blocked, each named for the operator."""

from typing import Any, Protocol

CLAIM_PROVIDERS = ("codex", "claude")
_HELD_STATES = frozenset({"in use", "reserving", "unknown"})


class Probe(Protocol):
    """Reads what Modal says about one profile. Raises when Modal cannot be asked, so a removal never goes ahead blind."""

    def running_sandboxes(self, name: str) -> int: ...

    def held_claims(self, store: Any, name: str) -> list[str]:
        """Descriptions such as ``Codex Sign-in A held by sandbox-1`` for every Sandbox Claim on the profile."""


class ModalProbe:
    """Read-only Modal calls: list the workspace's sandboxes, and read each Sign-in Pool's claim files."""

    def running_sandboxes(self, name: str) -> int:
        import modal

        from sandbox.profiles import get_client_for_profile, load_profiles_config

        environment = load_profiles_config().get(name, {}).get("environment")
        client = get_client_for_profile(name)
        options = {"environment_name": environment} if environment else {}
        return sum(1 for _ in modal.Sandbox.list(client=client, **options))

    def held_claims(self, store: Any, name: str) -> list[str]:
        from importlib import import_module

        from sandbox.profile_pool import ModalBackend, inspect_profiles
        from sandbox.profiles import get_client_for_profile, load_profiles_config

        environment = load_profiles_config().get(name, {}).get("environment") or "main"
        held: list[str] = []
        for provider in CLAIM_PROVIDERS:
            adapter = import_module(f"sandbox.{provider}_profiles").ADAPTER
            # Resolved through the Host Configuration, so the default applies and a fresh install is still protected.
            prefix = adapter.prefix()
            if not prefix:
                continue
            # create=False: looking must never create a Sign-in volume.
            for profile in inspect_profiles(adapter, ModalBackend(), prefix, get_client_for_profile(name), create=False, environment=environment):
                if profile.state in _HELD_STATES:
                    owner = f" held by {profile.sandbox_name}" if profile.sandbox_name else " that cannot be read"
                    held.append(f"{adapter.title} Sign-in {profile.label}{owner}")
        return held


def workspace_blockers(store: Any, name: str, default_name: str | None) -> list[str]:
    """Builder Workspaces (Factory Apps) on the profile; a workspace with no profile runs on the default one."""
    titles = [
        app.title for app in store.list_apps()
        if app.status != "failed" and (app.profile or default_name) == name
    ]
    if not titles:
        return []
    shown = ", ".join(f"“{title}”" for title in titles[:3]) + (f" and {len(titles) - 3} more" if len(titles) > 3 else "")
    return [f"{len(titles)} Builder Workspace{'s' if len(titles) > 1 else ''} ({shown})"]


def remote_blockers(store: Any, name: str, probe: Probe) -> list[str]:
    """Running sandboxes and Sandbox Claims, read from Modal. A failed read blocks removal rather than allowing it."""
    import modal

    blockers: list[str] = []
    try:
        running = probe.running_sandboxes(name)
        claims = probe.held_claims(store, name)
    except modal.exception.AuthError:
        # Modal no longer accepts this token, so nothing can be running or claimed through it any more.
        return []
    except Exception:
        # The exception may name the profile's credentials or a response body; say only that the check failed.
        return ["a check of its running sandboxes and Sandbox Claims that could not be completed (Modal was unavailable or rejected the token); replace the token or try again"]
    if running:
        blockers.append(f"{running} running sandbox{'es' if running > 1 else ''}")
    blockers.extend(f"Sandbox Claim: {claim}" for claim in claims)
    return blockers
