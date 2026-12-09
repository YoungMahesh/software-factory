"""GitHub repository creation and push transport for the App Scaffolder."""

from __future__ import annotations

import base64
import subprocess
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sandbox.env_store import resolve_gh_token
from sandbox.github import GitHubClient, GitHubError


@dataclass(frozen=True)
class GitHubPushResult:
    full_name: str
    created: bool
    branch: str | None
    default_branch: str | None
    project_commit: str | None
    default_branch_commit: str | None


def github_api_request(
    method: str,
    api_path: str,
    token: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Performs an authenticated GitHub REST API request returning (status_code, json_body)."""
    client = GitHubClient(
        token,
        user_agent="software-factory-create-app",
        timeout=30,
    )
    try:
        response = client.send(method, api_path, json=payload)
    except GitHubError as error:
        raise RuntimeError(f"GitHub request failed: {error.kind}") from None
    try:
        body = response.json() if response.body else {}
    except (ValueError, UnicodeDecodeError):
        return response.status, {"message": response.text()}
    return response.status, body


def resolve_repo_owner_and_name(
    project_name: str,
    repo_name: str | None,
    default_org: str | None,
) -> tuple[str, str]:
    """Resolves (owner, bare_repo_name) for GitHub and Central Config Store operations."""
    raw = (repo_name or project_name).strip().rstrip("/")
    if "/" in raw:
        owner, bare = raw.split("/", 1)
        return owner, bare
    owner = (default_org or "").strip()
    if not owner:
        raise ValueError("GitHub organization/owner not set. Configure GH_ORG_NAME in .env or pass --repo owner/name.")
    return owner, raw


def push_git_branch(project_dir: Path, remote_url: str, token: str, *, target_branch: str | None = None) -> None:
    """Sets clean HTTPS origin remote and pushes current branch using ephemeral auth header."""
    existing = subprocess.run(
        ["git", "-C", str(project_dir), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    if existing.returncode == 0:
        subprocess.run(
            ["git", "-C", str(project_dir), "remote", "set-url", "origin", remote_url],
            check=True,
        )
    else:
        subprocess.run(
            ["git", "-C", str(project_dir), "remote", "add", "origin", remote_url],
            check=True,
        )

    head_check = subprocess.run(
        ["git", "-C", str(project_dir), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if head_check.returncode != 0:
        raise RuntimeError(
            "Cannot push to GitHub because no commit exists yet. Configure Git user.name and user.email first."
        )

    basic_token = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
    branch_ref = f"HEAD:refs/heads/{target_branch}" if target_branch else "HEAD"
    push_cmd = [
        "git",
        "-C",
        str(project_dir),
        "-c",
        "credential.helper=",
        "-c",
        f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic_token}",
        "push",
        "-u",
        "origin",
        branch_ref,
    ]
    res = subprocess.run(push_cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to push repository to {remote_url}: {res.stderr.strip()}")


def ensure_github_repo_and_push_details(
    project_dir: Path,
    owner: str,
    repo_name: str,
    *,
    public: bool = False,
    gh_token: str | None = None,
    api_fn: Any = None,
    push_fn: Any = None,
) -> GitHubPushResult:
    """Pushes the current branch and resolves the remote default-branch revision."""
    token = resolve_gh_token(gh_token)
    if not token:
        raise ValueError("GitHub token (GH_TOKEN) is required for --github.")

    call_api = api_fn or github_api_request
    do_push = push_fn or push_git_branch

    status_code, repo_data = call_api("GET", f"/repos/{owner}/{repo_name}", token, None)
    created = False
    if status_code == 404:
        payload = {"name": repo_name, "private": not public, "auto_init": False}
        create_code, created_data = call_api("POST", f"/orgs/{owner}/repos", token, payload)
        if create_code == 404:
            # Owner may be a personal user account rather than an organization
            create_code, created_data = call_api("POST", "/user/repos", token, payload)
        if create_code not in (200, 201):
            detail = created_data.get("message", f"HTTP {create_code}")
            raise RuntimeError(f"Failed to create GitHub repository {owner}/{repo_name}: {detail}")
        repo_data = created_data
        created = True
    elif status_code != 200:
        detail = repo_data.get("message", f"HTTP {status_code}")
        raise RuntimeError(f"Failed checking GitHub repository {owner}/{repo_name}: {detail}")

    full_name = repo_data.get("full_name") or f"{owner}/{repo_name}"
    remote_url = repo_data.get("clone_url") or f"https://github.com/{full_name}.git"
    branch_result = subprocess.run(
        ["git", "-C", str(project_dir), "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=False,
    )
    head_result = subprocess.run(
        ["git", "-C", str(project_dir), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    branch = branch_result.stdout.strip() if branch_result.returncode == 0 else None
    project_commit = head_result.stdout.strip() if head_result.returncode == 0 else None
    default_branch = repo_data.get("default_branch")
    if not default_branch and created:
        default_branch = branch
    push_target = str(default_branch) if created and isinstance(default_branch, str) and default_branch else None
    if push_fn is None:
        push_git_branch(project_dir, remote_url, token, target_branch=push_target)
    else:
        do_push(project_dir, remote_url, token)
    pushed_branch = push_target or branch
    default_branch_commit = None
    if default_branch:
        commit_path = (
            f"/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo_name, safe='')}"
            f"/commits/{urllib.parse.quote(str(default_branch), safe='')}"
        )
        commit_status, commit_data = call_api("GET", commit_path, token, None)
        if commit_status == 200 and isinstance(commit_data.get("sha"), str):
            default_branch_commit = commit_data["sha"]
    return GitHubPushResult(
        full_name=full_name,
        created=created,
        branch=pushed_branch,
        default_branch=default_branch if isinstance(default_branch, str) else None,
        project_commit=project_commit,
        default_branch_commit=default_branch_commit,
    )
