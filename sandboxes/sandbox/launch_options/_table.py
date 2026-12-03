"""LAUNCH_OPTIONS: every Launch Option of a Development Sandbox, declared once (ADR 0150, principle 12).

The order is the order of the options in ``modal-sandbox --help``. Add an option by adding one entry here.
"""

from __future__ import annotations

from sandbox.config import DEFAULT_METRO_PORT, DEFAULT_T3_PORT, DEFAULT_WEB_PORT, DEFAULT_XFCE_PORT
from shared.image import DEFAULT_T3_USAGE_VOLUME

from ._option import EnvVar, LaunchOption, Tunnel
from ._stages import Stage
from ._validate import validate_options

_ON = "1"
MEMORY_ERROR = "--memory must be positive GB and can only be used with --vm."

LAUNCH_OPTIONS: tuple[LaunchOption, ...] = (
    LaunchOption(
        "full_clone", "--full-clone", "switch", False,
        "Clone complete Git commit history instead of default shallow clone (--depth 50).",
        env=(EnvVar("FULL_CLONE", _ON),),
        doc='Perform a full Git clone (default is shallow clone with depth 50).',
    ),
    LaunchOption(
        "browser", "--browser", "switch", False,
        "Also pre-bake a headless Google Chrome shared by the Playwright and Chrome DevTools MCP servers. Implied by --t3.",
        env=(EnvVar("ENABLE_BROWSER", _ON),), match_rank=3,
        stage=(Stage("tooling", "browser", 40),), image_layers=("browser",),
        doc='Pre-bake headless Playwright Chromium for browser automation (implied by `--t3`).',
    ),
    LaunchOption(
        "t3", "--t3", "switch", False,
        "Also run a T3 Code server in the sandbox and expose its WebUI over public HTTPS URL.",
        aliases=("--t3code",),
        env=(
            EnvVar("ENABLE_T3", _ON), EnvVar("T3_PORT", option="t3_port"),
            EnvVar("FLAGS_enforce_kernel_ipv6_support", "false"), EnvVar("T3_SSH_HOST", option="t3_ssh_host"),
        ),
        tunnel=Tunnel("t3_port", rank=1), hook="t3_persistence", implies=("browser",),
        stage=(Stage("tooling", "t3-profile", 10), Stage("tooling", "t3-inspector", 50), Stage("services", "t3-server", 20)),
        image_layers=("t3_opencode", "t3_runtime"),
        doc='Launch T3 Code server with encrypted pairing URL and ASCII QR code.',
    ),
    LaunchOption(
        "t3_port", "--t3-port", "value", DEFAULT_T3_PORT,
        f"Port for the T3 Code server, only used with --t3 (default: {DEFAULT_T3_PORT})", type=int,
        doc='T3 server port, used with `--t3`.',
    ),
    LaunchOption(
        "t3_ssh_host", "--t3-ssh-host", "value", None,
        "SSH host alias to use in T3 Code for 'Open in VS Code' links (defaults to sandbox instance name).",
        requires=("t3",),
        doc='Override SSH alias used by T3 and CLI connection registration; requires `--t3`.',
        doc_default="Instance name",
    ),
    LaunchOption(
        "t3_usage_volume", "--t3-usage-volume", "value", DEFAULT_T3_USAGE_VOLUME,
        f"Modal Volume name used to persist T3 Code usage and transcripts (default: {DEFAULT_T3_USAGE_VOLUME}).",
        requires=("t3",),
        check_rank=1,
        doc='History/transcript volume; requires `--t3`, incompatible with `--no-t3-persist`.',
    ),
    LaunchOption(
        "no_t3_persist", "--no-t3-persist", "switch", False,
        "Disable persistent T3 Code usage and transcript volume synchronization across sandboxes.",
        requires=("t3",), conflicts=("t3_usage_volume",), match_rank=7, feature="t3_persist",
        doc='Disable T3 history/transcript synchronization; requires `--t3`.',
    ),
    LaunchOption(
        "react_native", "--react-native", "switch", False,
        "Also configure Android SDK, NDK, OpenJDK 17, Gradle cache volumes, and Metro bundler port forwarding for React Native.",
        env=(EnvVar("ENABLE_REACT_NATIVE", _ON), EnvVar("METRO_PORT", option="metro_port")),
        tunnel=Tunnel("metro_port", rank=3), hook="gradle_volumes", match_rank=2,
        stage=(Stage("tooling", "react-native", 20),), image_layers=("react_native",),
        doc='Install Android SDK/NDK, OpenJDK 17, Watchman, and Metro bundler tunnel.',
    ),
    LaunchOption(
        "modal", "--modal", "switch", False,
        "Also configure Python 3, virtual environment, Modal SDK, and decrypt Modal client credentials.",
        env=(EnvVar("ENABLE_MODAL", _ON),), match_rank=5,
        stage=(Stage("tooling", "modal", 30),), image_layers=("modal_tooling",),
        doc='Create the sandbox virtualenv, install Modal and requirements.txt, and configure Modal Profiles from required `MODAL_TOKENS`.',
    ),
    LaunchOption(
        "profile", "--profile", "value", None,
        "Modal workspace profile to launch the sandbox in and set as active in the sandbox.",
        env=(EnvVar("MODAL_PROFILE", option="profile"),),
        doc='Modal Profile for launch and in-sandbox tooling.',
    ),
    LaunchOption(
        "metro_port", "--metro-port", "value", DEFAULT_METRO_PORT,
        f"Port for the React Native Metro bundler, only used with --react-native (default: {DEFAULT_METRO_PORT})",
        type=int,
        doc='Metro port, used with `--react-native`.',
    ),
    LaunchOption(
        "vm", "--vm", "switch", False,
        "Launch as a full Linux VM Sandbox (virtualization, Docker daemon, custom kernel privileges, swapfile allocation).",
        env=(EnvVar("ENABLE_DOCKER", _ON),), hook="vm_swap", match_rank=1,
        stage=(Stage("daemons", "docker", 20),),
        doc='Provision a Linux VM Sandbox with Docker daemon instead of standard container.',
    ),
    LaunchOption(
        "memory", "--memory", "value", None,
        "(Deprecated) Formerly set static VM RAM; VM sandboxes now use burstable RAM (128, 16384) MiB. "
        "If provided with --vm, sizes swapfile to 2 * N GB.",
        metavar="GB", type=int, requires=("vm",),
        requires_error=MEMORY_ERROR,
        check_rank=-1,
        doc='Deprecated: with `--vm`, sets swap to twice this value in GB; does not set VM RAM.',
    ),
    LaunchOption(
        "no_cloudflare", "--no-cloudflare", "switch", False,
        "Disable the default Cloudflare Tunnel for this sandbox.",
        env=(EnvVar("ENABLE_CLOUDFLARE", "0"),),
        stage=(Stage("daemons", "cloudflare-tunnel", 10), Stage("tooling", "cloudflare-inspector", 60)),  # on unless this is set
        doc='Disable Cloudflare application ingress; without a tunnel token startup also skips initialization.',
    ),
    LaunchOption(
        "sops", "--sops", "switch", False,
        "Retain SOPS age private key and credentials in ~/.config/sops for interactive debugging.",
        env=(EnvVar("ENABLE_SOPS", _ON),), match_rank=6,
        stage=(Stage("credentials", "sops", 10),),
        doc='Retain Age private key in `~/.config/sops` for interactive debugging.',
    ),
    LaunchOption(
        "xfce", "--xfce", "switch", False,
        "Also run an XFCE 4 desktop with TigerVNC, noVNC, and Google Chrome exposed over Cloudflare Tunnel (implies --vm).",
        env=(
            EnvVar("ENABLE_XFCE", _ON), EnvVar("XFCE_PORT", option="xfce_port"),
            EnvVar("XFCE_PASSWORD", option="xfce_password"),
        ),
        tunnel=Tunnel("xfce_port", rank=2, skip_port=DEFAULT_WEB_PORT), implies=("vm",), match_rank=4,
        stage=(Stage("tooling", "xfce-inspector", 70), Stage("services", "xfce-desktop", 10)), image_layers=("xfce",),
        doc='Provision an interactive XFCE 4 desktop and Google Chrome (automatically enforces `--vm`).',
    ),
    LaunchOption(
        "xfce_port", "--xfce-port", "value", DEFAULT_XFCE_PORT,
        f"Port for the noVNC web server, only used with --xfce (default: {DEFAULT_XFCE_PORT})", type=int,
        doc='Port for the noVNC websockify desktop bridge.',
    ),
    LaunchOption(
        "xfce_password", "--xfce-password", "value", None,
        "Optional password for VNC / noVNC authentication (defaults to passwordless with auto-connect).",
        doc='Optional password for VNC session authentication (defaults to passwordless).',
    ),
)

validate_options(LAUNCH_OPTIONS)
