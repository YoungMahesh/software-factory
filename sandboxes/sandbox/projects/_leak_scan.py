"""Finds copied text: draft text that also appears in a repository's files (ADR 0142 decision 5).

The draft is small and the repositories are large, so the draft is indexed and the files are streamed past it. Two
rules: a normalized line of MIN_LINE_CHARS or more, and a run of MIN_TOKEN_RUN consecutive tokens. Text that also
appears in the factory's own public repository is not copied project text, so each project match is checked against
the factory's files afterwards. Nothing here keeps or prints more of a file than a path and a line number.
"""

from __future__ import annotations

import bisect
import io
import tarfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from sandbox.projects._checkout import MAX_EXTRACTED_BYTES, MAX_EXTRACTED_FILES
from sandbox.projects._github import ProjectGitHubError
from sandbox.projects._leak_text import (
    MIN_LINE_CHARS,
    MIN_TOKEN_RUN,
    MIN_VOCAB_CHARS,
    normalize,
    token_spans,
)

_BINARY_SNIFF_BYTES = 8192


@dataclass
class ScanStats:
    files: int = 0
    binary_skipped: int = 0


def iter_text_files(archive: bytes, stats: ScanStats | None = None) -> Iterator[tuple[str, str]]:
    """The path (top-level directory removed) and text of every regular text file of a repository tarball.

    Any file counts (code, comments, docs, config, tests, SQL), whatever its name or directory; only files with a NUL
    byte near the start are skipped as binary. Links, devices and paths that leave the tree are skipped.
    """
    stats = stats if stats is not None else ScanStats()
    total = count = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as bundle:
            for member in bundle:
                parts = PurePosixPath(member.name).parts[1:]
                if not member.isfile() or not parts or ".." in parts or PurePosixPath(member.name).is_absolute():
                    continue
                total += member.size
                count += 1
                if total > MAX_EXTRACTED_BYTES or count > MAX_EXTRACTED_FILES:
                    raise ProjectGitHubError("The repository archive is too large to scan.")
                stream = bundle.extractfile(member)
                data = stream.read() if stream is not None else b""
                if b"\0" in data[:_BINARY_SNIFF_BYTES]:
                    stats.binary_skipped += 1
                    continue
                stats.files += 1
                yield "/".join(parts), data.decode("utf-8", errors="replace")
    except (tarfile.TarError, OSError) as exc:
        raise ProjectGitHubError(f"Repository archive is unreadable: {exc}") from exc


@dataclass(frozen=True)
class Draft:
    """The text under check, indexed for the scan."""

    text: str
    flat: str
    long_lines: frozenset[str]
    grams: dict[tuple[str, ...], int]      # a run of MIN_TOKEN_RUN tokens -> the draft line it first appears on
    first_tokens: frozenset[str]
    vocabulary: frozenset[str]

    @classmethod
    def of(cls, text: str) -> Draft:
        line_starts = [0]
        for number, char in enumerate(text):
            if char == "\n":
                line_starts.append(number + 1)
        spans = token_spans(text)
        words = [word for word, _ in spans]
        grams: dict[tuple[str, ...], int] = {}
        for index in range(len(words) - MIN_TOKEN_RUN + 1):
            gram = tuple(words[index:index + MIN_TOKEN_RUN])
            grams.setdefault(gram, bisect.bisect_right(line_starts, spans[index][1]))
        long_lines = frozenset(n for n in (normalize(line) for line in text.split("\n")) if len(n) >= MIN_LINE_CHARS)
        vocabulary = frozenset(w for w in words if len(w) >= MIN_VOCAB_CHARS and not w.isdigit())
        return cls(text, normalize(text), long_lines, grams, frozenset(g[0] for g in grams), vocabulary)

    def line_of(self, needle: str) -> int:
        """The first draft line that holds a normalized needle (1 when it only spans lines)."""
        for number, line in enumerate(self.text.split("\n"), 1):
            if needle in normalize(line):
                return number
        return 1


@dataclass(frozen=True)
class Hit:
    """One place a file repeats the draft. `needle` is the shared line, or the shared run of tokens."""

    kind: str                      # "line" | "run"
    path: str
    line: int
    draft_line: int
    needle: str | tuple[str, ...]
    index: int = 0                 # token index of a run, so neighbouring runs can be joined


@dataclass
class ProjectScan:
    hits: list[Hit] = field(default_factory=list)
    vocabulary: set[str] = field(default_factory=set)   # draft words the project's files use


def scan_project(draft: Draft, files: Iterable[tuple[str, str]]) -> ProjectScan:
    result = ProjectScan()
    for path, text in files:
        spans = token_spans(text)
        words = [word for word, _ in spans]
        result.vocabulary |= draft.vocabulary.intersection(words)
        result.hits.extend(_line_hits(draft, path, text))
        result.hits.extend(_run_hits(draft, path, text, spans, words))
    return result


def _line_hits(draft: Draft, path: str, text: str) -> Iterator[Hit]:
    if not draft.flat:
        return
    for number, raw in enumerate(text.split("\n"), 1):
        if len(raw.strip()) < MIN_LINE_CHARS:
            continue
        line = normalize(raw)
        if len(line) < MIN_LINE_CHARS:
            continue
        if line in draft.flat:
            yield Hit("line", path, number, draft.line_of(line), line)
            continue
        for long_line in draft.long_lines:
            if long_line in line:
                yield Hit("line", path, number, draft.line_of(long_line), long_line)
                break


def _run_hits(draft: Draft, path: str, text: str, spans: list[tuple[str, int]], words: list[str]) -> Iterator[Hit]:
    if not draft.grams:
        return
    newlines: list[int] | None = None
    for index in range(len(words) - MIN_TOKEN_RUN + 1):
        if words[index] not in draft.first_tokens:
            continue
        gram = tuple(words[index:index + MIN_TOKEN_RUN])
        draft_line = draft.grams.get(gram)
        if draft_line is None:
            continue
        if newlines is None:
            newlines = [at for at, char in enumerate(text) if char == "\n"]
        yield Hit("run", path, bisect.bisect_left(newlines, spans[index][1]) + 1, draft_line, gram, index)


@dataclass
class FactoryScan:
    lines: set[str] = field(default_factory=set)
    grams: set[tuple[str, ...]] = field(default_factory=set)
    vocabulary: set[str] = field(default_factory=set)


def scan_factory(draft: Draft, hits: Iterable[Hit], files: Iterable[tuple[str, str]]) -> FactoryScan:
    """Which of the project's matches, and which draft words, also appear in the factory's own files."""
    line_needles = {h.needle for h in hits if h.kind == "line"}
    gram_needles = {h.needle for h in hits if h.kind == "run"}
    shortest = min((len(n) for n in line_needles if isinstance(n, str)), default=0)
    found = FactoryScan()
    for _, text in files:
        words = [word for word, _ in token_spans(text)]
        found.vocabulary |= draft.vocabulary.intersection(words)
        if gram_needles:
            for index in range(len(words) - MIN_TOKEN_RUN + 1):
                gram = tuple(words[index:index + MIN_TOKEN_RUN])
                if gram in gram_needles:
                    found.grams.add(gram)
        if line_needles:
            for raw in text.split("\n"):
                if len(raw.strip()) >= shortest:
                    line = normalize(raw)
                    found.lines.update(n for n in line_needles if isinstance(n, str) and n in line)
    return found


def not_shared(hits: Iterable[Hit], factory: FactoryScan) -> list[Hit]:
    """The matches whose text the factory's own files do not also contain."""
    return [h for h in hits if h.needle not in (factory.lines if h.kind == "line" else factory.grams)]


def join_runs(hits: Iterable[Hit]) -> list[tuple[Hit, int]]:
    """Neighbouring run matches in one file, joined: the first hit and the number of tokens the run covers."""
    joined: list[tuple[Hit, int]] = []
    previous: Hit | None = None
    for hit in sorted((h for h in hits if h.kind == "run"), key=lambda h: (h.path, h.index)):
        if previous and hit.path == previous.path and hit.index == previous.index + 1:
            first, length = joined[-1]
            joined[-1] = (first, length + 1)
        else:
            joined.append((hit, MIN_TOKEN_RUN))
        previous = hit
    return joined

