"""Launch, pairing, and SSH contracts for unconditional T3 Code."""

import io
import os
from pathlib import Path
import tempfile
from unittest.mock import MagicMock, patch

from shared.image import DEFAULT_T3_USAGE_VOLUME, T3_STORAGE_MOUNT_PATH


def test_print_access_info_shows_pairing_url_and_persistent_storage():
    from sandbox.main import print_access_info

    output = io.StringIO()
    with patch("sys.stdout", output):
        print_access_info(
            app_name="app", sandbox_name="app-1", t3_url="https://t3.example", t3_port=3775,
            t3_pair_url="https://t3.example/pair#token=abc", t3_qr_code="█▀▀█",
            t3_persist=True, cloudflare_enabled=False,
        )
    assert "https://t3.example/pair#token=abc" in output.getvalue()
    assert f"Persistent volume ({DEFAULT_T3_USAGE_VOLUME})" in output.getvalue()
    assert "█▀▀█" in output.getvalue()


def _launch(testing: bool = False):
    from sandbox.main import create_parser, run_sandbox_launch

    sandbox = MagicMock()
    sandbox.object_id = "sb-unconditional-t3"
    sandbox.poll.return_value = None
    sandbox.exec.return_value.wait.return_value = 0
    tunnel = MagicMock(url="https://t3.example")
    sandbox.tunnels.return_value = {3775: tunnel}
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / ".env").write_text("GH_TOKEN=dummy\nGH_ORG_NAME=example\n")
        parser = create_parser()
        args = parser.parse_args(["-r", "repo", *( ["--testing"] if testing else [] )])
        with (
            patch("modal.Sandbox.create", return_value=sandbox) as create,
            patch("modal.App.lookup"),
            patch("sandbox.main.build_sandbox_image") as build_image,
            patch("sandbox.main.load_ssh_pub_key", return_value="ssh-ed25519 dummy"),
            patch("sandbox.launcher._setup_t3", return_value=("https://t3.example/pair#token=x", "QR")),
            patch("sandbox.writing_model.apply_on_launch"),
            patch("sandbox.launcher.resolve_factory_credentials", return_value=MagicMock(gh_token="dummy", extra_env={})),
        ):
            run_sandbox_launch(args, repo_root=root)
        return create.call_args.kwargs, build_image


def test_normal_launch_gets_fixed_t3_environment_image_tunnel_and_volume():
    options, build_image = _launch()
    env = options["env"]
    assert env["ENABLE_T3"] == env["ENABLE_BROWSER"] == "1"
    assert env["T3_PORT"] == "3775"
    assert env["T3_SSH_HOST"] == env["SANDBOX_NAME"]
    assert env["FLAGS_enforce_kernel_ipv6_support"] == "false"
    assert env["ENABLE_T3_PERSISTENCE"] == "1"
    assert env["T3_USAGE_VOLUME"] == DEFAULT_T3_USAGE_VOLUME
    assert options["encrypted_ports"] == [3775]
    assert options["volumes"][T3_STORAGE_MOUNT_PATH]
    build_image.assert_called_once_with(modal_tooling=False, react_native=False, xfce=False)


def test_testing_launch_skips_t3_history_mount_and_sync():
    options, _ = _launch(testing=True)
    assert options["env"]["ENABLE_T3"] == "1"
    assert options["env"]["ENABLE_T3_PERSISTENCE"] == "0"
    assert T3_STORAGE_MOUNT_PATH not in options["volumes"]
