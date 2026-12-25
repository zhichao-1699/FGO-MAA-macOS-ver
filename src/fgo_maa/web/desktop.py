"""Standalone macOS desktop entrypoint for `FGO-MAA.app`.

Design goals:
- Zero menu-bar icon / zero terminal window clutter.
- Portable co-located `user_data/` directly beside `FGO-MAA.app`.
- Single-instance check: re-clicking `FGO-MAA.app` focuses/opens the running browser UI.
- Browser-coupled lifecycle: closing the browser tab/window automatically stops any active
  run and shuts down the app after a short reload grace window (4s).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from fgo_maa.web.app import _ensure_macos_display_init, create_app
from fgo_maa.web.storage import resolve_default_project_root, resolve_storage_layout

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def _is_fgo_maa_running(host: str, port: int, timeout: float = 0.6) -> bool:
    url = f"http://{host}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return isinstance(data, dict) and data.get("status") == "ok"
    except Exception:
        return False


def _pick_port(host: str, preferred: int = DEFAULT_PORT) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, preferred))
            return preferred
        except OSError:
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _open_browser(url: str) -> None:
    if sys.platform == "darwin":
        try:
            subprocess.Popen(
                ["/usr/bin/open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except Exception:
            pass
    webbrowser.open(url)


def _wait_ready_and_open(host: str, port: int, *, stop_flag: threading.Event) -> None:
    url = f"http://{host}:{port}"
    deadline = time.monotonic() + 20.0
    while not stop_flag.is_set() and time.monotonic() < deadline:
        if _is_fgo_maa_running(host, port, timeout=0.35):
            _open_browser(url)
            return
        time.sleep(0.15)


def _setup_frozen_logging(log_dir: Path) -> None:
    if not getattr(sys, "frozen", False):
        return
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = (log_dir / "desktop.log").open("a", encoding="utf-8", buffering=1)
        sys.stdout = log_file
        sys.stderr = log_file
    except Exception:
        pass


def main() -> int:
    _ensure_macos_display_init()

    host = os.environ.get("FGO_MAA_HOST", DEFAULT_HOST)
    preferred_port = int(os.environ.get("FGO_MAA_PORT", str(DEFAULT_PORT)))

    # 1. Single-instance check: if already running on preferred port, just open the browser
    if _is_fgo_maa_running(host, preferred_port):
        _open_browser(f"http://{host}:{preferred_port}")
        return 0

    project_root = resolve_default_project_root()
    layout = resolve_storage_layout(project_root)
    layout.user_data_dir.mkdir(parents=True, exist_ok=True)
    layout.log_dir.mkdir(parents=True, exist_ok=True)
    _setup_frozen_logging(layout.log_dir)

    port = _pick_port(host, preferred_port)
    grace_sec = float(os.environ.get("FGO_MAA_AUTO_SHUTDOWN_GRACE_SEC", "4.0"))
    startup_timeout_sec = float(os.environ.get("FGO_MAA_STARTUP_TIMEOUT_SEC", "45.0"))
    no_browser = os.environ.get("FGO_MAA_NO_BROWSER", "").strip().lower() in {"1", "true", "yes"}

    server_holder: dict[str, uvicorn.Server] = {}

    def _trigger_shutdown() -> None:
        srv = server_holder.get("server")
        if srv is not None:
            srv.should_exit = True

    app = create_app(
        project_root=project_root,
        master_db_dir=layout.master_db_dir,
        user_data_dir=layout.user_data_dir,
        auto_shutdown_grace_sec=grace_sec,
        auto_shutdown_startup_timeout_sec=startup_timeout_sec,
        on_auto_shutdown=_trigger_shutdown,
    )

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_holder["server"] = server

    stop_opener = threading.Event()
    if not no_browser:
        threading.Thread(
            target=_wait_ready_and_open,
            args=(host, port),
            kwargs={"stop_flag": stop_opener},
            daemon=True,
        ).start()

    try:
        server.run()
    finally:
        stop_opener.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
