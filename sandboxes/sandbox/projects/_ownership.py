"""Tells whether an existing project file is the factory's or the project's own (ADR 0144 decision 4).

`projects sync` replaces an existing file that differs from the payload only when the file is the factory's older copy.
Two signals say so, and no marker file is added to the project (VISION principle 4):

* the file starts with the "Factory-owned" header, a leading comment block that contains the words `Factory-owned`;
* the file is, byte for byte, a version the factory released without a header (`LEGACY_DIGESTS`).

Anything else that differs is the project's own file.
"""

from __future__ import annotations

import hashlib

HEADER_MARKER = "Factory-owned"
_COMMENT_PREFIXES = ("#", "//")
_HEADER_SCAN_BYTES = 4096

# sha256 of payload files that a released package shipped WITHOUT the header, by payload path. Every payload file of
# every released package (tags `app-template/<feature>/v*`) was checked; only these two lacked one. They are the
# `web` 1.0.0 versions, unchanged in every later tag. The test `test_sync_ownership.py` recomputes them from the
# repository's tags. Add a row here only for a released headerless file; new payload files carry the header instead.
LEGACY_DIGESTS: dict[str, frozenset[str]] = {
    ".dockerignore": frozenset({"777dc0e00ab777a535aa58a6202439f95e0562e4bbd77b2f04f86ae10baeba8d"}),
    "pnpm-workspace.yaml": frozenset({"477a6fac1d2e0a8dedf5d2e959fea691e7136e47f90e4028ca64d937cdde9538"}),
}


def has_factory_header(data: bytes) -> bool:
    """True when the file opens with a comment block (`#` or `//` lines) that contains `Factory-owned`."""
    text = data[:_HEADER_SCAN_BYTES].decode("utf-8", errors="replace").removeprefix("﻿")
    for line in text.splitlines():
        if not line.startswith(_COMMENT_PREFIXES):
            return False
        if HEADER_MARKER in line:
            return True
    return False


def is_released_headerless_version(path: str, data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() in LEGACY_DIGESTS.get(path, frozenset())


def is_factory_file(path: str, data: bytes) -> bool:
    """Whether the existing file at payload `path` is the factory's (an older copy), as opposed to the project's own."""
    return has_factory_header(data) or is_released_headerless_version(path, data)
