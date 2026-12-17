"""Unified controller factory supporting hybrid, playcover, and macos channels."""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Any

import numpy as np
from maa.controller import Controller, CustomController, MacOSController, PlayCoverController
from maa.define import (
    MaaControllerFeatureEnum,
    MaaMacOSInputMethodEnum,
    MaaMacOSScreencapMethodEnum,
)
from maa.toolkit import Toolkit

from fgo_maa.controllers.models import (
    ControllerMode,
    DiscoveredTarget,
    WindowRect,
    extract_playtools_address,
)
from fgo_maa.controllers.playtools import PlayToolsClient, PlayToolsError

logger = logging.getLogger(__name__)
_CG_INITIALIZED = False


def ensure_macos_coregraphics_init() -> None:
    """Initialize CoreGraphics WindowServer connection on the calling thread.

    Prevents `Assertion failed: (did_initialize), function CGS_REQUIRE_INIT`
    when MaaFramework invokes ScreenCaptureKit from a background worker thread
    inside a headless Python CLI process.
    """
    global _CG_INITIALIZED
    if _CG_INITIALIZED or sys.platform != "darwin":
        return
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGMainDisplayID()
        _CG_INITIALIZED = True
    except OSError as exc:
        logger.warning("Failed to initialize CoreGraphics: %s", exc)


def discover_playcover_windows() -> list[DiscoveredTarget]:
    """List visible desktop windows via MaaToolkit and parse PlayTools addresses."""
    ensure_macos_coregraphics_init()
    windows = Toolkit.find_desktop_windows()
    targets: list[DiscoveredTarget] = []
    for win in windows:
        targets.append(
            DiscoveredTarget(
                window_id=int(win.hwnd),
                bundle_id=win.class_name,
                window_title=win.window_name,
                playtools_address=extract_playtools_address(win.window_name),
            )
        )
    return targets


class HybridPlayCoverController(CustomController):
    """MAA `MacSCK`-style hybrid controller built on MaaFramework `CustomController`.

    - Screencap: `MacOSController` (`ScreenCaptureKit`), with automatic titlebar cropping
      computed from MaaTools `RECT` so captured pixels match pure game content.
    - Touch/Swipe: `PlayToolsClient` TCP `TUCH`, providing background-capable in-process
      iOS touch injection without stealing mouse focus or requiring Accessibility permission.
    """

    def __init__(
        self,
        window_id: int,
        playtools_address: str,
        *,
        uuid: str = "",
        include_contact_byte: bool = True,
        crop_titlebar: bool = True,
    ) -> None:
        super().__init__()
        self._window_id = window_id
        self._playtools_address = playtools_address
        self._uuid = uuid
        self._crop_titlebar = crop_titlebar

        self._sck_controller = MacOSController(
            window_id=window_id,
            screencap_method=MaaMacOSScreencapMethodEnum.ScreenCaptureKit,
            input_method=MaaMacOSInputMethodEnum.Null,
        )
        self._playtools = PlayToolsClient(
            playtools_address,
            include_contact_byte=include_contact_byte,
        )
        self._window_rect: WindowRect | None = None
        self._last_capture_size: tuple[int, int] = (0, 0)

    def _map_to_touch_coords(self, x: int, y: int) -> tuple[int, int]:
        """Map coordinates from cropped screenshot space into MaaTools `SIZE` space."""
        touch_w, touch_h = self._playtools.screen_size
        cap_w, cap_h = self._last_capture_size
        if touch_w <= 0 or touch_h <= 0 or cap_w <= 0 or cap_h <= 0:
            return x, y
        if cap_w == touch_w and cap_h == touch_h:
            return x, y
        return round(x * touch_w / cap_w), round(y * touch_h / cap_h)

    def connect(self) -> bool:
        try:
            self._playtools.connect()
        except (OSError, PlayToolsError) as exc:
            logger.error("Hybrid controller failed to connect PlayTools: %s", exc)
            return False

        if not self._uuid:
            try:
                self._uuid = self._playtools.get_bundle_id()
            except (OSError, PlayToolsError) as exc:
                logger.warning("Failed to query BNDL from PlayTools: %s", exc)

        if self._crop_titlebar and self._playtools.version >= 3:
            try:
                self._window_rect = self._playtools.get_rect()
            except (OSError, PlayToolsError) as exc:
                logger.warning("Failed to query RECT for titlebar crop: %s", exc)
                self._window_rect = None

        job = self._sck_controller.post_connection().wait()
        return bool(job.succeeded)

    def connected(self) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return self._playtools.connected and bool(self._sck_controller.connected)

    def request_uuid(self) -> str:
        return self._uuid or f"hybrid:{self._playtools_address}:{self._window_id}"

    def get_features(self) -> int:
        return int(MaaControllerFeatureEnum.UseMouseDownAndUpInsteadOfClick)

    def start_app(self, intent: str) -> bool:
        return False

    def stop_app(self, intent: str) -> bool:
        try:
            self._playtools.stop_app()
            return True
        except (OSError, PlayToolsError):
            return False

    def screencap(self) -> np.ndarray:
        job = self._sck_controller.post_screencap().wait()
        if not job.succeeded:
            raise RuntimeError("ScreenCaptureKit screencap failed in HybridPlayCoverController")
        image = self._sck_controller.cached_image
        if image is None or image.size == 0:
            raise RuntimeError("ScreenCaptureKit returned empty cached_image")
        if self._crop_titlebar and self._window_rect is not None:
            image = self._window_rect.crop_titlebar(image)
        self._last_capture_size = (int(image.shape[1]), int(image.shape[0]))
        return image

    def click(self, x: int, y: int) -> bool:
        tx, ty = self._map_to_touch_coords(x, y)
        try:
            self._playtools.click(tx, ty)
            return True
        except (OSError, PlayToolsError):
            return False

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> bool:
        tx1, ty1 = self._map_to_touch_coords(x1, y1)
        tx2, ty2 = self._map_to_touch_coords(x2, y2)
        try:
            self._playtools.swipe(tx1, ty1, tx2, ty2, duration_ms=duration)
            return True
        except (OSError, PlayToolsError):
            return False

    def touch_down(self, contact: int, x: int, y: int, pressure: int) -> bool:
        tx, ty = self._map_to_touch_coords(x, y)
        try:
            self._playtools.touch_down(tx, ty, contact=contact)
            return True
        except (OSError, PlayToolsError):
            return False

    def touch_move(self, contact: int, x: int, y: int, pressure: int) -> bool:
        tx, ty = self._map_to_touch_coords(x, y)
        try:
            self._playtools.touch_move(tx, ty, contact=contact)
            return True
        except (OSError, PlayToolsError):
            return False

    def touch_up(self, contact: int) -> bool:
        try:
            self._playtools.touch_up(contact=contact)
            return True
        except (OSError, PlayToolsError):
            return False

    def click_key(self, keycode: int) -> bool:
        return False

    def input_text(self, text: str) -> bool:
        return False

    def key_down(self, keycode: int) -> bool:
        return False

    def key_up(self, keycode: int) -> bool:
        return False

    def get_custom_info(self) -> dict[str, Any]:
        return {
            "mode": ControllerMode.HYBRID.value,
            "window_id": self._window_id,
            "playtools_address": self._playtools_address,
            "playtools_version": self._playtools.version,
            "playtools_size": list(self._playtools.screen_size),
            "titlebar_height": self._window_rect.titlebar_height if self._window_rect else 0,
        }


def create_controller(
    mode: ControllerMode,
    *,
    playtools_address: str | None = None,
    window_id: int | None = None,
    uuid: str = "",
    macos_input_method: int = MaaMacOSInputMethodEnum.PostToPid,
    include_contact_byte: bool = True,
    crop_titlebar: bool = True,
) -> Controller:
    """Create a MaaFramework `Controller` for the requested channel."""
    if mode is ControllerMode.PLAYCOVER:
        if not playtools_address:
            raise ValueError("playcover mode requires playtools_address (host:port)")
        return PlayCoverController(address=playtools_address, uuid=uuid)

    if mode is ControllerMode.MACOS:
        if window_id is None:
            raise ValueError("macos mode requires window_id")
        ensure_macos_coregraphics_init()
        return MacOSController(
            window_id=window_id,
            screencap_method=MaaMacOSScreencapMethodEnum.ScreenCaptureKit,
            input_method=macos_input_method,
        )

    if mode is ControllerMode.HYBRID:
        if window_id is None or not playtools_address:
            raise ValueError("hybrid mode requires both window_id and playtools_address")
        ensure_macos_coregraphics_init()
        return HybridPlayCoverController(
            window_id=window_id,
            playtools_address=playtools_address,
            uuid=uuid,
            include_contact_byte=include_contact_byte,
            crop_titlebar=crop_titlebar,
        )

    raise ValueError(f"Unsupported controller mode: {mode}")
