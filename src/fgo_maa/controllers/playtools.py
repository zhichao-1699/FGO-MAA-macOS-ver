"""Pure-Python client for PlayCover's MaaTools TCP protocol.

Protocol matches both `MaaFramework`'s `PlayToolsClient.cpp` and legacy MAA's
`PlayToolsController.cpp`:
- Handshake: send `b"MAA\\x00"`, expect `b"OKAY"`
- Framed requests: `[uint16_be len][4-byte opcode][payload]`
  - `VERN` -> `uint32_be` protocol version (>= 2)
  - `SIZE` -> `uint16_be width`, `uint16_be height`
  - `RECT` -> `int16_be[8]` (window & content bounds)
  - `BNDL` -> `uint32_be len` + UTF-8 bundle ID
  - `SCRN` -> `uint32_be len` + raw RGBA pixels (v2+)
  - `BGR\\x01` -> `uint32_be w, h, len` + raw BGR pixels (v3+)
  - `TUCH` -> either 6-byte payload `(phase, x_be, y_be, contact)` (MaaFramework)
              or 5-byte payload `(phase, x_be, y_be)` (legacy MAA)
  - `TERM` -> terminate target iOS app
"""

from __future__ import annotations

import socket
import struct
import threading
import time
from collections.abc import Callable
from enum import IntEnum

import cv2
import numpy as np

from fgo_maa.controllers.models import WindowRect

HANDSHAKE_REQ = b"MAA\x00"
HANDSHAKE_ACK = b"OKAY"
MIN_PROTOCOL_VERSION = 2


class PlayToolsError(RuntimeError):
    """Raised when MaaTools TCP communication fails."""


class TouchPhase(IntEnum):
    """Mirrors iOS `UITouchPhase` expected by MaaTools."""

    BEGAN = 0
    MOVED = 1
    ENDED = 3


def parse_host_port(address: str) -> tuple[str, int]:
    """Parse `host:port` string into `(host, port)`."""
    if ":" not in address:
        raise ValueError(f"Expected 'host:port' address, got: {address!r}")
    host, port_str = address.rsplit(":", 1)
    host = host.strip()
    if not host:
        raise ValueError(f"Empty host in address: {address!r}")
    port = int(port_str.strip())
    if not (1 <= port <= 65535):
        raise ValueError(f"Port out of range (1..65535): {port}")
    return host, port


class PlayToolsClient:
    """Thread-safe TCP client for PlayCover's injected MaaTools service."""

    def __init__(
        self,
        address: str,
        *,
        timeout: float = 5.0,
        include_contact_byte: bool = True,
        socket_factory: Callable[[str, int, float], socket.socket] | None = None,
    ) -> None:
        self.address = address
        self.host, self.port = parse_host_port(address)
        self.timeout = timeout
        self.include_contact_byte = include_contact_byte
        self._socket_factory = socket_factory

        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._version: int = 0
        self._screen_size: tuple[int, int] = (0, 0)
        self._last_touch_pos: dict[int, tuple[int, int]] = {}

    @property
    def connected(self) -> bool:
        return self._sock is not None and self._screen_size[0] > 0

    @property
    def version(self) -> int:
        return self._version

    @property
    def screen_size(self) -> tuple[int, int]:
        return self._screen_size

    def connect(self) -> bool:
        """Open TCP socket, complete MAA handshake, and read `VERN` and `SIZE`."""
        with self._lock:
            if self.connected:
                return True
            self._close_locked()
            try:
                if self._socket_factory is not None:
                    sock = self._socket_factory(self.host, self.port, self.timeout)
                else:
                    sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
                self._sock = sock

                sock.sendall(HANDSHAKE_REQ)
                ack = self._recv_exact_locked(4)
                if ack != HANDSHAKE_ACK:
                    raise PlayToolsError(f"Invalid MaaTools handshake response: {ack!r}")

                self._version = self._query_version_locked()
                if self._version < MIN_PROTOCOL_VERSION:
                    raise PlayToolsError(
                        f"Unsupported MaaTools version {self._version} (< {MIN_PROTOCOL_VERSION})"
                    )
                self._screen_size = self._query_size_locked()
                return True
            except (OSError, PlayToolsError):
                self._close_locked()
                raise

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        self._screen_size = (0, 0)
        self._version = 0
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _ensure_connected_locked(self) -> socket.socket:
        if self._sock is None:
            raise PlayToolsError("PlayToolsClient is not connected")
        return self._sock

    def _recv_exact_locked(self, n: int) -> bytes:
        sock = self._ensure_connected_locked()
        chunks = bytearray()
        while len(chunks) < n:
            data = sock.recv(n - len(chunks))
            if not data:
                raise PlayToolsError(
                    f"Connection closed by MaaTools after {len(chunks)}/{n} bytes"
                )
            chunks.extend(data)
        return bytes(chunks)

    def _send_opcode_locked(self, opcode: bytes, payload: bytes = b"") -> None:
        if len(opcode) != 4:
            raise ValueError(f"Opcode must be 4 bytes, got {opcode!r}")
        sock = self._ensure_connected_locked()
        frame_len = len(opcode) + len(payload)
        header = struct.pack(">H", frame_len) + opcode
        sock.sendall(header + payload)

    def _query_version_locked(self) -> int:
        self._send_opcode_locked(b"VERN")
        (version,) = struct.unpack(">I", self._recv_exact_locked(4))
        return int(version)

    def _query_size_locked(self) -> tuple[int, int]:
        self._send_opcode_locked(b"SIZE")
        width, height = struct.unpack(">HH", self._recv_exact_locked(4))
        return int(width), int(height)

    def get_rect(self) -> WindowRect:
        """Query window and content bounds via `RECT` (requires MaaTools v3+)."""
        with self._lock:
            self._send_opcode_locked(b"RECT")
            raw = self._recv_exact_locked(16)
            values = struct.unpack(">8h", raw)
            return WindowRect(*values)

    def get_bundle_id(self) -> str:
        """Query the running iOS app bundle identifier via `BNDL`."""
        with self._lock:
            self._send_opcode_locked(b"BNDL")
            (length,) = struct.unpack(">I", self._recv_exact_locked(4))
            if length == 0:
                return ""
            return self._recv_exact_locked(length).decode("utf-8", errors="replace")

    def screencap_rgba(self) -> np.ndarray:
        """Capture frame using MaaTools `SCRN` (RGBA) and return BGR `np.ndarray`."""
        with self._lock:
            width, height = self._screen_size
            if width <= 0 or height <= 0:
                raise PlayToolsError("Screen size unknown; call connect() first")
            self._send_opcode_locked(b"SCRN")
            (image_size,) = struct.unpack(">I", self._recv_exact_locked(4))
            if image_size == 0:
                raise PlayToolsError("MaaTools SCRN returned 0-byte image")
            raw = self._recv_exact_locked(image_size)
            expected = width * height * 4
            if len(raw) != expected:
                raise PlayToolsError(
                    f"MaaTools SCRN size mismatch: got {len(raw)} bytes, "
                    f"expected {expected} ({width}x{height}x4)"
                )
            rgba = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
            return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)

    def screencap_bgr(self) -> np.ndarray:
        """Capture frame using MaaTools v3 `BGR\\x01` and return BGR `np.ndarray`."""
        with self._lock:
            self._send_opcode_locked(b"BGR\x01")
            width, height, image_size = struct.unpack(">III", self._recv_exact_locked(12))
            if width == 0 or height == 0 or image_size == 0:
                raise PlayToolsError(
                    f"MaaTools BGR returned invalid header: {width}x{height} ({image_size} bytes)"
                )
            raw = self._recv_exact_locked(image_size)
            expected = width * height * 3
            if len(raw) != expected:
                raise PlayToolsError(
                    f"MaaTools BGR size mismatch: got {len(raw)} bytes, "
                    f"expected {expected} ({width}x{height}x3)"
                )
            return np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3)).copy()

    def touch(self, phase: TouchPhase, x: int, y: int, contact: int = 0) -> None:
        """Send a raw `TUCH` touch event in MaaTools `SIZE` coordinates."""
        if not (0 <= contact <= 0xFF):
            raise ValueError(f"contact must be in 0..255, got {contact}")
        cx = max(0, min(int(x), 0xFFFF))
        cy = max(0, min(int(y), 0xFFFF))
        with self._lock:
            if self.include_contact_byte:
                payload = struct.pack(">BHHB", int(phase), cx, cy, contact)
            else:
                payload = struct.pack(">BHH", int(phase), cx, cy)
            self._send_opcode_locked(b"TUCH", payload)
            self._last_touch_pos[contact] = (cx, cy)

    def touch_down(self, x: int, y: int, contact: int = 0) -> None:
        self.touch(TouchPhase.BEGAN, x, y, contact=contact)

    def touch_move(self, x: int, y: int, contact: int = 0) -> None:
        self.touch(TouchPhase.MOVED, x, y, contact=contact)

    def touch_up(self, contact: int = 0) -> None:
        x, y = self._last_touch_pos.get(contact, (0, 0))
        self.touch(TouchPhase.ENDED, x, y, contact=contact)

    def click(self, x: int, y: int, hold_ms: int = 50, contact: int = 0) -> None:
        """Perform a tap with MAA's standard 50ms down/up hold separation."""
        self.touch_down(x, y, contact=contact)
        if hold_ms > 0:
            time.sleep(hold_ms / 1000.0)
        self.touch_up(contact=contact)

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 200,
        steps: int = 20,
        contact: int = 0,
    ) -> None:
        """Linear interpolated swipe with guaranteed `ENDED` release on error."""
        steps = max(2, steps)
        interval = max(0.002, (duration_ms / 1000.0) / steps)
        self.touch_down(x1, y1, contact=contact)
        try:
            for i in range(1, steps + 1):
                ratio = i / steps
                nx = round(x1 + (x2 - x1) * ratio)
                ny = round(y1 + (y2 - y1) * ratio)
                time.sleep(interval)
                self.touch_move(nx, ny, contact=contact)
        finally:
            self.touch_up(contact=contact)

    def stop_app(self) -> None:
        with self._lock:
            self._send_opcode_locked(b"TERM")
