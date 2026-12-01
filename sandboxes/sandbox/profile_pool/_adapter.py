"""The provider seam: everything that differs between Codex and Claude behind one Profile Pool."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from importlib import import_module
from typing import Any

from ._tokens import decode_status_token, status_token

MAX_FILE_BYTES = 100_000


@dataclass(frozen=True)
class ProviderAdapter:
    """Credential files, sandbox mount, status endpoint and login flow of one provider.

    `config_file` is optional context a login writes beside the credentials (Claude's `.claude.json`).
    The login flow and record models live in the provider's `<name>_login` package and load lazily.
    """

    name: str
    title: str
    prefix_env: str
    secret_env: str
    status_path: str
    home: str
    home_env: str
    mount_subpath: str
    auth_file: str
    config_file: str | None = None
    labels: tuple[str, ...] = ("A", "B", "C")
    sandbox_labels: tuple[str, ...] = ("A", "C")
    refresher_label: str = "B"

    @property
    def attempt_tag(self) -> str:
        return f"{self.name}_attempt"

    def prefix(self, fallback: Any = None) -> str:
        """The Sign-in Pool prefix: Host Configuration on a Factory Host or Local Factory, else the environment."""
        from sandbox.host_config import pool_prefix
        return pool_prefix(self.name, fallback)

    def status_secret(self, fallback: Any = None) -> str:
        """The secret signing this provider's pool-status tokens. Never log or return it."""
        from sandbox.host_config import status_secret
        return status_secret(self.name, fallback)

    @property
    def models(self):
        return import_module(f"sandbox.{self.name}_login._models")

    @property
    def flow(self):
        return import_module(f"sandbox.{self.name}_login._flow").LOGIN_HOLD

    def files_for(self, kind: str) -> tuple[str, ...]:
        """The credential files a publication of this kind writes, in digest order."""
        if kind == "login" and self.config_file:
            return (self.auth_file, self.config_file)
        return (self.auth_file,)

    def digest(self, kind: str, files: dict[str, bytes]) -> str:
        hasher = hashlib.sha256()
        for path in self.files_for(kind):
            hasher.update(files[path])
        return hasher.hexdigest()

    def validate(self, files: dict[str, bytes]) -> None:
        for path, content in files.items():
            noun = "configuration" if path == self.config_file else "credential"
            if not isinstance(content, bytes) or len(content) > MAX_FILE_BYTES:
                raise ValueError(f"Invalid {self.title} {noun} file")

    def status_access(self, endpoint: str, secret: str, profile: str | None, ttl: int) -> dict[str, str]:
        return status_token(endpoint, self.status_path, secret, profile, ttl, self.name)

    def decode_status_access(self, token: str, secret: str) -> str | None:
        return decode_status_token(token, secret, self.title)

    def attach(self, profile: Any, env: dict, volumes: dict, tags: dict) -> None:
        """Mounts one claimed Profile's volume and names it for the sandbox; B is reserved for the Quota Refresher."""
        if profile.label not in self.sandbox_labels:
            raise ValueError(f"{self.title} profile {profile.label} is reserved for the Quota Refresher")
        env.update({f"{self.name.upper()}_PROFILE": profile.label, self.home_env: self.home})
        volumes[self.home] = profile.volume.with_mount_options(sub_path=self.mount_subpath)
        tags[self.attempt_tag] = tags["instance_name"]
