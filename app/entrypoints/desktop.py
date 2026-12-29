"""砚火桌面端：自己的窗口加任务栏托盘图标，不需要命令框。

服务和窗口在同一个进程里，所以托盘图标在，就说明砚火在运行。窗口显示的就是网页端，
运行期间浏览器照样可以打开同一个地址。

用 ``pythonw -m app.entrypoints.desktop`` 启动时没有任何地方能看到报错，因此模块顶层
只用标准库，每一种启动失败都要弹出提示。
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import http.client
import json
import logging
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable
import webbrowser


ROOT = Path(__file__).resolve().parents[2]
ICON = ROOT / "static" / "inkforge.ico"
TITLE = "砚火"
HOST = "127.0.0.1"
START_TIMEOUT_SECONDS = 90
SPLASH = """<!doctype html><meta charset="utf-8"><style>
:root{color-scheme:light dark}
body{margin:0;height:100vh;display:grid;place-items:center;font:16px "Microsoft YaHei UI",sans-serif;
background:light-dark(#f6f1e7,#1d1a17);color:light-dark(#5b4a3f,#cfc3b4)}
</style><p>砚火正在启动……</p>"""

logger = logging.getLogger("app.desktop")


class StartupError(RuntimeError):
    """启动失败的原因，文字直接给作者看。"""


# --- 提示框 -----------------------------------------------------------------

def _message_box(text: str, flags: int) -> int:
    topmost_foreground = 0x00040000 | 0x00010000
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags | topmost_foreground)


def show_error(text: str) -> None:
    _message_box(text, 0x10)


def confirm(text: str) -> bool:
    yes_no_warning_default_no = 0x04 | 0x30 | 0x100
    return _message_box(text, yes_no_warning_default_no) == 6


# --- 只开一个 ---------------------------------------------------------------

class SingleInstance:
    """同一个端口只开一个桌面端；再次双击只是把已有的窗口叫出来。"""

    def __init__(self, port: int) -> None:
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateEventW.restype = ctypes.c_void_p
        self._handle = ctypes.c_void_p(
            self._kernel32.CreateEventW(None, False, False, f"Local\\InkForgeDesktop-{port}")
        )
        already_exists = 183
        self.is_first = ctypes.get_last_error() != already_exists

    def wake_first(self) -> None:
        any_process = -1
        ctypes.windll.user32.AllowSetForegroundWindow(any_process)
        self._kernel32.SetEvent(self._handle)

    def listen(self, callback: Callable[[], None]) -> None:
        def loop() -> None:
            infinite = 0xFFFFFFFF
            while self._kernel32.WaitForSingleObject(self._handle, infinite) == 0:
                callback()

        threading.Thread(target=loop, name="desktop-wake", daemon=True).start()


# --- 启动前准备 -------------------------------------------------------------

def dependencies_current(root: Path = ROOT) -> bool:
    """``run.ps1`` 装完依赖会记下 requirements.txt 的哈希；拉了新代码就会对不上。"""
    marker = root / ".venv" / "requirements.sha256"
    if not marker.is_file():
        return False
    expected = hashlib.sha256((root / "requirements.txt").read_bytes()).hexdigest()
    return marker.read_text(encoding="ascii", errors="replace").strip().lower() == expected


def update_dependencies() -> None:
    """装依赖要几分钟，放在看得见进度的窗口里做；做完它会重新打开桌面端。"""
    subprocess.Popen(
        ["cmd.exe", "/c", str(ROOT / "run.bat")],
        cwd=ROOT,
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )


def preflight_command() -> list[str]:
    command = [sys.executable, str(ROOT / "scripts" / "preflight_upgrade.py")]
    database = os.environ.get("INKFORGE_DB_PATH", "").strip()
    if database:
        # 换了作品库就另记一份标记，否则正式作品库会漏掉升级前的备份。
        command += ["--marker", str(Path(database).resolve().parent / "app.sha256")]
    return command


def run_preflight() -> None:
    result = subprocess.run(
        preflight_command(),
        cwd=ROOT,
        env={**os.environ, "PYTHONUTF8": "1"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise StartupError(
            "升级前备份作品库没有成功，为了保护作品，砚火没有启动。\n\n" + result.stderr.strip()
        )


# --- 本地服务 ---------------------------------------------------------------

def read_health(port: int, timeout: float = 2.0) -> dict[str, Any] | None:
    connection = http.client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()
    if response.status == 200 and isinstance(payload, dict) and "app_version" in payload:
        return payload
    return None


def claim_port(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind((HOST, port))
    except OSError as exc:
        listener.close()
        if read_health(port):
            raise StartupError(
                "砚火已经在命令框里运行了。\n\n请先关掉那个命令框，再打开桌面端。"
            ) from exc
        raise StartupError(f"端口 {port} 被别的程序占用了，砚火没法启动。") from exc
    return listener


class _LastError(logging.Handler):
    """uvicorn 把启动失败的原因只写进日志，这里留下最后一条给提示框用。"""

    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.reason = ""

    def emit(self, record: logging.LogRecord) -> None:
        lines = [line.strip() for line in record.getMessage().splitlines() if line.strip()]
        if lines and "Application startup failed" not in lines[-1]:
            self.reason = re.sub(r"^[\w.]*(?:Error|Exception): ", "", lines[-1])


class LocalServer:
    def __init__(self, port: int) -> None:
        self.port = port
        self.url = f"http://{HOST}:{port}/"
        self.error = ""
        self._server: Any = None
        self._listener = claim_port(port)
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="desktop-server", daemon=True)

    def _run(self) -> None:
        last_error = _LastError()
        logging.getLogger("uvicorn.error").addHandler(last_error)
        try:
            import uvicorn

            self._server = uvicorn.Server(
                uvicorn.Config("app.main:app", log_config=None, timeout_graceful_shutdown=5)
            )
            self._server.should_exit = self._stopping
            self._server.run(sockets=[self._listener])
        except BaseException as exc:  # uvicorn 启动失败时抛 SystemExit
            logger.exception("desktop server stopped")
            self.error = last_error.reason or f"{type(exc).__name__}: {exc}"
        else:
            self.error = last_error.reason
        finally:
            self._listener.close()

    def start(self) -> None:
        self._thread.start()

    def wait_ready(self) -> None:
        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self._server is not None and self._server.started:
                return
            if not self._thread.is_alive():
                raise StartupError("砚火没能启动。\n\n" + (self.error or "原因见日志。"))
            time.sleep(0.1)
        raise StartupError("砚火启动太久没有反应。")

    def wait_stopped(self) -> None:
        self._thread.join()

    def stop(self) -> None:
        self._stopping = True
        if self._server is not None:
            self._server.should_exit = True
        self._thread.join(timeout=15)


# --- 窗口和托盘 -------------------------------------------------------------

def create_shortcut() -> None:
    result = subprocess.run(
        [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(ROOT / "scripts" / "create_shortcut.ps1"),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip())


class FileBridge:
    """页面用 ``window.pywebview.api`` 调用：选位置、存文件、打开所在文件夹。

    没有下划线的方法都会暴露给页面，所以这里只放这两个。
    """

    def __init__(self) -> None:
        self._window: Any = None
        self._folder = ""
        self._saved: set[str] = set()

    def save_file(self, filename: str, content_base64: str, kind: str = "文件") -> dict[str, str]:
        try:
            chosen = self._ask(Path(filename).name, kind)
            if chosen is None:
                return {"status": "cancelled"}
            chosen.write_bytes(base64.b64decode(content_base64))
        except PermissionError:
            return {"status": "error", "message": "没能保存：同名文件正被别的程序打开，或这个文件夹不允许写入。请关掉它，或换个位置再试。"}
        except (OSError, ValueError) as exc:
            logger.exception("saving an export failed")
            return {"status": "error", "message": f"没能保存：{exc}"}
        self._folder = str(chosen.parent)
        self._saved.add(str(chosen))
        return {"status": "saved", "path": str(chosen)}

    def show_in_folder(self, path: str) -> bool:
        if path not in self._saved or not os.path.isfile(path):
            return False
        subprocess.Popen(f'explorer.exe /select,"{path}"')
        return True

    def _ask(self, filename: str, kind: str) -> Path | None:
        import webview

        suffix = Path(filename).suffix
        downloads = Path.home() / "Downloads"
        answer = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=self._folder or str(downloads if downloads.is_dir() else Path.home()),
            save_filename=filename,
            file_types=(f"{kind} (*{suffix})",),
        )
        if not answer:
            return None
        chosen = Path(answer if isinstance(answer, str) else answer[0])
        if chosen.suffix.lower() == suffix.lower():
            return chosen
        # 对话框没替作者补上扩展名：补上，但不悄悄盖掉已有的文件。
        named = chosen.with_name(chosen.name + suffix)
        count = 2
        while named.exists():
            named = chosen.with_name(f"{chosen.name} ({count}){suffix}")
            count += 1
        return named


class DesktopApp:
    def __init__(self, server: LocalServer, instance: SingleInstance, log_path: Path) -> None:
        self.server = server
        self.instance = instance
        self.log_path = log_path
        self.failed = False
        self._quitting = False
        self._told_about_tray = False
        self._quit_lock = threading.Lock()
        self._window: Any = None
        self._tray: Any = None

    def run(self, storage_path: Path) -> None:
        import webview

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("InkForge.Desktop")
        webview.settings["ALLOW_DOWNLOADS"] = True
        files = FileBridge()
        self._window = webview.create_window(
            TITLE,
            html=SPLASH,
            js_api=files,
            width=1360,
            height=860,
            min_size=(480, 480),
            text_select=True,
            zoomable=True,
        )
        files._window = self._window
        # 自动深浅色、灵感草稿等存在 localStorage 里，所以不能用无痕模式。
        webview.start(
            self._after_window_opens,
            private_mode=False,
            storage_path=str(storage_path),
            icon=str(ICON),
        )

    def _after_window_opens(self) -> None:
        """在后台线程里跑：窗口先出来，服务好了再换成工作台。"""
        import webview

        try:
            if not self._window.events.shown.wait(30):
                raise StartupError("砚火的窗口没能打开。")
            self._on_ui(self._setup_ui)
            self.instance.listen(self.show)
            self.server.wait_ready()
            if webview.renderer == "edgechromium":
                self._window.load_url(self.server.url)
                self._window.events.loaded.wait(30)
                self._on_ui(self._enable_browser_keys)
            else:
                # 没装 WebView2 时 pywebview 会退回到打不开工作台的旧 IE 内核。
                self._on_ui(self._native.Hide)
                webbrowser.open(self.server.url)
                self._notify("这台电脑没有 WebView2，已改用浏览器打开。")
            self.server.wait_stopped()
            if not self._quitting:
                raise StartupError("砚火意外停止了。\n\n" + self.server.error)
        except Exception as exc:
            if self._quitting:
                return
            logger.exception("desktop app failed")
            self.failed = True
            show_error(f"{exc}\n\n日志：{self.log_path}")
            self._close()

    @property
    def _native(self) -> Any:
        return self._window.native

    def _on_ui(self, action: Callable[[], Any]) -> None:
        from System import Action

        self._native.Invoke(Action(action))

    def _setup_ui(self) -> None:
        import System.Windows.Forms as forms
        from System.Drawing import Icon

        form = self._native
        area = forms.Screen.FromControl(form).WorkingArea
        width, height = min(form.Width, area.Width), min(form.Height, area.Height)
        form.SetBounds(
            area.Left + (area.Width - width) // 2,
            area.Top + (area.Height - height) // 2,
            width,
            height,
        )

        def on_closing(_sender: Any, args: Any) -> None:
            # 只拦作者点的关闭；关机、注销时照常退出。
            if self._quitting or args.CloseReason != forms.CloseReason.UserClosing:
                self._quitting = True
                return
            args.Cancel = True
            form.Hide()
            if not self._told_about_tray:
                self._told_about_tray = True
                self._notify("砚火还在运行。点这个图标可以重新打开，右键可以退出。")

        form.FormClosing += on_closing

        menu = forms.ContextMenuStrip()

        def add(text: str, action: Callable[[], None]) -> None:
            def run() -> None:
                try:
                    action()
                except Exception as exc:
                    logger.exception("tray action failed: %s", text)
                    show_error(f"{text}没有成功。\n\n{exc}")

            # 菜单动作可能要等页面回话，不能占着界面线程。
            menu.Items.Add(text).Click += lambda *_: threading.Thread(
                target=run, daemon=True
            ).start()

        add("打开砚火", self.show)
        add("用浏览器打开", lambda: webbrowser.open(self.server.url))
        menu.Items.Add(forms.ToolStripSeparator())
        add("创建桌面快捷方式", self._create_shortcut)
        add("查看日志", lambda: os.startfile(self.log_path))
        menu.Items.Add(forms.ToolStripSeparator())
        add("退出砚火", self.quit)

        tray = forms.NotifyIcon()
        tray.Icon = Icon(str(ICON), forms.SystemInformation.SmallIconSize)
        tray.Text = f"砚火正在运行\n{self.server.url}"
        tray.ContextMenuStrip = menu

        def on_click(_sender: Any, args: Any) -> None:
            if args.Button == forms.MouseButtons.Left:
                self._show_on_ui()

        tray.MouseClick += on_click
        tray.BalloonTipClicked += lambda *_: self._show_on_ui()
        tray.Visible = True
        self._tray = tray

    def _enable_browser_keys(self) -> None:
        """pywebview 默认关掉右键菜单和 Ctrl+F，写作时要用。"""
        settings = self._native.webview.CoreWebView2.Settings
        settings.AreDefaultContextMenusEnabled = True
        settings.AreBrowserAcceleratorKeysEnabled = True

    def _notify(self, text: str) -> None:
        import System.Windows.Forms as forms

        self._tray.ShowBalloonTip(5000, TITLE, text, getattr(forms.ToolTipIcon, "None"))

    def _create_shortcut(self) -> None:
        create_shortcut()
        self._notify("桌面上已经有“砚火”图标了，以后双击它就能打开。")

    def _show_on_ui(self) -> None:
        import System.Windows.Forms as forms

        form = self._native
        form.Show()
        if form.WindowState == forms.FormWindowState.Minimized:
            form.WindowState = forms.FormWindowState.Normal
        form.Activate()

    def show(self) -> None:
        self._on_ui(self._show_on_ui)

    def _has_unsaved_edits(self) -> bool:
        answer: list[Any] = []

        def ask() -> None:
            answer.append(
                self._window.evaluate_js(
                    "typeof editVersion!=='undefined'&&editVersion!==savedVersion"
                )
            )

        # 页面卡住时不会回话，不能让“退出”也跟着卡住。
        thread = threading.Thread(target=ask, daemon=True)
        thread.start()
        thread.join(timeout=3)
        return bool(answer and answer[0])

    def quit(self) -> None:
        if not self._quit_lock.acquire(blocking=False):
            return
        try:
            warnings = []
            if self._has_unsaved_edits():
                warnings.append("有修改还没保存，退出会丢掉这些修改。")
            if (read_health(self.server.port) or {}).get("active_director_tasks"):
                warnings.append("自动创作还在进行，退出后会停下，下次可以从检查点继续。")
            if warnings and not confirm("\n".join(warnings) + "\n\n仍然退出吗？"):
                return
            self._close()
        finally:
            self._quit_lock.release()

    def _close(self) -> None:
        self._quitting = True

        def close() -> None:
            if self._tray is not None:
                self._tray.Visible = False
                self._tray.Dispose()
            self._native.Close()

        self._on_ui(close)


# --- 入口 -------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动砚火桌面端")
    parser.add_argument("--port", type=int, default=int(os.environ.get("INKFORGE_PORT", "7860")))
    parser.add_argument(
        "--skip-dependency-check", action="store_true", help="使用自备的 Python 环境时跳过依赖核对"
    )
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        parser.error("桌面端目前只支持 Windows，请改用 python -m app。")

    # pythonw 没有标准输出，任何一句 print 都会报错。
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    instance = SingleInstance(args.port)
    if not instance.is_first:
        instance.wake_first()
        return 0

    log_path = None
    try:
        if not args.skip_dependency_check and not dependencies_current():
            update_dependencies()
            return 0
        run_preflight()

        from app.core.config import settings
        from app.core.logging import configure_logging
        from app.entrypoints.server import log_file

        log_path = log_file()
        configure_logging(log_path)
        server = LocalServer(args.port)
        server.start()
        desktop = DesktopApp(server, instance, log_path)
        try:
            desktop.run(settings.database_path.parent / "webview")
        finally:
            server.stop()
    except Exception as exc:
        logger.exception("desktop startup failed")
        detail = str(exc) if isinstance(exc, StartupError) else f"砚火没能启动。\n\n{exc}"
        show_error(detail + (f"\n\n日志：{log_path}" if log_path else ""))
        return 1
    return 1 if desktop.failed else 0


if __name__ == "__main__":
    code = main()
    logging.shutdown()
    # 服务已经停好；还在等模型回话的线程不该让看不见的进程继续挂着。
    os._exit(code)
