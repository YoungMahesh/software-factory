"""Generated-block parsing, replacement and drift detection for Markdown docs."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Reason = Literal["missing-file", "missing-block", "duplicate-block", "unterminated-block", "stale"]
BlockReason = Literal["missing-block", "duplicate-block", "unterminated-block"]

_NAME_RE = re.compile(r"[a-z][a-z0-9-]*")
_START_RE = re.compile(r"<!-- generated:(?P<name>[a-z][a-z0-9-]*)(?P<tail>\s.*)?-->")
_END_RE = re.compile(r"<!-- /generated:(?P<name>[a-z][a-z0-9-]*) -->")
_RUN_HINT = "run python -m sandbox.docgen"


@dataclass(frozen=True)
class Generator:
    """One generated block: the Markdown file, the block name and the body renderer."""

    path: str  # repo-root-relative POSIX path of the Markdown file
    name: str  # block name, matched against [a-z][a-z0-9-]*
    render: Callable[[], str]  # returns the block body without markers

    def __post_init__(self) -> None:
        if not _NAME_RE.fullmatch(self.name):
            raise ValueError(f"invalid generated block name {self.name!r}: expected [a-z][a-z0-9-]*")


@dataclass(frozen=True)
class Drift:
    """One reason a generated block in a file is not current."""

    path: str
    name: str
    reason: Reason

    def __str__(self) -> str:
        return f"{self.path}: {self.name}: {self.reason} ({_RUN_HINT})"


class _BlockError(ValueError):
    """A structural problem with one block; check and apply turn it into a Drift."""

    def __init__(self, reason: BlockReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _marker_name(pattern: re.Pattern[str], line: str) -> str | None:
    match = pattern.fullmatch(line.strip())
    return match.group("name") if match else None


def _locate(lines: list[str], name: str) -> tuple[int, int]:
    """Return the indexes of the start and end marker lines for one block."""
    starts = [i for i, line in enumerate(lines) if _marker_name(_START_RE, line) == name]
    ends = [i for i, line in enumerate(lines) if _marker_name(_END_RE, line) == name]
    if not starts and not ends:
        raise _BlockError("missing-block", f"no generated block {name!r}")
    if len(starts) > 1 or len(ends) > 1:
        raise _BlockError("duplicate-block", f"generated block {name!r} appears more than once")
    if not starts or not ends or ends[0] < starts[0]:
        raise _BlockError("unterminated-block", f"generated block {name!r} has no matching end marker")
    return starts[0], ends[0]


def render_block_text(text: str, name: str, body: str) -> str:
    """Return ``text`` with the block ``name`` rewritten to hold ``body``.

    Raises ValueError when the block is missing, duplicated or unterminated.
    """
    lines = text.splitlines(keepends=True)
    start, end = _locate(lines, name)
    inner = body.strip("\n")
    inner_text = inner + "\n" if inner else ""
    start_line = f"<!-- generated:{name} - edit the registry, then run python -m sandbox.docgen -->\n"
    end_line = f"<!-- /generated:{name} -->\n"
    return "".join(lines[:start]) + start_line + inner_text + end_line + "".join(lines[end + 1 :])


def _resolve(generators: Sequence[Generator] | None) -> Sequence[Generator]:
    if generators is None:
        from ._generators import GENERATORS

        return GENERATORS
    return generators


def _plan(root: Path, generators: Sequence[Generator]) -> tuple[list[Drift], dict[str, str]]:
    """Compute drifts and the new text of every file that would change. Never writes."""
    groups: dict[str, list[Generator]] = {}
    for generator in generators:
        groups.setdefault(generator.path, []).append(generator)

    drifts: list[Drift] = []
    new_texts: dict[str, str] = {}
    for path, group in groups.items():
        file_path = root / path
        if not file_path.is_file():
            drifts.extend(Drift(path, g.name, "missing-file") for g in group)
            continue
        with file_path.open(encoding="utf-8", newline="") as handle:
            original = handle.read()
        working = original
        for generator in group:
            try:
                updated = render_block_text(working, generator.name, generator.render())
            except _BlockError as exc:
                drifts.append(Drift(path, generator.name, exc.reason))
                continue
            if updated != working:
                drifts.append(Drift(path, generator.name, "stale"))
                working = updated
        if working != original:
            new_texts[path] = working
    return drifts, new_texts


def check_blocks(root: Path, generators: Sequence[Generator] | None = None) -> list[Drift]:
    """Report every generated block that is missing, broken or stale. Never writes."""
    drifts, _ = _plan(root, _resolve(generators))
    return drifts


def apply_blocks(root: Path, generators: Sequence[Generator] | None = None) -> list[Path]:
    """Rewrite stale generated blocks and return the changed paths, sorted.

    Raises ValueError, writing nothing, when any block is missing, duplicated or unterminated.
    """
    drifts, new_texts = _plan(root, _resolve(generators))
    blocking = [drift for drift in drifts if drift.reason != "stale"]
    if blocking:
        details = "\n".join(str(drift) for drift in blocking)
        raise ValueError(f"cannot rewrite generated blocks; fix these first:\n{details}")
    for path in sorted(new_texts):
        with (root / path).open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(new_texts[path])
    return [Path(path) for path in sorted(new_texts)]
