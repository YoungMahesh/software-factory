"""Stage task-scoped Provider credentials into an isolated T3 state directory."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sandbox.agent_config._compiler import (
    CLAUDE_PATH, CLAUDE_SETTINGS_PATH, CODEX_PATH, OPENCODE_PATH, T3_DEFAULTS_PATH,
    compile_files,
)
from sandbox.providers import host_signin_files, with_automation

_FILES = host_signin_files()
_PROVIDER = {row.id: row.automation.binary for row in with_automation()}
_T3_DRIVER = {row.id: row.automation.driver for row in with_automation()}
# Every automation driver except Codex's, which _base_settings disables under its own key and each
# Codex instance re-enables; then the T3 drivers Factory never uses.
_DISABLED = tuple(row.automation.driver for row in with_automation() if row.id != "codex") + (
    "cursor", "grok", "fx", "kiro", "muse", "pi")
RUN_DEFAULT_FILES = {
    path: Path("agent-defaults") / path.lstrip("/")
    for path in (CODEX_PATH, CLAUDE_PATH, CLAUDE_SETTINGS_PATH, OPENCODE_PATH)
}
_OPENCODE_SIGN_IN_ID = "opencode"
_USAGE_DRIVERS = ("claudeAgent", "codex")


class OrchestrationSpecUnavailable(RuntimeError):
    """The Factory Backend could not provide the effective run defaults."""


def _get(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def _safe_id(value: str) -> bool:
    return bool(value and len(value) <= 128 and value[0].isalnum()
                and all(char.isalnum() or char in "_-" for char in value))


class RuntimeCredentials:
    """Lease host Sign-ins and materialize only the task's available selections.

    ``save`` must be called after the container has stopped or been quiesced. State is
    deliberately retained on exit so interrupted runs can be recovered.
    """

    def __init__(self, factory_store, task, run_id, state_directory: Path, ttl_seconds: int, run=None):
        self.factory_store = factory_store
        self.task = task
        self.run_id = str(run_id)
        self.state_directory = Path(state_directory).resolve()
        self.ttl_seconds = int(ttl_seconds)
        self.unavailable: list[dict[str, str]] = []
        self._leases: dict[tuple[str, str], Any] = {}
        self._antigravity: dict[str, tuple[Any, Any, Any]] = {}
        self._opencode: dict[str, str] = {}
        self._resolved: dict[tuple[str, str], str] = {}
        self._quota_keys: dict[tuple[str, str], str] = {}
        self.exhausted_quotas: set[tuple[str, str]] = set()
        self._stack = ExitStack()
        self._entered = False
        self.run = run
        self._selections = list(_get(task, "models", []) or [])
        for role in ("orchestrator", "subagent"):
            selected = _get(run, role) if run is not None else None
            if selected is not None and selected not in self._selections:
                self._selections.append(selected)

    def __enter__(self):
        self._entered = True
        try:
            self.state_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._secure_dir(self.state_directory)
            settings = self._base_settings()
            for entry in self._selections:
                provider = _get(entry, "provider")
                sign_in_id = _get(entry, "sign_in_id")
                if provider not in _PROVIDER or not isinstance(sign_in_id, str) or not sign_in_id:
                    self._mark_unavailable(entry, "Invalid saved Sign-in selection")
                    continue
                try:
                    if not _safe_id(sign_in_id):
                        raise ValueError("Invalid Sign-in identifier")
                    instance_id = self._prepare_entry(provider, sign_in_id)
                    self._resolved[(provider, sign_in_id)] = instance_id
                except Exception:
                    self._mark_unavailable(entry, "Saved Sign-in is unavailable")
                    continue
                settings["providerInstances"][instance_id] = self._instance_config(provider, instance_id, sign_in_id)
            selected = _get(self.run, "subagent") if self.run is not None else None
            run_instance_id = None
            if selected is not None:
                run_instance_id = self._resolved.get(
                    (_get(selected, "provider"), _get(selected, "sign_in_id"))
                )
            self._stage_agent_defaults(run_instance_id)
            settings.update(self._t3_defaults)
            self._write_json(self.state_directory / "t3" / "userdata" / "settings.json", settings)
            self.exhausted_quotas = self._known_exhausted_quotas()
            return self
        except Exception:
            self._stack.close()
            self._entered = False
            raise

    def __exit__(self, *_):
        # Releasing reservations never removes staged data: recovery needs its state.
        self._stack.close()
        self._entered = False

    def retain_reservations(self):
        """Keep durable reservations until explicit recovery confirms termination."""
        for lease in self._leases.values():
            lease.release_allowed = False
            lease.store.hold_reserved(lease.sign_in_id, lease.token)

    def selection(self, entry) -> dict[str, Any]:
        provider = _get(entry, "provider")
        sign_in_id = _get(entry, "sign_in_id")
        if provider not in _PROVIDER or (provider, sign_in_id) not in self._active_keys():
            raise ValueError("Provider selection is unavailable")
        result = {"instanceId": self._resolved[(provider, sign_in_id)], "model": _get(entry, "model")}
        options = _get(entry, "options", {})
        result["options"] = options
        return result

    def quota_key(self, entry) -> tuple[str, str]:
        """Return the shared quota identity for an attempted or skipped Provider Sign-in."""
        provider = str(_get(entry, "provider") or "")
        sign_in_id = str(_get(entry, "sign_in_id") or "")
        return provider, self._quota_keys.get((provider, sign_in_id), sign_in_id)

    def _active_keys(self):
        return {(provider, sign_in_id) for provider, sign_in_id in self._leases} | {
            ("antigravity", key) for key in self._antigravity
        } | {("opencode", key) for key in self._opencode}

    def _known_exhausted_quotas(self) -> set[tuple[str, str]]:
        getter = getattr(self.factory_store, "get_quota_state", None)
        if not callable(getter):
            return set()
        try:
            state = getter()
            profiles = getattr(state, "profiles", None) or []
        except Exception:
            return set()
        now_ts = datetime.now(timezone.utc).timestamp()
        exhausted: set[tuple[str, str]] = set()
        for row in profiles:
            quota = getattr(row, "quota", None)
            if quota is None:
                continue
            windows = (getattr(quota, "five_hour", None), getattr(quota, "weekly", None))
            is_exhausted = any(
                w is not None and getattr(w, "remaining_pct", 100) <= 0
                and getattr(w, "reset_at", None) is not None
                and w.reset_at.timestamp() > now_ts
                for w in windows
            )
            if not is_exhausted:
                continue
            provider = str(getattr(row, "provider", "") or "")
            for candidate in (getattr(row, "profile", None), getattr(row, "display_name", None)):
                if isinstance(candidate, str) and candidate.strip():
                    exhausted.add((provider, candidate.strip().lower()))
        return exhausted

    def _prepare_entry(self, provider, sign_in_id):
        key = (provider, sign_in_id)
        if provider == "opencode":
            return self._prepare_opencode(sign_in_id)
        if provider in _FILES:
            if key not in self._leases:
                from sandbox.host_signins import HostSignIns, HostSignInStore
                database = getattr(self.factory_store, "database", None)
                store = HostSignInStore(database if database is not None else str(self.factory_store.db_path))
                service = HostSignIns(store)
                cm = service.reserve(sign_in_id, self.run_id, self.ttl_seconds)
                lease = self._stack.enter_context(cm)
                if lease.provider != provider:
                    raise ValueError("Sign-in provider does not match task")
                record = store.get(sign_in_id)
                account = (record or {}).get("account")
                self._quota_keys[key] = account.strip().lower() if isinstance(account, str) and account.strip() else sign_in_id
                self._stage_host_lease(lease)
                self._leases[key] = lease
            return "host-" + sign_in_id
        return self._prepare_antigravity(sign_in_id)

    def _stage_host_lease(self, lease):
        home = self.state_directory / "profiles" / lease.sign_in_id
        self._secure_dir(home)
        if getattr(lease, "reattached", False) and all((home / name).exists() for name in _FILES[lease.provider]):
            self._validate_auth(lease.provider, {name: self._read_regular(home / name) for name in _FILES[lease.provider]})
            return
        self._validate_auth(lease.provider, lease.files)
        for filename, data in lease.files.items():
            if filename not in _FILES[lease.provider]:
                raise ValueError("Unexpected credential file")
            self._write_bytes(home / filename, data)

    def _prepare_opencode(self, selected):
        """Reuse the one host-held OpenCode Go Sign-in; never create another secret store."""
        if selected != _OPENCODE_SIGN_IN_ID:
            raise ValueError("OpenCode Sign-in is unavailable")
        if selected in self._opencode:
            return self._opencode[selected]
        from sandbox.opencode import SignInService

        try:
            service = SignInService(self.factory_store)
            view = service.view().get("sign_in") or {}
            key = service.export()
        except Exception:
            raise ValueError("OpenCode Sign-in is unavailable") from None
        if view.get("status") != "signed_in" or not key or "\n" in key or "\r" in key:
            raise ValueError("OpenCode Sign-in is unavailable")
        # Docker reads this env-file when it starts T3; the key never enters an API response.
        self._write_bytes(
            self.state_directory / "opencode.env",
            f"OPENCODE_GO_API_KEY={key}\n".encode(),
            mode=0o600,
        )
        self._quota_keys[("opencode", selected)] = _OPENCODE_SIGN_IN_ID
        self._opencode[selected] = _OPENCODE_SIGN_IN_ID
        return _OPENCODE_SIGN_IN_ID

    def _prepare_antigravity(self, selected):
        if selected in self._antigravity:
            return self._antigravity[selected][0]
        from sandbox.antigravity import host_profiles
        profiles = host_profiles(self.factory_store)
        match_pair = next(((quota_key, source) for quota_key, source in profiles
                           if selected in {source.account_id, source.instance_id}), None)
        if match_pair is None or not match_pair[1].signed_in:
            raise ValueError("Antigravity Sign-in is unavailable")
        quota_key, match = match_pair
        cm = match.runtime()
        credentials, save = self._stack.enter_context(cm)
        instance_id = "agy-" + match.account_id
        digest = hashlib.sha256(instance_id.encode("utf-8")).hexdigest()
        base = self.state_directory / "t3" / "userdata" / "providers" / "antigravity" / digest / "antigravity-acp"
        self._secure_dir(base)
        expiry = datetime.fromtimestamp(credentials.expires_at, timezone.utc).isoformat().replace("+00:00", "Z") if credentials.expires_at else "2020-01-01T00:00:00Z"
        oauth = {"token": {"access_token": credentials.access_token or "placeholder", "token_type": "Bearer",
                            "refresh_token": credentials.refresh_token, "expiry": expiry}, "auth_method": "consumer"}
        token = {"client_id": credentials.client_id, "client_secret": credentials.client_secret,
                 "refresh_token": credentials.refresh_token, "token_uri": "https://oauth2.googleapis.com/token",
                 "scopes": ["https://www.googleapis.com/auth/cloud-platform",
                            "https://www.googleapis.com/auth/userinfo.email", "https://www.googleapis.com/auth/aicode"]}
        self._write_json(base / "settings.json", {"auth": {"type": "oauth-personal"}})
        self._write_json(base / "acp_token.json", token)
        self._write_json(base / "antigravity-oauth-token", oauth)
        cache = base / "cache"
        self._secure_dir(cache)
        self._write_json(cache / "acp-auth-state.json", {"methodId": "oauth-personal"})
        self._write_json(cache / "onboarding.json", {"consumerOnboardingComplete": False,
                                                       "enterpriseOnboardingComplete": False,
                                                       "onboardingComplete": False})
        self._quota_keys[("antigravity", selected)] = str(quota_key or match.account_id or selected).strip().lower()
        self._antigravity[selected] = (instance_id, base / "antigravity-oauth-token", save)
        return instance_id

    @staticmethod
    def _base_settings():
        disabled = {key: {"driver": key, "enabled": False} for key in _DISABLED}
        disabled["codex"] = {"driver": "codex", "enabled": False}
        return {"providerInstances": disabled, "defaultThreadEnvMode": "worktree",
                "autoResumeLimitedThreads": False, "snoozeLimitedThreads": False,
                "continueThreadsAfterServerUpdate": False}

    def _stage_agent_defaults(self, run_instance_id=None):
        try:
            spec, _ = self.factory_store.get_agent_config()
            run_selection = _get(self.run, "subagent") if self.run is not None else None
            compiled = compile_files(
                spec, run_selection=run_selection, run_instance_id=run_instance_id
            )
            t3_defaults = json.loads(compiled[T3_DEFAULTS_PATH])
        except Exception:
            raise OrchestrationSpecUnavailable("Orchestration Spec unavailable") from None
        # writingModelEntry is only the Development Sandbox startup wrapper for writing_model.py.
        t3_defaults.pop("writingModelEntry", None)
        for target, relative in RUN_DEFAULT_FILES.items():
            self._write_bytes(self.state_directory / relative, compiled[target].encode(), mode=0o644)
        self._t3_defaults = t3_defaults

    def _instance_config(self, provider, instance_id, sign_in_id):
        config = {}
        if provider == "codex":
            config.update(binaryPath="/usr/local/bin/codex", setupMode="existing", homePath=f"/state/profiles/{sign_in_id}")
        elif provider == "claude":
            config.update(binaryPath="/usr/local/bin/claude", homePath=f"/state/profiles/{sign_in_id}")
        elif provider == "opencode":
            return {"driver": _T3_DRIVER[provider], "enabled": True,
                    "binaryPath": "/usr/local/bin/opencode"}
        else:
            config["binaryPath"] = "/usr/local/bin/antigravity"
        entry = {"driver": _T3_DRIVER[provider], "enabled": True, "config": config}
        if _T3_DRIVER[provider] in _USAGE_DRIVERS:
            # T3 Code scans transcripts only with usage access; the Factory collects that usage (ADR 0156).
            entry["usageAccess"] = "allowed"
        return entry

    def save(self):
        """Persist provider rotations from the quiescent container using safe files only."""
        for (provider, sign_in_id), lease in self._leases.items():
            home = self.state_directory / "profiles" / sign_in_id
            expected = _FILES[provider]
            files = {name: self._read_regular(home / name) for name in expected}
            self._validate_auth(provider, files)
            lease.save(files)
        for _, (instance_id, path, save) in self._antigravity.items():
            raw = self._read_regular(path)
            data = self._decode_json(raw)
            token = data.get("token") if isinstance(data, dict) else None
            if not isinstance(token, dict) or not token.get("access_token") or not token.get("refresh_token"):
                raise ValueError("Antigravity runtime credential data is incomplete")
            save(data)

    @staticmethod
    def _validate_auth(provider, files):
        parsed = {name: RuntimeCredentials._decode_json(value) for name, value in files.items()}
        if provider == "codex":
            tokens = parsed["auth.json"].get("tokens")
            if not isinstance(tokens, dict) or not tokens.get("access_token") or not tokens.get("refresh_token"):
                raise ValueError("Codex runtime credential data is incomplete")
        else:
            creds = parsed[".credentials.json"]
            oauth = creds.get("claudeAiOauth") or creds.get("oauth") or creds
            if (not isinstance(oauth, dict) or not (oauth.get("accessToken") or oauth.get("access_token"))
                    or not (oauth.get("refreshToken") or oauth.get("refresh_token"))):
                raise ValueError("Claude runtime credential data is incomplete")

    @staticmethod
    def _decode_json(data):
        try:
            value = json.loads(data.decode("utf-8"))
        except Exception:
            raise ValueError("Runtime credential data is malformed") from None
        if not isinstance(value, dict):
            raise ValueError("Runtime credential data is malformed")
        return value

    def _read_regular(self, path):
        base = self.state_directory.resolve()
        self._assert_safe_path(path)
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(base):
            raise ValueError("Runtime credential file is missing or unsafe")
        return path.read_bytes()

    def _write_json(self, path, value):
        self._write_bytes(path, _json_bytes(value))

    def _write_bytes(self, path, value, *, mode=0o600):
        self._secure_dir(path.parent)
        self._assert_safe_path(path)
        if path.is_symlink():
            raise ValueError("Credential staging path is unsafe")
        descriptor, temporary = tempfile.mkstemp(prefix=".stage-", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(value)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, mode)
            try:
                os.chown(temporary, 10001, 10001)
            except PermissionError:
                if os.stat(temporary).st_uid != 10001:
                    raise RuntimeError("Cannot assign runtime file ownership") from None
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _secure_dir(self, path):
        resolved = self._assert_safe_path(path)
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        base = self.state_directory
        if not path.resolve().is_relative_to(base):
            raise ValueError("Credential staging directory is unsafe")
        for current in resolved:
            os.chmod(current, 0o700)
            try:
                os.chown(current, 10001, 10001)
            except PermissionError:
                if current.stat().st_uid != 10001:
                    raise RuntimeError("Cannot assign runtime credential directory ownership") from None

    def _assert_safe_path(self, path):
        base = self.state_directory
        try:
            relative = path.absolute().relative_to(base)
        except ValueError:
            raise ValueError("Credential staging path is unsafe") from None
        current = base
        ancestors = []
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("Credential staging path is unsafe")
            ancestors.append(current)
        return ancestors

    def _mark_unavailable(self, entry, reason):
        self.unavailable.append({"provider": str(_get(entry, "provider", "unknown")),
                                 "sign_in_id": str(_get(entry, "sign_in_id", ""))[:100],
                                 "reason": reason})
