"""The Factory Host's Tailscale node, reached through its saved SSH connection."""

from __future__ import annotations

import json
import shlex

from . import _host_access
from ._models import now_iso
from ._tailscale_models import TailscaleHost, TailscalePeer

MISSING = "__SF_TAILSCALE_MISSING__"
ERROR = "__SF_TAILSCALE_ERROR__"

_STATUS_SCRIPT = f"""
set -u
if ! command -v tailscale >/dev/null 2>&1; then
  printf '%s\\n' '{MISSING}'
  exit 0
fi
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo -n"; fi
out="$(mktemp)"
err="$(mktemp)"
trap 'rm -f "$out" "$err"' EXIT
if $SUDO tailscale status --json >"$out" 2>"$err"; then
  cat "$out"
elif grep -q '"BackendState"' "$out" 2>/dev/null; then
  cat "$out"
else
  printf '%s\\n' '{ERROR}'
  head -c 500 "$err"
fi
""".strip()

_INSTALL_SCRIPT = """
set -eu
if ! command -v curl >/dev/null 2>&1; then
  printf 'curl is required to install Tailscale on the Factory Host.\\n' >&2
  exit 1
fi
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo -n"; fi
script="$(mktemp)"
trap 'rm -f "$script"' EXIT
curl -fsSL --max-time 120 https://tailscale.com/install.sh -o "$script"
$SUDO sh "$script"
""".strip()


def _up_script(hostname: str) -> str:
    return f"""
set -eu
if ! command -v tailscale >/dev/null 2>&1; then
  printf 'Tailscale is not installed on the Factory Host.\\n' >&2
  exit 1
fi
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo -n"; fi
umask 077
key="$(mktemp)"
trap 'rm -f "$key"' EXIT
cat > "$key"
$SUDO tailscale up --auth-key=file:"$key" --hostname={shlex.quote(hostname)} --accept-routes=false --accept-dns=false --timeout=90s
$SUDO tailscale ip -4
""".strip()


def read_status() -> tuple[TailscaleHost, list[TailscalePeer]]:
    """Read and parse the Factory Host's node and peers in one SSH command."""
    return parse_status(_host_access.run(_STATUS_SCRIPT, timeout=45))


def install() -> str:
    """Install Tailscale on the Factory Host with Tailscale's official install script."""
    return _host_access.run(_INSTALL_SCRIPT, timeout=300)


def up(auth_key: str, hostname: str) -> str:
    """Join the Factory Host to a tailnet without putting the auth key in argv."""
    return _host_access.run(_up_script(hostname), timeout=150, stdin=auth_key)


def parse_status(output: str) -> tuple[TailscaleHost, list[TailscalePeer]]:
    if MISSING in output:
        return TailscaleHost(installed=False, checked_at=now_iso()), []
    if ERROR in output:
        detail = output.split(ERROR, 1)[1].strip().splitlines()
        message = detail[0][:400] if detail and detail[0].strip() else "Tailscale status failed on the Factory Host."
        return TailscaleHost(installed=True, error=message, checked_at=now_iso()), []
    start, end = output.find("{"), output.rfind("}")
    if start < 0 or end <= start:
        return TailscaleHost(installed=True, error="Tailscale returned an unreadable status.", checked_at=now_iso()), []
    try:
        data = json.loads(output[start:end + 1])
    except ValueError:
        return TailscaleHost(installed=True, error="Tailscale returned an unreadable status.", checked_at=now_iso()), []
    if not isinstance(data, dict):
        return TailscaleHost(installed=True, error="Tailscale returned an unreadable status.", checked_at=now_iso()), []

    own = data.get("Self") if isinstance(data.get("Self"), dict) else {}
    tailnet = data.get("CurrentTailnet") if isinstance(data.get("CurrentTailnet"), dict) else {}
    backend = str(data.get("BackendState") or "")
    host = TailscaleHost(
        installed=True,
        connected=backend == "Running",
        id=str(own.get("ID") or "") or None,
        hostname=str(own.get("HostName") or "") or None,
        dns_name=str(own.get("DNSName") or "").rstrip(".") or None,
        addresses=_addresses(own.get("TailscaleIPs")),
        version=str(data.get("Version") or "") or None,
        tailnet=str(tailnet.get("Name") or "") or None,
        error=None if backend == "Running" else _backend_message(backend),
        checked_at=now_iso(),
    )
    peers = []
    raw_peers = data.get("Peer") if isinstance(data.get("Peer"), dict) else {}
    for value in raw_peers.values():
        if not isinstance(value, dict):
            continue
        relay = str(value.get("Relay") or "") or None
        peers.append(
            TailscalePeer(
                id=str(value.get("ID") or "") or "",
                hostname=str(value.get("HostName") or "") or "",
                dns_name=str(value.get("DNSName") or "").rstrip(".") or None,
                os=str(value.get("OS") or "") or None,
                addresses=_addresses(value.get("TailscaleIPs")),
                online=bool(value.get("Online")),
                direct=bool(str(value.get("CurAddr") or "").strip()),
                relay=relay,
                last_seen=str(value.get("LastSeen") or "") or None,
            )
        )
    peers.sort(key=lambda peer: (not peer.online, peer.hostname.casefold()))
    return host, peers[:500]


def _addresses(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item]


def _backend_message(backend: str) -> str:
    return {
        "NeedsLogin": "The Factory Host is not signed in to Tailscale. Join it with an auth key.",
        "NeedsMachineAuth": "The Factory Host is waiting for approval in the Tailscale admin console.",
        "Stopped": "Tailscale is stopped on the Factory Host. Start the tailscaled service, then check again.",
        "NoState": "Tailscale is not running on the Factory Host.",
    }.get(backend, f"Tailscale on the Factory Host is {backend or 'not ready'}.")
