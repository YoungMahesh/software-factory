"""The `env.map` environment mapping manifest: parsing, staging removal, and updates (ADR 0065)."""

from __future__ import annotations

import warnings

from sandbox.staging_env import is_staging_env_name


def is_encrypted_sops_payload(raw_text: str) -> bool:
    """Checks if text appears to be a SOPS-encrypted file or JSON/YAML manifest."""
    indicators = ("sops:", "ENC[AES", "ENC[", '"sops":', "mac: ENC")
    return any(ind in raw_text for ind in indicators)


def parse_env_map(raw_text: str) -> list[tuple[str, str]]:
    """Parses plaintext env.map content returning a list of (src_rel, dest_rel) tuples."""
    if is_encrypted_sops_payload(raw_text):
        warnings.warn(
            "env.map is encrypted with SOPS. env.map must be a plaintext manifest. Skipping decryption.",
            UserWarning,
            stacklevel=2,
        )
        return []
    mappings: list[tuple[str, str]] = []
    for line in raw_text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            src, dest = line.split("=", 1)
            s, d = src.strip(), dest.strip().lstrip("/")
            if s and d:
                mappings.append((s, d))
    return mappings


def env_map_without_staging(raw_text: str) -> str:
    """Drops env.map lines that name the staging file (ADR 0136); delivery never lists Staging Credentials."""
    kept = [
        ln
        for ln in raw_text.splitlines()
        if ln.strip().startswith("#")
        or "=" not in ln
        or not is_staging_env_name(ln.split("=", 1)[0].strip())
    ]
    return "\n".join(kept) + "\n"


def update_env_map_content(
    raw_text: str | None, src_name: str, dest_rel_path: str
) -> str:
    """Updates or appends a mapping in env.map content, ensuring uniqueness by src_name."""
    lines, found, clean_dest = [], False, dest_rel_path.strip().lstrip("/")
    if raw_text:
        for line in raw_text.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in line:
                s, _ = line.split("=", 1)
                if s.strip() == src_name:
                    lines.append(f"{src_name} = {clean_dest}")
                    found = True
                    continue
            lines.append(line)
    if not found:
        lines.append(f"{src_name} = {clean_dest}")
    return "\n".join(lines).strip() + "\n"


__all__ = [
    "env_map_without_staging",
    "is_encrypted_sops_payload",
    "parse_env_map",
    "update_env_map_content",
]
