"""The Shared Base Image: cached once by Modal and shared by Standard and VM Sandboxes."""

from collections.abc import Iterable
from pathlib import Path

import modal

from shared.app_staging import (
    stage_app_template_into_image,
    stage_sandbox_runtime_into_image,
)

from ._paths import SHARED_DIR
from ._tools import (
    BASE_IMAGE_FILES,
    BASE_TOOL_COMMANDS,
    LOCAL_STARTUP_STAGES_DIR,
    REMOTE_STARTUP_STAGES_DIR,
)
from ._versions import NODE_MAJOR, PNPM_VERSION, RUFF_VERSION, SOPS_VERSION

SHARED_SSH_PUB_KEY = SHARED_DIR / "ssh-key.pub"

UV_TOOL_DIR = "/opt/uv-tools"
UV_TOOL_BIN_DIR = "/usr/local/bin"
RUFF_INSTALL_COMMAND = (
    "uv tool install --no-cache --no-python-downloads --python python3 "
    f"ruff=={RUFF_VERSION}"
)

SOPS_INSTALL_COMMANDS = (
    f"curl -fsSL https://github.com/getsops/sops/releases/download/{SOPS_VERSION}/sops-{SOPS_VERSION}.linux.amd64 -o /usr/local/bin/sops",
    "chmod +x /usr/local/bin/sops",
)


def load_ssh_pub_key() -> str:
    """Loads SSH public key content from shared/ssh-key.pub.

    Raises FileNotFoundError if the shared public key is missing."""
    if not SHARED_SSH_PUB_KEY.exists():
        raise FileNotFoundError(
            f"SSH public key not found at {SHARED_SSH_PUB_KEY}."
        )
    return SHARED_SSH_PUB_KEY.read_text().strip()


def add_local_files_if_present(
    image: modal.Image, files: Iterable[tuple[Path | str, str]]
) -> modal.Image:
    """Conditionally stages existing local files into a Modal image."""
    for local_path, remote_path in files:
        if Path(local_path).exists():
            image = image.add_local_file(local_path, remote_path, copy=True)
    return image


BASE_IMAGE_ENV: dict[str, str] = {
    "DEBIAN_FRONTEND": "noninteractive",
    "UV_TOOL_DIR": UV_TOOL_DIR,
    "UV_TOOL_BIN_DIR": UV_TOOL_BIN_DIR,
    "IS_SANDBOX": "1",
}

BASE_IMAGE_APT_PACKAGES: tuple[str, ...] = (
    "curl",
    "git",
    "gh",
    "htop",
    "jq",
    "openssh-server",
    "wget",
    "docker.io",
    "docker-buildx",
    "docker-compose-v2",
    "unzip",
    "ripgrep",
    "age",
    "tree",
    "lsof",
    "psmisc",
    "fd-find",
    "python3",
    "python3-pip",
    "python3-venv",
    "python-is-python3",
    # Core POSIX, archive, and text utilities
    "file",
    "bsdextrautils",
    "bc",
    "gettext-base",
    "xxd",
    "dos2unix",
    "zip",
    "zstd",
    # Network and process debugging
    "dnsutils",
    "iputils-ping",
    "rsync",
    "socat",
    "strace",
    # Database clients matching Resource Plane and local state workflows
    "postgresql-client",
    "sqlite3",
    # Shell formatting and minimal SSH ergonomics
    "shfmt",
    "tmux",
    "nano",
    # System libraries and fonts required by headless Chromium/Chrome and T3 Code browser
    "libnss3",
    "libatk1.0-0t64",
    "libatk-bridge2.0-0t64",
    "libatspi2.0-0t64",
    "libdbus-1-3",
    "libx11-6",
    "libxcb1",
    "libxcomposite1",
    "libxdamage1",
    "libxext6",
    "libxfixes3",
    "libxrandr2",
    "libxkbcommon0",
    "libgbm1",
    "libasound2t64",
    "libexpat1",
    "fontconfig",
    "fonts-liberation",
)


BASE_RUN_COMMANDS: tuple[str, ...] = (
    # Install Node.js 24 and pnpm at image build time
    f"curl -fsSL https://deb.nodesource.com/setup_{NODE_MAJOR}.x | bash -",
    "apt-get install -y nodejs",
    "corepack enable pnpm",
    f"corepack prepare pnpm@{PNPM_VERSION} --activate",
    # Install SOPS
    *SOPS_INSTALL_COMMANDS,
    # Install Cloudflared
    "curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /usr/local/bin/cloudflared",
    "chmod +x /usr/local/bin/cloudflared",
    # Install Astral uv, uvx, and pinned ruff CLI
    "curl -fsSL https://astral.sh/uv/install.sh | env UV_INSTALL_DIR='/usr/local/bin' sh",
    RUFF_INSTALL_COMMAND,
    # Symlink fd-find to fd
    "ln -sf /usr/bin/fdfind /usr/local/bin/fd",
    # Configure global pip defaults to allow non-venv installs when needed
    "mkdir -p /etc && printf '[global]\\nbreak-system-packages = true\\n' > /etc/pip.conf",
    # Configure SSH daemon
    "mkdir -p /run/sshd /root/.ssh /etc/ssh/sshd_config.d",
    "echo 'PermitRootLogin prohibit-password' > /etc/ssh/sshd_config.d/modal.conf",
    "echo 'PubkeyAuthentication yes' >> /etc/ssh/sshd_config.d/modal.conf",
    "echo 'PasswordAuthentication no' >> /etc/ssh/sshd_config.d/modal.conf",
    "ssh-keygen -A",
)

base_image = (
    modal.Image.from_registry("ubuntu:24.04", add_python="3.12")
    .env(BASE_IMAGE_ENV)
    .apt_install(*BASE_IMAGE_APT_PACKAGES)
    .run_commands(*BASE_RUN_COMMANDS)
)

base_image = add_local_files_if_present(base_image, BASE_IMAGE_FILES)
# startup.sh refuses to start without the stage scripts that sit beside it, so a missing directory fails the build.
base_image = base_image.add_local_dir(LOCAL_STARTUP_STAGES_DIR, REMOTE_STARTUP_STAGES_DIR, copy=True)
base_image = base_image.run_commands(*BASE_TOOL_COMMANDS)
base_image = base_image.add_local_dir(
    SHARED_DIR / "skills", "/root/.agents/skills", copy=True
).run_commands(
    "mkdir -p /root/.gemini/config",
    "ln -s /root/.agents/skills /root/.gemini/config/skills",
)


base_image = stage_app_template_into_image(base_image)
base_image = stage_sandbox_runtime_into_image(base_image)
