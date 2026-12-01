"""VPS wall-clock scheduler; provider credentials stay on Factory Backend."""

import base64
import json
import os
import time
import urllib.error
import urllib.request


TICK_SECONDS = 300  # The Factory Backend decides whether a tick is due; this only wakes it.


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def seconds_until_next_tick(now: float) -> float:
    return max(1, TICK_SECONDS - now % TICK_SECONDS)


def is_not_due(body: bytes) -> bool:
    try:
        return json.loads(body).get("skipped") == "not_due"
    except (ValueError, AttributeError):
        return False


def refresh() -> None:
    origin = os.environ["SANDBOX_CONTROL_PLANE_URL"].rstrip("/")
    if not (origin.startswith("https://") or origin.startswith("http://factory-backend:")):
        raise ValueError("Quota scheduler requires an HTTPS or factory-backend control plane origin")
    credentials = f"{os.environ['WEB_UI_USERNAME']}:{os.environ['WEB_UI_PASSWORD']}"
    request = urllib.request.Request(
        origin + "/api/quotas/refresh",
        data=b'{"source":"cron"}',
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(credentials.encode()).decode()},
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=60) as response:
            status, body = response.status, response.read()
        if status == 200 and is_not_due(body):
            return  # Most ticks are early for the configured interval; stay quiet about them.
        print(f"Quota refresher dispatched: HTTP {status}", flush=True)
    except urllib.error.HTTPError as exc:
        print(f"Quota refresher dispatch rejected: HTTP {exc.code}", flush=True)
    except (urllib.error.URLError, TimeoutError):
        print("Quota refresher dispatch failed: connection error or timeout", flush=True)


if __name__ == "__main__":
    while True:
        time.sleep(seconds_until_next_tick(time.time()))
        refresh()
