"""Authenticated Issue reads and reviewed-action writes for the automation client.

Separate from pull-request publication so Close/Update keep their own bounded,
reconcilable request shapes. Every method raises ``GitHubRequestError`` with the
HTTP status and never forwards a response body or transport exception text.
"""

from __future__ import annotations

from typing import Any


class IssueActionMixin:
    """One Issue, its comments, and the two reviewed mutations on that Issue."""

    def read_issue(self, repo: str, number: int) -> dict[str, Any]:
        """Read exactly one Issue; pull requests are not Issues for this workflow."""
        row = self._api("GET", f"/repos/{self._clean_repo(repo)}/issues/{int(number)}")
        if (
            not isinstance(row, dict)
            or "pull_request" in row
            or row.get("number") != number
        ):
            raise ValueError("Selected item is not a GitHub issue")
        return row

    def list_issue_comments(self, repo: str, number: int) -> list[dict[str, Any]]:
        """Read every comment page needed to reconcile one closing marker."""
        comments: list[dict[str, Any]] = []
        for page in range(1, 21):
            rows = self._api(
                "GET",
                f"/repos/{self._clean_repo(repo)}/issues/{int(number)}/comments",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(rows, list):
                raise RuntimeError("GitHub returned invalid issue comment data")
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("body"), str):
                    raise RuntimeError("GitHub returned invalid issue comment data")
            comments.extend(rows)
            if len(rows) < 100:
                return comments
        raise RuntimeError(
            "Issue comment history exceeds the safe reconciliation limit"
        )

    def post_issue_comment(self, repo: str, number: int, body: str) -> dict[str, Any]:
        """Post one comment and return its receipt for the durable action record."""
        if not isinstance(body, str) or not body.strip():
            raise ValueError("Issue comment must not be empty")
        row = self._api(
            "POST",
            f"/repos/{self._clean_repo(repo)}/issues/{int(number)}/comments",
            json={"body": body},
        )
        if not isinstance(row, dict) or not row.get("id"):
            raise RuntimeError("GitHub returned an invalid issue comment receipt")
        return row

    def close_issue(self, repo: str, number: int) -> dict[str, Any]:
        """Close one Issue and require GitHub to confirm the closed state."""
        row = self._api(
            "PATCH",
            f"/repos/{self._clean_repo(repo)}/issues/{int(number)}",
            json={"state": "closed"},
        )
        if not isinstance(row, dict) or row.get("state") != "closed":
            raise RuntimeError("GitHub did not confirm the Issue closure")
        return row

    def update_issue(
        self,
        repo: str,
        number: int,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> dict[str, Any]:
        """Patch only the reviewed title/body fields and return the Issue receipt."""
        payload: dict[str, str] = {}
        if title is not None:
            if not isinstance(title, str) or not title.strip():
                raise ValueError("Issue title must not be empty")
            payload["title"] = title
        if body is not None:
            if not isinstance(body, str):
                raise ValueError("Issue body must be text")
            payload["body"] = body
        if not payload:
            raise ValueError("Issue update must change at least one field")
        row = self._api(
            "PATCH",
            f"/repos/{self._clean_repo(repo)}/issues/{int(number)}",
            json=payload,
        )
        if not isinstance(row, dict) or row.get("number") != number:
            raise RuntimeError("GitHub returned an invalid Issue update receipt")
        return row
