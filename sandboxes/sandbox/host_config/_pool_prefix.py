"""Default Sign-in Pool prefixes, and the rule that a prefix is fixed once a Sign-in exists under it.

A Sign-in lives in a Modal Volume named ``<prefix>-a``, ``-b`` or ``-c``. Changing the prefix would leave those Volumes
and their Sign-ins unreachable, so the change is refused as soon as the pool holds any.

The defaults are ``factory-codex`` and ``factory-claude`` (Volumes ``factory-codex-a`` and so on): they name the
provider and the product, and carry no operator or organization name. An existing install keeps its prefix because the
environment value is imported once, before the default applies, so no Volume is renamed or orphaned.
"""

from ._errors import Rejected, Unavailable

DEFAULT_PREFIXES = {"codex": "factory-codex", "claude": "factory-claude"}

LOCKED = "A Sign-in already exists under this prefix. Changing the prefix would orphan it, so the prefix is now read-only."
_UNKNOWN = "Modal could not be asked whether a Sign-in exists under this prefix, so the prefix was not changed. Try again."
# A Profile in these states holds nothing and was never claimed.
_EMPTY_STATES = frozenset({"available", "not created"})


def sign_in_exists(provider: str, prefix: str) -> bool:
    """Whether any Modal Profile's workspace holds a saved Sign-in, or a claim, under ``prefix``.

    Raises ``Unavailable`` when Modal cannot be read: the answer is then unknown and the prefix stays as it is.
    """
    from importlib import import_module

    from sandbox.profile_pool import ModalBackend, inspect_profiles
    from sandbox.profiles import get_client_for_profile, load_profiles_config

    adapter = import_module(f"sandbox.{provider}_profiles").ADAPTER
    configured = load_profiles_config()
    try:
        for name, profile in configured.items():
            environment = profile.get("environment") or "main"
            for entry in inspect_profiles(adapter, ModalBackend(), prefix, get_client_for_profile(name), create=False, environment=environment):
                if entry.saved_login or entry.state not in _EMPTY_STATES:
                    return True
    except Exception:
        # The exception may name credentials or a response body; say only that the check failed.
        raise Unavailable(_UNKNOWN) from None
    return False


def prefix_guard(provider: str):
    def guard(current: str | None, new: str) -> None:
        if current is None or current == new:
            return
        if sign_in_exists(provider, current):
            raise Rejected(LOCKED)

    return guard
