"""Text rules of the leak guard (ADR 0142 decision 5): the named thresholds, normalization, tokens and name variants.

Everything here is pure. The thresholds are starting values (ADR 0142 says to revisit them after the pilot); change
them here and nowhere else.
"""

from __future__ import annotations

import re
import unicodedata

# A normalized line (whitespace collapsed) at least this long, found in a project file, is copied text.
MIN_LINE_CHARS = 40
# So is a run of this many consecutive tokens (words, identifiers and numbers, case-insensitive, punctuation ignored).
MIN_TOKEN_RUN = 8
# A matched line is never shown with more than this many of its characters.
PREVIEW_CHARS = 8
# Vocabulary candidates: words of at least this many characters (shorter ones are never project-specific).
MIN_VOCAB_CHARS = 4
# A vocabulary warning shows at most this many characters of a word.
MAX_VOCAB_WORD_CHARS = 32
# At most this many findings of one rule are listed; the rest are counted.
MAX_LISTED = 8

_WHITESPACE = re.compile(r"\s+")
_TOKEN = re.compile(r"\w+")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NAME_PARTS = re.compile(r"[^A-Za-z0-9]+")
_SEPARATOR = r"[\s._-]{0,3}"


def normalize(text: str) -> str:
    """Whitespace collapsed to single spaces and trimmed. Case is kept (a line is compared as written)."""
    return _WHITESPACE.sub(" ", text).strip()


def canonical(text: str) -> str:
    """The text as the guard reads it: NFKC-folded, with zero-width and other invisible format characters removed,
    so a name or a secret cannot slip through spelled with look-alike or hidden characters. Line breaks are kept,
    so line numbers still match the text that is filed."""
    folded = unicodedata.normalize("NFKC", text)
    return "".join(char for char in folded if unicodedata.category(char) != "Cf" or char in "\n")


def token_spans(text: str) -> list[tuple[str, int]]:
    """Every token of the text, lowercased, with the offset it starts at."""
    return [(match.group().lower(), match.start()) for match in _TOKEN.finditer(text)]


def preview(text: str) -> str:
    """At most PREVIEW_CHARS characters of a matched text, so an output never carries a whole line."""
    flat = normalize(text)
    return flat[:PREVIEW_CHARS] + ("..." if len(flat) > PREVIEW_CHARS else "")


def name_pattern(name: str) -> re.Pattern[str] | None:
    """A case-insensitive pattern for a name and its hyphen, underscore, space, dot, camel and Pascal spellings.

    `my-app` matches `my-app`, `my_app`, `my app`, `my.app`, `myApp`, `MyApp` and `MYAPP`, anywhere in a text (also
    inside a longer word, which is the safe direction). None for a name with no letters or digits.
    """
    parts = [part for part in _NAME_PARTS.split(_CAMEL_BOUNDARY.sub(" ", name)) if part]
    if not parts:
        return None
    return re.compile(_SEPARATOR.join(re.escape(part) for part in parts), re.IGNORECASE)
