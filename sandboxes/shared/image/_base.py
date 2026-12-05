"""The Shared Base Image: cached once by Modal and shared by Standard and VM Sandboxes."""

from collections.abc import Iterable
from pathlib import Path

import modal

from shared.app_staging import (
    stage_app_template_into_image,
    stage_sandbox_runtime_into_image,
)

from ._manifest import DownloadStep, UvToolStep, manifest
from ._paths import SHARED_DIR
from ._render import render_skills_commands, render_step, render_steps
from ._tools import (
    BASE_IMAGE_FILES,
    BASE_TOOL_COMMANDS,
)
from ._versions import VERSION_CONTEXT

SHARED_SSH_PUB_KEY = SHARED_DIR / "ssh-key.pub"

UV_TOOL_DIR = manifest.base.env["UV_TOOL_DIR"]
UV_TOOL_BIN_DIR = manifest.base.env["UV_TOOL_BIN_DIR"]

BASE_IMAGE_ENV: dict[str, str] = dict(manifest.base.env)
BASE_IMAGE_APT_PACKAGES: tuple[str, ...] = tuple(manifest.base.apt)
BASE_RUN_COMMANDS: tuple[str, ...] = render_steps(
    manifest.base.install, VERSION_CONTEXT
)


def _single_step(step_type, **match) -> tuple[str, ...]:
    """Renders the one base install step of `step_type` that matches."""
    for step in manifest.base.install:
        if isinstance(step, step_type) and all(
            getattr(step, key) == value for key, value in match.items()
        ):
            return render_step(step, VERSION_CONTEXT)
    raise ValueError(f"manifest has no {step_type.__name__} step matching {match}")


RUFF_INSTALL_COMMAND = _single_step(UvToolStep, name="ruff")[0]
SOPS_INSTALL_COMMANDS = _single_step(DownloadStep, destination="/usr/local/bin/sops")


def load_ssh_pub_key() -> str:
    """Loads SSH public key content from shared/ssh-key.pub.

    Raises FileNotFoundError if the shared public key is missing."""
    if not SHARED_SSH_PUB_KEY.exists():
        raise FileNotFoundError(f"SSH public key not found at {SHARED_SSH_PUB_KEY}.")
    return SHARED_SSH_PUB_KEY.read_text().strip()


def add_local_files_if_present(
    image: modal.Image, files: Iterable[tuple[Path | str, str]]
) -> modal.Image:
    """Conditionally stages existing local files into a Modal image."""
    for local_path, remote_path in files:
        if Path(local_path).exists():
            image = image.add_local_file(local_path, remote_path, copy=True)
    return image


base_image = (
    modal.Image.from_registry(
        manifest.base.image.registry, add_python=manifest.base.image.python
    )
    .env(BASE_IMAGE_ENV)
    .apt_install(*BASE_IMAGE_APT_PACKAGES)
    .run_commands(*BASE_RUN_COMMANDS)
)
base_image = add_local_files_if_present(base_image, BASE_IMAGE_FILES)
# startup.sh refuses to start without the stage scripts that sit beside it, so a missing directory fails the build.
base_image = base_image.add_local_dir(
    manifest.base.startup_stages.source,
    manifest.base.startup_stages.install,
    copy=manifest.base.startup_stages.copy_files,
)
base_image = base_image.run_commands(*BASE_TOOL_COMMANDS)
base_image = base_image.add_local_dir(
    manifest.base.skills.source, manifest.base.skills.install, copy=True
).run_commands(*render_skills_commands(manifest.base.skills))


base_image = stage_app_template_into_image(base_image)
base_image = stage_sandbox_runtime_into_image(base_image)
