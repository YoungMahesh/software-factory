"""The Host Configuration's secret keys, enumerated from the registry so keys added by later slices travel with no change here."""

from sandbox.host_config import HostConfig, Key
from sandbox.host_config import _state

# Secret registry keys a transfer leaves out, each with the reason. A secret key that is neither carried nor listed here
# fails ``test_every_secret_key_is_carried_or_excluded``, so a new credential can never be left out by accident.
#
# The generated status secrets (``codex_status_secret``, ``claude_status_secret``) are NOT excluded: ADR 0132 is silent
# about them, and they sign the pool-status tokens that running sandboxes already hold. A host that kept its own freshly
# generated secret would reject those tokens, so they are carried and the sandboxes that know them keep working.
EXCLUDED_SECRET_KEYS: dict[str, str] = {}


def carried_keys(config: HostConfig) -> tuple[Key, ...]:
    """Every secret key of the registry except the excluded ones."""
    return tuple(key for key in config.registry.credentials() if key.name not in EXCLUDED_SECRET_KEYS)


def stored_secrets(config: HostConfig) -> dict[str, str]:
    """Carried keys that hold a stored value. A key that was never saved, imported, or generated is simply absent."""
    stored: dict[str, str] = {}
    for key in carried_keys(config):
        entry = _state.read(config.store, key, config._environ)
        if entry is not None and entry.value:
            stored[key.name] = entry.value
    return stored
