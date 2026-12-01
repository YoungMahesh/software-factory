"""Host Configuration: registry-driven runtime settings and write-only credentials held in the Factory Backend store."""

from .._masking import mask_hint
from ._errors import Rejected, Unavailable
from ._github import github_org, github_token, overlay_github
from ._modal_profiles import ModalProfiles
from ._modal_routes import router as modal_profiles_router
from ._launch import apply_to_secrets, git_identity, modal_tokens, on_factory_host, ssh_public_key, timezone, tunnel_domain
from ._pools import pool_prefix, status_secret
from ._registry import REGISTRY, Key, Registry
from ._routes import router
from ._service import HostConfig, resolve

__all__ = [
    "HostConfig", "Key", "ModalProfiles", "REGISTRY", "Registry", "Rejected", "Unavailable", "apply_to_secrets", "git_identity", "github_org", "github_token",
    "mask_hint", "modal_profiles_router", "modal_tokens", "on_factory_host", "overlay_github", "pool_prefix", "resolve", "router", "ssh_public_key", "status_secret", "timezone", "tunnel_domain",
]
