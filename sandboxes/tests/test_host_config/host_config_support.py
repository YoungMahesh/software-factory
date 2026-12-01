"""Shared fixtures values: a registry that adds a credential, and a scripted verify hook."""

import base64

from sandbox.apps._store import FactoryStateStore
from sandbox.host_config import HostConfig, Key, REGISTRY, Registry, Rejected, Unavailable

SECRET = "tok-live-0123456789abcd"
OTHER_SECRET = "tok-live-9876543210wxyz"


def ed25519_line(fill: int, comment: str) -> str:
    """A structurally valid OpenSSH ed25519 public key line (the 32 key bytes are filler)."""
    blob = (11).to_bytes(4, "big") + b"ssh-ed25519" + (32).to_bytes(4, "big") + bytes([fill]) * 32
    return f"ssh-ed25519 {base64.b64encode(blob).decode()} {comment}"


ED25519 = ed25519_line(7, "operator@example")
OTHER_ED25519 = ed25519_line(9, "other@example")


class FakeVerify:
    """Records each verified value and replays the scripted outcome."""

    def __init__(self):
        self.outcome = None
        self.calls = []

    def __call__(self, value):
        self.calls.append(value)
        if self.outcome is not None:
            raise self.outcome


def registry_with_credential(verify) -> Registry:
    return Registry(REGISTRY.keys + (
        Key("test_token", "Test token", secret=True, seed_env=("TEST_TOKEN",), launch_env="TEST_TOKEN", verify=verify),
    ))


def reopen(config):
    """A new service over a new store on the same database file, as a restart would give."""
    return HostConfig(FactoryStateStore(config.store.root_dir))


__all__ = ["ED25519", "FakeVerify", "OTHER_ED25519", "OTHER_SECRET", "Rejected", "SECRET", "Unavailable", "registry_with_credential", "reopen"]
