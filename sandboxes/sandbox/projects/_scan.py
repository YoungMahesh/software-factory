"""Reads which npm libraries a checkout declares in a package.json and imports from non-test source."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path, PurePosixPath

SOURCE_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
DEPENDENCY_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
MAX_SOURCE_BYTES = 1_000_000

# Directories that hold dependencies, build output or tests; nothing in them is project source.
IGNORED_DIRS = frozenset({
    ".git", "node_modules", ".next", ".turbo", ".expo", "dist", "build", "out", "coverage",
    "__tests__", "__mocks__", "__fixtures__", "test", "tests", "e2e", "cypress", "fixtures",
})
_TEST_FILE = re.compile(r"\.(?:test|spec|e2e|cy)\.[^.]+$|^(?:vitest|jest|playwright|cypress)[.\w-]*\.[^.]+$")

_STRING_OR_COMMENT = re.compile(
    r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|(/\*.*?\*/|//[^\n]*)""", re.DOTALL
)
_IMPORT_PATTERNS = (
    re.compile(r"""\b(?:import|export)\b[^;"'`]*?\bfrom\s*["']([^"'\n]+)["']"""),
    re.compile(r"""\bimport\s*["']([^"'\n]+)["']"""),
    re.compile(r"""\b(?:require|import)\s*\(\s*["']([^"'\n]+)["']\s*\)"""),
)
_SCOPED = re.compile(r"^(@[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")
_BARE = re.compile(r"^([A-Za-z0-9_.-]+)")


def is_source_file(name: str) -> bool:
    return name.endswith(SOURCE_SUFFIXES) and not name.endswith(".d.ts") and not _TEST_FILE.search(name)


def package_name(specifier: str) -> str | None:
    """`@scope/pkg/sub` -> `@scope/pkg`, `pkg/sub` -> `pkg`; relative paths and builtins -> None."""
    if specifier.startswith((".", "/", "#", "node:", "~")):
        return None
    match = _SCOPED.match(specifier) if specifier.startswith("@") else _BARE.match(specifier)
    return match.group(1) if match else None


def imported_packages(source: str) -> set[str]:
    """Package names imported or required by source text, ignoring comments."""
    code = _STRING_OR_COMMENT.sub(lambda match: match.group(1) or " ", source)
    names: set[str] = set()
    for pattern in _IMPORT_PATTERNS:
        for specifier in pattern.findall(code):
            name = package_name(specifier)
            if name:
                names.add(name)
    return names


def declared_packages(manifest_text: str) -> set[str]:
    try:
        data = json.loads(manifest_text)
    except json.JSONDecodeError:
        return set()
    if not isinstance(data, dict):
        return set()
    names: set[str] = set()
    for section in DEPENDENCY_SECTIONS:
        block = data.get(section)
        if isinstance(block, dict):
            names.update(str(key) for key in block)
    return names


def scan_checkout(root: Path) -> dict[str, list[str]]:
    """Libraries declared in a package.json (the file's own or an ancestor's) and imported by non-test source.

    Returns each library with the sorted repository-relative paths of the source files importing it.
    Dependencies that are declared but never imported, and imports with no declaration, are not returned.
    """
    declared: dict[str, set[str]] = {}
    sources: list[tuple[str, Path]] = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in IGNORED_DIRS)
        directory = PurePosixPath(Path(current).relative_to(root).as_posix())
        for name in files:
            path = Path(current) / name
            if path.is_symlink():
                continue
            if name == "package.json":
                declared[directory.as_posix()] = declared_packages(path.read_text(encoding="utf-8", errors="replace"))
            elif is_source_file(name) and path.stat().st_size <= MAX_SOURCE_BYTES:
                sources.append(((directory / name).as_posix(), path))

    def visible(directory: PurePosixPath) -> set[str]:
        names: set[str] = set()
        for candidate in (directory, *directory.parents):
            names |= declared.get(candidate.as_posix(), set())
        return names

    used: dict[str, set[str]] = {}
    for relative, path in sorted(sources):
        available = visible(PurePosixPath(relative).parent)
        if not available:
            continue
        for library in imported_packages(path.read_text(encoding="utf-8", errors="replace")) & available:
            used.setdefault(library, set()).add(relative)
    return {library: sorted(paths) for library, paths in sorted(used.items())}
