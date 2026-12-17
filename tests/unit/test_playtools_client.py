"""Offline unit tests for PlayToolsClient wire protocol using in-memory socketpair."""

from __future__ import annotations

import socket
import struct
import threading

import numpy as np
import pytest

from fgo_maa.controllers.playtools import (
    HANDSHAKE_ACK,
    HANDSHAKE_REQ,
    PlayToolsClient,
    PlayToolsError,
    TouchPhase,
    parse_host_port,
)


def _recv_exact(conn: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            raise EOFError("Client disconnected")
        buf.extend(chunk)
    return bytes(buf)


class _MockMaaToolsServer:
    def __init__(self, version: int = 3, width: int = 4, height: int = 2) -> None:
        self.version = version
        self.width = width
        self.height = height
        self.received_touches: list[tuple[int, int, int, int | None]] = []
        self.terminated = False

        self._client_sock, self._server_sock = socket.socketpair()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def make_client(self, *, include_contact_byte: bool = True) -> PlayToolsClient:
        return PlayToolsClient(
            "127.0.0.1:54321",
            include_contact_byte=include_contact_byte,
            socket_factory=lambda _h, _p, _t: self._client_sock,
        )

    def _serve(self) -> None:
        with self._server_sock as conn:
            try:
                hs = _recv_exact(conn, 4)
                if hs != HANDSHAKE_REQ:
                    conn.sendall(b"NOPE")
                    return
                conn.sendall(HANDSHAKE_ACK)

                while True:
                    (frame_len,) = struct.unpack(">H", _recv_exact(conn, 2))
                    body = _recv_exact(conn, frame_len)
                    opcode = body[:4]
                    payload = body[4:]

                    if opcode == b"VERN":
                        conn.sendall(struct.pack(">I", self.version))
                    elif opcode == b"SIZE":
                        conn.sendall(struct.pack(">HH", self.width, self.height))
                    elif opcode == b"RECT":
                        conn.sendall(struct.pack(">8h", 10, 20, 1280, 748, 10, 48, 1280, 720))
                    elif opcode == b"BNDL":
                        raw = b"com.bilibili.fatego"
                        conn.sendall(struct.pack(">I", len(raw)) + raw)
                    elif opcode == b"SCRN":
                        # Red in RGBA = (255, 0, 0, 255) -> BGR should be (0, 0, 255)
                        rgba = bytes([255, 0, 0, 255]) * (self.width * self.height)
                        conn.sendall(struct.pack(">I", len(rgba)) + rgba)
                    elif opcode == b"BGR\x01":
                        bgr = bytes([10, 20, 30]) * (self.width * self.height)
                        conn.sendall(struct.pack(">III", self.width, self.height, len(bgr)) + bgr)
                    elif opcode == b"TUCH":
                        if len(payload) == 6:
                            phase, x, y, contact = struct.unpack(">BHHB", payload)
                            self.received_touches.append((phase, x, y, contact))
                        elif len(payload) == 5:
                            phase, x, y = struct.unpack(">BHH", payload)
                            self.received_touches.append((phase, x, y, None))
                        else:
                            raise AssertionError(f"Unexpected TUCH payload len: {len(payload)}")
                    elif opcode == b"TERM":
                        self.terminated = True
                        break
            except (EOFError, OSError):
                return

    def close(self) -> None:
        try:
            self._client_sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)
        try:
            self._server_sock.close()
        except OSError:
            pass


def test_parse_host_port() -> None:
    assert parse_host_port("localhost:54321") == ("localhost", 54321)
    with pytest.raises(ValueError):
        parse_host_port("localhost")
    with pytest.raises(ValueError):
        parse_host_port("localhost:99999")


def test_playtools_client_6byte_protocol_roundtrip() -> None:
    server = _MockMaaToolsServer(version=3, width=4, height=2)
    client = server.make_client(include_contact_byte=True)
    try:
        assert client.connect() is True
        assert client.version == 3
        assert client.screen_size == (4, 2)
        assert client.get_bundle_id() == "com.bilibili.fatego"

        rect = client.get_rect()
        assert rect.titlebar_height == 28
        assert (rect.content_width, rect.content_height) == (1280, 720)

        img_rgba = client.screencap_rgba()
        assert img_rgba.shape == (2, 4, 3)
        assert np.array_equal(img_rgba[0, 0], np.array([0, 0, 255], dtype=np.uint8))

        img_bgr = client.screencap_bgr()
        assert img_bgr.shape == (2, 4, 3)
        assert np.array_equal(img_bgr[0, 0], np.array([10, 20, 30], dtype=np.uint8))

        client.click(120, 340, hold_ms=0, contact=2)
        client.stop_app()
    finally:
        client.close()
        server.close()

    assert server.received_touches == [
        (int(TouchPhase.BEGAN), 120, 340, 2),
        (int(TouchPhase.ENDED), 120, 340, 2),
    ]
    assert server.terminated is True


def test_playtools_client_5byte_legacy_touch() -> None:
    server = _MockMaaToolsServer(version=2)
    client = server.make_client(include_contact_byte=False)
    try:
        client.connect()
        client.touch_down(50, 60)
        client.touch_move(70, 80)
        client.touch_up()
    finally:
        client.close()
        server.close()

    assert server.received_touches == [
        (int(TouchPhase.BEGAN), 50, 60, None),
        (int(TouchPhase.MOVED), 70, 80, None),
        (int(TouchPhase.ENDED), 70, 80, None),
    ]


def test_playtools_client_rejects_old_version() -> None:
    server = _MockMaaToolsServer(version=1)
    client = server.make_client()
    try:
        with pytest.raises(PlayToolsError, match="Unsupported MaaTools version"):
            client.connect()
    finally:
        client.close()
        server.close()
