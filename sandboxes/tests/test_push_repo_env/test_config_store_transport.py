"""Central Config Store transport used by the repository environment push CLI."""

from __future__ import annotations

import json

from github_transport_support import (
    ScriptedTransport,
    json_response,
    route_config_store,
)
from scripts.push_repo_env import commit_to_env_store


def test_commit_to_env_store_creates_a_new_file_through_the_shared_seam():
    transport = ScriptedTransport(
        json_response({"message": "Not Found"}, status=404),
        json_response({"commit": {"sha": "abc123"}}, status=201),
    )
    with route_config_store(transport):
        sha = commit_to_env_store(
            owner="sFactory0",
            env_repo="config",
            path="env/my-app/default.env",
            content_bytes=b"SOPS_CIPHERTEXT",
            token="ghp_test",
        )
    assert sha == "abc123"
    put_body = json.loads(transport.requests[1].body)
    assert "chore(my-app): update default.env" in put_body["message"]
    assert transport.requests[1].headers["Authorization"] == "Bearer ghp_test"
