"""Runs `projects detect` on a local project against a manifest holding the given features.

Usage: detect-scaffold.py <project-dir> '<json: feature id -> version>'. Prints the report as JSON. It
reads nothing from GitHub: the checkout is the local directory, and the manifest lives in memory.
"""

import json
import shutil
import sys
from pathlib import Path

from sandbox.config_store import StoredCommit, StoredFile
from sandbox.projects._commands import detect_project
from sandbox.projects._detect import report_as_dict
from sandbox.projects._github import RemoteProjectRevision
from sandbox.projects._manifest import ProjectManifestStore, serialize_manifest
from sandbox.projects._registry import load_registry

COMMIT = "a" * 40


class MemoryStore:
    def __init__(self, features):
        entries = {name: {"version": version, "verified_commit": COMMIT} for name, version in features.items()}
        self.file = StoredFile("projects/my-app/features.yml", serialize_manifest(entries), "sha-1")

    def read(self, path):
        return self.file

    def write(self, path, content, message, *, expected_sha=None):
        raise AssertionError("detect is read-only")


project, features = Path(sys.argv[1]), json.loads(sys.argv[2])
report = detect_project(
    owner="my-org", repo="my-app", revision=RemoteProjectRevision("main", COMMIT),
    manifests=ProjectManifestStore(MemoryStore(features)), registry=load_registry(),
    fetch=lambda commit, destination: shutil.copytree(project, destination, dirs_exist_ok=True),
)
print(json.dumps(report_as_dict(report)))
