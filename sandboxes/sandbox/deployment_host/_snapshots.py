"""Protected immutable configuration snapshots addressed by their content hash."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

NAME = re.compile(r"^factory-config-([0-9a-f]{40})$")
CONFIG_KEY = "DEPLOYMENT_FACTORY_CONFIG"
PROVENANCE = {"SOFTWARE_FACTORY_COMMIT", "SOFTWARE_FACTORY_COMMIT_SHORT", "SOFTWARE_FACTORY_REF", "SOFTWARE_FACTORY_DIRTY",
              CONFIG_KEY, "FACTORY_CONFIG_ID", "FACTORY_CONFIG_SECRET"}


class SnapshotStore:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or os.environ.get("FACTORY_DEPLOYMENT_SNAPSHOT_DIR", "/snapshots"))
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)

    @staticmethod
    def _encode(values: dict[str, str]) -> tuple[str, bytes]:
        if not isinstance(values, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in values.items()):
            raise ValueError("Configuration snapshot must be a string-to-string mapping.")
        clean = {key: value for key, value in values.items() if key not in PROVENANCE}
        if CONFIG_KEY in values:
            try:
                decoded = json.loads(values[CONFIG_KEY])
            except (TypeError, json.JSONDecodeError) as exc:
                raise ValueError("Legacy snapshot has an invalid configuration payload.") from exc
            if not isinstance(decoded, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in decoded.items()):
                raise ValueError("Legacy snapshot has an invalid configuration payload.")
            expected = json.dumps(decoded, sort_keys=True, separators=(",", ":"))
            if values[CONFIG_KEY] != expected:
                raise ValueError("Legacy snapshot configuration is not canonical.")
            clean = decoded
        raw = json.dumps(clean, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(raw).hexdigest()
        if CONFIG_KEY in values and values.get("FACTORY_CONFIG_ID") != digest:
            raise ValueError("Legacy snapshot content hash does not match its identity.")
        return f"factory-config-{digest[:40]}", raw

    def put(self, values: dict[str, str]) -> str:
        identity, raw = self._encode(values)
        target = self.root / f"{identity}.json"
        if target.exists():
            if target.read_bytes() != raw:
                raise ValueError(f"Snapshot identity collision or corrupt snapshot: {identity}")
            return identity
        fd, temp_name = tempfile.mkstemp(prefix=".snapshot-", dir=self.root)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, target)
            target.chmod(0o600)
        finally:
            if os.path.exists(temp_name): os.unlink(temp_name)
        return identity

    def get(self, identity: str) -> dict[str, str]:
        if not NAME.fullmatch(identity):
            raise ValueError(f"Invalid snapshot identity: {identity}")
        path = self.root / f"{identity}.json"
        try:
            raw = path.read_bytes()
        except FileNotFoundError as exc:
            raise KeyError(identity) from exc
        try:
            values = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Snapshot is not valid JSON: {identity}") from exc
        actual, canonical = self._encode(values)
        if actual != identity or canonical != raw:
            raise ValueError(f"Snapshot integrity check failed: {identity}")
        return values

    def list_ids(self) -> list[str]:
        result = []
        for path in self.root.glob("factory-config-*.json"):
            identity = path.name[:-5]
            if NAME.fullmatch(identity):
                result.append(identity)
        return sorted(result)
