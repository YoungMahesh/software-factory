"""CLI (`modal-sandbox t3-usage ...`) for importing, verifying, compacting, pruning, and backing up T3 usage data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from typing import Sequence

from sandbox.age_passphrase import NotDecryptable
from sandbox.apps._sqlite_io import is_encrypted_backup
from sandbox.state_cli import _default_db_path, _passphrase, _passphrase_options

from ._archive import build_bundle_tar_gz
from ._fs import atomic_write_bytes
from ._migrate import (
    DEFAULT_USAGE_VOLUME,
    import_modal_volumes,
    import_usage_dirs,
    resolve_profile_volume_specs,
    verify_combined_usage,
)
from ._merge import merge_usage_dirs
from ._store import T3UsageStore


def _store_for(state_dir: str | None) -> T3UsageStore:
    root = Path(state_dir) if state_dir else _default_db_path(None).parent
    return T3UsageStore(root)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modal-sandbox t3-usage",
        description="Manage Factory Host T3 Code usage history and import existing Modal Volumes.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    imp = sub.add_parser("import", help="Import one or more Modal Volumes or local directories into the host store.")
    imp.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")
    imp.add_argument("--from-dir", action="append", default=[], help="Local exported usage directory to merge (repeatable).")
    imp.add_argument(
        "--volume",
        action="append",
        default=[],
        help=f"Modal Volume name or PROFILE:VOLUME to import read-only (repeatable, default: {DEFAULT_USAGE_VOLUME}).",
    )
    imp.add_argument("--profile", action="append", default=[], help="Modal profile name owning --volume (repeatable).")
    imp.add_argument("--all-profiles", action="store_true", help="Import the volume across all configured Modal profiles.")
    imp.add_argument("--no-verify", action="store_true", help="Skip `/opt/t3/t3` totals verification.")
    imp.add_argument("--dry-run", action="store_true", help="Compute and verify merge in a temp dir without writing state.")

    ver = sub.add_parser("verify", help="Compare host T3 usage totals against source directories.")
    ver.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")
    ver.add_argument("--from-dir", action="append", required=True, help="Exported usage directory to verify against.")

    mrg = sub.add_parser("merge", help="Merge a baseline store and recovered sources into a verified archive.")
    mrg.add_argument("--state-dir", default=None, help="Factory Host data directory used for temporary staging.")
    mrg.add_argument("--baseline-dir", required=True, help="Current usage directory to preserve (t3-usage/ or its state root).")
    mrg.add_argument("--from-dir", action="append", required=True, help="Recovered usage directory to merge (repeatable).")
    mrg.add_argument("--output", required=True, help="Destination archive path (mode 0600).")
    mrg.add_argument("--no-verify", action="store_true", help="Skip T3 totals, preservation, and repeat-import verification.")

    st = sub.add_parser("status", help="Inspect host T3 usage storage summary.")
    st.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")

    cmp = sub.add_parser("compact", help="Compact usage deltas into the base scan cache.")
    cmp.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")

    prn = sub.add_parser("prune", help="Prune stale T3 usage conversation snapshots.")
    prn.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")
    prn.add_argument("--days", type=int, default=92, help="Retention window in days (default: 92).")

    bak = sub.add_parser("backup", help="Archive host `t3-usage/` to a compressed (optionally age-encrypted) tarball.")
    bak.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")
    bak.add_argument("--output", required=True, help="Destination archive path (mode 0600).")
    bak.add_argument("--encrypt", action="store_true", help="Encrypt the archive with an age passphrase.")
    _passphrase_options(bak)

    rst = sub.add_parser("restore", help="Restore a compressed or age-encrypted `t3-usage/` archive.")
    rst.add_argument("--state-dir", default=None, help="Factory Host data directory containing t3-usage/.")
    rst.add_argument("--input", required=True, help="Source archive path.")
    _passphrase_options(rst)
    rst.add_argument("--yes", action="store_true", help="Confirm replacing destination t3-usage/ directory.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    store = _store_for(args.state_dir)

    if args.command == "status":
        print(json.dumps(store.status(), indent=2))
        return 0

    if args.command == "compact":
        print(json.dumps(store.compact(), indent=2))
        return 0

    if args.command == "prune":
        print(json.dumps(store.prune(days=args.days), indent=2))
        return 0

    if args.command == "verify":
        result = verify_combined_usage([Path(p) for p in args.from_dir], store.root)
        print(json.dumps(result, indent=2))
        return 1 if result.get("matched") is False else 0

    if args.command == "merge":
        state_root = Path(args.state_dir) if args.state_dir else _default_db_path(None).parent
        state_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="t3-usage-merge-", dir=str(state_root)) as tmp:
            staging = Path(tmp) / "t3-usage"
            result = merge_usage_dirs(
                args.baseline_dir,
                [Path(p) for p in args.from_dir],
                staging,
                verify=not args.no_verify,
            )
            if not args.no_verify and result.get("verified") is not True:
                print(json.dumps(result, indent=2))
                return 1
            payload = build_bundle_tar_gz(staging)
            atomic_write_bytes(Path(args.output), payload, mode=0o600)
            result["archive"] = str(Path(args.output))
            result["archive_bytes"] = len(payload)
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "import":
        verify = not args.no_verify
        if args.from_dir:
            target = store.root
            if args.dry_run:
                import shutil

                with tempfile.TemporaryDirectory(prefix="t3-usage-dry-") as tmp:
                    dry_target = Path(tmp) / "t3-usage"
                    if store.root.is_dir():
                        shutil.copytree(store.root, dry_target, dirs_exist_ok=True)
                    result = import_usage_dirs(args.from_dir, dry_target, verify=verify)
                    result["dry_run"] = True
            else:
                with store._lock:
                    result = import_usage_dirs(args.from_dir, target, verify=verify)
                    store._hash_cache.clear()
        else:
            specs = resolve_profile_volume_specs(
                args.volume or None,
                args.profile or None,
                all_profiles=args.all_profiles,
            )
            result = import_modal_volumes(specs, store, verify=verify, dry_run=args.dry_run)
        print(json.dumps(result, indent=2))
        ver = result.get("verification") or {}
        return 1 if ver.get("matched") is False else 0

    if args.command == "backup":
        encrypt = args.encrypt or bool(args.passphrase_file)
        try:
            passphrase = _passphrase(args, confirm=not args.passphrase_file) if encrypt else None
            out = store.backup_archive(args.output, passphrase)
        except (ValueError, OSError, FileNotFoundError, NotDecryptable) as exc:
            parser.error(str(exc))
        print(str(out))
        return 0

    if args.command == "restore":
        if not args.yes:
            parser.error(f"Pass --yes to confirm restoring '{args.input}' over '{store.root}'.")
        try:
            passphrase = _passphrase(args, confirm=False) if is_encrypted_backup(args.input) else None
            restored = store.restore_archive(args.input, passphrase)
        except (ValueError, OSError, FileNotFoundError, NotDecryptable) as exc:
            parser.error(str(exc))
        print(f"Restored T3 usage store at '{restored}'.")
        return 0

    parser.print_help(sys.stderr)
    return 2
