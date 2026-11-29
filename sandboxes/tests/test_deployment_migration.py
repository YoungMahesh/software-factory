"""Migration preserves real configuration contents and never silently exports incomplete history."""

import hashlib
import io
import json
import zipfile

import pytest

from sandbox.deployment_migration._export import build_export, canonical_configuration, collect_records


def snapshot(values):
    return "factory-config-" + hashlib.sha256(canonical_configuration(values)).hexdigest()[:40]


def write_job(root, **updates):
    record = {"deploy_id": "dash-example", "status": "failed", "created_at": "2026-01-01T00:00:00Z",
              "updated_at": "2026-01-01T00:00:00Z", **updates}
    target = root / "dashboard-deploys" / "dash-example.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(record))
    return record


def test_export_preserves_actual_old_and_new_snapshots_and_original_job(tmp_path):
    old, new = {"CUSTOM_KEY": "old", "WEB_UI_PASSWORD": "previous-secret"}, {"CUSTOM_KEY": "new"}
    records = {snapshot(old): old, snapshot(new): new}
    record = write_job(tmp_path, config_secret=snapshot(new), previous_config_secret=snapshot(old))
    (tmp_path / "admission.json").write_text(json.dumps({"owner": "deployment-backend-upgrade", "active": {}}))
    payload, counts = build_export(tmp_path, records.__getitem__)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["jobs"] == [{"kind": "dashboard", "record": record}]
        assert manifest["admission"] == {"owner": None}
        assert manifest["legacy_admission"]["owner"] == "deployment-backend-upgrade"
        assert manifest["control"]["enabled"] is False
        assert json.loads(archive.read(f"snapshots/{snapshot(old)}.json")) == old
    assert counts == {"jobs": 1, "snapshots": 2}


def test_export_rejects_current_credentials_substituted_for_missing_history(tmp_path):
    old = {"CUSTOM_KEY": "old"}
    write_job(tmp_path, previous_config_secret=snapshot(old))
    with pytest.raises(ValueError, match="identity mismatch"):
        build_export(tmp_path, lambda name: {"CUSTOM_KEY": "current"})


@pytest.mark.parametrize("admission", [{"owner": "dash-running"}, {"active": {"ticket": "operation"}}])
def test_export_refuses_active_maintenance_or_activity(tmp_path, admission):
    write_job(tmp_path)
    (tmp_path / "admission.json").write_text(json.dumps(admission))
    with pytest.raises(RuntimeError, match="drained"):
        collect_records(tmp_path)


def test_export_refuses_unfinished_jobs_even_if_worker_claim_looks_stale(tmp_path):
    write_job(tmp_path, status="deploying")
    with pytest.raises(RuntimeError, match="explicitly recover"):
        build_export(tmp_path, lambda name: {})


def test_export_rejects_identity_and_path_like_snapshot_references(tmp_path):
    write_job(tmp_path, config_secret="../../secret")
    with pytest.raises(ValueError, match="snapshot reference"):
        build_export(tmp_path, lambda name: {})


def test_snapshot_digest_matches_existing_configuration_identity():
    from sandbox.deployments._configuration import encode_configuration

    values = {"CUSTOM_KEY": "value", "SOFTWARE_FACTORY_COMMIT": "a" * 40, "FACTORY_CONFIG_SECRET": "ignored"}
    assert snapshot(values) == "factory-config-" + encode_configuration(values)["FACTORY_CONFIG_ID"][:40]
