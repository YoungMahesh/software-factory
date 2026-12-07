"""Verification prompt, task declaration, and structured result parsing."""

from __future__ import annotations

import json
from typing import Any

from sandbox.automations._models import Task, ToolRequirement

from ._models import (
    OperatorQuestion,
    VerificationEvidence,
    VerificationQuestion,
    VerificationResult,
    VerificationRound,
    VerificationSession,
)

REQUIRED_TOOLS = (
    ("pnpm", ["pnpm", "--version"], None),
    ("npm", ["npm", "--version"], None),
    ("uv", ["uv", "--version"], None),
    ("repo-bootstrap", ["repo-bootstrap", "--version"], "repo-bootstrap"),
)


def verification_task(session: VerificationSession) -> Task:
    issue = session.issue_version
    payload = json.dumps(
        {
            "repo": session.repo,
            "number": session.number,
            "title": issue.title,
            "body": issue.body,
            "labels": issue.labels,
            "updated_at": issue.updated_at,
            "fingerprint": issue.fingerprint,
        },
        ensure_ascii=False,
        indent=2,
    )
    return Task(
        id="issue-verification",
        revision=1,
        name=f"Verify {session.repo}#{session.number}",
        repo=session.repo,
        branch=None,
        prompt="",
        files={"issue.json": payload},
        required_tools=[
            ToolRequirement(name=name, command=command, expected=expected)
            for name, command, expected in REQUIRED_TOOLS
        ],
        models=[session.model],
    )


CONTRACT = (
    "End with exactly one JSON object using this shape:\n"
    '{"recommendation":"valid|close|update","summary":"...",'
    '"evidence":[{"file":"path","lines":"10-20","code":"optional excerpt","note":"why"}],'
    '"proposed_title":"optional","proposed_body":"optional","close_comment":"optional",'
    '"questions":[{"text":"...","recommended_answer":"..."}]}\n'
    "Include at least one concrete file/code reference. Questions are optional and "
    "only when an operator decision changes the assessment."
)


def build_prompt(session: VerificationSession) -> str:
    return (
        "You are verifying a GitHub Issue against the latest remote main commit already "
        "checked out at /workspace. The recorded Issue is in /state/task-inputs/issue.json.\n\n"
        f"Repository: {session.repo}\n"
        f"Issue: #{session.number} {session.issue_version.title}\n"
        f"Main commit: {session.baseline.commit if session.baseline else 'unknown'}\n\n"
        "Inspect the code and tests. Decide whether the Issue is still valid, should close, "
        "or needs updating. Every finding must reference real code with file paths or excerpts. "
        "Do not modify files, do not run git push, do not create a pull request, and do not "
        "edit GitHub. This is analysis only.\n\n" + CONTRACT
    )


def build_answers_prompt(
    session: VerificationSession, answered: VerificationRound
) -> str:
    lines = [
        "This is a continuation of the same Issue verification session. The same "
        f"main commit ({session.baseline.commit if session.baseline else 'unknown'}) is "
        "already checked out at /workspace. Do not re-clone, reset, checkout another "
        "baseline, or repeat the initial assessment.",
        "",
        f"Repository: {session.repo}",
        f"Issue: #{session.number} {session.issue_version.title}",
        f"The operator answered every question in round {answered.index}:",
    ]
    for question in answered.questions:
        answer = question.answer
        mode = "Yes" if answer and answer.mode == "yes" else "Custom Answer"
        lines.append(f"- Question: {question.text}")
        lines.append(f"  Recommended answer: {question.recommended_answer}")
        lines.append(f"  Operator answer ({mode}): {answer.text if answer else ''}")
    lines.extend(
        [
            "",
            "Reassess the Issue using these answers. Keep the evidence current and only "
            "ask another round when a real decision remains.",
            "",
            CONTRACT,
        ]
    )
    return "\n".join(lines)


def build_operator_prompt(
    session: VerificationSession, question: OperatorQuestion
) -> str:
    return (
        "This is the same Issue verification session and main commit, still checked "
        "out at /workspace. Do not re-clone, reset, or repeat the initial assessment.\n\n"
        f"Repository: {session.repo}\n"
        f"Issue: #{session.number} {session.issue_version.title}\n"
        f"The operator asks or challenges: {question.text}\n\n"
        "Reply to the operator in the summary and reassess with current evidence. If a "
        "real decision remains, ask a new question round.\n\n" + CONTRACT
    )


def parse_result(
    projection: dict[str, Any], run_id: str, round_index: int = 1
) -> VerificationResult:
    decoder = json.JSONDecoder()
    found: dict[str, Any] | None = None
    for item in projection.get("turnItems", []):
        if item.get("runId") != run_id or item.get("type") != "assistant_message":
            continue
        text = item.get("text")
        if not isinstance(text, str):
            continue
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except ValueError:
                continue
            if (
                isinstance(value, dict)
                and value.get("recommendation") in {"valid", "close", "update"}
                and isinstance(value.get("summary"), str)
            ):
                found = value
    if found is None:
        raise ValueError("Verification response did not contain a valid recommendation")
    return normalize_result(found, round_index=round_index)


def normalize_result(value: dict[str, Any], round_index: int = 1) -> VerificationResult:
    recommendation = value.get("recommendation")
    summary = value.get("summary")
    if recommendation not in {"valid", "close", "update"}:
        raise ValueError("Verification recommendation must be valid, close, or update")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("Verification summary must be nonempty text")
    raw_evidence = value.get("evidence")
    if not isinstance(raw_evidence, list) or not raw_evidence:
        raise ValueError("Verification must include at least one code reference")
    evidence: list[VerificationEvidence] = []
    for row in raw_evidence[:50]:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("file"), str)
            or not row["file"].strip()
        ):
            raise ValueError("Each verification evidence row needs a file reference")
        evidence.append(
            VerificationEvidence(
                file=row["file"].strip()[:500],
                lines=_optional_text(row.get("lines"), 200),
                code=_optional_text(row.get("code"), 4000),
                note=_optional_text(row.get("note"), 2000),
            )
        )
    questions: list[VerificationQuestion] = []
    raw_questions = value.get("questions") or []
    if not isinstance(raw_questions, list):
        raise ValueError("Verification questions must be a list")
    for index, row in enumerate(raw_questions[:20], start=1):
        if not isinstance(row, dict):
            raise ValueError("Each verification question must be an object")
        text, recommended = row.get("text"), row.get("recommended_answer")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Each verification question needs text")
        if not isinstance(recommended, str) or not recommended.strip():
            raise ValueError("Each verification question needs a recommended answer")
        questions.append(
            VerificationQuestion(
                id=f"r{round_index}-{index}",
                round=round_index,
                text=text.strip()[:4000],
                recommended_answer=recommended.strip()[:4000],
            )
        )
    return VerificationResult(
        recommendation=recommendation,
        summary=summary.strip()[:4000],
        evidence=evidence,
        proposed_title=_optional_text(value.get("proposed_title"), 500),
        proposed_body=_optional_text(value.get("proposed_body"), 20000),
        close_comment=_optional_text(value.get("close_comment"), 4000),
        questions=questions,
    )


def _optional_text(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Verification text fields must be strings")
    return value.strip()[:limit] or None
