"""Read-only checkout of a repository's default-branch commit for detection (no git, no token on disk)."""

from __future__ import annotations

import io
import tarfile
import urllib.parse
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from sandbox.github import GitHubClient, GitHubError
from sandbox.projects._github import ProjectGitHubError
from sandbox.projects._scan import IGNORED_DIRS, MAX_SOURCE_BYTES, is_source_file

MAX_ARCHIVE_BYTES = 200_000_000


def download_tarball(owner: str, repo: str, commit: str, token: str) -> bytes:
    """Download the commit's tarball; the token goes only to api.github.com, never to the redirect target."""
    url = (
        f"https://api.github.com/repos/{urllib.parse.quote(owner, safe='')}/"
        f"{urllib.parse.quote(repo, safe='')}/tarball/{urllib.parse.quote(commit, safe='')}"
    )
    client = GitHubClient(
        token,
        user_agent="software-factory-project-detect",
        timeout=60,
    )
    try:
        return client.download(url, max_bytes=MAX_ARCHIVE_BYTES)
    except GitHubError as error:
        if error.kind == "too_large":
            raise ProjectGitHubError(
                f"{owner}/{repo} is larger than {MAX_ARCHIVE_BYTES // 1_000_000} MB; cannot scan it.",
                status=error.status,
            ) from None
        if error.response is not None:
            raise ProjectGitHubError(
                f"Cannot download {owner}/{repo}@{commit[:12]}: HTTP {error.status}",
                status=error.status,
            ) from None
        raise ProjectGitHubError(f"GitHub download failed: {error.kind}") from None


def extract_sources(archive: bytes, destination: Path) -> None:
    """Write only the package.json and source files a scan reads, refusing paths that escape `destination`."""
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as bundle:
            for member in bundle:
                _extract_member(bundle, member, destination)
    except tarfile.TarError as exc:
        raise ProjectGitHubError(f"Repository archive is unreadable: {exc}") from exc


def _extract_member(
    bundle: tarfile.TarFile, member: tarfile.TarInfo, destination: Path
) -> None:
    if not member.isfile() or member.size > MAX_SOURCE_BYTES:
        return
    parts = PurePosixPath(member.name).parts[
        1:
    ]  # drop the archive's top-level directory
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
    owner: str,
    repo: str,
    commit: str,
    token: str,
    destination: Path,
    download: Callable[[str, str, str, str], bytes] = download_tarball,
) -> Path:
    extract_sources(download(owner, repo, commit, token), destination)
    return destination


MAX_EXTRACTED_BYTES = 1_000_000_000
MAX_EXTRACTED_FILES = 100_000


def extract_all(archive: bytes, destination: Path) -> None:
    """Write every regular file of the archive below `destination` for `verify`, which builds the whole project.

    Symbolic and hard links, devices and anything that would leave `destination` are skipped, so nothing in the
    archive can write outside it. Files keep only an executable bit, never setuid or group/world write.
    """
    root = destination.resolve()
    total = count = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as bundle:
            for member in bundle:
                parts = PurePosixPath(member.name).parts[
                    1:
                ]  # drop the archive's top-level directory
                if (
                    not member.isfile()
                    or not parts
                    or ".." in parts
                    or PurePosixPath(member.name).is_absolute()
                ):
                    continue
                total += member.size
                count += 1
                if total > MAX_EXTRACTED_BYTES or count > MAX_EXTRACTED_FILES:
                    raise ProjectGitHubError(
                        "The repository archive is too large to verify."
                    )
                target = root.joinpath(*parts)
                if not target.resolve().is_relative_to(root):
                    continue
                stream = bundle.extractfile(member)
                if stream is not None:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(stream.read())
                    target.chmod(0o755 if member.mode & 0o111 else 0o644)
    except (tarfile.TarError, OSError) as exc:
        raise ProjectGitHubError(f"Repository archive is unreadable: {exc}") from exc


def fetch_full_checkout(
    owner: str,
    repo: str,
    commit: str,
    token: str,
    destination: Path,
    download: Callable[[str, str, str, str], bytes] = download_tarball,
) -> Path:
    """The complete tree of one commit (lockfile, scripts, Dockerfile and all), unlike the source-only checkout."""
    extract_all(download(owner, repo, commit, token), destination)
    return destination
