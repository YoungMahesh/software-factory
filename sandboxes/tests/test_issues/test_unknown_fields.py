"""Improve removes template filler before saving the editable, reviewed body."""

from pathlib import Path

import pytest

from sandbox.issues._templates import render_template


@pytest.mark.parametrize("template", [
    Path(".github/ISSUE_TEMPLATE/bug_report.md").read_text(),
    "name: Bug\nbody:\n  - type: textarea\n    attributes:\n      label: Describe the Bug\n"
    "  - type: input\n    attributes:\n      label: OS\n"
    "  - type: input\n    attributes:\n      label: Python Version\n",
])
@pytest.mark.parametrize("acknowledged", [False, True])
def test_improve_omits_unknown_template_fields_and_empty_sections(setup, template, acknowledged):
    store, backend, github, refine, _ = setup
    name = "bug.yml" if template.startswith("name:") else "bug.md"
    _, instructions = render_template(name, template)
    github.templates.return_value["bug"] = (name, instructions)
    refine.return_value = ({"kind": "bug", "title": "Login fails", "questions": ["What error appears?"],
                            "body": "## Describe the Bug\nLogin fails.\n\n## Environment & Logs\n"
                            "- **OS**: Unknown\n- **Python Version**: Unknown\n"
                            "- **Modal SDK Version**: Unknown\n- **CLI Output / Stack Trace**: Unknown\n"
                            "\n## OS\nUnknown\n\n## Python Version\nNot provided\n"}, "model")
    draft = backend.create({"repo": "owner/app", "raw_text": "Login fails", "acknowledge_unknowns": acknowledged})
    for _ in range(2):
        draft = backend.improve(draft.id, draft.version)
        assert draft.body == "## Describe the Bug\nLogin fails."
        assert store.get_issue_draft(draft.id).body == draft.body
        assert draft.questions == ["What error appears?"]


def test_improve_preserves_known_values_prose_and_code(setup):
    _, backend, _, refine, _ = setup
    body = ("## Bug\nAn unknown error occurs.\nError: Unknown\n> **Error**: Unknown\n\n## Environment & Logs\n"
            "- **OS**: Ubuntu 24.04\n- **Python Version**: Unknown\n"
            "\n### Logs\n```text\n## Internal heading\n- **OS**: Unknown\nUnknown\n```\n"
            "\n## Additional Context\nUnknown command is the literal error.\n")
    refine.return_value = ({"kind": "bug", "title": "Login fails", "body": body, "questions": []}, "model")
    draft = backend.create({"repo": "owner/app", "raw_text": "Login fails"})
    assert backend.improve(draft.id, draft.version).body == body.replace("- **Python Version**: Unknown\n", "").rstrip()


def test_empty_improvement_preserves_saved_draft(setup):
    store, backend, _, refine, _ = setup
    draft = backend.create({"repo": "owner/app", "raw_text": "Original"})
    refine.return_value = ({"kind": "bug", "title": "Bug", "body": "## Environment\nUnknown", "questions": []}, "model")
    with pytest.raises(ValueError, match="invalid issue draft"):
        backend.improve(draft.id, draft.version)
    assert store.get_issue_draft(draft.id) == draft


def test_operator_edits_are_published_without_cleaning_again(setup):
    _, backend, github, refine, _ = setup
    refine.return_value = ({"kind": "bug", "title": "Login fails", "body": "## Bug\nLogin fails.", "questions": []}, "model")
    draft = backend.create({"repo": "owner/app", "raw_text": "Login fails"})
    draft = backend.improve(draft.id, draft.version)
    fields = {name: getattr(draft, name) for name in ("repo", "kind", "raw_text", "title", "body", "answers", "acknowledge_unknowns")}
    fields["body"] = "## Bug\nLogin fails.\n\n## OS\nUnknown"
    draft = backend.save(draft.id, draft.version, fields)
    backend.publish(draft.id, draft.version)
    assert github.create.call_args.args[0].body == fields["body"]
