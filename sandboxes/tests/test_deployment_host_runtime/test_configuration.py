"""Snapshot loading uses the host SnapshotStore and stable legacy identity rules."""

from sandbox.deployment_host._snapshots import SnapshotStore
from sandbox.deployments._configuration import configuration, snapshot_id, write_snapshot


def test_snapshot_store_round_trips_clean_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("FACTORY_DEPLOYMENT_SNAPSHOT_DIR", str(tmp_path))
    monkeypatch.setenv("FACTORY_DEPLOYMENT_HOST", "1")
    values = {
        "WEB_UI_USERNAME": "operator",
        "WEB_UI_PASSWORD": "secret",
        "SOFTWARE_FACTORY_COMMIT": "ignored-provenance",
        "FACTORY_CONFIG_SECRET": "ignored-wrapper",
    }
    identity = write_snapshot(values)
    assert identity == snapshot_id(values)
    assert SnapshotStore().get(identity) == {
        "WEB_UI_USERNAME": "operator",
        "WEB_UI_PASSWORD": "secret",
    }
    monkeypatch.setenv("FACTORY_DEPLOYMENT_CONFIG_ID", identity)
    assert configuration() == SnapshotStore().get(identity)
