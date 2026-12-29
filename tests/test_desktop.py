"""桌面端没有命令框，所以每种启动失败都必须变成看得懂的提示。"""
from __future__ import annotations

import hashlib
import logging
import socket
from pathlib import Path

import pytest

from app.entrypoints import desktop

ROOT = Path(__file__).resolve().parents[1]


def _source_tree(root: Path, marker: str | None) -> Path:
    (root / ".venv").mkdir()
    (root / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    if marker is not None:
        (root / ".venv" / "requirements.sha256").write_text(marker, encoding="ascii")
    return root


def test_dependencies_are_current_only_when_the_marker_matches(tmp_path):
    root = _source_tree(tmp_path, None)
    assert not desktop.dependencies_current(root)
    marker = root / ".venv" / "requirements.sha256"
    digest = hashlib.sha256((root / "requirements.txt").read_bytes()).hexdigest()
    marker.write_text(digest.upper() + "\r\n", encoding="ascii")  # 与 run.ps1 写法一致
    assert desktop.dependencies_current(root)
    (root / "requirements.txt").write_text("fastapi\npywebview\n", encoding="utf-8")
    assert not desktop.dependencies_current(root)


def test_isolated_database_never_marks_the_real_one_as_backed_up(monkeypatch, tmp_path):
    monkeypatch.setenv("INKFORGE_DB_PATH", str(tmp_path / "other.db"))
    assert desktop.preflight_command()[-2:] == ["--marker", str(tmp_path.resolve() / "app.sha256")]
    monkeypatch.delenv("INKFORGE_DB_PATH")
    assert "--marker" not in desktop.preflight_command()


@pytest.mark.parametrize(
    "health, expected", [(None, "被别的程序占用"), ({"app_version": "1"}, "已经在命令框里运行")]
)
def test_busy_port_says_who_holds_it(monkeypatch, health, expected):
    monkeypatch.setattr(desktop, "read_health", lambda _port: health)
    with socket.socket() as other:
        other.bind((desktop.HOST, 0))
        other.listen()
        with pytest.raises(desktop.StartupError, match=expected):
            desktop.claim_port(other.getsockname()[1])


def test_failed_startup_reports_the_reason_uvicorn_only_logs(monkeypatch):
    import uvicorn

    def fail(_self, sockets=None):
        log = logging.getLogger("uvicorn.error")
        log.error("Traceback (most recent call last):\napp.lock.LockError: 同一个作品库已经打开")
        log.error("Application startup failed. Exiting.")

    monkeypatch.setattr(uvicorn.Server, "run", fail)
    server = desktop.LocalServer(0)
    server.start()
    with pytest.raises(desktop.StartupError, match=r"\n\n同一个作品库已经打开"):
        server.wait_ready()


def test_start_scripts_open_the_desktop_app_and_ship_its_icon():
    script = (ROOT / "run.ps1").read_text(encoding="utf-8")
    shortcut = (ROOT / "scripts" / "create_shortcut.ps1").read_text(encoding="utf-8")
    for text in (script, shortcut):
        assert "pythonw.exe" in text and "app.entrypoints.desktop" in text
    assert desktop.ICON.read_bytes()[:4] == b"\x00\x00\x01\x00"
