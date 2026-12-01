"""The keys of the Host Configuration: what each holds, whether it is secret, and where it is seeded from."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from . import _validators as validators
from . import _connection_validators as connection_validators
from ._github_verify import verify_github_token


def _tracked_ssh_public_key() -> str | None:
    from shared.image import load_ssh_pub_key

    try:
        return load_ssh_pub_key()
    except OSError:
        return None


def derived_resource_plane_domain() -> str | None:
    """``resources.<APPS_BASE_DOMAIN>`` from the bootstrap environment, or ``None`` without an App Base Domain."""
    from sandbox.caddy_wildcard._rendering import resolve_default_resource_plane_domain

    return resolve_default_resource_plane_domain()


@dataclass(frozen=True)
class Key:
    name: str
    label: str
    type: Literal[
        "text", "email", "timezone", "domain", "ssh-public-key", "github-org", "github-token",
        "tunnel-token", "age-private-key", "resource-plane-token", "resource-plane-domain",
    ] = "text"
    secret: bool = False
    # Environment variables imported once, in order, on the first read with no stored value.
    seed_env: tuple[str, ...] = ()
    # The variable a launch injects the resolved value as (None when the value is not launch input).
    launch_env: str | None = None
    # Used when nothing is stored; a callable lets the tracked-file fallback be read lazily.
    default: str | Callable[[], str | None] | None = None
    # What consumers fall back to when nothing is stored, without it being stored or launched: an environment
    # value equal to it is not imported as an override (the value only matters once it differs).
    derived: Callable[[], str | None] | None = None
    validate: Callable[[str], str] = validators.text
    # Checks a value against its service before it is stored; raises Rejected or Unavailable.
    verify: Callable[[str], None] | None = None
    # Whether a Settings Export includes it. Secrets are never exportable.
    exportable: bool = True

    def __post_init__(self) -> None:
        if self.secret and self.exportable:
            object.__setattr__(self, "exportable", False)

    def default_value(self) -> str | None:
        return self.default() if callable(self.default) else self.default


@dataclass(frozen=True)
class Registry:
    keys: tuple[Key, ...] = field(default_factory=tuple)

    def get(self, name: str) -> Key:
        for key in self.keys:
            if key.name == name:
                return key
        raise KeyError(name)

    def settings(self) -> tuple[Key, ...]:
        return tuple(key for key in self.keys if not key.secret)

    def credentials(self) -> tuple[Key, ...]:
        return tuple(key for key in self.keys if key.secret)


REGISTRY = Registry((
    Key("git_name", "Git name", type="text", seed_env=("DEFAULT_GIT_NAME",), launch_env="DEFAULT_GIT_NAME", validate=validators.person_name),
    Key("git_email", "Git email", type="email", seed_env=("DEFAULT_GIT_EMAIL",), launch_env="DEFAULT_GIT_EMAIL", validate=validators.email),
    # No maintainer default: the dashboard proposes the browser's timezone until one is saved.
    Key("timezone", "Timezone", type="timezone", seed_env=("DEFAULT_TIMEZONE",), launch_env="DEFAULT_TIMEZONE", validate=validators.timezone),
    Key("tunnel_domain", "Tunnel domain", type="domain", seed_env=("MODAL_SANDBOX_TUNNEL_DOMAIN", "CLOUDFLARE_TUNNEL_DOMAIN"), launch_env="MODAL_SANDBOX_TUNNEL_DOMAIN", validate=validators.domain),
    # SSH_AUTHORIZED_KEY in the environment never had an effect, so nothing is imported for it.
    Key("ssh_public_key", "Sandbox SSH public key", type="ssh-public-key", launch_env="SSH_AUTHORIZED_KEY", default=_tracked_ssh_public_key, validate=validators.ssh_public_key),
    # The runtime GitHub copy of the Factory Backend (ADR 0130, decision 6); the deployment copies stay in .env.
    Key("gh_org_name", "GitHub organization", type="github-org", seed_env=("GH_ORG_NAME", "GH_ORG"), launch_env="GH_ORG_NAME", validate=validators.github_org),
    Key("gh_token", "GitHub token", type="github-token", secret=True, seed_env=("GH_TOKEN", "GITHUB_TOKEN"), launch_env="GH_TOKEN", validate=validators.github_token, verify=verify_github_token),
    # Connections without a cheap read-only check: shape is validated locally and nothing is verified over the network.
    Key("tunnel_token", "Cloudflare tunnel token", type="tunnel-token", secret=True, seed_env=("CLOUDFLARE_TUNNEL_TOKEN",), launch_env="CLOUDFLARE_TUNNEL_TOKEN", validate=connection_validators.tunnel_token),
    Key("age_private_key", "Configuration-store decryption key", type="age-private-key", secret=True, seed_env=("AGE_PRIVATE_KEY", "SOPS_AGE_KEY"), launch_env="AGE_PRIVATE_KEY", validate=connection_validators.age_private_key),
    Key("resource_plane_admin_token", "Resource Plane admin token", type="resource-plane-token", secret=True, seed_env=("RESOURCE_PLANE_ADMIN_TOKEN", "DB_HOST_ADMIN_TOKEN"), launch_env="RESOURCE_PLANE_ADMIN_TOKEN", validate=connection_validators.admin_token),
    # An optional override; without one the Resource Plane is resources.<APPS_BASE_DOMAIN>, derived where it is used.
    Key("resource_plane_domain", "Resource Plane domain", type="resource-plane-domain", seed_env=("RESOURCE_PLANE_DOMAIN", "DB_HOST_DOMAIN"), launch_env="RESOURCE_PLANE_DOMAIN", validate=validators.domain, derived=derived_resource_plane_domain),
))
