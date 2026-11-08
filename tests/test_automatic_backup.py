from __future__ import annotations

from pathlib import Path

from app.storage.project_store import ProjectStore
from app.storage.automatic_backup import AutomaticBackupService


def test_automatic_backup_runs_when_due_and_is_throttled(tmp_path: Path):
    store = ProjectStore(tmp_path / "projects.db", tmp_path / "secrets.db")
    store.create("自动备份测试")
    backup_root = tmp_path / "backups"
    service = AutomaticBackupService(
        lambda: store,
        lambda: backup_root,
        interval_seconds=60,
        keep=3,
    )

    first = service.run_once(now=1_000_000)
    assert first is not None
    assert first.name.startswith("inkforge-auto-")
    first.touch()
    first_time = first.stat().st_mtime

    assert service.run_once(now=first_time + 30) is None
    # Nothing changed since the first backup: the copy is discarded.
    assert service.run_once(now=first_time + 61) is None
    project = store.list()[0]
    full = store.get(project["id"])
    full["title"] = "自动备份测试（已修改）"
    store.save(full["id"], full)
    second = service.run_once(now=first_time + 200)
    assert second is not None
    assert second != first
    assert second.name.endswith(".db.gz")
    assert store.inspect_backup(second)["compatible"] is True


def test_backup_is_compacted_compressed_and_restorable(tmp_path: Path):
    store = ProjectStore(tmp_path / "projects.db", tmp_path / "secrets.db")
    project = store.create("压缩备份")
    project["chapters"][0]["content"] = "正文" * 20000 if project.get("chapters") else ""
    store.save(project["id"], project)
    plain = store.backup(tmp_path / "plain")
    packed = store.backup(tmp_path / "packed", compress=True)
    assert plain.name.endswith(".db") and packed.name.endswith(".db.gz")
    assert packed.stat().st_size < plain.stat().st_size
    preview = store.inspect_backup(packed)
    assert preview["compatible"] is True and preview["compressed"] is True
    current = store.get(project["id"])
    current["title"] = "恢复前被改动"
    store.save(current["id"], current)
    store.restore_database_backup(packed, tmp_path / "packed")
    assert store.get(project["id"])["title"] == "压缩备份"


def test_tiered_retention_keeps_hourly_daily_weekly(tmp_path: Path):
    from datetime import datetime

    from app.storage.database_backup import tiered_keep

    now = datetime(2026, 11, 8, 12, 0).timestamp()
    items = []
    for hours in range(0, 24 * 80, 1):
        path = tmp_path / f"b{hours}"
        items.append((path, now - hours * 3600))
    kept = tiered_keep(items, now, hourly=24, daily=14, weekly=8)
    ages = sorted((now - stamp) / 3600 for path, stamp in items if path in kept)
    assert ages[0] == 0
    assert sum(1 for age in ages if age < 24) == 24
    assert 13 <= sum(1 for age in ages if 24 <= age < 24 * 14) <= 14
    assert all(age < 24 * 7 * 8 for age in ages)
    assert len(kept) < 24 + 14 + 9
