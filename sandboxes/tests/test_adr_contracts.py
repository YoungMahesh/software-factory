"""Contract tests for the ADR corpus.

The 2026-12-05 audit found duplicate numbers, stale visible ADR numbers whose
link target was correct, index/body status disagreement, and dangling
references. These tests keep the index and the records honest without
rewriting historical decisions.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADR_DIR = ROOT / "docs/adr"
INDEX = ADR_DIR / "index.md"

PREFIX = re.compile(r"^(\d{4})-")
LINKED = re.compile(r"\[ADR (\d{4})\]\((\d{4})-")
ROW = re.compile(
    r"^(?P<head>\| \*\*(?P<num>\d{4})\*\* \| \[[^\]]+\]\((?P<link>[^)]+)\) \| )"
    r"(?P<cell>.*?)(?P<tail> \|)$"
)


def _adr_files() -> list[Path]:
    return sorted(
        path
        for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")
        if path.name != "index.md"
    )


def _rows() -> list[re.Match[str]]:
    return [
        match for line in INDEX.read_text().splitlines() if (match := ROW.match(line))
    ]


def test_adr_numbers_are_unique() -> None:
    numbers = [PREFIX.match(path.name).group(1) for path in _adr_files()]
    duplicates = sorted({number for number in numbers if numbers.count(number) > 1})
    assert not duplicates, f"Duplicate ADR numbers: {duplicates}"


def test_every_adr_is_indexed_once_with_its_number() -> None:
    files = {path.name: PREFIX.match(path.name).group(1) for path in _adr_files()}
    rows = _rows()
    indexed = [row.group("link") for row in rows]
    assert len(indexed) == len(set(indexed)), (
        "An ADR is listed more than once in docs/adr/index.md"
    )
    assert not sorted(set(files) - set(indexed)), (
        f"ADRs missing from docs/adr/index.md: {sorted(set(files) - set(indexed))}"
    )
    assert not sorted(set(indexed) - set(files)), (
        f"Index rows without an ADR file: {sorted(set(indexed) - set(files))}"
    )
    wrong = [
        (row.group("num"), row.group("link"), files[row.group("link")])
        for row in rows
        if row.group("link") in files and row.group("num") != files[row.group("link")]
    ]
    assert not wrong, f"Index row number does not match the ADR filename: {wrong}"


def test_adr_references_name_their_link_target() -> None:
    stale = []
    for path in [*_adr_files(), INDEX]:
        for label, target in LINKED.findall(path.read_text()):
            if label != target:
                stale.append(f"{path.relative_to(ROOT)}: [ADR {label}] -> {target}")
    assert not stale, "Stale ADR numbers in references:\n" + "\n".join(stale)


def test_adr_references_point_at_existing_files() -> None:
    existing = {PREFIX.match(path.name).group(1) for path in _adr_files()}
    dangling = []
    for path in [*_adr_files(), INDEX]:
        for target in re.findall(r"\]\((\d{4})-[^)]*\.md\)", path.read_text()):
            if target not in existing:
                dangling.append(f"{path.relative_to(ROOT)}: ADR {target}")
    assert not dangling, "Dangling ADR links:\n" + "\n".join(dangling)


def _status_category(text: str) -> str:
    lowered = text.lower()
    if "superseded by" in lowered:
        return "superseded"
    if "amended by" in lowered:
        return "amended"
    if "implementation pending" in lowered:
        return "pending"
    if (
        "implementation present" in lowered
        or "implemented" in lowered
        or "delivered" in lowered
    ):
        return "implemented"
    return "accepted"


def test_index_status_agrees_with_the_adr_status_line() -> None:
    mismatches = []
    for row in _rows():
        path = ADR_DIR / row.group("link")
        if not path.exists() or not row.group("cell").strip():
            continue
        status = re.search(r"^\*\*Status\*\*:?\s*(.*)$", path.read_text(), re.MULTILINE)
        if not status:
            continue
        body_category = _status_category(status.group(1))
        index_category = _status_category(row.group("cell"))
        if body_category != index_category:
            mismatches.append(
                f"ADR {row.group('num')}: body={body_category}, index={index_category}"
            )
    assert not mismatches, "ADR status drift:\n" + "\n".join(mismatches)
