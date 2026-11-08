"""Online database backups, backup inspection and verified restore.

Mixed into :class:`app.storage.project_store.ProjectStore`; methods rely on
the store's ``path``, ``lock``, ``secret_store`` and ``_connect``."""
from __future__ import annotations

import gzip
import json
import os
import re
import hashlib
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.storage.sqlite_schema import DATABASE_SCHEMA_VERSION


BACKUP_NAME_RE = re.compile(r"inkforge-[A-Za-z0-9._-]+\.db(?:\.gz)?")
BACKUP_INDEX_NAME = ".inkforge-backup-index.json"
_STAMP_RE = re.compile(r"-(\d{8}-\d{6}-\d{6})\.db(?:\.gz)?$")


def is_backup_name(name: str) -> bool:
    return bool(BACKUP_NAME_RE.fullmatch(name))


def list_backup_files(directory: Path, prefix: str = "inkforge") -> list[Path]:
    """Plain (``.db``) and compressed (``.db.gz``) backups with ``prefix``."""
    if not directory.is_dir():
        return []
    found = [
        path
        for pattern in (f"{prefix}-*.db", f"{prefix}-*.db.gz")
        for path in directory.glob(pattern)
        if path.is_file() and is_backup_name(path.name)
    ]
    return sorted(set(found), key=lambda item: item.name, reverse=True)


def backup_timestamp(path: Path) -> float:
    """Creation time from the file name; falls back to the modification time."""
    match = _STAMP_RE.search(path.name)
    if match:
        try:
            return datetime.strptime(match.group(1), "%Y%m%d-%H%M%S-%f").timestamp()
        except ValueError:
            pass
    return path.stat().st_mtime


def tiered_keep(
    items: list[tuple[Path, float]],
    now: float,
    *,
    hourly: int = 24,
    daily: int = 14,
    weekly: int = 8,
) -> set[Path]:
    """Grandfather-father-son retention.

    The newest backup is always kept.  Within the last ``hourly`` hours one
    backup per hour survives, then one per day for ``daily`` days, then one
    per ISO week for ``weekly`` weeks; anything older is dropped.
    """
    ordered = sorted(items, key=lambda item: item[1], reverse=True)
    keep: set[Path] = set()
    seen: set[tuple[str, object]] = set()
    for index, (path, stamp) in enumerate(ordered):
        if index == 0:
            keep.add(path)
            seen.add(("h", int(stamp // 3600)))
            continue
        age = max(0.0, now - stamp)
        moment = datetime.fromtimestamp(stamp)
        if age < hourly * 3600:
            bucket: tuple[str, object] = ("h", int(stamp // 3600))
        elif age < daily * 86400:
            bucket = ("d", moment.date().isoformat())
        elif age < weekly * 7 * 86400:
            iso = moment.isocalendar()
            bucket = ("w", f"{iso[0]}-{iso[1]}")
        else:
            continue
        if bucket not in seen:
            seen.add(bucket)
            keep.add(path)
    return keep


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_index(directory: Path) -> dict[str, Any]:
    try:
        value = json.loads((directory / BACKUP_INDEX_NAME).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_index(directory: Path, index: dict[str, Any]) -> None:
    target = directory / BACKUP_INDEX_NAME
    temporary = target.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, target)
    except OSError:
        pass


@contextmanager
def materialized_backup(path: Path) -> Iterator[Path]:
    """Yield a plain SQLite file for ``path``, decompressing ``.db.gz`` to a temp file."""
    if not path.name.endswith(".gz"):
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="inkforge-backup-") as directory:
        plain = Path(directory) / path.name[: -len(".gz")]
        with gzip.open(path, "rb") as source, plain.open("wb") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
        yield plain


class DatabaseBackupMixin:
    def backup(
        self,
        directory: Path,
        keep: int = 12,
        *,
        prefix: str = "inkforge",
        compress: bool = False,
        skip_unchanged: bool = False,
        retention: str = "count",
        now: float | None = None,
    ) -> Path | None:
        """Write a compacted copy of the database into ``directory``.

        The copy is produced with ``VACUUM INTO`` so free pages are not
        carried over.  ``compress`` stores it as ``.db.gz``.  With
        ``skip_unchanged`` the copy is discarded (and ``None`` returned) when
        its content hash equals the newest backup of the same prefix.
        ``retention`` is ``"count"`` (keep the newest ``keep`` files) or
        ``"tiered"`` (hourly/daily/weekly, ``keep`` hourly slots).
        """
        if not re.fullmatch(r"inkforge(?:-[a-z]+)?", prefix):
            raise ValueError("Invalid backup prefix")
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        destination = directory / f"{prefix}-{stamp}.db{'.gz' if compress else ''}"
        index = _read_index(directory)
        with tempfile.TemporaryDirectory(prefix="inkforge-vacuum-", dir=directory) as work:
            compact = Path(work) / "snapshot.db"
            with self.lock:
                self._vacuum_to(compact)
            content_hash = _sha256_file(compact)
            previous = index.get(prefix) if isinstance(index.get(prefix), dict) else {}
            if (
                skip_unchanged
                and previous.get("sha256") == content_hash
                and (directory / str(previous.get("filename", ""))).is_file()
            ):
                return None
            if compress:
                partial = destination.with_name(destination.name + ".part")
                with compact.open("rb") as source, gzip.open(partial, "wb", compresslevel=6) as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                os.replace(partial, destination)
            else:
                os.replace(compact, destination)
        index[prefix] = {"sha256": content_hash, "filename": destination.name}
        _write_index(directory, index)
        backups = [
            path
            for path in list_backup_files(directory, prefix)
            if not path.name.startswith("inkforge-before-restore-")
        ]
        if retention == "tiered":
            moment = datetime.now().timestamp() if now is None else now
            survivors = tiered_keep(
                [(path, backup_timestamp(path)) for path in backups],
                moment,
                hourly=max(1, keep),
            )
            survivors.add(destination)
            for old_backup in backups:
                if old_backup not in survivors:
                    old_backup.unlink(missing_ok=True)
        else:
            for old_backup in backups[max(1, keep):]:
                if old_backup != destination:
                    old_backup.unlink(missing_ok=True)
        return destination

    def _vacuum_to(self, destination: Path) -> None:
        """Compact consistent copy via ``VACUUM INTO`` (falls back to the backup API)."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.unlink(missing_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("PRAGMA busy_timeout = 10000")
            try:
                connection.execute("VACUUM INTO ?", (str(destination),))
                return
            except sqlite3.OperationalError:
                destination.unlink(missing_ok=True)
        finally:
            connection.close()
        self._backup_to(destination)

    def _backup_to(self, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as source:
            source.execute("PRAGMA wal_checkpoint(PASSIVE)")
            with closing(sqlite3.connect(destination)) as target:
                source.backup(target)
                target.commit()

    @staticmethod
    def _replace_database(source_path: Path, destination_path: Path) -> None:
        with closing(sqlite3.connect(source_path)) as source:
            source.row_factory = sqlite3.Row
            integrity = str(source.execute("PRAGMA integrity_check").fetchone()[0])
            if integrity.lower() != "ok":
                raise ValueError(f"备份完整性校验失败：{integrity}")
            with closing(sqlite3.connect(destination_path, timeout=10)) as destination:
                destination.execute("PRAGMA busy_timeout = 10000")
                source.backup(destination)
                destination.commit()

    def inspect_backup(self, path: Path) -> dict[str, Any]:
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(path.name)
        result: dict[str, Any] = {
            "filename": path.name,
            "size_bytes": path.stat().st_size,
            "modified_at": datetime.fromtimestamp(
                path.stat().st_mtime, timezone.utc
            ).isoformat(),
            "integrity": "invalid",
            "compatible": False,
            "projects": [],
            "counts": {},
            "warnings": [],
            "schema_version": 0,
            "supported_schema_version": DATABASE_SCHEMA_VERSION,
            "migration_required": False,
        }
        result["sha256"] = _sha256_file(path)
        result["compressed"] = path.name.endswith(".gz")
        try:
            with materialized_backup(path) as plain:
                self._inspect_sqlite(plain, result)
        except (OSError, EOFError, gzip.BadGzipFile) as exc:
            result["warnings"].append(f"无法解压备份：{exc}")
        return result

    def _inspect_sqlite(self, path: Path, result: dict[str, Any]) -> None:
        try:
            with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                integrity = str(db.execute("PRAGMA integrity_check").fetchone()[0])
                result["integrity"] = integrity
                schema_version = int(db.execute("PRAGMA user_version").fetchone()[0])
                result["schema_version"] = schema_version
                result["migration_required"] = (
                    schema_version < DATABASE_SCHEMA_VERSION
                )
                if schema_version > DATABASE_SCHEMA_VERSION:
                    result["warnings"].append(
                        f"备份数据库版本为 {schema_version}，当前程序只支持到 "
                        f"{DATABASE_SCHEMA_VERSION}；请升级砚火后再恢复"
                    )
                tables = {
                    str(row["name"])
                    for row in db.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                required = {"projects", "revisions"}
                missing = sorted(required - tables)
                if missing:
                    result["warnings"].append(
                        "缺少必要数据表：" + "、".join(missing)
                    )
                    return
                projects = []
                invalid_payloads = 0
                for row in db.execute(
                    "SELECT id, title, payload, updated_at FROM projects "
                    "ORDER BY updated_at DESC"
                ).fetchall():
                    try:
                        payload = json.loads(row["payload"])
                        chapters = [
                            item
                            for item in payload.get("chapters", [])
                            if isinstance(item, dict)
                        ]
                        character_count = sum(
                            len(str(item.get("content", "")).strip())
                            for item in chapters
                        )
                    except (TypeError, ValueError, json.JSONDecodeError):
                        chapters = []
                        character_count = 0
                        invalid_payloads += 1
                    projects.append(
                        {
                            "id": str(row["id"]),
                            "title": str(row["title"]),
                            "updated_at": str(row["updated_at"]),
                            "chapters": len(chapters),
                            "characters": character_count,
                        }
                    )
                if invalid_payloads:
                    result["warnings"].append(
                        f"有 {invalid_payloads} 个作品数据无法解析"
                    )
                def count(table: str) -> int:
                    return int(
                        db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    )
                result["projects"] = projects
                result["counts"] = {
                    "projects": len(projects),
                    "revisions": count("revisions"),
                    "chapter_versions": count("chapter_versions")
                    if "chapter_versions" in tables
                    else 0,
                    "director_tasks": count("director_tasks")
                    if "director_tasks" in tables
                    else 0,
                }
                result["compatible"] = (
                    integrity.lower() == "ok"
                    and invalid_payloads == 0
                    and schema_version <= DATABASE_SCHEMA_VERSION
                )
        except sqlite3.DatabaseError as exc:
            result["warnings"].append(f"无法读取 SQLite 备份：{exc}")

    def restore_database_backup(
        self, source_path: Path, safety_directory: Path
    ) -> dict[str, Any]:
        source_path = source_path.resolve()
        preview = self.inspect_backup(source_path)
        if not preview.get("compatible"):
            detail = "；".join(preview.get("warnings", [])) or str(
                preview.get("integrity", "未知错误")
            )
            raise ValueError(f"该备份不能安全恢复：{detail}")
        safety_directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        safety_path = safety_directory / f"inkforge-before-restore-{stamp}.db"
        with self.lock:
            self._backup_to(safety_path)
            try:
                with materialized_backup(source_path) as plain:
                    self._replace_database(plain, self.path)
                self._init()
                restored = self.inspect_backup(self.path)
                if not restored.get("compatible"):
                    raise ValueError("恢复后的数据库未通过完整性校验")
            except Exception:
                self._replace_database(safety_path, self.path)
                self._init()
                raise
        safety_backups = sorted(
            safety_directory.glob("inkforge-before-restore-*.db"), reverse=True
        )
        for old_backup in safety_backups[5:]:
            old_backup.unlink(missing_ok=True)
        return {
            "ok": True,
            "restored_from": source_path.name,
            "safety_backup": safety_path.name,
            "preview": restored,
        }
