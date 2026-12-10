"""Filesystem boundary for registered Test Run artifacts."""
from __future__ import annotations
import os
from pathlib import Path
import re
import shutil

RUN_ID = re.compile(r"^trun_[A-Fa-f0-9]{24}$")
MEDIA_TYPES = {"report.json": "application/json", "video.mp4": "video/mp4", "screenshots/desktop.png": "image/png", "screenshots/mobile.png": "image/png", "logs/harness.log": "text/plain"}


class ArtifactStore:
    def __init__(self, root_dir):
        self.root = Path(os.environ.get("FACTORY_TESTING_REPORTS_DIR", Path(root_dir) / "testing-reports")).resolve()

    def path(self, run_id, name):
        if not RUN_ID.fullmatch(run_id) or name not in MEDIA_TYPES: return None
        base = (self.root / run_id).resolve()
        target = (base / name).resolve()
        try: target.relative_to(base)
        except ValueError: return None
        return target

    def delete(self, run_id):
        if not RUN_ID.fullmatch(run_id): raise ValueError("Invalid run id")
        target=(self.root/run_id).resolve()
        try: target.relative_to(self.root)
        except ValueError: raise ValueError("Invalid run id")
        shutil.rmtree(target, ignore_errors=True)
