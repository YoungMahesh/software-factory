"""Shared fakes and fixture projects for Project Feature Manifest tests (no live GitHub or config store)."""

from __future__ import annotations

import json
import shutil
import tarfile
from io import BytesIO
from pathlib import Path

from sandbox.config_store import ConfigStoreHTTPError, StoredCommit, StoredFile

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40


class MemoryConfigStore:
    """Fake Central Config Store: many files, compare-and-swap writes, directory listing."""

    def __init__(self):
        self.files: dict[str, StoredFile] = {}
        self.writes: list[str] = []

    def read(self, path):
        return self.files.get(path)

    def write(self, path, content, message, *, expected_sha=None):
        current = self.files.get(path)
        if (current and expected_sha != current.sha) or (current is None and expected_sha is not None):
            raise ConfigStoreHTTPError(409, {"message": "sha mismatch"}, path)
        self.writes.append(path)
        sha = f"sha-{len(self.writes)}"
        self.files[path] = StoredFile(path, content, sha)
        return StoredCommit(path, sha, f"commit-{len(self.writes)}")

    def list_directory(self, path):
        names = sorted({key.split("/")[1] for key in self.files if key.startswith(path + "/")})
        return [{"name": name, "type": "dir"} for name in names]


def package_json(*dependencies: str, dev: tuple[str, ...] = ()) -> str:
    return json.dumps({
        "name": "my-app",
        "dependencies": {name: "1.0.0" for name in dependencies},
        "devDependencies": {name: "1.0.0" for name in dev},
    })


def write_tree(root: Path, files: dict[str, str]) -> Path:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def tarball(files: dict[str, str], top: str = "my-org-my-app-abc123") -> bytes:
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
        for name, content in files.items():
            data = content.encode("utf-8")
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            bundle.addfile(info, BytesIO(data))
    return buffer.getvalue()


# One fixture project per service: a client library declared AND imported by non-test source.
DATABASE_PROJECT = {
    "package.json": package_json("next", "pg", "drizzle-orm"),
    "src/db.ts": "import { Pool } from 'pg';\nimport { drizzle } from 'drizzle-orm/node-postgres';\nexport const pool = new Pool();\n",
}
AUTH_PROJECT = {
    "package.json": package_json("next", "better-auth"),
    "src/auth.ts": "import { betterAuth } from \"better-auth\";\nexport const auth = betterAuth({});\n",
}
STORAGE_PROJECT = {
    "package.json": package_json("next", "@aws-sdk/client-s3"),
    "src/files.ts": "import {\n  S3Client,\n  PutObjectCommand,\n} from '@aws-sdk/client-s3';\nexport const s3 = new S3Client({});\n",
}


def install_scaffold_packages(project: Path, registry, template: Path, *, payload_overrides: dict[str, str] | None = None) -> None:
    """What `pnpm install` leaves for a scaffold's `@repo/*` URL dependencies: each package under its workspace's
    node_modules, with the template's payload (or `payload_overrides`, path -> released content, for the web package)."""
    for manifest in sorted(project.glob("apps/*/package.json")):
        declared = json.loads(manifest.read_text(encoding="utf-8")).get("dependencies", {})
        for feature in registry.features.values():
            if feature.alias not in declared:
                continue
            package = manifest.parent / "node_modules" / feature.alias
            package.mkdir(parents=True)
            (package / "package.json").write_text(json.dumps({"name": feature.package, "version": feature.version}), encoding="utf-8")
            if feature.payload:
                shutil.copytree(template / feature.source / "payload", package / "payload")
                if feature.feature_id == "web":
                    for path, content in (payload_overrides or {}).items():
                        (package / "payload" / path).write_text(content, encoding="utf-8")
