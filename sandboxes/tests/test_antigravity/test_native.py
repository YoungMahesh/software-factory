"""Real isolated worker processes with synthetic OAuth results and no Google account."""

import json
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlencode

import pytest

from sandbox.antigravity import _native, _oauth
from sandbox.antigravity._state import oauth_client


def wait_for(predicate):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    pytest.fail("Login worker did not reach its expected state")


@pytest.fixture
def worker(service, credentials, tmp_path, monkeypatch):
    url = "https://accounts.google.com/o/oauth2/auth?" + urlencode({
        "client_id": oauth_client()[0], "redirect_uri": "https://antigravity.google/oauth-callback",
        "code_challenge_method": "S256", "state": "attempt-state",
    })
    binary = tmp_path / "synthetic-cli"
    binary.write_text(f'''#!{sys.executable}
import json, os, sys, time
from pathlib import Path
from datetime import datetime, timezone, timedelta
root = Path(sys.argv[sys.argv.index('--app-data-dir') + 1])
print({url!r}, flush=True)
code = sys.stdin.readline().strip()
if code == 'fail':
    print('private provider diagnostic', flush=True)
    sys.exit(1)
(root / 'antigravity-oauth-token').write_text(json.dumps({{
    'auth_method': 'consumer', 'token': {{'access_token': 'native-access', 'refresh_token': 'native-refresh',
    'expiry': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}}
}}))
''')
    binary.chmod(0o700)
    monkeypatch.setattr(_native, "cli_path", lambda: str(binary))
    monkeypatch.setattr(_oauth, "refresh", lambda c: c)
    monkeypatch.setattr(_oauth, "identity", lambda access: ("google-sub", "me@example.invalid"))
    processes = []
    popen = _native.subprocess.Popen
    def track(*args, **kwargs):
        process = popen(*args, **kwargs)
        processes.append((process, Path(kwargs['cwd'])))
        return process
    monkeypatch.setattr(_native.subprocess, "Popen", track)
    threads = []
    def dispatch(*args):
        thread = threading.Thread(target=_native.run_login, args=args)
        threads.append(thread)
        thread.start()
    yield dispatch, processes, threads
    for row in service.accounts():
        if row.attempt and row.attempt.active:
            service.cancel(row.id, row.attempt.id)
    for thread in threads:
        thread.join(timeout=5)
        assert not thread.is_alive()
    for process, directory in processes:
        assert process.poll() is not None
        assert not directory.exists()


def test_native_code_flow_publishes_only_after_identity_verification(service, worker):
    dispatch, processes, threads = worker
    row = service.add("Personal")
    attempt = service.begin(row["id"], dispatch=dispatch)
    wait_for(lambda: service.view()["accounts"][0]["attempt"]["status"] == "waiting")
    view = service.view()["accounts"][0]
    assert view["signed_in"] is False
    assert oauth_client()[1] not in json.dumps(view)
    service.complete(row["id"], attempt["id"], "https://antigravity.google/oauth-callback?code=synthetic-code&state=attempt-state")
    threads[0].join(timeout=5)
    view = service.view()["accounts"][0]
    assert view["attempt"]["status"] == "success"
    assert view["email"] == "me@example.invalid"
    assert "native-refresh" not in json.dumps(view)
    assert service.accounts()[0].credentials.refresh_token == "native-refresh"


def test_native_worker_cancellation_stops_process_without_erasing_saved_login(service, signed, worker):
    account_id = signed()
    attempt = service.begin(account_id, dispatch=worker[0])
    wait_for(lambda: service.view()["accounts"][0]["attempt"]["status"] == "waiting")
    service.cancel(account_id, attempt["id"])
    worker[2][0].join(timeout=5)
    assert service.view()["accounts"][0]["attempt"]["status"] == "cancelled"
    assert service.accounts()[0].credentials.refresh_token == "private-refresh"


def test_native_failure_does_not_publish_diagnostics_or_remove_credentials(service, signed, worker):
    account_id = signed()
    attempt = service.begin(account_id, dispatch=worker[0])
    wait_for(lambda: service.view()["accounts"][0]["attempt"]["status"] == "waiting")
    service.complete(account_id, attempt["id"], "fail")
    worker[2][0].join(timeout=5)
    row = service.view()["accounts"][0]
    assert row["signed_in"] and row["attempt"]["status"] == "error"
    assert "private provider diagnostic" not in json.dumps(row)


@pytest.mark.parametrize("value", ["https://evil.invalid/?code=x", "code\nsecond-code", "", "https://antigravity.google/oauth-callback?code=x&state=wrong"])
def test_submitted_code_rejects_wrong_origin_state_or_terminal_injection(value):
    with pytest.raises(ValueError):
        _native.submitted_code(value, "https://accounts.google.com/o/oauth2/auth?state=expected")


def test_native_client_binding_is_checked_before_showing_url():
    with pytest.raises(ValueError, match="does not match"):
        _native._authorization_url("https://accounts.google.com/o/oauth2/auth?client_id=other", "configured")
