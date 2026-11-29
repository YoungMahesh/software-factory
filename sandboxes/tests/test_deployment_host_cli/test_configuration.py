"""Explicit configuration refresh preserves structured credentials and literal strings."""

import base64
import json

from sandbox.app_deploy._config import serialize_dotenv
from sandbox.deployment_cli._operator import main
from sandbox.deployment_host import DeploymentStore, SnapshotStore


def test_refresh_round_trips_json_quotes_backslashes_and_private_key(monkeypatch, tmp_path):
    monkeypatch.setenv("FACTORY_DEPLOYMENT_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("FACTORY_DEPLOYMENT_SNAPSHOT_DIR", str(tmp_path / "snapshots"))
    private = "-----BEGIN TEST PRIVATE KEY-----\nnot-a-real-key\n-----END TEST PRIVATE KEY-----\n"
    profiles = json.dumps([{"name": "test", "token_id": "fake-id", "token_secret": "fake-secret"}])
    values = {"MODAL_TOKENS": profiles, "CUSTOM_KEY": 'literal "quotes" \\path ${UNCHANGED}',
              "RESOURCE_PLANE_SSH_PRIVATE_KEY_B64": base64.b64encode(private.encode()).decode()}
    source = tmp_path / "refresh.env"
    source.write_text(serialize_dotenv(values))
    assert main(["refresh-config", str(source)]) == 0
    config_id = DeploymentStore().control_status()["active_config"]
    restored = SnapshotStore().get(config_id)
    assert json.loads(restored["MODAL_TOKENS"]) == json.loads(profiles)
    assert restored["CUSTOM_KEY"] == values["CUSTOM_KEY"]
    assert restored["RESOURCE_PLANE_SSH_PRIVATE_KEY"] == private
    assert "RESOURCE_PLANE_SSH_PRIVATE_KEY_B64" not in restored
