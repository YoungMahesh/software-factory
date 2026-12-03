"""Sandbox images layered on the Shared Base Image, one feature flag at a time."""

import modal

from shared.t3_patches import T3_PATCH_SCRIPT

from ._base import add_local_files_if_present, base_image
from ._paths import SHARED_DIR, _resolve_file, _SCRIPTS_SEARCH_DIRS
from ._versions import (
    CLAUDE_CODE_VERSION,
    CODEX_VERSION,
    T3_ACTIVE_JSON,
    T3_ANTIGRAVITY_MANAGED_DIR,
    T3_ANTIGRAVITY_URL,
    T3_ANTIGRAVITY_VERSION_DIR,
    T3_INSTALL_COMPLETE_JSON,
    T3_TAR_URL,
)

LOCAL_OPENCODE_CONFIG = SHARED_DIR / "opencode.json"
REMOTE_OPENCODE_CONFIG = "/root/.config/opencode/opencode.json"
LOCAL_CODEXPROFILE = _resolve_file("codexprofile", *_SCRIPTS_SEARCH_DIRS)
REMOTE_CODEXPROFILE = "/usr/local/bin/codexprofile"
LOCAL_CLAUDEPROFILE = _resolve_file("claudeprofile", *_SCRIPTS_SEARCH_DIRS)
REMOTE_CLAUDEPROFILE = "/usr/local/bin/claudeprofile"
LOCAL_T3_KEYBINDINGS = SHARED_DIR / "t3-keybindings.json"
REMOTE_T3_KEYBINDINGS = "/root/.t3/userdata/keybindings.json"
LOCAL_T3_WRAPPER = SHARED_DIR / "t3-wrapper.sh"
REMOTE_T3_WRAPPER = "/usr/local/bin/t3"


def browser_enabled(
    *,
    browser: bool = False,
    t3: bool = False,
) -> bool:
    """Resolves whether Browser Tooling should be provisioned.

    A standalone `--browser` launch is supported, but `--t3` implies it so
    browser MCP servers and built-in browser panels work out of the box."""
    return browser or t3


def build_sandbox_image(
    *,
    browser: bool = False,
    modal_tooling: bool = False,
    react_native: bool = False,
    t3: bool = False,
    xfce: bool = False,
) -> modal.Image:
    """Builds a customized sandbox image layered on top of base_image."""
    image = base_image
    path_prefixes: list[str] = []

    if react_native:
        image = (
            image.env(
                {
                    "DEBIAN_FRONTEND": "noninteractive",
                    "ANDROID_HOME": "/opt/android-sdk",
                    "ANDROID_SDK_ROOT": "/opt/android-sdk",
                    "JAVA_HOME": "/usr/lib/jvm/java-17-openjdk-amd64",
                }
            )
            .apt_install(
                "openjdk-17-jdk",
                "watchman",
            )
            .run_commands(
                "npm install -g --ignore-scripts @expo/ngrok",
                "mkdir -p /opt/android-sdk/cmdline-tools",
                (
                    "curl -fsSL https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip "
                    "-o /tmp/cmdline-tools.zip"
                ),
                "unzip -q /tmp/cmdline-tools.zip -d /opt/android-sdk/cmdline-tools",
                "mv /opt/android-sdk/cmdline-tools/cmdline-tools /opt/android-sdk/cmdline-tools/latest",
                "rm -f /tmp/cmdline-tools.zip",
                (
                    "yes | /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --licenses > /dev/null || true"
                ),
                (
                    "/opt/android-sdk/cmdline-tools/latest/bin/sdkmanager "
                    "'platform-tools' 'platforms;android-34' 'build-tools;34.0.0' 'cmake;3.22.1' 'ndk;26.1.10909125'"
                ),
                "mkdir -p /root/.gradle /run/user/0",
            )
        )
        path_prefixes.extend(
            [
                "/opt/android-sdk/cmdline-tools/latest/bin",
                "/opt/android-sdk/platform-tools",
            ]
        )

    if t3:
        image = image.run_commands(
            "curl -fsSL https://opencode.ai/v2/install | bash"
        )
        path_prefixes.append("/root/.opencode/bin")
        image = add_local_files_if_present(
            image,
            [
                (LOCAL_OPENCODE_CONFIG, REMOTE_OPENCODE_CONFIG),
                (LOCAL_CODEXPROFILE, REMOTE_CODEXPROFILE),
                (LOCAL_CLAUDEPROFILE, REMOTE_CLAUDEPROFILE),
            ],
        )

    if browser_enabled(browser=browser, t3=t3):
        image = image.run_commands(
            "uvx playwright install --with-deps chromium",
            "chmod -R 777 /root/.cache/ms-playwright 2>/dev/null || true",
        )

    if modal_tooling:
        image = image.run_commands(
            "python3 -m venv /opt/modal-env",
            "/opt/modal-env/bin/pip install --upgrade modal",
            "mkdir -p /root/.modal",
        )
        path_prefixes.append("/opt/modal-env/bin")

    if t3:
        image = image.run_commands(
            "chmod 755 /usr/local/bin/codexprofile",
            "chmod 755 /usr/local/bin/claudeprofile",
            f"npm install -g @openai/codex@{CODEX_VERSION} @anthropic-ai/claude-code@{CLAUDE_CODE_VERSION}",
            "mkdir -p /opt/t3",
            f"curl -fsSL {T3_TAR_URL} | tar -xz -C /opt/t3 --strip-components=1",
            "ln -sf /opt/t3/t3 /usr/local/bin/t3",
            T3_PATCH_SCRIPT,
            f"mkdir -p {T3_ANTIGRAVITY_VERSION_DIR}",
            f"curl -fsSL {T3_ANTIGRAVITY_URL} | tar -xz -C {T3_ANTIGRAVITY_VERSION_DIR}",
            f"chmod 0755 {T3_ANTIGRAVITY_VERSION_DIR}/antigravity",
            f"echo '{T3_INSTALL_COMPLETE_JSON}' > {T3_ANTIGRAVITY_VERSION_DIR}/.install-complete.json",
            f"echo '{T3_ACTIVE_JSON}' > {T3_ANTIGRAVITY_MANAGED_DIR}/active.json",
            "/opt/t3/t3 browser setup",
        )
        image = add_local_files_if_present(
            image,
            [
                (LOCAL_T3_KEYBINDINGS, REMOTE_T3_KEYBINDINGS),
                (LOCAL_T3_WRAPPER, REMOTE_T3_WRAPPER),
            ],
        )

    if xfce:
        image = (
            image.apt_install(
                "xfce4", "xfce4-terminal", "dbus-x11",
                "tigervnc-standalone-server", "tigervnc-tools",
                "novnc", "websockify", "xdotool", "scrot",
            )
            .run_commands(
                "wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb",
                "apt-get install -y /tmp/chrome.deb && rm -f /tmp/chrome.deb",
                "sed -i 's/CLEANUP => 1/CLEANUP => 0/' /usr/share/perl5/TigerVNC/Wrapper.pm 2>/dev/null || true",
                "sed -i 's|\"$HERE/chrome\"|\"$HERE/chrome\" --no-sandbox --disable-dev-shm-usage|' /opt/google/chrome/google-chrome 2>/dev/null || true",
                "sed -i 's|Exec=/usr/bin/google-chrome-stable|Exec=/usr/bin/google-chrome-stable --no-sandbox --disable-dev-shm-usage|' /usr/share/applications/google-chrome.desktop 2>/dev/null || true",
            )
        )

    if path_prefixes:
        image = image.env({"PATH": ":".join(path_prefixes) + ":${PATH}"})

    return image
