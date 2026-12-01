"""Gathering what a Credentials Transfer carries from this Factory's stores."""

from sandbox.antigravity import _transfer as antigravity
from sandbox.host_config import HostConfig, ModalProfiles
from sandbox.opencode import SignInService

from . import _connections


def collect(config: HostConfig, modal: ModalProfiles, opencode: SignInService) -> list[dict]:
    """Every Modal Profile, carried secret key, signed-in Antigravity account, and the OpenCode key, as plain dicts."""
    items: list[dict] = []
    for entry in modal.entries():
        items.append({
            "type": "modal_profile", "name": entry.name, "token_id": entry.token_id, "token_secret": entry.token_secret,
            "environment": entry.environment, "default": entry.default,
        })
    for name, value in _connections.stored_secrets(config).items():
        items.append({"type": "connection", "key": name, "value": value})
    for row in antigravity.transferable(config.store):
        credentials = row.credentials
        items.append({
            "type": "antigravity_sign_in", "name": row.name, "email": row.email, "subject": row.subject,
            "refresh_token": credentials.refresh_token, "client_id": credentials.client_id, "client_secret": credentials.client_secret,
        })
    key = opencode.export()
    if key:
        items.append({"type": "opencode_sign_in", "key": key})
    return items
