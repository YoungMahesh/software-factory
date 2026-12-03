"""Fakes for the leak guard and filing tests: archives, secrets, a config store with env files, and a fake GitHub."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from projects_support import tarball
from sandbox.config_store import StoredFile
from sandbox.projects._leak_guard import GuardSources
from sandbox.projects._leak_secrets import SecretValues

FACTORY = "sFactory0/software-factory"
COMMIT = "c" * 40
# Invented single-token strings: one is exactly MIN_LINE_CHARS long, the other one character shorter.
LINE_40 = "orderledger" + "x" * 29
LINE_39 = "orderledger" + "x" * 28
RUN_8 = "ant bat cow dog eel fox gnu hen"
RUN_7 = "ant bat cow dog eel fox gnu"

PROJECT_FILES = {
    "src/ledger.ts": f"export const a = 1;\n  {LINE_40}  \nexport const b = 2;\n",
    "docs/notes.md": f"Notes\n{RUN_8} then more\n",
    "migrations/001.sql": "CREATE TABLE zorblax_entries (id int);\n",
    "README.md": "A small service.\n",
}
FACTORY_FILES = {"README.md": "The factory keeps one way for each area.\n", "docs/a.md": "Practice notes.\n"}


def sources(project: dict[str, str] | None = None, factory: dict[str, str] | None = None,
            secrets: SecretValues | None = None) -> GuardSources:
    return GuardSources(
        project=lambda: (COMMIT, tarball(PROJECT_FILES if project is None else project)),
        factory=lambda: tarball(FACTORY_FILES if factory is None else factory, top="factory-abc"),
        secrets=lambda: secrets or SecretValues(),
    )


class FakeIssues:
    """A fake GitHub: records every issue it is asked to create, and edits or comments on nothing."""

    def __init__(self) -> None:
        self.created: list[tuple[str, str, str, tuple[str, ...]]] = []

    def __call__(self, repository: str, title: str, body: str, labels: Sequence[str]) -> str:
        self.created.append((repository, title, body, tuple(labels)))
        return f"https://github.com/{repository}/issues/{len(self.created) + 40}"


class EnvStore:
    """A fake Central Config Store folder of encrypted env files: `ENC:<plaintext>` is what the fake decrypts."""

    def __init__(self, files: dict[str, str]):
        self.files = files

    def list_directory(self, path: str) -> list[dict[str, Any]]:
        return [{"name": name, "type": "file"} for name in sorted(self.files)]

    def read(self, path: str) -> StoredFile | None:
        name = path.rsplit("/", 1)[-1]
        return StoredFile(path, self.files[name].encode(), "sha") if name in self.files else None


def decrypt(ciphertext: str) -> str:
    if ciphertext.startswith("ENC:"):
        return ciphertext[4:]
    raise RuntimeError(f"cannot decrypt {ciphertext}")   # a hostile error: it echoes the file's content
