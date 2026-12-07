"""Antigravity's numeric quota API and an isolated native Hydrogen Low ping."""

from datetime import timedelta
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import httpx
from pydantic import ValidationError

from shared.antigravity_client import ANTIGRAVITY_CLIENT_ID, ANTIGRAVITY_CLIENT_SECRET

from ._models import QuotaError, QuotaNumbers, Window, utc_now

MODEL = "gemini-4-hydrogen-low"
QUOTA_ORIGINS = ("https://daily-cloudcode-pa.googleapis.com", "https://cloudcode-pa.googleapis.com")


def configured_profiles(store=None) -> list[tuple[str, object]]:
    if store is not None or os.environ.get("FACTORY_BACKEND_LOCAL") == "1":
        from sandbox.antigravity import host_profiles
        try:
            accounts = host_profiles(store)
        except ValueError as exc:
            raise QuotaError(str(exc)) from None
        if not accounts:
            raise QuotaError("No Antigravity accounts are signed in. Open Antigravity Profiles.")
        return accounts
    try:
        entries = json.loads(os.environ.get("ANTIGRAVITY_TOKENS", "[]"))
        if not isinstance(entries, list) or not entries:
            raise ValueError
        result = []
        for index, entry in enumerate(entries):
            if isinstance(entry, str):
                name, token = f"Account {index + 1}", entry
            elif isinstance(entry, dict):
                name = entry.get("name") or f"Account {index + 1}"
                token = entry.get("token") or entry.get("refresh_token")
            else:
                raise ValueError
            if not isinstance(name, str) or not isinstance(token, str) or not token:
                raise ValueError
            result.append((name, token))
        if len({name for name, _ in result}) != len(result):
            raise ValueError
        return result
    except (ValueError, TypeError):
        raise QuotaError("ANTIGRAVITY_TOKENS must contain uniquely named profiles with refresh tokens") from None


def _window(bucket: dict) -> Window:
    fraction = bucket.get("remainingFraction")
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)):
        raise ValueError
    window = Window(remaining_pct=fraction * 100, reset_at=bucket.get("resetTime"))
    if window.remaining_pct < 100 and window.reset_at is None:
        raise ValueError
    return window


def parse_numbers(summary: dict) -> QuotaNumbers:
    """Never substitute a weekly bucket or model-catalog estimate for five-hour data."""
    try:
        groups = [g for g in summary["groups"] if "gemini" in g["displayName"].lower()]
        if len(groups) != 1:
            raise ValueError
        buckets = groups[0]["buckets"]
        five = [b for b in buckets if b.get("bucketId") == "gemini-5h" or b.get("window") == "5h"]
        week = [b for b in buckets if b.get("bucketId") == "gemini-weekly" or b.get("window") == "weekly"]
        if len(five) != 1 or len(week) != 1 or five[0] is week[0]:
            raise ValueError
        return QuotaNumbers(five_hour=_window(five[0]), weekly=_window(week[0]))
    except (KeyError, TypeError, AttributeError, ValueError, ValidationError):
        raise QuotaError("Antigravity did not return valid, separate Gemini five-hour and weekly quota numbers") from None


class AntigravityProfile:
    def __init__(self, refresh_token):
        self.source = refresh_token if hasattr(refresh_token, "access_token") else None
        self.refresh_token = refresh_token if isinstance(refresh_token, str) else None
        self.token = None

    def _access_token(self):
        if self.source:
            try:
                self.token = self.source.access_token()
                return
            except (ValueError, KeyError) as exc:
                raise QuotaError(str(exc)) from None
        client_id, client_secret = ANTIGRAVITY_CLIENT_ID, ANTIGRAVITY_CLIENT_SECRET
        with httpx.Client(timeout=15) as client:
            try:
                response = client.post("https://oauth2.googleapis.com/token", data={
                    "client_id": client_id, "client_secret": client_secret,
                    "refresh_token": self.refresh_token, "grant_type": "refresh_token",
                })
                response.raise_for_status()
                self.token = response.json()["access_token"]
                if not isinstance(self.token, str) or not self.token:
                    raise ValueError
            except (httpx.HTTPError, ValueError, KeyError):
                raise QuotaError("Antigravity OAuth token refresh failed") from None

    def fetch_numbers(self) -> QuotaNumbers:
        self._access_token()
        with httpx.Client(timeout=15) as client:
            for origin in QUOTA_ORIGINS:
                try:
                    response = client.post(f"{origin}/v1internal:retrieveUserQuotaSummary", json={}, headers={
                        "Authorization": f"Bearer {self.token}",
                        "User-Agent": "antigravity/hub/2.9.1 linux/amd64",
                    })
                    response.raise_for_status()
                    return parse_numbers(response.json())
                except (httpx.HTTPError, ValueError, QuotaError):
                    continue
        raise QuotaError("Antigravity quota fetch failed: five-hour and weekly numbers are unavailable")

    def ping(self) -> None:
        # Native CLI resolves Hydrogen Low correctly; no guessed internal model IDs.
        self._run_cli("Reply hi only. Do not use tools.", "Antigravity Hydrogen Low dummy request failed")

    def generate(self, prompt: str, model: str = MODEL, effort: str = "low") -> str:
        """One tool-less completion for the Writing Model."""
        if self.token is None:
            self._access_token()
        return self._run_cli(prompt, "Antigravity Writing Model request failed", model=model, effort=effort)

    def _run_cli(self, prompt: str, failure: str, *, model: str = MODEL, effort: str = "low") -> str:
        try:
            with self.source.runtime() if self.source else nullcontext((None, None)) as (credentials, save):
                return self._run_with_credentials(prompt, failure, credentials, save, model=model, effort=effort)
        except (ValueError, KeyError):
            raise QuotaError("Antigravity credentials changed or require sign-in. Open Antigravity Profiles.") from None

    def _run_with_credentials(self, prompt, failure, credentials, save, *, model: str = MODEL, effort: str = "low"):
        with TemporaryDirectory(prefix="quota-antigravity-") as directory:
            home = Path(directory)
            auth_dir = home / ".gemini" / "antigravity-cli"
            auth_dir.mkdir(parents=True, mode=0o700)
            auth = auth_dir / "antigravity-oauth-token"
            auth.write_text(json.dumps({"auth_method": "consumer", "token": {
                "access_token": credentials.access_token if credentials else self.token,
                "refresh_token": credentials.refresh_token if credentials else self.refresh_token,
                "token_type": "Bearer", "expiry": (utc_now() + timedelta(minutes=5)).isoformat(),
            }}))
            auth.chmod(0o600)
            try:
                result = subprocess.run([
                    "antigravity", "--model", model, "--effort", effort, "--mode", "plan",
                    "--disable-slash-commands", "--print-timeout", "60s", "--print", prompt,
                ], cwd=home, env={"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
                                 "HOME": str(home), "AGY_CLI_DISABLE_AUTO_UPDATE": "1"},
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=75, check=False)
                if result.returncode:
                    raise QuotaError(failure)
                return result.stdout.decode("utf-8", "replace")
            except (OSError, subprocess.TimeoutExpired):
                raise QuotaError("Antigravity request could not complete within its timeout") from None
            finally:
                if save:
                    try:
                        save(json.loads(auth.read_text()))
                    except (OSError, ValueError, KeyError, TypeError):
                        raise QuotaError("Antigravity runtime credentials could not be saved safely. Retry or sign in again.") from None
