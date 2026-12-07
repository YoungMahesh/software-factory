"""Text rules of the leak guard (ADR 0142 decision 5): the named thresholds, normalization, tokens and name variants.

Everything here is pure. The thresholds were reviewed after the pilot (see `docs/guides/cli.md`); change them here
and nowhere else.
"""

from __future__ import annotations

import itertools
import re
import string
import unicodedata

# A normalized line (whitespace collapsed, spacing around punctuation ignored) at least this long, found in a project
# file, is copied text.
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
_SPACE_AROUND_PUNCT = re.compile(r"\s*([^\w\s]|_)\s*")
_TOKEN = re.compile(r"\w+")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NAME_PARTS = re.compile(r"[^A-Za-z0-9]+")
_SEPARATOR = r"[\s._-]{0,3}"
_MARKDOWN_ESCAPE = re.compile(rf"\\([{re.escape(string.punctuation)}])")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>")
_SECRET_LINE_BREAK = r"(?:[^\S\r\n]*[\r\n]+[^\S\r\n]*)?"
_SECRET_ANY_SPACE = r"\s*"

# Common cross-script look-alikes that NFKC leaves alone. Only the project's name is folded this way; folding copied
# prose could turn unrelated non-Latin text into a false match.
_CONFUSABLES = str.maketrans(
    {
        # Cyrillic
        "А": "A",
        "В": "B",
        "Е": "E",
        "К": "K",
        "М": "M",
        "Н": "H",
        "О": "O",
        "Р": "P",
        "С": "C",
        "Т": "T",
        "У": "Y",
        "Х": "X",
        "І": "I",
        "Ј": "J",
        "Ѕ": "S",
        "Ү": "Y",
        "Ӏ": "I",
        "Ԛ": "Q",
        "Ԝ": "W",
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ѕ": "s",
        "ү": "y",
        "ԁ": "d",
        "һ": "h",
        "ӏ": "l",
        "ԛ": "q",
        "ԝ": "w",
        # Greek
        "Α": "A",
        "Β": "B",
        "Ε": "E",
        "Ζ": "Z",
        "Η": "H",
        "Ι": "I",
        "Κ": "K",
        "Μ": "M",
        "Ν": "N",
        "Ο": "O",
        "Ρ": "P",
        "Τ": "T",
        "Υ": "Y",
        "Χ": "X",
        "α": "a",
        "β": "b",
        "γ": "y",
        "δ": "d",
        "ε": "e",
        "ζ": "z",
        "η": "n",
        "ι": "i",
        "κ": "k",
        "λ": "l",
        "μ": "u",
        "ν": "v",
        "ο": "o",
        "ρ": "p",
        "σ": "s",
        "ς": "s",
        "τ": "t",
        "υ": "u",
        "χ": "x",
        "ω": "w",
        # Latin letters outside the basic alphabet
        "ı": "i",
        "ȷ": "j",
        "ɑ": "a",
        "ɡ": "g",
    }
)


def normalize(text: str) -> str:
    """Whitespace collapsed to single spaces, trimmed, and spaces around punctuation removed, so a line compares the
    same when only its spacing around punctuation changes. Case is kept (a line is compared as written)."""
    flat = _WHITESPACE.sub(" ", text).strip()
    return _SPACE_AROUND_PUNCT.sub(r"\1", flat)


def canonical(text: str) -> str:
    """The text as the guard reads it: NFKC-folded, with zero-width and other invisible format characters removed,
    so a name or a secret cannot slip through spelled with look-alike or hidden characters. Line breaks are kept,
    so line numbers still match the text that is filed."""
    folded = unicodedata.normalize("NFKC", text)
    return "".join(
        char for char in folded if unicodedata.category(char) != "Cf" or char in "\n"
    )


def unescape_markdown(text: str) -> str:
    """Remove markdown's backslash escapes (`my\\_app` becomes `my_app`). Repeats for doubled escapes."""
    while True:
        unescaped = _MARKDOWN_ESCAPE.sub(r"\1", text)
        if unescaped == text:
            return text
        text = unescaped


def _markup_fill(match: re.Match[str], fill: str) -> str:
    """A removed comment or tag, keeping the line breaks it contained so line numbers still match."""
    return "\n" * match.group(0).count("\n") + fill


def without_tags(text: str, *, fill: str = "") -> str:
    """Remove HTML comments and tags, preserving their line breaks. `fill` replaces a tag that has no line break, so
    a name split by `<wbr>` stays contiguous when it is empty or separated when it is a space."""
    text = _HTML_COMMENT.sub(lambda match: _markup_fill(match, fill), text)
    return _HTML_TAG.sub(lambda match: _markup_fill(match, fill), text)


def visible(text: str, *, fill: str = "") -> str:
    """The text as a reader sees it: markdown escapes removed and HTML comments and tags dropped."""
    return without_tags(unescape_markdown(text), fill=fill)


def fold_confusables(text: str) -> str:
    """Fold common look-alike letters from other alphabets to Latin. Length and line breaks are kept."""
    return text.translate(_CONFUSABLES)


def token_spans(text: str) -> list[tuple[str, int]]:
    """Every token of the text, lowercased, with the offset it starts at."""
    return [(match.group().lower(), match.start()) for match in _TOKEN.finditer(text)]


def preview(text: str) -> str:
    """At most PREVIEW_CHARS characters of a matched text, so an output never carries a whole line."""
    flat = normalize(text)
    return flat[:PREVIEW_CHARS] + ("..." if len(flat) > PREVIEW_CHARS else "")


def secret_pattern(value: str, *, any_space: bool = False) -> re.Pattern[str] | None:
    """A case-insensitive pattern for a secret value, allowing whitespace between its characters.

    By default only a line break (and the indentation around it) may split a non-space run; whitespace inside the value
    matches any whitespace run. `any_space` allows spaces anywhere, for an already normalized match preview. None for an
    empty value.
    """
    clean = canonical(value).strip()
    if not clean:
        return None
    gap = _SECRET_ANY_SPACE if any_space else _SECRET_LINE_BREAK
    space = _SECRET_ANY_SPACE if any_space else r"\s+"
    parts = [
        space if is_space else gap.join(re.escape(char) for char in group)
        for is_space, group in itertools.groupby(clean, str.isspace)
    ]
    return re.compile("".join(parts), re.IGNORECASE)


def name_pattern(name: str) -> re.Pattern[str] | None:
    """A case-insensitive pattern for a name and its hyphen, underscore, space, dot, camel and Pascal spellings.

    `my-app` matches `my-app`, `my_app`, `my app`, `my.app`, `myApp`, `MyApp` and `MYAPP`, anywhere in a text (also
    inside a longer word, which is the safe direction). None for a name with no letters or digits.
    """
    parts = [part for part in _NAME_PARTS.split(_CAMEL_BOUNDARY.sub(" ", name)) if part]
    if not parts:
        return None
    return re.compile(_SEPARATOR.join(re.escape(part) for part in parts), re.IGNORECASE)
