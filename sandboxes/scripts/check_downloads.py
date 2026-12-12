#!/usr/bin/env python3
"""Check the external download registry for broken or slow sources.

Examples:
    python sandboxes/scripts/check_downloads.py --id t3-runtime
    python sandboxes/scripts/check_downloads.py --all --json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sandbox.downloads import (  # noqa: E402
    DEFAULT_MANIFEST,
    DownloadManifestError,
    Thresholds,
    check,
    failed,
    format_report,
    load,
    results_payload,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--id", action="append", dest="ids", help="Check one resource id; repeat for several.")
    parser.add_argument("--all", action="store_true", help="Check every resource (default when --id is omitted).")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable report.")
    parser.add_argument("--timeout", type=float, help="Per-request timeout in seconds.")
    parser.add_argument("--sample-seconds", type=float, help="Maximum time spent measuring one archive.")
    parser.add_argument("--min-bytes-per-second", type=float, help="Report an archive slower than this as slow.")
    parser.add_argument("--skip-images", action="store_true", help="Do not run docker manifest checks.")
    args = parser.parse_args(argv)
    if args.ids and args.all:
        parser.error("--id and --all are mutually exclusive")
    try:
        manifest = load(args.manifest)
    except DownloadManifestError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2
    thresholds = Thresholds(
        timeout_seconds=args.timeout or manifest.thresholds.timeout_seconds,
        sample_seconds=args.sample_seconds or manifest.thresholds.sample_seconds,
        sample_bytes=manifest.thresholds.sample_bytes,
        min_bytes_per_second=args.min_bytes_per_second or manifest.thresholds.min_bytes_per_second,
    )
    ids = args.ids
    if args.skip_images and not ids:
        ids = [item.id for item in manifest.checkable() if item.kind != "image"]
    results = check(manifest, ids=ids, thresholds=thresholds)
    if args.json:
        print(json.dumps(results_payload(results), indent=2, sort_keys=True))
    else:
        print(format_report(results))
    return 1 if failed(results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
