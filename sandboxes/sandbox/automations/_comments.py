"""Trusted, idempotent Issue completion comments for issue-page runs.

The host owns the comment, exactly as it owns PR publication. A stable marker
identifies the saved publication operation, and every attempt lists the Issue's
comments before posting so retries, restarts, and ambiguous responses never
produce a second completion comment.
"""

from __future__ import annotations

import json
import re

_COMMENT_MARKER_PREFIX = "<!-- software-factory-completion:"
_COMMENT_ERROR = (
    "The Issue completion comment could not be confirmed; inspect the Issue "
    "before retrying."
)


class AutomationComments:
    """Completion-comment operations mixed into the trusted GitHub adapter."""

    @staticmethod
    def _comment_marker(task_id: str, run_id: str, issue) -> str:
        return (
            f"{_COMMENT_MARKER_PREFIX}task={task_id};"
            f"issue={issue.repo}#{issue.number};run={run_id} -->"
        )

    def _list_comments(self, repo: str, number: int) -> list[dict]:
        result: list[dict] = []
        for page in range(1, 21):
            rows = self._api(
                "GET",
                f"/repos/{self._clean_repo(repo)}/issues/{number}/comments",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(rows, list):
                raise RuntimeError("GitHub returned an invalid Issue comment list")
            result.extend(rows)
            if len(rows) < 100:
                return result
        raise RuntimeError(
            "Issue comment history exceeds the safe reconciliation limit"
        )

    def _reconcile_comment(
        self, repo: str, task_id: str, run_id: str, issue
    ) -> dict | None:
        marker = self._comment_marker(task_id, run_id, issue)
        rows = [
            row
            for row in self._list_comments(repo, issue.number)
            if marker in str(row.get("body") or "")
        ]
        if len(rows) > 1:
            raise RuntimeError(
                "Multiple Issue completion comments match this operation"
            )
        if not rows:
            return None
        comment_id = rows[0].get("id")
        url = str(rows[0].get("html_url") or "")
        expected = (
            f"https://github.com/{repo}/issues/{issue.number}#issuecomment-{comment_id}"
        )
        if not isinstance(comment_id, int) or comment_id < 1 or url != expected:
            raise RuntimeError("GitHub returned an invalid Issue comment receipt")
        return {"comment_id": comment_id, "comment_url": url}

    @staticmethod
    def _check_lines(verification) -> str:
        if isinstance(verification, str):
            try:
                verification = json.loads(verification)
            except ValueError:
                verification = []
        if not isinstance(verification, list):
            verification = []
        lines = []
        for row in verification:
            if not isinstance(row, dict):
                continue
            command = row.get("command")
            argv = (
                " ".join(str(part) for part in command)
                if isinstance(command, list)
                else str(command or "")
            )
            exit_code = row.get("exit_code")
            status = "passed" if exit_code == 0 else f"failed (exit {exit_code})"
            lines.append(f"- `{argv}` — {status}")
        return "\n".join(lines) or "- No required checks were reported."

    def _comment_body(
        self,
        task_id: str,
        run_id: str,
        issue,
        summary: str,
        verification,
        pr_url: str,
    ) -> str:
        marker = self._comment_marker(task_id, run_id, issue)
        return (
            f"{marker}\n"
            "## Implementation complete\n\n"
            f"{summary[:1000]}\n\n"
            "### Required checks\n"
            f"{self._check_lines(verification)}\n\n"
            f"Pull request: {pr_url}\n\n"
            f"The Issue remains open until the pull request is merged (Refs #{issue.number})."
        )

    @staticmethod
    def _valid_comment_url(repo: str, number: int, row: dict) -> tuple[int, str]:
        comment_id = row.get("id")
        url = str(row.get("html_url") or "")
        expected = (
            f"https://github.com/{repo}/issues/{number}#issuecomment-{comment_id}"
        )
        if not isinstance(comment_id, int) or comment_id < 1 or url != expected:
            raise RuntimeError("GitHub returned an invalid Issue comment receipt")
        return comment_id, url

    def publish_completion_comment(
        self, run, summary: str, verification, *, pr_url: str | None = None
    ) -> dict:
        """Post one marker-reconciled completion comment for a confirmed PR."""
        if run.issue is None:
            return {"state": "needs_verification", "error": _COMMENT_ERROR}
        task = self.automation_store.get_run_snapshot(run.id)
        if task is None:
            return {"state": "needs_verification", "error": _COMMENT_ERROR}
        try:
            repo, _ = self._repo(task)
        except Exception:
            return {"state": "needs_verification", "error": _COMMENT_ERROR}
        operation_id = getattr(run, "publication_id", None) or run.id
        try:
            receipt = self.automation_store.get_comment_receipt(operation_id)
        except Exception:
            receipt = None
        if (
            receipt
            and receipt.get("state") == "commented"
            and receipt.get("comment_url")
        ):
            return {
                "state": "commented",
                "comment_id": receipt.get("comment_id"),
                "comment_url": receipt.get("comment_url"),
            }
        # Listing before every post is the duplicate-prevention authority.
        try:
            existing = self._reconcile_comment(repo, task.id, operation_id, run.issue)
        except Exception:
            return {"state": "needs_verification", "error": _COMMENT_ERROR}
        if existing is not None:
            self.automation_store.comment_receipt(operation_id, "commented", **existing)
            return {"state": "commented", **existing}
        link = pr_url or getattr(run, "pr_url", None) or ""
        if not re.fullmatch(r"https://github\.com/[^/]+/[^/]+/pull/\d+", link):
            return {"state": "needs_verification", "error": _COMMENT_ERROR}
        self.automation_store.comment_receipt(
            operation_id, "comment_intent", detail="create_comment"
        )
        try:
            created = self._api(
                "POST",
                f"/repos/{self._clean_repo(repo)}/issues/{run.issue.number}/comments",
                json={
                    "body": self._comment_body(
                        task.id, operation_id, run.issue, summary, verification, link
                    )
                },
            )
            comment_id, comment_url = self._valid_comment_url(
                repo, run.issue.number, created
            )
            self.automation_store.comment_receipt(
                operation_id,
                "commented",
                comment_id=comment_id,
                comment_url=comment_url,
            )
            return {
                "state": "commented",
                "comment_id": comment_id,
                "comment_url": comment_url,
            }
        except Exception:
            # Reconcile exactly once; never blindly retry an uncertain POST.
            try:
                existing = self._reconcile_comment(
                    repo, task.id, operation_id, run.issue
                )
            except Exception:
                existing = None
            if existing is not None:
                self.automation_store.comment_receipt(
                    operation_id, "commented", **existing
                )
                return {"state": "commented", **existing}
            self.automation_store.comment_receipt(
                operation_id, "needs_verification", detail="comment failed or uncertain"
            )
            return {"state": "needs_verification", "error": _COMMENT_ERROR}
