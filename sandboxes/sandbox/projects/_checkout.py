"""Read-only checkout of a repository's default-branch commit for detection (no git, no token on disk)."""

from __future__ import annotations

import io
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from sandbox.projects._github import ProjectGitHubError
from sandbox.projects._scan import IGNORED_DIRS, MAX_SOURCE_BYTES, is_source_file

MAX_ARCHIVE_BYTES = 200_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download_tarball(owner: str, repo: str, commit: str, token: str) -> bytes:
    """Download the commit's tarball; the token goes only to api.github.com, never to the redirect target."""
    url = (f"https://api.github.com/repos/{urllib.parse.quote(owner, safe='')}/"
           f"{urllib.parse.quote(repo, safe='')}/tarball/{urllib.parse.quote(commit, safe='')}")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "User-Agent": "software-factory-project-detect"}
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        try:
            response = opener.open(urllib.request.Request(url, headers=headers), timeout=60)
        except urllib.error.HTTPError as exc:
            if exc.code not in (301, 302, 303, 307, 308) or not exc.headers.get("Location"):
                raise ProjectGitHubError(f"Cannot download {owner}/{repo}@{commit[:12]}: HTTP {exc.code}") from exc
            target = exc.headers["Location"]
            response = urllib.request.urlopen(
                urllib.request.Request(target, headers={"User-Agent": headers["User-Agent"]}), timeout=60,
            )
        with response:
            data = response.read(MAX_ARCHIVE_BYTES + 1)
    except (OSError, ValueError) as exc:
        raise ProjectGitHubError(f"GitHub download failed: {type(exc).__name__}") from exc
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ProjectGitHubError(f"{owner}/{repo} is larger than {MAX_ARCHIVE_BYTES // 1_000_000} MB; cannot scan it.")
    return data


def extract_sources(archive: bytes, destination: Path) -> None:
    """Write only the package.json and source files a scan reads, refusing paths that escape `destination`."""
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as bundle:
            for member in bundle:
                _extract_member(bundle, member, destination)
    except tarfile.TarError as exc:
        raise ProjectGitHubError(f"Repository archive is unreadable: {exc}") from exc


def _extract_member(bundle: tarfile.TarFile, member: tarfile.TarInfo, destination: Path) -> None:
    if not member.isfile() or member.size > MAX_SOURCE_BYTES:
        return
    parts = PurePosixPath(member.name).parts[1:]  # drop the archive's top-level directory
    if not parts or any(part == ".." for part in parts):
        return
    if any(part in IGNORED_DIRS for part in parts[:-1]):
        return
    name = parts[-1]
    if name != "package.json" and not is_source_file(name):
        return
    target = destination.joinpath(*parts)
    stream = bundle.extractfile(member)
    if stream is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(stream.read())


def fetch_default_branch_checkout(
    owner: str, repo: str, commit: str, token: str, destination: Path,
    download: Callable[[str, str, str, str], bytes] = download_tarball,
) -> Path:
    extract_sources(download(owner, repo, commit, token), destination)
    return destination
