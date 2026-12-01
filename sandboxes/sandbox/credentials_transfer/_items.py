"""The items inside a Credentials Transfer: one model per kind, each parsed on its own so a bad item fails alone.

Every secret field has ``repr=False`` so it stays out of tracebacks and accidental log lines, and a validation error is
never shown: pydantic echoes the offending input, which here is a credential.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

MAX_ITEMS = 200
_Text = Annotated[str, StringConstraints(min_length=1, max_length=8192)]
_Name = Annotated[str, StringConstraints(min_length=1, max_length=200)]
_Optional = Annotated[str | None, StringConstraints(max_length=512)]


class _Item(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ModalProfileItem(_Item):
    type: Literal["modal_profile"]
    name: _Name
    token_id: _Text = Field(repr=False)
    token_secret: _Text = Field(repr=False)
    environment: _Optional = None
    default: bool = False


class ConnectionItem(_Item):
    """One secret key of the Host Configuration registry: GitHub access, the status secrets, and any added later."""

    type: Literal["connection"]
    key: _Name
    value: _Text = Field(repr=False)


class AntigravityItem(_Item):
    type: Literal["antigravity_sign_in"]
    name: _Name
    email: _Optional = None
    subject: _Optional = None
    refresh_token: _Text = Field(repr=False)
    client_id: _Text
    client_secret: _Text = Field(repr=False)


class OpenCodeItem(_Item):
    type: Literal["opencode_sign_in"]
    key: _Text = Field(repr=False)


KINDS = {"modal_profile": ModalProfileItem, "connection": ConnectionItem, "antigravity_sign_in": AntigravityItem, "opencode_sign_in": OpenCodeItem}
KIND_LABELS = {
    "modal_profile": "Modal Profile", "connection": "Connection",
    "antigravity_sign_in": "Antigravity Sign-in", "opencode_sign_in": "OpenCode Sign-in",
}


def parse(raw: object) -> _Item | None:
    """The item, or ``None`` when it is malformed or of a kind this Factory does not know."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")
    model = KINDS.get(kind) if isinstance(kind, str) else None
    if model is None:
        return None
    try:
        return model.model_validate(raw)
    except ValidationError:
        return None


def kind_of(raw: object) -> str:
    """The display kind of a raw item for a result row, whether or not it parsed."""
    name = raw.get("type") if isinstance(raw, dict) else None
    return KIND_LABELS.get(name, "Item") if isinstance(name, str) else "Item"


def label_of(raw: object, index: int) -> str:
    """A name safe to show for an item, taken only from the non-secret fields and bounded."""
    if isinstance(raw, dict):
        for field in ("name", "key"):
            value = raw.get(field)
            if raw.get("type") != "opencode_sign_in" and isinstance(value, str) and 0 < len(value) <= 80 and value.isprintable():
                return value
        if raw.get("type") == "opencode_sign_in":
            return "OpenCode Sign-in"
    return f"Item {index + 1}"
