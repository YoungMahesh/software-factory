"""The leak guard (ADR 0142 decision 5): checks the exact text of a public proposal before anything is filed.

Hard refusals: the project's name (and its organization's, when that is project-specific), text copied from the
project's default branch, and any secret value. A warning, never a refusal: vocabulary the project uses and the
factory's public repository does not. A finding names the rule and where it is; it never carries a secret value, and
never more than PREVIEW_CHARS characters of a matched line.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from sandbox.projects._leak_scan import (
    Draft,
    ScanStats,
    iter_text_files,
    join_runs,
    not_shared,
    scan_factory,
    scan_project,
)
from sandbox.projects._leak_secrets import SecretValues
from sandbox.projects._leak_text import (
    MAX_LISTED,
    MAX_VOCAB_WORD_CHARS,
    MIN_LINE_CHARS,
    MIN_TOKEN_RUN,
    canonical,
    fold_confusables,
    name_pattern,
    preview,
    secret_pattern,
    unescape_markdown,
    visible,
)
from sandbox.projects._proposal_issue import IssueText

NAME, ORG, COPIED_LINE, COPIED_RUN = "project-name", "organization-name", "copied-line", "copied-run"
SECRET, UNREADABLE, VOCABULARY = "secret-value", "env-unreadable", "project-vocabulary"


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


@dataclass(frozen=True)
class GuardSources:
    """Where the guard reads from; production fetches them, tests pass fakes."""

    project: Callable[[], tuple[str, bytes]]   # the default-branch commit and its tarball
    factory: Callable[[], bytes]               # the tarball of the factory's own public repository
    secrets: Callable[[], SecretValues]


@dataclass
class GuardResult:
    refusals: list[Finding] = field(default_factory=list)
    warnings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.refusals


def organization_is_project_specific(org: str, factory_repository: str) -> bool:
    """The placeholder rule: the project's organization is project-specific unless it owns the factory repository."""
    return org.lower() != factory_repository.split("/", 1)[0].lower()


def _where(issue: IssueText, number: int) -> str:
    return f"line {number} ({issue.field_of(number)})"


def _name_findings(issue: IssueText, text: str, rule: str, label: str, name: str) -> list[Finding]:
    """Every place the name occurs in the whole text, so a name broken across a line break, markup or a look-alike
    spelling is found too."""
    pattern = name_pattern(fold_confusables(canonical(name)))
    if pattern is None:
        return []
    out: list[Finding] = []
    seen: set[int] = set()
    # The first view removes tags (a name split by <wbr> becomes contiguous). The second keeps them, so a name written
    # inside tag-like angle brackets (where the text between < and > looks like a tag) is still found.
    for haystack in (fold_confusables(visible(text)), fold_confusables(unescape_markdown(text))):
        for match in pattern.finditer(haystack):
            line = haystack.count(chr(10), 0, match.start()) + 1
            if line in seen:
                continue
            seen.add(line)
            out.append(Finding(rule, f"{_where(issue, line)} contains {label} or a spelling of it. "
                                     "Describe the practice generically."))
    return out


def _secret_findings(issue: IssueText, text: str, secrets: SecretValues) -> list[Finding]:
    out = []
    # Check visible text first (catches escapes and <wbr>/comments), then unescaped/raw text (catches secrets that
    # themselves contain angle brackets or backslashes).
    haystacks = tuple(dict.fromkeys((visible(text), unescape_markdown(text), text)))
    for value, label in secrets.values.items():
        pattern = secret_pattern(value)
        if pattern is None:
            continue
        matched = next(((candidate, match) for candidate in haystacks
                        if (match := pattern.search(candidate)) is not None), None)
        if matched is None:
            continue
        candidate, match = matched
        line = candidate.count(chr(10), 0, match.start()) + 1
        out.append(Finding(SECRET, f"{_where(issue, line)} contains a secret value ({label}). Remove it."))
    for name, reason in secrets.unreadable.items():
        out.append(Finding(UNREADABLE, f"env/<repo>/{name} exists but the secret check cannot read it: {reason}. "
                                       "Run this from your machine or a Factory Host that holds the decryption key."))
    return out


def _shown(text: str, secrets: SecretValues) -> str:
    """A few characters of a matched text; nothing at all when the text holds a secret value."""
    haystack = visible(text, fill=" ")
    haystacks = tuple(dict.fromkeys((haystack, visible(text), unescape_markdown(text), text)))
    if any((pattern := secret_pattern(value, any_space=True)) is not None
           and any(pattern.search(candidate) for candidate in haystacks)
           for value in secrets.values):
        return ""
    return preview(haystack)


def _short(word: str) -> str:
    return word if len(word) <= MAX_VOCAB_WORD_CHARS else word[:MAX_VOCAB_WORD_CHARS] + "..."


def _cap(findings: list[Finding]) -> list[Finding]:
    """At most MAX_LISTED findings of each rule are listed; the rest are counted."""
    out: list[Finding] = []
    for rule in dict.fromkeys(f.rule for f in findings):
        same = [f for f in findings if f.rule == rule]
        out.extend(same[:MAX_LISTED])
        if len(same) > MAX_LISTED:
            out.append(Finding(rule, f"... and {len(same) - MAX_LISTED} more {rule} findings."))
    return out


def check_issue(
    issue: IssueText, *, repo: str, org: str, factory_repository: str, sources: GuardSources,
) -> GuardResult:
    """Run every rule on the text. Raises only when a source cannot be fetched (nothing is then checked or filed)."""
    result = GuardResult()
    text = canonical(issue.text)
    findings = _name_findings(issue, text, NAME, "the project's name", repo)
    if organization_is_project_specific(org, factory_repository):
        findings += _name_findings(issue, text, ORG, "the project's organization name", org)
    secrets = sources.secrets()
    findings += _secret_findings(issue, text, secrets)

    draft = Draft.of(text)
    commit, project_archive = sources.project()
    stats = ScanStats()
    scanned = scan_project(draft, iter_text_files(project_archive, stats))
    factory_stats = ScanStats()
    factory = scan_factory(draft, scanned.hits, iter_text_files(sources.factory(), factory_stats))
    remaining = not_shared(scanned.hits, factory)

    seen: set[tuple[str, int]] = set()
    for hit in (h for h in remaining if h.kind == "line"):
        seen.add((hit.path, hit.line))
        findings.append(Finding(COPIED_LINE, (
            f"{_where(issue, hit.draft_line)} repeats a line of at least {MIN_LINE_CHARS} characters found at "
            f"{hit.path}:{hit.line} (\"{_shown(str(hit.needle), secrets)}\"). Say it in your own words.")))
    for first, length in join_runs(remaining):
        if (first.path, first.line) in seen:
            continue
        findings.append(Finding(COPIED_RUN, (
            f"{_where(issue, first.draft_line)} repeats {length} consecutive words (at least {MIN_TOKEN_RUN}) found "
            f"at {first.path}:{first.line} (\"{_shown(' '.join(first.needle), secrets)}\"). Say it in your own words.")))

    result.refusals = _cap(findings)
    # Warnings quote the draft's own words, so they are only produced for a draft that passed: a refused draft's
    # words may be the very text (a copied line, a secret) that the refusal must not repeat.
    vocabulary = sorted(scanned.vocabulary - factory.vocabulary) if not result.refusals else []
    if vocabulary:
        result.warnings.append(Finding(VOCABULARY, (
            "words the project's files use and the factory's public repository does not (check they are not "
            f"project-specific): {', '.join(_short(word) for word in vocabulary[:MAX_LISTED * 3])}"
            + (f" and {len(vocabulary) - MAX_LISTED * 3} more" if len(vocabulary) > MAX_LISTED * 3 else ""))))
    result.notes = [
        f"Project: {stats.files} text files of the default branch at {commit[:12]} scanned"
        f" ({stats.binary_skipped} binary files skipped).",
        f"Factory repository: {factory_stats.files} text files read for text that is also public.",
        f"Secrets: {len(secrets.values)} values of {secrets.files} environment files checked; none are printed.",
    ]
    return result
