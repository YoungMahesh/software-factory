"""Regenerate the dashboard Automation Run lifecycle projection."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sandbox.config import resolve_factory_root

from ._lifecycle import (
    DASHBOARD_LIFECYCLE_REL_PATH,
    check_dashboard_lifecycle,
    write_dashboard_lifecycle,
)


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m sandbox.automations",
        description="Write or check the dashboard Automation Run lifecycle JSON projection.",
    )
    parser.add_argument(
        "--check", action="store_true", help="report drift without writing"
    )
    args = parser.parse_args(argv)
    factory_root = root if root is not None else resolve_factory_root()

    if args.check:
        drift = check_dashboard_lifecycle(factory_root)
        if drift:
            print(drift, file=sys.stderr)
            return 1
        print("automation-run lifecycle projection is current")
        return 0

    if write_dashboard_lifecycle(factory_root):
        print(f"updated {DASHBOARD_LIFECYCLE_REL_PATH.as_posix()}")
    else:
        print("automation-run lifecycle projection is current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
