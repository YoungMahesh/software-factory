"""Fakes for Modal Profile tests: nothing here reaches Modal, and every token below is a made-up value."""

from sandbox.apps import FactoryAppRecord
from sandbox.host_config import Rejected, Unavailable

ID = "ak-test-id-0000000000a1"
SECRET = "as-test-secret-0000000b2c3"
OTHER_ID = "ak-test-id-0000000000z9"
OTHER_SECRET = "as-test-secret-0000000y8x7"
THIRD_ID, THIRD_SECRET = "ak-test-id-0000000000q5", "as-test-secret-0000000p4o3"
EVERY_SECRET = (ID, SECRET, OTHER_ID, OTHER_SECRET, THIRD_ID, THIRD_SECRET)


class FakeVerifier:
    """Records each (token_id, token_secret) it was asked about and replays the scripted outcome."""

    def __init__(self):
        self.outcome = None
        self.calls = []

    def __call__(self, token_id, token_secret):
        self.calls.append((token_id, token_secret))
        if self.outcome is not None:
            raise self.outcome


class FakeProbe:
    """Stands in for what Modal reports about a profile: running sandboxes and held Sandbox Claims."""

    def __init__(self):
        self.running = 0
        self.claims = []
        self.error = None
        self.asked = []

    def running_sandboxes(self, name):
        self.asked.append(name)
        if self.error:
            raise self.error
        return self.running

    def held_claims(self, store, name):
        if self.error:
            raise self.error
        return list(self.claims)


def workspace(app_id="app_1", profile="work", status="ready", title="Checkout"):
    return FactoryAppRecord(app_id=app_id, slug=app_id, title=title, prompt="p", profile=profile, status=status)


__all__ = [
    "EVERY_SECRET", "FakeProbe", "FakeVerifier", "ID", "OTHER_ID", "OTHER_SECRET", "Rejected", "SECRET",
    "THIRD_ID", "THIRD_SECRET", "Unavailable", "workspace",
]
