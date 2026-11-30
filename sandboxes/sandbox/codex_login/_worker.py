"""Device login workers stage credentials; only the authority can publish them."""

from pathlib import Path
from tempfile import TemporaryDirectory
import time

from ._rpc import CodexRPC, LoginStopped


def execute_login(store, scope: dict, label: str, attempt_id: str):
    hold = store.profile_pool("codex").login(scope, label, attempt_id)
    if not hold.worker_claim():
        return
    checked, enabled = 0, True

    def active():
        nonlocal checked, enabled
        if time.monotonic() - checked >= 2:
            enabled = hold.poll()["status"] in {"starting", "pending"}
            checked = time.monotonic()
        return enabled

    try:
        with TemporaryDirectory(prefix="factory-codex-login-") as directory:
            home = Path(directory)
            (home / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
            with CodexRPC(home, active) as rpc:
                device = rpc.request("account/login/start", {"type": "chatgptDeviceCode"})
                if not hold.device(device["verificationUrl"], device["userCode"]):
                    raise LoginStopped()
                rpc.wait_login(device["loginId"])
                account = rpc.request("account/read", {"refreshToken": False}).get("account") or {}
                identity = account.get("email")
                if not isinstance(identity, str):
                    identity = None
                # Stop Codex before reading/publishing its final credential file.
            auth = (home / "auth.json").read_bytes()
            hold.publish(auth, identity[:320] if identity else None)
    except LoginStopped:
        return
    except Exception:
        # Provider errors and process output may contain secrets; expose a fixed message.
        hold.fail()
