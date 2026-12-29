"""桌面端没有命令框，所以每种启动失败都必须变成看得懂的提示。"""
from __future__ import annotations

import base64
import hashlib
import logging
import socket
import sys
import types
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


@pytest.fixture
def bridge(monkeypatch, tmp_path):
    fake = types.SimpleNamespace(FileDialog=types.SimpleNamespace(SAVE=30))
    monkeypatch.setitem(sys.modules, "webview", fake)
    files = desktop.FileBridge()
    asked = {}

    def answer_with(answer):
        def dialog(kind, **options):
            asked.update(options, kind=kind)
            return answer
        files._window = types.SimpleNamespace(create_file_dialog=dialog)
    return files, answer_with, asked


def test_saving_an_export_reports_where_it_went(bridge, tmp_path):
    files, answer_with, asked = bridge
    target = tmp_path / "渡口灯.docx"
    answer_with((str(target),))
    content = base64.b64encode(b"word").decode()
    assert files.save_file("渡口灯.docx", content, "Word") == {"status": "saved", "path": str(target)}
    assert target.read_bytes() == b"word"
    assert asked["save_filename"] == "渡口灯.docx" and asked["file_types"] == ("Word (*.docx)",)
    assert not files.show_in_folder(str(tmp_path / "别的.docx"))
    answer_with(None)
    assert files.save_file("渡口灯.docx", content) == {"status": "cancelled"}


def test_missing_extension_is_added_without_overwriting(bridge, tmp_path):
    files, answer_with, _ = bridge
    (tmp_path / "我的书.pdf").write_bytes(b"old")
    answer_with(str(tmp_path / "我的书"))
    assert files.save_file("a.pdf", base64.b64encode(b"new").decode())["path"] == str(tmp_path / "我的书 (2).pdf")
    assert (tmp_path / "我的书.pdf").read_bytes() == b"old"


def test_a_file_open_in_word_gives_a_readable_reason(bridge, monkeypatch, tmp_path):
    files, answer_with, _ = bridge
    answer_with((str(tmp_path / "a.docx"),))

    def locked(*_args):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(Path, "write_bytes", locked)
    result = files.save_file("a.docx", "")
    assert result["status"] == "error" and "正被别的程序打开" in result["message"]
