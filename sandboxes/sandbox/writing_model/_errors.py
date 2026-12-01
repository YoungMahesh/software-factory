"""User-safe Writing Model failures; messages never contain CLI output or credentials."""


class WritingModelUnavailable(RuntimeError):
    """The selected Writing Model could not complete; callers preserve the user's draft."""

# An unusable Improve reply. A bad edit to the Issue Improvement Prompt is a likely cause (ADR 0124).
INVALID_DRAFT = (
    "The AI returned an invalid issue draft. Your saved draft was preserved. If this keeps happening, "
    "check the Issue Improvement Prompt in Factory Settings."
)
