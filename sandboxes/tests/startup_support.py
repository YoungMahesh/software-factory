"""The startup script as one text: `startup.sh` with its stage scripts inlined where the phases run them.

`shared/startup.sh` keeps the parts that are not option-specific and runs the phases of `shared/startup.d/`. Many
tests assert on the text of the whole script, and a few run it under a fake root with `sed`. They read it through
`inlined_startup()`, which returns the script a monolithic `startup.sh` would be: the stage scripts, in the order
the registry runs them, replace the dispatch lines, and the dispatch header is dropped."""

from __future__ import annotations

import atexit
import re
import shutil
import tempfile
from pathlib import Path

from sandbox.launch_options import startup_stages
from shared.image import LOCAL_STARTUP_SCRIPT, LOCAL_STARTUP_STAGES_DIR

HEADER_BEGIN = "# --- startup stages (begin) ---\n"
HEADER_END = "# --- startup stages (end) ---\n"
DISPATCH_LINE = re.compile(r"run_startup_phase (?P<phase>[a-z]+)\n")

_cache: dict[str, Path] = {}


def phase_files(phase: str, stages_dir: Path = LOCAL_STARTUP_STAGES_DIR) -> list[Path]:
    """The stage scripts of one phase in the order the registry runs them."""
    return [stages_dir / stage.path for stage, _ in startup_stages() if stage.phase == phase]


def inline_stages(main_text: str, stages_dir: Path = LOCAL_STARTUP_STAGES_DIR) -> str:
    """Drops the dispatch header and replaces each `run_startup_phase NAME` line with that phase's stage scripts."""
    lines = main_text.splitlines(keepends=True)
    begin = lines.index(HEADER_BEGIN)
    end = lines.index(HEADER_END)
    assert lines[end + 1] == "\n", "the dispatch header is followed by one blank line"
    out: list[str] = []
    for line in [*lines[:begin], *lines[end + 2:]]:
        match = DISPATCH_LINE.fullmatch(line)
        if match is None:
            out.append(line)
            continue
        out.extend(path.read_text(encoding="utf-8") for path in phase_files(match["phase"], stages_dir))
    return "".join(out)


def inlined_startup_text() -> str:
    return inlined_startup().read_text(encoding="utf-8")


def inlined_startup() -> Path:
    """A file named `startup.sh` holding the whole script, written once per test run outside the repository."""
    if "path" not in _cache:
        directory = Path(tempfile.mkdtemp(prefix="inlined-startup-"))
        atexit.register(shutil.rmtree, directory, ignore_errors=True)
        path = directory / "startup.sh"
        path.write_text(inline_stages(LOCAL_STARTUP_SCRIPT.read_text(encoding="utf-8")), encoding="utf-8")
        _cache["path"] = path
    return _cache["path"]
