"""Pinned versions of the tools baked into sandbox images.

A pin lives here once. The command text that installs it is built from the
constant, and an agreement test checks the other places that name the version."""

RUFF_VERSION = "0.17.6"
NODE_MAJOR = 24
PNPM_VERSION = "12.25.1"
SOPS_VERSION = "v3.13.3"

# T3 Code release and the Codex and Claude Code CLIs it drives
T3_VERSION = "0.1.11"
T3_SHA256 = "2b691c07f5bcb5adea4a863d5324aae7db21bd6d82280cec7787836dcaa013e1"
CODEX_VERSION = "0.171.0"
CLAUDE_CODE_VERSION = "2.1.332"
T3_TAR_URL = f"https://github.com/pingdotgg/t3code/releases/download/v{T3_VERSION}/t3-{T3_VERSION}-linux-x64.tar.gz"

# Antigravity ACP runtime
T3_ANTIGRAVITY_VERSION = "1.5.15"
T3_ANTIGRAVITY_SHA512 = (
    "af3f0be58b8475940d79f9abea19e762ecc3d265ea9f56cff8dd805e27ba299b"
    "44a305a79504a7ffe6ebdfa29a294c56edc4caed1875990bfaf2fef1508ec8b0"
)
T3_ANTIGRAVITY_RELEASE_ID = T3_ANTIGRAVITY_SHA512[:64]
T3_ANTIGRAVITY_URL = (
    f"https://storage.googleapis.com/antigravity-public/antigravity-cli/"
    f"{T3_ANTIGRAVITY_VERSION}-5514532022517760/linux-x64/cli_linux_x64.tar.gz"
)
T3_ANTIGRAVITY_MANAGED_DIR = "/root/.t3/tools/antigravity-acp/linux-x64"
T3_ANTIGRAVITY_VERSION_DIR = (
    f"{T3_ANTIGRAVITY_MANAGED_DIR}/versions/{T3_ANTIGRAVITY_RELEASE_ID}"
)
T3_ANTIGRAVITY_BYTES = 273879752
T3_INSTALL_COMPLETE_JSON = (
    f'{{"releaseId":"{T3_ANTIGRAVITY_RELEASE_ID}","version":"{T3_ANTIGRAVITY_VERSION}",'
    f'"executable":{{"name":"antigravity","bytes":{T3_ANTIGRAVITY_BYTES}}}}}'
)
T3_ACTIVE_JSON = f'{{"releaseId":"{T3_ANTIGRAVITY_RELEASE_ID}"}}'
