"""A Modal Profile as stored in the credentials record, and the checks on what an operator submits."""

import re

from .._masking import mask_hint
from ._errors import Rejected
from ._state import ModalProfileEntry
from ._validators import text

DEFAULT_ENVIRONMENT = "main"
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_ENVIRONMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def profile_name(value: str) -> str:
    """Names are lowercase slugs, the shape the MODAL_TOKENS import already produces; they never change."""
    name = text(value).lower()
    if not _NAME.match(name):
        raise Rejected("Use 1 to 40 lowercase letters, digits, hyphens, or underscores, starting with a letter or digit.")
    return name


def environment_name(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not _ENVIRONMENT.match(value):
        raise Rejected("Use a Modal environment name of letters, digits, hyphens, or underscores.")
    return value


def token_pair(token_id: str, token_secret: str) -> tuple[str, str]:
    return text(token_id), text(token_secret)


def view(entry: ModalProfileEntry) -> dict:
    """The only serialization of a profile; neither the token ID nor the secret is ever included whole."""
    return {
        "name": entry.name,
        "environment": entry.environment or DEFAULT_ENVIRONMENT,
        "default": entry.default,
        "source": "imported" if entry.imported else "saved",
        "token_id_hint": mask_hint(entry.token_id),
        "token_secret_hint": mask_hint(entry.token_secret),
        "updated_at": entry.updated_at,
    }
