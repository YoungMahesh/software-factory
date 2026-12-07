"""CLI entry point for the Launch Options projection: ``python -m sandbox.launch_options [--check]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sandbox.config import resolve_factory_root

from ._manifest import DASHBOARD_MANIFEST_REL_PATH, check_dashboard_manifest, write_dashboard_manifest


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    """Write or check the dashboard Launch Options JSON projection."""
    parser = argparse.ArgumentParser(
        prog="python -m sandbox.launch_options",
        description="Write or check the dashboard Launch Options JSON projection.",
    )
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    args = parser.parse_args(argv)
    factory_root = root if root is not None else resolve_factory_root()

    if args.check:
        drift = check_dashboard_manifest(factory_root)
        if drift:
            print(drift, file=sys.stderr)
            return 1
        print("launch-options projection is current")
        return 0

    changed = write_dashboard_manifest(factory_root)
    if changed:
        print(f"updated {DASHBOARD_MANIFEST_REL_PATH.as_posix()}")
    else:
        print("launch-options projection is current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
