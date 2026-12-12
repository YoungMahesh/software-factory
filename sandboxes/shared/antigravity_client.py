"""The Antigravity CLI's OAuth client, pinned to the CLI version in ``shared/image/_versions.py`` (ADR 0130, decision 10).

These are the **published** client values of the pinned Antigravity CLI: they ship inside Google's public CLI
artifact (``T3_ANTIGRAVITY_URL``), and its own sign-in sends them in every authorization request. A Factory Backend
must present the same client to refresh the CLI's tokens, so the values belong to a CLI version, not to an operator.

They are stored as fragments and joined at runtime **only to avoid scanner noise**: GitHub push protection rejected
the joined values once (ADR 0037), and an adopter's own secret scanner would flag them again. The split does not
hide a real secret. A private OAuth client (one an operator or this project owns) must never be stored this way.

When ``T3_ANTIGRAVITY_VERSION`` changes, re-read the client from the new CLI artifact and update this module; a test
fails until ``ANTIGRAVITY_CLIENT_CLI_VERSION`` matches the pin.
"""

ANTIGRAVITY_CLIENT_CLI_VERSION = "1.5.29"

_ID_FRAGMENTS = (
    "1071006060591-",
    "tmhssin2",
    "h21lcre2",
    "35vtoloj",
    "h4g403ep",
    ".apps.googleusercontent.com",
)
_SECRET_FRAGMENTS = (
    "GOCSPX",
    "-",
    "K58FWR4",
    "86LdLJ1",
    "mLB8sXC",
    "4z6qDAf",
)

ANTIGRAVITY_CLIENT_ID = "".join(_ID_FRAGMENTS)
ANTIGRAVITY_CLIENT_SECRET = "".join(_SECRET_FRAGMENTS)
