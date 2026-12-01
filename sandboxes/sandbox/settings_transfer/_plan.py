"""What a section of a Settings Export would change on this host, computed identically for preview and apply."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

Status = Literal["new", "changed", "unchanged"]


class InvalidFile(ValueError):
    """The file cannot be read as a Settings Export; the message is fixed text and safe to show."""


@dataclass
class FieldChange:
    key: str
    label: str
    current: Any
    incoming: Any
    # "removed" marks a setting this host has that the file does not, which a replace clears.
    change: Literal["new", "changed", "unchanged", "removed"]

    def view(self) -> dict:
        return {"key": self.key, "label": self.label, "current": self.current, "incoming": self.incoming, "change": self.change}


@dataclass
class Skipped:
    field: str
    reason: str


@dataclass
class SectionPlan:
    id: str
    label: str
    status: Status
    fields: list[FieldChange] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Replaces the section atomically on this host; absent when nothing would change.
    apply: Callable[[], None] | None = None

    def view(self) -> dict:
        return {
            "id": self.id, "label": self.label, "status": self.status,
            "fields": [item.view() for item in self.fields],
            "skipped": [{"field": item.field, "reason": item.reason} for item in self.skipped],
            "warnings": list(self.warnings),
        }


def change_of(current: Any, incoming: Any, *, has_current: bool = True, has_incoming: bool = True) -> str:
    if has_incoming and not has_current:
        return "new"
    if has_current and not has_incoming:
        return "removed"
    return "unchanged" if current == incoming else "changed"


def require_object(label: str, value: object) -> dict:
    if not isinstance(value, dict):
        raise InvalidFile(f"The {label} section must be an object.")
    return value
