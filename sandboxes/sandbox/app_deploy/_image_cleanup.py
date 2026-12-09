"""Best-effort cleanup of old images belonging to one Hosted App."""

from __future__ import annotations

import shlex
import sys

from sandbox.infra_deploy import VpsSshConfig
from sandbox.caddy_wildcard import _ssh_run


def current_container_image_id(vps_config: VpsSshConfig, container_name: str) -> str:
    """Return the image ID currently backing this app, when one exists."""
    result = _ssh_run(
        vps_config,
        f"docker inspect --format '{{{{.Image}}}}' {shlex.quote(container_name)} 2>/dev/null || true",
        timeout=15,
    )
    return result.stdout.strip()


def image_cleanup_script(repository: str, local_tag: str, container_name: str, previous_id: str) -> str:
    """Render a host script that prunes only this app's unused image tags."""
    return f"""#!/bin/sh
repository={shlex.quote(repository)}
local_tag={shlex.quote(local_tag)}
container={shlex.quote(container_name)}
previous={shlex.quote(previous_id)}
current=$(docker inspect --format '{{{{.Image}}}}' "$container" 2>/dev/null) || current=''
used=' '
containers=$(docker ps -aq 2>/dev/null) || {{
    echo 'Warning: could not inspect container image use; skipping cleanup.' >&2
    exit 0
}}
for cid in $containers; do
    iid=$(docker inspect --format '{{{{.Image}}}}' "$cid" 2>/dev/null) || {{
        echo 'Warning: could not inspect container image use; skipping cleanup.' >&2
        exit 0
    }}
    [ -n "$iid" ] || {{
        echo 'Warning: could not inspect container image use; skipping cleanup.' >&2
        exit 0
    }}
    used="$used$iid "
done
images=$(docker image ls --no-trunc --format '{{{{.Repository}}}}:{{{{.Tag}}}} {{{{.ID}}}}' 2>/dev/null) || {{
    echo 'Warning: could not list Hosted App images for cleanup.' >&2
    exit 0
}}
printf '%s\\n' "$images" | while IFS=' ' read -r ref iid; do
    case "$ref" in
        "$repository":*|"$local_tag") ;;
        *) continue ;;
    esac
    [ -n "$ref" ] || continue
    [ "$iid" != "$current" ] || continue
    [ "$iid" != "$previous" ] || continue
    case "$used" in *" $iid "*) continue ;; esac
    if ! docker image rm "$ref" >/dev/null 2>&1; then
        echo "Warning: could not remove unused Hosted App image $ref." >&2
    fi
done
"""


def cleanup_hosted_images(
    vps_config: VpsSshConfig,
    repository: str,
    local_tag: str,
    container_name: str,
    previous_id: str,
) -> None:
    """Prune old images after a healthy deploy; cleanup errors are warnings."""
    result = _ssh_run(
        vps_config,
        image_cleanup_script(repository, local_tag, container_name, previous_id),
        timeout=45,
    )
    if result.returncode != 0:
        print(
            f"Warning: Hosted App image cleanup failed: {result.stderr.strip() or result.stdout.strip()}",
            file=sys.stderr,
        )
    elif result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr)
