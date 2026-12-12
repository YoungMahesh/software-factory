"""Build an OpenShell OCI image from the same Image Manifest as Modal sandboxes.

The manifest is authoritative for packages, pinned tools, skills and optional layers.
This module renders those declarations into a Dockerfile and a build context, so an
OpenShell sandbox gets the same declared toolset while its startup stays non-root.
"""

from __future__ import annotations

import hashlib
import io
import tarfile
from pathlib import Path
from typing import Iterable

from shared.image._manifest import manifest
from shared.image._paths import REPO_ROOT, SHARED_DIR
from shared.image._render import render_skills_commands, render_steps
from shared.image._versions import VERSION_CONTEXT

BASE_STAGE = manifest.base.image.registry
SANDBOX_UID = 1000
DEFAULT_LAYERS = ("t3_opencode", "browser", "t3_runtime")
PUBLISHED_REPOSITORY = "software-factory-openshell"
POLICY_NAME = "openshell-policy.yaml"
_SKIPPED_NAMES = frozenset({"__pycache__", ".DS_Store"})
_SKIPPED_SUFFIXES = (".pyc",)


def _relative_context_path(path: Path) -> str:
    """A path inside the build context's `factory/` directory."""
    resolved = path.resolve()
    try:
        return str(resolved.relative_to((REPO_ROOT / "sandboxes").resolve()))
    except ValueError:
        return str(resolved.relative_to(REPO_ROOT.resolve()))


def _run(command: str) -> str:
    return f"RUN set -eux; {command}"


def _tool_lines() -> list[str]:
    lines: list[str] = []
    for tool in manifest.base.tools:
        source = Path(tool.source)
        if not source.is_file():
            continue
        mode = "0755" if tool.chmod is not None else "0644"
        install = tool.install
        lines.append(_run(f"install -D -m {mode} /tmp/factory/{_relative_context_path(source)} {install}"))
        if tool.in_scripts_dir:
            name = Path(install).name
            lines.append(_run(f"mkdir -p /root/.scripts; ln -sf {install} /root/.scripts/{name}"))
            for alias in tool.scripts_aliases:
                lines.append(_run(f"ln -sf {install} /root/.scripts/{alias}"))
        for alias in tool.bin_aliases:
            lines.append(_run(f"ln -sf {install} /usr/local/bin/{alias}"))
    return lines


def _layer_blocks(enabled: Iterable[str]) -> tuple[list[str], list[str], list[str]]:
    """Return (env assignments, Dockerfile RUN lines, PATH prefixes) for the enabled manifest layers."""
    env: list[str] = []
    lines: list[str] = []
    prefixes: list[str] = []
    for layer in sorted(manifest.layers, key=lambda item: item.rank):
        if layer.id not in enabled:
            continue
        env.extend(f"{key}={value}" for key, value in layer.env.items())
        prefixes.extend(prefix.replace("/root", "/sandbox", 1) for prefix in layer.path_prefixes)
        if layer.apt:
            packages = " ".join(layer.apt)
            lines.append(_run(f"apt-get update; apt-get install -y --no-install-recommends {packages}; rm -rf /var/lib/apt/lists/*"))
        commands = list(render_steps(layer.install, VERSION_CONTEXT))
        if layer.id == "t3_runtime":
            # OpenShell runs as an unprivileged container user without host AppArmor control. T3's browser setup
            # writes and loads an AppArmor profile; the startup script disables Chrome's sandbox instead.
            commands = [command for command in commands if command != "/opt/t3/t3 browser setup"]
        lines.extend(_run(command) for command in commands)
        for staged in layer.files:
            source = Path(staged.source)
            if not source.is_file():
                continue
            mode = "0755" if staged.install.startswith("/usr/local/bin") else "0644"
            lines.append(
                _run(f"install -D -m {mode} /tmp/factory/{_relative_context_path(source)} {staged.install}")
            )
    return env, lines, prefixes


def dockerfile(*, layers: Iterable[str] = DEFAULT_LAYERS) -> str:
    """The complete Dockerfile text for one OpenShell image build."""
    enabled = tuple(dict.fromkeys((*DEFAULT_LAYERS, *layers)))
    env, layer_lines, prefixes = _layer_blocks(enabled)
    base_env = [f"{key}={value}" for key, value in manifest.base.env.items()]
    environment = "\n".join(f"ENV {line}" for line in (*base_env, *env))
    base_commands = [*render_steps(manifest.base.install, VERSION_CONTEXT)]
    apt = " ".join(manifest.base.apt)
    tool_lines = _tool_lines()
    skill_commands = [*render_skills_commands(manifest.base.skills)]
    startup = manifest.base.startup_stages
    skills = manifest.base.skills
    home_copy = (
        f"useradd --no-create-home --home-dir /sandbox --shell /bin/bash --uid {SANDBOX_UID} --non-unique sandbox || true; "
        # The Docker driver inherits the image user's supplementary groups. T3's
        # node-pty needs the tty group to open the devpts slave devices.
        "usermod -aG tty ubuntu; "
        "mkdir -p /sandbox; cp -a /root/. /sandbox/; "
        "sed -i 's#/root/#/sandbox/#g' /sandbox/.gitconfig 2>/dev/null || true; "
        "mkdir -p /sandbox/.gemini/config; ln -sfn /sandbox/.agents/skills /sandbox/.gemini/config/skills; "
        f"chown -R {SANDBOX_UID}:{SANDBOX_UID} /sandbox"
    )
    path = ":".join((*prefixes, "/usr/local/bin", "/usr/local/sbin", "/usr/bin", "/usr/sbin", "/bin", "/sbin"))
    parts = [
        "# Generated from sandboxes/shared/image/manifest.yaml by sandbox.openshell._image.",
        "# Do not edit by hand: edit the manifest and regenerate the build context.",
        f"FROM {BASE_STAGE}",
        environment,
        _run(f"apt-get update; apt-get install -y --no-install-recommends {apt}; rm -rf /var/lib/apt/lists/*"),
        *(f"{_run(command)}" for command in base_commands),
        "COPY factory /tmp/factory",
        *tool_lines,
        _run(
            "install -D -m 0755 /tmp/factory/shared/openshell-startup.sh /root/.startup/openshell-startup.sh"
        ),
        _run(
            f"mkdir -p {startup.install}; cp -a /tmp/factory/{_relative_context_path(Path(startup.source))}/. {startup.install}/"
        ),
        _run(f"mkdir -p {skills.install} /root/.agents; cp -a /tmp/factory/{_relative_context_path(Path(skills.source))}/. {skills.install}/"),
        *(_run(command) for command in skill_commands),
        *layer_lines,
        _run(home_copy),
        "ENV HOME=/sandbox",
        f"ENV PATH={path}",
        f"USER {SANDBOX_UID}:{SANDBOX_UID}",
        "WORKDIR /sandbox",
        'CMD ["/sandbox/.startup/openshell-startup.sh"]',
        "",
    ]
    return "\n".join(parts)


def _context_sources() -> tuple[tuple[Path, str], ...]:
    """(repository directory, path under `factory/`) for every directory the image copies."""
    return (
        (SHARED_DIR, "shared"),
        (REPO_ROOT / "scripts", "scripts"),
        (REPO_ROOT / "sandboxes" / "scripts", "scripts"),
    )


def _skipped(relative: Path) -> bool:
    return any(part in _SKIPPED_NAMES for part in relative.parts) or relative.suffix in _SKIPPED_SUFFIXES


def _context_files(sources: Iterable[tuple[Path, str]] | None = None) -> dict[str, Path]:
    """Every file the image copies, keyed by its path under `factory/`.

    The build context and the image fingerprint both read this mapping, so they cannot
    disagree. A later source overrides an earlier one at the same path, as `sandboxes/scripts`
    overlays `scripts/`. Bytecode and OS metadata are skipped so a local run cannot change the image.
    The OpenShell policy is runtime configuration, delivered at launch, so it is not image content:
    editing it selects no new image.
    """
    files: dict[str, Path] = {}
    for source, target in (_context_sources() if sources is None else sources):
        if not source.is_dir():
            continue
        for path in sorted(source.rglob("*")):
            relative = path.relative_to(source)
            if path.is_file() and not _skipped(relative):
                files[f"{target}/{relative.as_posix()}"] = path
    files.pop(f"shared/{POLICY_NAME}", None)
    return files


def build_context(*, layers: Iterable[str] = DEFAULT_LAYERS) -> bytes:
    """A gzipped tar with the Dockerfile and every file under `factory/`, for the image workflow to build."""
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz", dereference=True) as archive:
        text = dockerfile(layers=layers).encode("utf-8")
        info = tarfile.TarInfo("Dockerfile")
        info.size = len(text)
        archive.addfile(info, io.BytesIO(text))
        for arcname, path in sorted(_context_files().items()):
            archive.add(path, arcname=f"factory/{arcname}", recursive=False)
    return output.getvalue()


def environment_fingerprint(*, layers: Iterable[str] = DEFAULT_LAYERS, sources: Iterable[tuple[Path, str]] | None = None) -> str:
    """The identity of one OpenShell environment image: a sha256 over its Dockerfile and every file it copies.

    A change to the Image Manifest, a startup script, a skill or a helper selects a new fingerprint,
    so a published tag or a cached local image is never reused for different content. Permission
    bits count because `COPY` keeps them.
    """
    digest = hashlib.sha256(dockerfile(layers=layers).encode("utf-8"))
    for arcname, path in sorted(_context_files(sources).items()):
        mode = "x" if path.stat().st_mode & 0o111 else "-"
        content = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(f"{arcname}\0{mode}\0{content}\n".encode("utf-8"))
    return digest.hexdigest()


def published_repository(owner: str) -> str:
    """The public GHCR repository that holds the environment images for one owner."""
    return f"ghcr.io/{owner.strip().lower()}/{PUBLISHED_REPOSITORY}"


def published_tag(*, layers: Iterable[str] = DEFAULT_LAYERS) -> str:
    """The registry tag of one environment, named by its fingerprint; a tag is never reused for other content."""
    return f"env-{environment_fingerprint(layers=layers)}"


def local_image_tag(image_digest: str) -> str:
    """The local Docker tag a launch gives a pulled image, named by its registry digest so a cached copy is exact."""
    return f"software-factory-openshell:{image_digest.removeprefix('sha256:')}"


def policy_text() -> str:
    """The OpenShell filesystem and network policy applied when a sandbox is created. It is runtime configuration, not part of the image's software."""
    return (SHARED_DIR / POLICY_NAME).read_text(encoding="utf-8")
