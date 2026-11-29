"""Transfer real snapshot contents without writing credentials to tool output."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Callable
import zipfile


DIRECTORIES = {"dashboard-deploys": "dashboard", "resources-deploys": "resources", "docs-deploys": "docs"}
SNAPSHOT_NAME = re.compile(r"factory-config-[a-f0-9]{40}")


def canonical_configuration(values: dict[str, str]) -> bytes:
    omitted = {"SOFTWARE_FACTORY_COMMIT", "SOFTWARE_FACTORY_COMMIT_SHORT", "SOFTWARE_FACTORY_REF",
               "SOFTWARE_FACTORY_DIRTY", "DEPLOYMENT_FACTORY_CONFIG", "FACTORY_CONFIG_ID", "FACTORY_CONFIG_SECRET"}
    if not isinstance(values, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items()):
        raise ValueError("Configuration snapshot must contain string values")
    return json.dumps({k: v for k, v in values.items() if k not in omitted}, sort_keys=True,
                      separators=(",", ":")).encode()


def collect_records(root: Path) -> tuple[list[dict], dict, set[str]]:
    jobs, refs = [], set()
    for directory, kind in DIRECTORIES.items():
        for path in sorted((root / directory).glob("*.json")):
            record = json.loads(path.read_text())
            if record.get("deploy_id") != path.stem:
                raise ValueError(f"Deployment identity mismatch in {path.name}")
            jobs.append({"kind": kind, "record": record})
            for key in ("config_secret", "previous_config_secret"):
                name = record.get(key)
                if name:
                    if not SNAPSHOT_NAME.fullmatch(name):
                        raise ValueError("Invalid configuration snapshot reference")
                    refs.add(name)
    admission_path = root / "admission.json"
    admission = json.loads(admission_path.read_text()) if admission_path.exists() else {}
    if admission.get("owner") not in (None, "deployment-backend-upgrade") or admission.get("active"):
        raise RuntimeError("Deployment maintenance and activity must be drained before final export")
    terminal = {"ready", "failed", "partial"}
    if any(job["record"].get("status") not in terminal for job in jobs):
        raise RuntimeError("Finish or explicitly recover all deployment jobs before final export")
    return jobs, admission, refs


def read_encrypted_snapshot(name: str, recipient: str, identity: Path, *, app=None) -> dict[str, str]:
    """Attach a historical Secret to a short-lived process; return only ciphertext over its stdout."""
    import modal

    script = r'''import json, os, subprocess, sys
raw = os.environ.get("DEPLOYMENT_FACTORY_CONFIG")
if not raw:
    raise RuntimeError("Snapshot does not contain its immutable configuration")
values = json.loads(raw)
result = subprocess.run(["age", "--armor", "--recipient", sys.argv[1]],
    input=json.dumps(values,sort_keys=True,separators=(",",":")).encode(),
    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
if result.returncode:
    raise RuntimeError("Snapshot encryption failed")
sys.stdout.write(result.stdout.decode("ascii"))
'''
    image = modal.Image.debian_slim(python_version="3.12").apt_install("age")
    sandbox = modal.Sandbox.create("python", "-c", script, recipient, image=image,
                                   secrets=[modal.Secret.from_name(name)], app=app, timeout=120)
    try:
        encrypted = sandbox.stdout.read()
        sandbox.wait()
        if sandbox.returncode:
            raise RuntimeError(f"Could not export historical configuration {name}")
        result = subprocess.run(["age", "--decrypt", "--identity", str(identity)], input=encrypted.encode(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if result.returncode:
            raise RuntimeError("Could not decrypt historical configuration with the supplied identity")
        values = json.loads(result.stdout)
        expected = "factory-config-" + hashlib.sha256(canonical_configuration(values)).hexdigest()[:40]
        if expected != name:
            raise ValueError(f"Historical snapshot identity mismatch: {name}")
        return values
    finally:
        sandbox.terminate()


def build_export(root: Path, snapshot_reader: Callable[[str], dict[str, str]]) -> tuple[bytes, dict]:
    jobs, admission, refs = collect_records(root)
    output = io.BytesIO()
    manifest = {"schema_version": 1, "jobs": jobs, "admission": {"owner": None},
                "legacy_admission": {**admission, "owner": None},
                "legacy_controller_fence": admission.get("owner"),
                "control": {"enabled": False, "submissions_enabled": False}}
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
        for name in sorted(refs):
            values = snapshot_reader(name)
            content = canonical_configuration(values)
            if "factory-config-" + hashlib.sha256(content).hexdigest()[:40] != name:
                raise ValueError(f"Historical snapshot identity mismatch: {name}")
            archive.writestr(f"snapshots/{name}.json", content)
    return output.getvalue(), {"jobs": len(jobs), "snapshots": len(refs)}


def export_modal_deployments(output: Path | str, *, recipient: str, identity: Path | str,
                             volume_name: str = "factory-deployment-state-v1", require_fenced: bool = True) -> dict:
    """Export a drained legacy controller to an age-encrypted archive, preserving historical snapshots."""
    import modal
    from sandbox.state_cli import export_modal_volume_to_dir

    target, key = Path(output), Path(identity)
    if target.exists():
        raise FileExistsError("Export destination already exists")
    if not key.is_file():
        raise FileNotFoundError("An age decryption identity file is required")
    with tempfile.TemporaryDirectory(prefix="factory-deployment-export-") as directory:
        root = Path(directory)
        root.chmod(0o700)
        volume = modal.Volume.from_name(volume_name, create_if_missing=False)
        export_modal_volume_to_dir(volume, root)
        _, admission, _ = collect_records(root)
        if require_fenced and admission.get("owner") != "deployment-backend-upgrade":
            raise RuntimeError("Pause the legacy controller with its upgrade gate before final export")
        with modal.App("factory-deployment-export").run() as app:
            payload, summary = build_export(root, lambda name: read_encrypted_snapshot(name, recipient, key, app=app))
        encrypted = subprocess.run(["age", "--recipient", recipient], input=payload,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if encrypted.returncode:
            raise RuntimeError("Could not encrypt the deployment export")
        target.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encrypted.stdout)
        return summary


def fence_legacy_controller() -> None:
    """Close legacy job admission and verify every deployment worker has finished."""
    import modal

    state = modal.Function.from_name("sandbox-deployment-backend", "deployment_state_operation")
    state.remote("begin_upgrade", (), {})
    try:
        for name in ("run_dashboard_deploy", "run_resources_deploy", "run_docs_deploy", "queue_dashboard_deploy"):
            stats = modal.Function.from_name("sandbox-deployment-backend", name).get_current_stats()
            if stats.num_running_inputs or stats.backlog:
                raise RuntimeError("Wait for legacy deployment workers and queued calls to finish")
    except Exception:
        state.remote("open_admission", ("deployment-backend-upgrade",), {})
        raise
