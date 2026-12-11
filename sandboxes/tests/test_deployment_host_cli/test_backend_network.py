"""The Deployment Backend install creates the shared Docker network when it is missing and keeps an existing one."""

import subprocess

import pytest

from sandbox.deployment_cli._infra import NETWORK_PREFLIGHT


@pytest.mark.parametrize(
    ("network_present", "expect_create"),
    [("1", False), ("0", True)],
    ids=["existing-network-is-kept", "missing-network-is-created"],
)
def test_the_backend_install_creates_dbhost_network_only_when_it_is_missing(tmp_path, network_present, expect_create):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    fake_docker = bin_dir / "docker"
    fake_docker.write_text(
        "#!/bin/sh\n"
        'echo "$*" >> "$DOCKER_LOG"\n'
        'if [ "$1 $2" = "network inspect" ]; then [ "$NETWORK_PRESENT" = 1 ]; exit $?; fi\n'
        "exit 0\n"
    )
    fake_docker.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "DOCKER_LOG": str(log), "NETWORK_PRESENT": network_present}

    result = subprocess.run(
        ["/bin/sh", "-c", NETWORK_PREFLIGHT + "true"], env=env, capture_output=True, text=True, check=False,
    )

    assert result.returncode == 0, result.stderr
    calls = log.read_text().splitlines() if log.exists() else []
    assert "network inspect dbhost-network" in calls
    assert ("network create dbhost-network" in calls) is expect_create
