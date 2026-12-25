"""Storm Pod (风暴罐/星光之砂) & Starlight Teapot (星见茶壶) toggle detector and lifecycle hook."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import cv2
import numpy as np

from fgo_maa.hooks.events import HookEvent, HookEventType

logger = logging.getLogger(__name__)


class ToggleMode(StrEnum):
    IGNORE = "ignore"
    ON = "on"
    OFF = "off"


class TeapotCoords720p:
    """Verified 1280x720 coordinates for CN FGO Teapot & Storm Pod toggles."""

    TOGGLE_BUTTON: tuple[int, int] = (883, 678)
    TOGGLE_ROI: tuple[int, int, int, int] = (848, 644, 72, 68)
    PARTY_CAROUSEL_ROI: tuple[int, int, int, int] = (640, 635, 320, 85)
    PARTY_DIALOG_TOGGLES_ROI: tuple[int, int, int, int] = (400, 320, 500, 140)
    PARTY_DIALOG_CLOSE_BUTTON: tuple[int, int] = (636, 567)
    REPEAT_TOGGLES_ROI: tuple[int, int, int, int] = (400, 425, 500, 95)


@dataclass(frozen=True)
class ToggleDetection:
    found: bool
    is_on: bool | None = None
    click_point: tuple[int, int] | None = None
    icon_score: float = 0.0
    state_score: float = 0.0


def _template_match_loc(
    region_bgr: np.ndarray,
    template_bgr: np.ndarray | None,
) -> tuple[float, tuple[int, int]]:
    if (
        template_bgr is None
        or not template_bgr.size
        or not region_bgr.size
        or region_bgr.shape[0] < template_bgr.shape[0]
        or region_bgr.shape[1] < template_bgr.shape[1]
    ):
        return 0.0, (0, 0)
    res = cv2.matchTemplate(region_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    return float(max_val), (int(max_loc[0]), int(max_loc[1]))


def _classify_toggle_circle_hsv(roi_bgr: np.ndarray) -> bool | None:
    if not roi_bgr.size:
        return None
    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    blue = (
        (hsv[:, :, 0] >= 95)
        & (hsv[:, :, 0] <= 125)
        & (hsv[:, :, 1] > 140)
        & (hsv[:, :, 2] > 120)
    )
    orange = (hsv[:, :, 0] <= 28) & (hsv[:, :, 1] >= 120) & (hsv[:, :, 2] >= 150)
    blue_frac = float(blue.mean())
    orange_frac = float(orange.mean())
    if max(blue_frac, orange_frac) < 0.12:
        return None
    return orange_frac > blue_frac


def detect_item_toggle(
    frame_bgr: np.ndarray,
    *,
    search_roi: tuple[int, int, int, int],
    icon_template: np.ndarray | None,
    on_template: np.ndarray | None = None,
    off_template: np.ndarray | None = None,
    icon_threshold: float = 0.80,
    state_threshold: float = 0.78,
) -> ToggleDetection:
    """Locate an item icon (teapot or storm pod) and classify its ON/OFF toggle beside it."""
    if frame_bgr.ndim != 3 or not frame_bgr.size:
        raise ValueError("Expected nonempty 3-channel BGR image")
    h_img, w_img = frame_bgr.shape[:2]
    rx, ry, rw, rh = search_roi
    x1, y1 = max(0, rx), max(0, ry)
    x2, y2 = min(w_img, rx + rw), min(h_img, ry + rh)
    region = frame_bgr[y1:y2, x1:x2]
    icon_score, (lx, ly) = _template_match_loc(region, icon_template)
    if icon_score < icon_threshold:
        return ToggleDetection(found=False, icon_score=icon_score)

    icon_x = x1 + lx
    icon_y = y1 + ly
    bx1 = max(0, icon_x + 65)
    bx2 = min(w_img, icon_x + 175)
    by1 = max(0, icon_y - 15)
    by2 = min(h_img, icon_y + 72)
    btn_roi = frame_bgr[by1:by2, bx1:bx2]

    on_score, on_loc = _template_match_loc(btn_roi, on_template)
    off_score, off_loc = _template_match_loc(btn_roi, off_template)
    best_state_score = max(on_score, off_score)
    if best_state_score >= state_threshold:
        is_on = on_score >= off_score
        loc = on_loc if is_on else off_loc
        tpl = on_template if is_on else off_template
        assert tpl is not None
        cx = bx1 + loc[0] + tpl.shape[1] // 2
        cy = by1 + loc[1] + tpl.shape[0] // 2
        return ToggleDetection(
            found=True,
            is_on=is_on,
            click_point=(cx, cy),
            icon_score=icon_score,
            state_score=best_state_score,
        )

    hsv_on = _classify_toggle_circle_hsv(btn_roi)
    if hsv_on is None:
        return ToggleDetection(found=True, is_on=None, icon_score=icon_score)
    cx = icon_x + 126
    cy = icon_y + 30
    return ToggleDetection(
        found=True,
        is_on=hsv_on,
        click_point=(min(w_img - 5, cx), min(h_img - 5, cy)),
        icon_score=icon_score,
        state_score=best_state_score,
    )


def detect_teapot_is_off(
    frame_bgr: np.ndarray,
    *,
    off_template: np.ndarray | None = None,
    threshold: float = 0.78,
) -> bool:
    """Return True if the party screen's Teapot toggle is currently OFF (blue '关' circle)."""
    if frame_bgr.ndim != 3 or frame_bgr.shape[0] < 712 or frame_bgr.shape[1] < 920:
        raise ValueError(f"Expected 1280x720 party frame, got shape {frame_bgr.shape}")
    x, y, w, h = TeapotCoords720p.TOGGLE_ROI
    roi = frame_bgr[y : y + h, x : x + w]
    if (
        off_template is not None
        and off_template.size
        and roi.shape[0] >= off_template.shape[0]
        and roi.shape[1] >= off_template.shape[1]
    ):
        score = float(cv2.matchTemplate(roi, off_template, cv2.TM_CCOEFF_NORMED).max())
        return score >= threshold

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    blue_mask = (
        (hsv[:, :, 0] >= 95)
        & (hsv[:, :, 0] <= 125)
        & (hsv[:, :, 1] > 140)
        & (hsv[:, :, 2] > 120)
    )
    return float(blue_mask.mean()) >= 0.20


class TeapotHook:
    """Lifecycle hook managing Starlight Teapot & Storm Pod toggles on Party & Repeat screens."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        max_teapots: int = 0,
        teapot_mode: ToggleMode | None = None,
        storm_pod_mode: ToggleMode = ToggleMode.IGNORE,
        max_storm_pods: int = 0,
        off_template: np.ndarray | None = None,
        on_template: np.ndarray | None = None,
        teapot_icon_template: np.ndarray | None = None,
        storm_pod_icon_template: np.ndarray | None = None,
        auto_disable_when_exhausted: bool = True,
        carousel_wait_sec: float = 4.5,
        carousel_poll_sec: float = 0.45,
        name: str = "teapot",
    ) -> None:
        if max_teapots < 0:
            raise ValueError("max_teapots must be >= 0 (0 means unlimited)")
        if max_storm_pods < 0:
            raise ValueError("max_storm_pods must be >= 0 (0 means unlimited)")
        self.name = name
        self.teapot_mode = (
            teapot_mode
            if teapot_mode is not None
            else (ToggleMode.ON if enabled else ToggleMode.IGNORE)
        )
        self.storm_pod_mode = storm_pod_mode
        self.enabled = (
            self.teapot_mode is not ToggleMode.IGNORE
            or self.storm_pod_mode is not ToggleMode.IGNORE
        )
        self.max_teapots = max_teapots
        self.max_storm_pods = max_storm_pods
        self.off_template = off_template
        self.on_template = on_template
        self.teapot_icon_template = teapot_icon_template
        self.storm_pod_icon_template = storm_pod_icon_template
        self.auto_disable_when_exhausted = auto_disable_when_exhausted
        self.carousel_wait_sec = carousel_wait_sec
        self.carousel_poll_sec = carousel_poll_sec
        self.teapots_used = 0
        self.storm_pods_used = 0
        self.current_run_armed = False
        self.current_run_storm_pod_armed = False
        self.last_disable_failed = False

    @classmethod
    def from_outer_dir(
        cls,
        outer_image_dir: Path | None,
        *,
        enabled: bool = True,
        max_teapots: int = 0,
        teapot_mode: ToggleMode | None = None,
        storm_pod_mode: ToggleMode = ToggleMode.IGNORE,
        max_storm_pods: int = 0,
        auto_disable_when_exhausted: bool = True,
    ) -> TeapotHook:
        def _load(filename: str) -> np.ndarray | None:
            if outer_image_dir is None:
                return None
            path = outer_image_dir / filename
            return cv2.imread(str(path), cv2.IMREAD_COLOR) if path.is_file() else None

        return cls(
            enabled=enabled,
            max_teapots=max_teapots,
            teapot_mode=teapot_mode,
            storm_pod_mode=storm_pod_mode,
            max_storm_pods=max_storm_pods,
            off_template=_load("teapot_off.png"),
            on_template=_load("toggle_on.png"),
            teapot_icon_template=_load("teapot_icon.png"),
            storm_pod_icon_template=_load("storm_pod_icon.png"),
            auto_disable_when_exhausted=auto_disable_when_exhausted,
        )

    @property
    def has_quota(self) -> bool:
        return self.max_teapots == 0 or self.teapots_used < self.max_teapots

    @property
    def has_storm_pod_quota(self) -> bool:
        return self.max_storm_pods == 0 or self.storm_pods_used < self.max_storm_pods

    def want_teapot_for_next_run(self) -> bool:
        return self.teapot_mode is ToggleMode.ON and self.has_quota

    def want_storm_pod_for_next_run(self) -> bool:
        return self.storm_pod_mode is ToggleMode.ON and self.has_storm_pod_quota

    def _desired_state(self, mode: ToggleMode, *, has_quota: bool) -> bool | None:
        if mode is ToggleMode.IGNORE:
            return None
        if mode is ToggleMode.OFF:
            return False
        if has_quota:
            return True
        return False if self.auto_disable_when_exhausted else None

    def _apply_toggle(
        self,
        label: str,
        detection: ToggleDetection,
        desired_on: bool | None,
        *,
        click_fn: Callable[[int, int], bool],
    ) -> bool:
        if desired_on is None or not detection.found or detection.is_on is None:
            return False
        if desired_on:
            if not detection.is_on:
                if detection.click_point is None or not click_fn(*detection.click_point):
                    return False
                logger.info("Enabled %s at %s", label, detection.click_point)
            return True
        if detection.is_on and detection.click_point is not None:
            logger.info("Disabling %s at %s", label, detection.click_point)
            if not click_fn(*detection.click_point):
                logger.error("Failed to click-disable %s at %s", label, detection.click_point)
                self.last_disable_failed = True
        return False

    def ensure_teapot_state(
        self,
        frame_bgr: np.ndarray,
        *,
        click_fn: Callable[[int, int], bool],
    ) -> bool:
        """Inspect Party frame, toggle Teapot button if needed, and return whether armed."""
        if self.teapot_icon_template is not None:
            det = detect_item_toggle(
                frame_bgr,
                search_roi=TeapotCoords720p.PARTY_CAROUSEL_ROI,
                icon_template=self.teapot_icon_template,
                on_template=self.on_template,
                off_template=self.off_template,
            )
            if not det.found:
                # Carousel is currently showing Storm Pod instead of Teapot; do NOT assume armed!
                logger.info("Teapot icon not visible on Party carousel slot; skipping toggle")
                self.current_run_armed = False
                return False
            desired = self._desired_state(self.teapot_mode, has_quota=self.has_quota)
            armed = self._apply_toggle("Starlight Teapot", det, desired, click_fn=click_fn)
            self.current_run_armed = armed
            return armed

        # Legacy single-frame fallback (when no icon template is supplied)
        is_off = detect_teapot_is_off(frame_bgr, off_template=self.off_template)
        want_on = self.want_teapot_for_next_run()

        if want_on:
            if is_off:
                logger.info(
                    "Enabling Starlight Teapot at %s (used=%d, limit=%s)",
                    TeapotCoords720p.TOGGLE_BUTTON,
                    self.teapots_used,
                    self.max_teapots or "unlimited",
                )
                if not click_fn(*TeapotCoords720p.TOGGLE_BUTTON):
                    self.current_run_armed = False
                    return False
            self.current_run_armed = True
            return True

        if not is_off and self.auto_disable_when_exhausted:
            logger.info(
                "Teapot quota exhausted; toggling OFF at %s", TeapotCoords720p.TOGGLE_BUTTON
            )
            if not click_fn(*TeapotCoords720p.TOGGLE_BUTTON):
                self.last_disable_failed = True
        self.current_run_armed = False
        return False

    def _detect_dual_dialog(self, frame_bgr: np.ndarray) -> tuple[ToggleDetection, ToggleDetection]:
        roi = TeapotCoords720p.PARTY_DIALOG_TOGGLES_ROI
        det_st = detect_item_toggle(
            frame_bgr,
            search_roi=roi,
            icon_template=self.storm_pod_icon_template,
            on_template=self.on_template,
            off_template=self.off_template,
        )
        det_tp = detect_item_toggle(
            frame_bgr,
            search_roi=roi,
            icon_template=self.teapot_icon_template,
            on_template=self.on_template,
            off_template=self.off_template,
        )
        return det_st, det_tp

    def ensure_party_toggles(
        self,
        *,
        screencap_fn: Callable[[], np.ndarray | None],
        click_fn: Callable[[int, int], bool],
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> dict[str, bool]:
        """Handle Party bottom toggle slot and multi-item '道具自动使用设定' popup (REQ-10)."""
        self.last_disable_failed = False
        desired_teapot = self._desired_state(self.teapot_mode, has_quota=self.has_quota)
        desired_storm = self._desired_state(
            self.storm_pod_mode, has_quota=self.has_storm_pod_quota
        )
        result = {"teapot": False, "storm_pod": False}
        if desired_teapot is None and desired_storm is None:
            self.current_run_armed = False
            self.current_run_storm_pod_armed = False
            return result

        # If teapot icon template is absent, fall back to legacy single-frame check for teapot.
        if (
            desired_teapot is not None
            and desired_storm is None
            and self.teapot_icon_template is None
        ):
            frame = screencap_fn()
            if frame is not None:
                result["teapot"] = self.ensure_teapot_state(frame, click_fn=click_fn)
            return result

        frame = screencap_fn()
        if frame is None:
            return result

        # 1) Check if the multi-item '道具自动使用设定' popup is already open.
        det_st, det_tp = self._detect_dual_dialog(frame)
        if det_st.found or det_tp.found:
            if desired_storm is not None:
                result["storm_pod"] = self._apply_toggle(
                    "Storm Pod", det_st, desired_storm, click_fn=click_fn
                )
            if desired_teapot is not None:
                result["teapot"] = self._apply_toggle(
                    "Starlight Teapot", det_tp, desired_teapot, click_fn=click_fn
                )
            click_fn(*TeapotCoords720p.PARTY_DIALOG_CLOSE_BUTTON)
            self.current_run_armed = result["teapot"]
            self.current_run_storm_pod_armed = result["storm_pod"]
            return result

        # 2) Inspect Party bottom slot. In multi-item quests, clicking the bottom slot opens
        # the '道具自动使用设定' popup where both Storm Pod and Teapot can be configured together.
        bottom_tp = detect_item_toggle(
            frame,
            search_roi=TeapotCoords720p.PARTY_CAROUSEL_ROI,
            icon_template=self.teapot_icon_template,
            on_template=self.on_template,
            off_template=self.off_template,
        )
        bottom_st = detect_item_toggle(
            frame,
            search_roi=TeapotCoords720p.PARTY_CAROUSEL_ROI,
            icon_template=self.storm_pod_icon_template,
            on_template=self.on_template,
            off_template=self.off_template,
        )
        trigger_pt = (
            bottom_tp.click_point
            if bottom_tp.found and bottom_tp.click_point
            else (bottom_st.click_point if bottom_st.found else None)
        )

        # Single-item optimization: if only teapot is requested, teapot is visible and ALREADY in
        # desired state, no click is needed at all.
        if (
            desired_storm is None
            and desired_teapot is not None
            and bottom_tp.found
            and bottom_tp.is_on == desired_teapot
        ):
            result["teapot"] = bool(desired_teapot)
            self.current_run_armed = result["teapot"]
            self.current_run_storm_pod_armed = False
            return result

        if trigger_pt is not None:
            click_fn(*trigger_pt)
            if self.carousel_poll_sec > 0:
                sleeper(self.carousel_poll_sec)
            after = screencap_fn()
            if after is not None:
                det_st2, det_tp2 = self._detect_dual_dialog(after)
                if det_st2.found or det_tp2.found:
                    if desired_storm is not None:
                        result["storm_pod"] = self._apply_toggle(
                            "Storm Pod", det_st2, desired_storm, click_fn=click_fn
                        )
                    if desired_teapot is not None:
                        result["teapot"] = self._apply_toggle(
                            "Starlight Teapot", det_tp2, desired_teapot, click_fn=click_fn
                        )
                    click_fn(*TeapotCoords720p.PARTY_DIALOG_CLOSE_BUTTON)
                    self.current_run_armed = result["teapot"]
                    self.current_run_storm_pod_armed = result["storm_pod"]
                    return result
                # Did not open a popup -> single-item direct toggle succeeded!
                if desired_teapot is not None and bottom_tp.found:
                    result["teapot"] = bool(desired_teapot)
                if desired_storm is not None and bottom_st.found:
                    result["storm_pod"] = bool(desired_storm)
                self.current_run_armed = result["teapot"]
                self.current_run_storm_pod_armed = result["storm_pod"]
                return result

        # 3) Fallback carousel wait when neither icon was visible on the first frame.
        pending: dict[str, tuple[bool, np.ndarray | None]] = {}
        if desired_teapot is not None:
            pending["teapot"] = (desired_teapot, self.teapot_icon_template)
        if desired_storm is not None:
            pending["storm_pod"] = (desired_storm, self.storm_pod_icon_template)
        deadline = clock() + max(0.0, self.carousel_wait_sec)
        while pending and clock() < deadline:
            if self.carousel_poll_sec > 0:
                sleeper(self.carousel_poll_sec)
            frame = screencap_fn()
            if frame is None:
                break
            for key in list(pending):
                desired_on, icon_tpl = pending[key]
                det = detect_item_toggle(
                    frame,
                    search_roi=TeapotCoords720p.PARTY_CAROUSEL_ROI,
                    icon_template=icon_tpl,
                    on_template=self.on_template,
                    off_template=self.off_template,
                )
                if det.found and det.is_on is not None:
                    result[key] = self._apply_toggle(key, det, desired_on, click_fn=click_fn)
                    pending.pop(key)

        self.current_run_armed = result["teapot"]
        self.current_run_storm_pod_armed = result["storm_pod"]
        return result

    def ensure_repeat_toggles(
        self,
        frame_bgr: np.ndarray,
        *,
        click_fn: Callable[[int, int], bool],
    ) -> dict[str, bool]:
        """Toggle both Storm Pod (left) and Teapot (right) on the Repeat Quest dialog."""
        self.last_disable_failed = False
        result = {"teapot": False, "storm_pod": False}
        desired_storm = self._desired_state(
            self.storm_pod_mode, has_quota=self.has_storm_pod_quota
        )
        if desired_storm is not None and self.storm_pod_icon_template is not None:
            det_st = detect_item_toggle(
                frame_bgr,
                search_roi=TeapotCoords720p.REPEAT_TOGGLES_ROI,
                icon_template=self.storm_pod_icon_template,
                on_template=self.on_template,
                off_template=self.off_template,
            )
            result["storm_pod"] = self._apply_toggle(
                "Storm Pod", det_st, desired_storm, click_fn=click_fn
            )

        desired_teapot = self._desired_state(self.teapot_mode, has_quota=self.has_quota)
        if desired_teapot is not None and self.teapot_icon_template is not None:
            det_tp = detect_item_toggle(
                frame_bgr,
                search_roi=TeapotCoords720p.REPEAT_TOGGLES_ROI,
                icon_template=self.teapot_icon_template,
                on_template=self.on_template,
                off_template=self.off_template,
            )
            result["teapot"] = self._apply_toggle(
                "Starlight Teapot", det_tp, desired_teapot, click_fn=click_fn
            )

        self.current_run_armed = result["teapot"]
        self.current_run_storm_pod_armed = result["storm_pod"]
        return result

    def on_event(self, event: HookEvent) -> None:
        if event.event_type is HookEventType.SESSION_START:
            self.teapots_used = 0
            self.storm_pods_used = 0
            self.current_run_armed = False
            self.current_run_storm_pod_armed = False
        elif event.event_type is HookEventType.RUN_START:
            # Preserve armed state when armed on Repeat Quest dialog right before RUN_START.
            if event.payload.get("preserve_armed", False):
                return
            self.current_run_armed = False
            self.current_run_storm_pod_armed = False
        elif event.event_type is HookEventType.RUN_COMPLETED:
            if bool(event.payload.get("teapot_used", self.current_run_armed)):
                self.teapots_used += 1
            if bool(event.payload.get("storm_pod_used", self.current_run_storm_pod_armed)):
                self.storm_pods_used += 1
            self.current_run_armed = False
            self.current_run_storm_pod_armed = False
