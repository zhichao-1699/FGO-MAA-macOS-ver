"""Storm Pod / Starlight Teapot (星见茶壶) lifecycle hook and 720p toggle detector."""

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

from fgo_maa.hooks.events import HookEvent, HookEventType

logger = logging.getLogger(__name__)


class TeapotCoords720p:
    """Verified 1280x720 coordinates of the CN FGO Teapot toggle on Party Confirmation screen."""

    TOGGLE_BUTTON: tuple[int, int] = (883, 678)
    TOGGLE_ROI: tuple[int, int, int, int] = (848, 644, 72, 68)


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

    # Fallback HSV heuristic: OFF button is a saturated blue circle; ON shifts to warm amber/gold.
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    blue_mask = (hsv[:, :, 0] >= 95) & (hsv[:, :, 0] <= 125) & (hsv[:, :, 1] > 140) & (
        hsv[:, :, 2] > 120
    )
    return float(blue_mask.mean()) >= 0.20


class TeapotHook:
    """Lifecycle hook managing Starlight Teapot usage quota and toggle state before battle."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        max_teapots: int = 0,
        off_template: np.ndarray | None = None,
        auto_disable_when_exhausted: bool = True,
        name: str = "teapot",
    ) -> None:
        if max_teapots < 0:
            raise ValueError("max_teapots must be >= 0 (0 means unlimited)")
        self.name = name
        self.enabled = enabled
        self.max_teapots = max_teapots
        self.off_template = off_template
        self.auto_disable_when_exhausted = auto_disable_when_exhausted
        self.teapots_used = 0
        self.current_run_armed = False

    @classmethod
    def from_outer_dir(
        cls,
        outer_image_dir: Path | None,
        *,
        enabled: bool = True,
        max_teapots: int = 0,
        auto_disable_when_exhausted: bool = True,
    ) -> TeapotHook:
        tpl_path = outer_image_dir / "teapot_off.png" if outer_image_dir else None
        tpl = (
            cv2.imread(str(tpl_path), cv2.IMREAD_COLOR)
            if tpl_path is not None and tpl_path.is_file()
            else None
        )
        return cls(
            enabled=enabled,
            max_teapots=max_teapots,
            off_template=tpl,
            auto_disable_when_exhausted=auto_disable_when_exhausted,
        )

    @property
    def has_quota(self) -> bool:
        return self.max_teapots == 0 or self.teapots_used < self.max_teapots

    def want_teapot_for_next_run(self) -> bool:
        return self.enabled and self.has_quota

    def ensure_teapot_state(
        self,
        frame_bgr: np.ndarray,
        *,
        click_fn,
    ) -> bool:
        """Inspect Party frame, toggle Teapot button if needed, and return whether armed."""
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
            click_fn(*TeapotCoords720p.TOGGLE_BUTTON)
        self.current_run_armed = False
        return False

    def on_event(self, event: HookEvent) -> None:
        if event.event_type is HookEventType.SESSION_START:
            self.teapots_used = 0
            self.current_run_armed = False
        elif event.event_type is HookEventType.RUN_START:
            self.current_run_armed = False
        elif event.event_type is HookEventType.RUN_COMPLETED:
            used = bool(event.payload.get("teapot_used", self.current_run_armed))
            if used:
                self.teapots_used += 1
            self.current_run_armed = False
