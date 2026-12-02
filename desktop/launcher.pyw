"""Cross-platform windowless desktop launcher for AiP Clinical Studio.

Runs under signed pythonw.exe on Windows (Smart App Control compliant, zero console window)
or python3 on macOS/Linux, manages the local FastAPI workstation server lifecycle,
and opens a dedicated Edge/Chrome desktop window (--app mode) with isolated data storage.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def show_error_dialog(title: str, message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        sys.stderr.write(f"{title}: {message}\n")


def find_free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", port))
                return int(sock.getsockname()[1])
        except OSError:
            continue
    return 8765


def get_app_data_root() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "AiP Clinical Studio"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "AiP Clinical Studio"
    return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "aip-clinical-studio"


def resolve_python_exe(app_root: Path) -> Path:
    candidates = [
        app_root / ".venv" / "Scripts" / "python.exe",
        app_root / ".venv" / "bin" / "python",
        app_root / "backend" / ".venv" / "Scripts" / "python.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    return Path(sys.executable)


def resolve_browser_exe() -> str | None:
    if sys.platform.startswith("win"):
        candidates = [
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                return found
    return None


def wait_for_health(url: str, proc: subprocess.Popen[bytes], timeout_sec: float = 25.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.25)
    return False


def terminate_process(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=4)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> int:
    app_root = Path(__file__).resolve().parent.parent
    backend_dir = app_root / "backend"
    if not (backend_dir / "app" / "main.py").exists():
        show_error_dialog("AiP Clinical Studio", f"Backend entry point not found:\n{backend_dir}")
        return 1

    if "--check" in sys.argv:
        sys.path.insert(0, str(backend_dir))
        import app.main  # noqa: F401
        print("LAUNCHER_SELF_CHECK_OK")
        return 0

    data_root = get_app_data_root()
    data_dir = data_root / "data"
    logs_dir = data_root / "logs"
    profile_dir = data_root / "webview-profile"
    data_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    profile_dir.mkdir(parents=True, exist_ok=True)

    port = find_free_port(8765)
    python_exe = resolve_python_exe(app_root)
    server_log_path = logs_dir / "server.log"

    env = os.environ.copy()
    env["AIP_DATA_DIR"] = str(data_dir)
    env["AIP_CORS_ORIGINS"] = f"http://127.0.0.1:{port},http://localhost:{port}"

    creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
    log_handle = server_log_path.open("w", encoding="utf-8", errors="replace")

    server_proc: subprocess.Popen[bytes] | None = None
    try:
        server_proc = subprocess.Popen(
            [str(python_exe), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(backend_dir),
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
        )

        base_url = f"http://127.0.0.1:{port}/"
        if not wait_for_health(base_url + "api/health", server_proc, timeout_sec=25.0):
            terminate_process(server_proc)
            show_error_dialog(
                "AiP Clinical Studio",
                f"Local clinical engine failed to respond on port {port}.\nCheck logs:\n{server_log_path}",
            )
            return 1

        browser_exe = resolve_browser_exe()
        if browser_exe:
            ui_proc = subprocess.Popen(
                [
                    browser_exe,
                    f"--app={base_url}",
                    f"--user-data-dir={profile_dir}",
                    "--window-size=1440,920",
                    "--no-first-run",
                    "--disable-features=TranslateUI",
                ]
            )
            ui_proc.wait()
        else:
            import webbrowser

            webbrowser.open(base_url)
            try:
                import tkinter as tk
                from tkinter import messagebox

                root = tk.Tk()
                root.withdraw()
                messagebox.showinfo(
                    "AiP Clinical Studio",
                    f"AiP Clinical Studio is running at {base_url}\n\nClick OK when finished to shut down the local workstation server.",
                )
                root.destroy()
            except Exception:
                server_proc.wait()
    finally:
        terminate_process(server_proc)
        log_handle.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
