"""Snapshot launches reserve fresh provider claims rather than inheriting them."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from sandbox import claude_profiles, codex_profiles
from sandbox.core import LaunchRequest
from sandbox.launcher import SandboxLauncher


@pytest.fixture
def launch_profiles(tmp_path, monkeypatch):
    sandbox = MagicMock(object_id="sb-new")
    sandbox.poll.return_value = None
    sandbox.tunnels.return_value = {}
    create = MagicMock(return_value=sandbox)
    monkeypatch.setattr("modal.Sandbox.create", create)
    monkeypatch.setattr("modal.App.lookup", MagicMock())
    monkeypatch.setattr("modal.Image.from_id", MagicMock())
    monkeypatch.setattr("sandbox._launcher_secrets.build_sandbox_secrets", lambda _: [])
    config = {"CODEX_PROFILE_VOLUME_PREFIX": "codex", "CLAUDE_PROFILE_VOLUME_PREFIX": "claude"}
    monkeypatch.setattr("sandbox.launcher.resolve_factory_credentials", lambda **kw:
                        SimpleNamespace(gh_token=None, extra_env=config))
    records, releases, reservations, volumes = {}, {}, {}, {}
    for provider, module, label in (("codex", codex_profiles, "A"), ("claude", claude_profiles, "C")):
        volume = MagicMock(object_id=f"vo-{provider}")
        volumes[f"{provider}-{label.lower()}"] = volume
        reservations[provider] = MagicMock(return_value={
            "prefix": provider, "label": label, "environment": "main", "volume_id": volume.object_id,
        })
        monkeypatch.setattr(f"sandbox.{provider}_login._launcher.reserve_sandbox", reservations[provider])
        records[provider] = MagicMock()
        releases[provider] = MagicMock(return_value=("cleared", None))
        monkeypatch.setattr(module.Profile, "record", records[provider])
        monkeypatch.setattr(module.Profile, "release", releases[provider])
        name = "prepare_profile" if provider == "codex" else "prepare_claude_profile"
        monkeypatch.setattr(f"sandbox.launcher.{name}", module.prepare_profile)
    monkeypatch.setattr("modal.Volume.from_name", lambda name, **kw: volumes[name])
    launcher = SandboxLauncher(repo_root=tmp_path, build_image_fn=MagicMock(),
                               load_pubkey_fn=lambda: "test-key", resolve_provenance_fn=lambda _: {})
    return SimpleNamespace(launcher=launcher, create=create, reservations=reservations,
                           records=records, releases=releases, volumes=volumes)


@pytest.mark.parametrize("from_snapshot", [None, "im-snapshot"])
@pytest.mark.parametrize("available", [(True, True), (True, False), (False, True), (False, False)])
def test_snapshot_and_fresh_launches_attach_available_profiles(launch_profiles, from_snapshot, available):
    setup = launch_profiles
    for provider, selected in zip(("codex", "claude"), available):
        if not selected:
            setup.reservations[provider].return_value = None
    running = setup.launcher.launch(LaunchRequest(
        name="new-sandbox", from_snapshot=from_snapshot, t3=True, no_t3_persist=True,
        profile="selected-modal-profile",
    ))
    options = setup.create.call_args.kwargs
    for provider, label, key, selected in (
        ("codex", "A", "CODEX_HOME", available[0]),
        ("claude", "C", "CLAUDE_CONFIG_DIR", available[1]),
    ):
        setup.reservations[provider].assert_called_once()
        assert setup.reservations[provider].call_args.args[1].profile == "selected-modal-profile"
        assert getattr(running.response, f"{provider}_profile") == (label if selected else None)
        home = f"/root/.{provider}-profile"
        if selected:
            assert options["env"][key] == home
            assert options["env"][f"{provider.upper()}_PROFILE"] == label
            volume = setup.volumes[f"{provider}-{label.lower()}"]
            volume.with_mount_options.assert_called_once_with(sub_path=f"/{provider}-home")
            assert options["volumes"][home] is volume.with_mount_options.return_value
            assert options["tags"][f"{provider}_attempt"] == running.sandbox_name
            setup.records[provider].assert_called_once_with(running.sandbox_name, "new-sandbox", "sb-new")
        else:
            assert home not in options["volumes"]
            assert key not in options["env"]
            setup.records[provider].assert_not_called()


def test_snapshot_without_t3_does_not_reserve_profiles(launch_profiles):
    setup = launch_profiles
    setup.launcher.launch(LaunchRequest(name="plain", from_snapshot="im-snapshot", t3=False))
    for reserve in setup.reservations.values():
        reserve.assert_not_called()


@pytest.mark.parametrize("failure", ["claude-reservation", "sandbox-creation"])
def test_failed_snapshot_launch_releases_new_claims(launch_profiles, failure):
    setup = launch_profiles
    if failure == "claude-reservation":
        setup.reservations["claude"].side_effect = RuntimeError("reservation failed")
    else:
        setup.create.side_effect = RuntimeError("creation failed")
    with pytest.raises(RuntimeError, match="failed"):
        setup.launcher.launch(LaunchRequest(name="new-sandbox", from_snapshot="im-snapshot",
                                          t3=True, no_t3_persist=True))
    reserved_name = setup.reservations["codex"].call_args.args[2]["instance_name"]
    setup.releases["codex"].assert_called_once_with(reserved_name)
    if failure == "sandbox-creation":
        setup.releases["claude"].assert_called_once_with(reserved_name)
    else:
        setup.create.assert_not_called()
    for record in setup.records.values():
        record.assert_not_called()
