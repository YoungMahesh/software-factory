"""Conservative Markdown cleanup for model-generated template filler, before review."""

import re

_UNKNOWN = re.compile(r"(?:unknown|not (?:provided|specified|available|confirmed)|n/a|tbd)[.!]?", re.I)
_FIELD = re.compile(r"^ {0,3}(?P<bullet>(?:[-*+]|\d+[.)])\s+)?(?P<label>\*\*[^*]+\*\*:?|[^:\n]+:)\s*(?P<value>.*?)\s*$")
_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+\S")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def clean_improved_body(body: str, template: str) -> str:
    """Drop placeholder-only fields/sections while preserving prose and literal code.

    This only runs on an Improve result. Operator edits and publication are never
    rewritten. Exact placeholder values qualify; a sentence mentioning unknowns does not.
    """
    lines = body.splitlines()
    template_fields = {match["label"].strip(" *:").casefold() for line in template.splitlines()
                       if (match := _FIELD.match(line))}
    removed, headings, literal = set(), [], set()
    fence = None
    for index, line in enumerate(lines):
        marker = _FENCE.match(line)
        if fence:
            literal.add(index)
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            literal.add(index)
            continue
        if line.startswith(("    ", "\t")):
            literal.add(index)
            continue
        if line.lstrip().startswith(">"):
            continue
        heading = _HEADING.match(line)
        if heading:
            headings.append((index, len(heading[1])))
            continue
        field = _FIELD.match(line)
        if field and not (field["bullet"] or field["label"].startswith("**")
                          or field["label"].strip(" *:").casefold() in template_fields):
            continue
        value = field["value"] if field else line
        if _UNKNOWN.fullmatch(value.strip(" *_`")):
            removed.add(index)

    # Children are considered first, so an empty parent disappears with its empty children.
    for position in range(len(headings) - 1, -1, -1):
        start, level = headings[position]
        end = next((i for i, depth in headings[position + 1:] if depth <= level), len(lines))
        if not any(i not in removed and lines[i].strip() for i in range(start + 1, end)):
            removed.update(range(start, end))

    result = []
    for index, line in enumerate(lines):
        if index not in removed:
            if not line.strip() and result and not result[-1].strip() and index not in literal:
                continue
            result.append(line)
    return "\n".join(result).strip()
