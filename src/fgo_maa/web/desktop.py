"""Standalone macOS desktop entrypoint for `FGO-MAA.app`.

Design goals:
- Zero menu-bar icon / zero terminal window clutter.
- Portable co-located `user_data/` directly beside `FGO-MAA.app`.
- Single-instance OS lock scoped to `user_data/`: re-clicking `FGO-MAA.app` opens the
  exact port of the already-running instance (even when using a fallback ephemeral port).
- Browser-coupled lifecycle: closing the browser tab/window automatically stops any active
  run and shuts down the app after a short reload grace window (4s).
"""

from __future__ import annotations

import fcntl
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
from fgo_maa.web.storage import (
    default_storage_config_path,
    resolve_default_project_root,
    resolve_storage_layout,
)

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


def _read_recorded_port(port_file: Path) -> int | None:
    try:
        raw = port_file.read_text(encoding="utf-8").strip()
        port = int(raw)
        return port if 1 <= port <= 65535 else None
    except Exception:
        return None


def main() -> int:
    _ensure_macos_display_init()

    host = os.environ.get("FGO_MAA_HOST", DEFAULT_HOST)
    preferred_port = int(os.environ.get("FGO_MAA_PORT", str(DEFAULT_PORT)))

    project_root = resolve_default_project_root()
    layout = resolve_storage_layout(project_root)
    layout.user_data_dir.mkdir(parents=True, exist_ok=True)
    layout.log_dir.mkdir(parents=True, exist_ok=True)
    _setup_frozen_logging(layout.log_dir)

    no_browser = os.environ.get("FGO_MAA_NO_BROWSER", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    # Acquire OS-level single-instance lock in stable App Support dir (survives user_data moves).
    runtime_dir = (
        default_storage_config_path().parent
        if getattr(sys, "frozen", False)
        else layout.log_dir
    )
    runtime_dir.mkdir(parents=True, exist_ok=True)
    lock_file_path = runtime_dir / "desktop.lock"
    port_file_path = runtime_dir / "desktop.port"
    lock_fp = lock_file_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        live_port = _read_recorded_port(port_file_path) or preferred_port
        if not no_browser and _is_fgo_maa_running(host, live_port, timeout=1.0):
            _open_browser(f"http://{host}:{live_port}")
        lock_fp.close()
        return 0

    try:
        if _is_fgo_maa_running(host, preferred_port):
            if not no_browser:
                _open_browser(f"http://{host}:{preferred_port}")
            return 0

        port = _pick_port(host, preferred_port)
        port_file_path.write_text(str(port), encoding="utf-8")

        grace_sec = float(os.environ.get("FGO_MAA_AUTO_SHUTDOWN_GRACE_SEC", "4.0"))
        startup_timeout_sec = float(os.environ.get("FGO_MAA_STARTUP_TIMEOUT_SEC", "45.0"))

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
            port_file_path.unlink(missing_ok=True)
        return 0
    finally:
        try:
            fcntl.flock(lock_fp.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fp.close()


if __name__ == "__main__":
    raise SystemExit(main())
