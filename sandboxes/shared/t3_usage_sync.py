#!/usr/bin/env python3
"""T3 Code persistent usage synchronizer.

Synchronizes usage records (the usage scan cache, slim Antigravity copies and the sandbox's OpenCode
database) between the live sandbox filesystem (/root/.t3/userdata) and the persistent Modal Volume
mounted at /root/.t3-storage (ADR 0156). It acts only on a volume that carries the layout marker.
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
import signal
import sys
import time
from typing import Any

try:
    from shared import t3_usage_layout, t3_usage_slim
except ImportError:  # Installed as a standalone script beside its helper.
    import t3_usage_layout
    import t3_usage_slim

logger = logging.getLogger("t3-usage-sync")

DEFAULT_STORAGE_DIR = Path(os.environ.get("T3_STORAGE_DIR", "/root/.t3-storage"))
DEFAULT_USERDATA_DIR = Path(os.environ.get("T3_USERDATA_DIR", "/root/.t3/userdata"))
DEFAULT_INTERVAL_SECS = int(os.environ.get("T3_SYNC_INTERVAL", "30"))


class T3UsageSync:
    """Synchronizes T3 Code usage records with a persistent volume of the records-1 layout."""

    def __init__(
        self,
        storage_dir: Path | str = DEFAULT_STORAGE_DIR,
        userdata_dir: Path | str = DEFAULT_USERDATA_DIR,
        sync_interval: int = DEFAULT_INTERVAL_SECS,
        home_dir: Path | str | None = None,
    ) -> None:
        self.storage_dir = Path(storage_dir)
        self.userdata_dir = Path(userdata_dir)
        self.interval = sync_interval
        self.home_dir = Path(home_dir) if home_dir else Path.home()
        self._running = True
        self._warned = False

        self.storage_conversations = self.storage_dir / "conversations"
        self.storage_cache = self.storage_dir / "cache"
        self.storage_opencode = self.storage_dir / "opencode"

    def marked(self) -> bool:
        """True when the volume carries the layout marker. An unmarked volume is never written to."""
        if t3_usage_layout.active(self.storage_dir):
            return True
        if not self._warned:
            logger.warning(
                "Storage %s has no %s layout marker; leaving it untouched.",
                self.storage_dir,
                t3_usage_layout.LAYOUT_NAME,
            )
            self._warned = True
        return False

    def ensure_storage_dirs(self) -> None:
        """Ensures the volume's storage directories exist."""
        for d in (self.storage_conversations, self.storage_cache, self.storage_opencode):
            d.mkdir(parents=True, exist_ok=True)

    def find_live_antigravity_conv_dirs(self) -> list[Path]:
        """Locates active Antigravity ACP conversation directories."""
        dirs: list[Path] = []
        p1 = self.userdata_dir / "providers" / "antigravity"
        if p1.is_dir():
            for child in p1.iterdir():
                acp_conv = child / "antigravity-acp" / "conversations"
                if acp_conv.is_dir() and acp_conv not in dirs:
                    dirs.append(acp_conv)

        gemini_acp = self.home_dir / ".gemini" / "antigravity-acp" / "conversations"
        if gemini_acp.is_dir() and gemini_acp not in dirs:
            dirs.append(gemini_acp)

        gemini_cli = self.home_dir / ".gemini" / "antigravity-cli" / "conversations"
        if gemini_cli.is_dir() and gemini_cli not in dirs:
            dirs.append(gemini_cli)

        return dirs

    def hydrate(self) -> dict[str, int]:
        """Hydrates the usage cache into the live sandbox. Conversations and transcripts are not restored."""
        counts = {"caches": 0, "conversations": 0, "transcripts": 0}
        if not self.storage_dir.is_dir():
            logger.info("Storage directory %s not found; skipping hydration", self.storage_dir)
            return counts
        if not self.marked():
            return counts

        self.userdata_dir.mkdir(parents=True, exist_ok=True)
        t3_usage_layout.hydrate(self, counts)
        logger.info(
            "Hydration complete: %d cache files, %d conversations, %d transcripts restored",
            counts["caches"],
            counts["conversations"],
            counts["transcripts"],
        )
        return counts

    def sync(self) -> dict[str, int]:
        """Flushes this sandbox's usage records to persistent storage."""
        counts = {"caches": 0, "conversations": 0, "transcripts": 0}
        if not self.storage_dir.is_dir() or not self.marked():
            return counts

        self.ensure_storage_dirs()
        t3_usage_layout.sync_cache(self, counts)
        t3_usage_slim.sync_antigravity_slim(self, counts)
        t3_usage_layout.sync_opencode(self, counts)

        try:
            os.sync()
        except AttributeError:
            pass

        return counts

    def status(self) -> dict[str, Any]:
        """Returns status of persistent storage and live usage state."""
        storage_mounted = self.storage_dir.is_dir()
        conv_count = (
            len(list(self.storage_conversations.glob("*.db*")))
            if self.storage_conversations.is_dir()
            else 0
        )
        cache_count = (
            len(list(self.storage_cache.glob("*.json"))) if self.storage_cache.is_dir() else 0
        )
        live_conv_count = sum(
            len(list(d.glob("*.db*"))) for d in self.find_live_antigravity_conv_dirs()
        )
        live_cache_count = (
            len(list(self.userdata_dir.glob("usage-*.json"))) if self.userdata_dir.is_dir() else 0
        )
        result = {
            "storage_dir": str(self.storage_dir),
            "storage_mounted": storage_mounted,
            "persisted_conversations": conv_count,
            "persisted_cache_files": cache_count,
            "live_conversations": live_conv_count,
            "live_cache_files": live_cache_count,
        }
        result["layout"] = t3_usage_layout.LAYOUT_NAME if t3_usage_layout.active(self.storage_dir) else "none"
        result["deltas"], result["opencode_files"] = t3_usage_layout.details(self.storage_dir)
        return result

    def prune(self, *, now: float | None = None) -> int:
        """Prune expired usage artifacts on a marker volume according to T3 settings."""
        return t3_usage_slim.prune_storage(self.storage_dir, self.userdata_dir, now=now)

    def run_daemon(self) -> None:
        """Runs the continuous synchronization loop."""
        logger.info(
            "Starting T3 usage sync daemon (storage: %s, userdata: %s, interval: %ds)",
            self.storage_dir,
            self.userdata_dir,
            self.interval,
        )

        def _handle_signal(signum: int, _frame: object) -> None:
            logger.info("Received signal %d; performing final sync and exiting...", signum)
            self._running = False

        signal.signal(signal.SIGTERM, _handle_signal)
        signal.signal(signal.SIGINT, _handle_signal)

        self.hydrate()
        self.prune()
        last_prune = time.monotonic()

        while self._running:
            if time.monotonic() - last_prune >= t3_usage_slim.SECONDS_PER_DAY:
                try:
                    self.prune()
                except Exception as exc:
                    logger.error("Error during retention prune: %s", exc)
                last_prune = time.monotonic()
            try:
                self.sync()
            except Exception as exc:
                logger.error("Error during sync cycle: %s", exc)

            for _ in range(self.interval):
                if not self._running:
                    break
                time.sleep(1)

        self.sync()
        logger.info("T3 usage sync daemon stopped.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synchronize T3 Code usage records with persistent Modal storage."
    )
    parser.add_argument(
        "--storage-dir",
        default=DEFAULT_STORAGE_DIR,
        type=Path,
        help=f"Path to mounted persistent storage volume (default: {DEFAULT_STORAGE_DIR})",
    )
    parser.add_argument(
        "--userdata-dir",
        default=DEFAULT_USERDATA_DIR,
        type=Path,
        help=f"Path to T3 userdata directory (default: {DEFAULT_USERDATA_DIR})",
    )
    parser.add_argument(
        "--home-dir",
        default=Path.home(),
        type=Path,
        help="Path to home directory (default: current user home)",
    )
    parser.add_argument(
        "--interval",
        default=DEFAULT_INTERVAL_SECS,
        type=int,
        help=f"Sync interval in seconds for daemon mode (default: {DEFAULT_INTERVAL_SECS})",
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=["hydrate", "sync", "daemon", "status", "compact"],
        help="Action to perform (default: daemon if none specified)",
    )
    parser.add_argument("--hydrate", action="store_true", help="Perform a one-time hydration")
    parser.add_argument("--sync", action="store_true", help="Perform a one-time sync")
    parser.add_argument("--daemon", action="store_true", help="Run sync loop as daemon")
    parser.add_argument("--status", action="store_true", help="Print persistent storage status")

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] [t3-usage-sync] %(message)s",
    )

    syncer = T3UsageSync(
        storage_dir=args.storage_dir,
        userdata_dir=args.userdata_dir,
        sync_interval=args.interval,
        home_dir=args.home_dir,
    )

    action = args.action
    if args.status or action == "status":
        stat = syncer.status()
        print("T3 Usage Persistence Status:")
        print(
            f"  Storage Directory:       {stat['storage_dir']} (Mounted: {stat['storage_mounted']})"
        )
        print(f"  Persisted Conversations: {stat['persisted_conversations']}")
        print(f"  Persisted Caches:        {stat['persisted_cache_files']}")
        print(f"  Live Conversations:      {stat['live_conversations']}")
        print(f"  Live Caches:             {stat['live_cache_files']}")
        print(f"  Layout:                  {stat.get('layout', 'none')}")
        print(f"  Deltas:                  {stat.get('deltas', 0)}")
        print(f"  OpenCode Files:          {stat.get('opencode_files', 0)}")
        return 0

    if action == "compact":
        print(f"Compacted {t3_usage_layout.compact(syncer.storage_cache)} deltas")
        return 0

    if args.hydrate or action == "hydrate":
        res = syncer.hydrate()
        print(f"Hydrated: {res}")
        return 0

    if args.sync or action == "sync":
        res = syncer.sync()
        print(f"Synced: {res}")
        return 0

    # Default to running daemon
    syncer.run_daemon()
    return 0


if __name__ == "__main__":
    sys.exit(main())
