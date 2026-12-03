"""Pins the text of the monolithic `shared/startup.sh` (ADR 0150 decision 5, ADR 0148 decision 7).

`fixtures/startup/startup_monolithic.sh.txt` is `git show origin/main:sandboxes/shared/startup.sh` taken before the
optional blocks moved into `shared/startup.d/`. Historical Filesystem Snapshots still run a script like it, and the
split is mechanical: the stage files and the dispatch lines of the new script must reproduce this text."""

from pathlib import Path

SANDBOXES = Path(__file__).resolve().parents[2]
OLD_STARTUP = SANDBOXES / "tests" / "fixtures" / "startup" / "startup_monolithic.sh.txt"


def test_startup_script_is_still_the_monolithic_pin():
    assert (SANDBOXES / "shared" / "startup.sh").read_text(encoding="utf-8") == OLD_STARTUP.read_text(encoding="utf-8")
