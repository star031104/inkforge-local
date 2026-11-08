"""Compress stored history and shrink the work database file.

Run with InkForge closed:

    python scripts/compact_database.py            # compress + VACUUM
    python scripts/compact_database.py --dry-run  # report sizes only

A verified compressed backup is written first (``data/backups``).  Project
revisions and frozen model contexts are rewritten as compressed BLOBs, then
``VACUUM`` returns the freed pages to the file system.  Older InkForge
versions cannot read compressed history rows, so keep the backup if you
might downgrade.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.storage.instance_lock import ApplicationInstanceLock  # noqa: E402
from app.storage.project_store import ProjectStore  # noqa: E402


def database_path() -> Path:
    configured = os.environ.get("INKFORGE_DB_PATH", "").strip()
    return Path(configured).resolve() if configured else ROOT / "data" / "inkforge.db"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backup-dir", type=Path)
    args = parser.parse_args()
    path = database_path()
    if not path.is_file():
        raise SystemExit(f"database not found: {path}")
    lock = ApplicationInstanceLock(path.with_name(path.name + ".lock"))
    lock.acquire()
    try:
        before = path.stat().st_size
        if args.dry_run:
            with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
                free = db.execute("PRAGMA freelist_count").fetchone()[0]
                page = db.execute("PRAGMA page_size").fetchone()[0]
            print(json.dumps({"bytes": before, "free_bytes": free * page}, ensure_ascii=False))
            return 0
        store = ProjectStore(path)
        backup = store.backup(args.backup_dir or path.parent / "backups", compress=True)
        if backup is None or not store.inspect_backup(backup).get("compatible"):
            raise SystemExit("backup verification failed; nothing changed")
        stats = store.compact_history()
        with closing(sqlite3.connect(path, timeout=30)) as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            db.execute("VACUUM")
        after = path.stat().st_size
        print(json.dumps({"backup": str(backup), **stats, "file_before": before, "file_after": after}, ensure_ascii=False))
        return 0
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
