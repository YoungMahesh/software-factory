"""Which host-key policy this process applies to Factory Host SSH commands, chosen once per process.

``strict`` (the default) is the pinned check: ``build_ssh_cmd`` adds the strict options and the dedicated
``known_hosts``. ``headless`` is for the long-running deployment workers, which cannot read the Central Config
Store: ``build_ssh_cmd`` adds no host-key option, so the ``accept-new`` default that ``ensure_headless_ssh_config``
writes into ``~/.ssh/config`` applies exactly as it did before pinning existed. Each headless entry point calls
:func:`use_headless_policy` once at its start; no call site chooses per command.
"""

from __future__ import annotations

STRICT = "strict"
HEADLESS = "headless"

_policy = STRICT


def use_headless_policy() -> None:
    """Called once by an entry point of a headless process (a deployment worker or API, a Modal deploy function)."""
    global _policy
    _policy = HEADLESS


def is_headless() -> bool:
    return _policy == HEADLESS
