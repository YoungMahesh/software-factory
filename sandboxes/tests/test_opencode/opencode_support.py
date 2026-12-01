"""Shared synthetic key values and the scripted usage endpoint for OpenCode Sign-in tests."""

KEY = "sk-live-0123456789abcd"
OTHER = "sk-live-9876543210wxyz"


class FakeUsage:
    """Injectable stand-in for ``fetch_usage``: records each key and replays the scripted outcome."""

    def __init__(self):
        self.outcome = {"usage": {"rolling": {"percent": 5}}}
        self.calls = []

    def __call__(self, key):
        self.calls.append(key)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome
