"""Command line entry point: ``python -m sandbox.docgen`` rewrites blocks, ``--check`` reports drift."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sandbox.config import resolve_factory_root
from sandbox.docgen import apply_blocks, check_blocks


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    """Run the generated-block command and return the process exit code."""
    parser = argparse.ArgumentParser(prog="python -m sandbox.docgen", description="Rewrite generated Markdown blocks.")
    parser.add_argument("--check", action="store_true", help="report stale or broken blocks without writing")
    args = parser.parse_args(argv)
    factory_root = root if root is not None else resolve_factory_root()

    if args.check:
        drifts = check_blocks(factory_root)
        if drifts:
            for drift in drifts:
                print(drift, file=sys.stderr)
            return 1
        print("generated blocks are current")
        return 0

    try:
        changed = apply_blocks(factory_root)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    for path in changed:
        print(f"updated {path.as_posix()}")
    if not changed:
        print("generated blocks are current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
