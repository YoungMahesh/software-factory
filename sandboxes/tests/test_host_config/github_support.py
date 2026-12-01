"""Fakes for GitHub access tests: nothing here reaches GitHub, and every token below is a made-up value."""

TOKEN = "ghp_test0000000000000000000000000001"
OTHER_TOKEN = "ghp_test0000000000000000000000000002"
EVERY_TOKEN = (TOKEN, OTHER_TOKEN)


class FakeGitHub:
    """Stands in for the one GitHub request that checks a token: records the token and replays a status or an error."""

    def __init__(self):
        self.status = 200
        self.error = None
        self.calls = []

    def __call__(self, token):
        self.calls.append(token)
        if self.error is not None:
            raise self.error
        return self.status
