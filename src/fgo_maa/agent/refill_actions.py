"""MaaFramework CustomAction bridge for controllable AP refill (apples/SQ) on 1280x720 screens."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from maa.context import Context
from maa.custom_action import CustomAction

from fgo_maa.domain.refill_policy import (
    AppleKind,
    RefillActionKind,
    RefillPolicy,
    RefillScreenObservation,
    RefillStateMachine,
    VisibleAppleOption,
)

logger = logging.getLogger(__name__)


class RefillCoords720p:
    """Verified 1280x720 coordinates for CN PlayCover FGO AP Refill dialog."""

    ICON_SEARCH_ROI: tuple[int, int, int, int] = (295, 110, 155, 450)
    ROW_CLICK_X: int = 640
    SCROLL_SWIPE_START: tuple[int, int] = (640, 480)
    SCROLL_SWIPE_END: tuple[int, int] = (640, 180)
    SCROLL_DURATION_MS: int = 450
    CONFIRM_OK_BUTTON: tuple[int, int] = (835, 560)
    CLOSE_BUTTON: tuple[int, int] = (640, 620)


APPLE_TEMPLATE_FILENAMES: dict[AppleKind, str] = {
    AppleKind.GOLD: "gold_apple.png",
    AppleKind.SILVER: "silver_apple.png",
    AppleKind.BRONZE: "bronze_apple.png",
    AppleKind.COBALT: "cobalt_apple.png",
    AppleKind.SAINT_QUARTZ: "saint_quartz.png",
}


def load_refill_templates(refill_dir: Path | None) -> dict[AppleKind, np.ndarray]:
    if refill_dir is None or not refill_dir.exists():
        return {}
    loaded: dict[AppleKind, np.ndarray] = {}
    for kind, filename in APPLE_TEMPLATE_FILENAMES.items():
        path = refill_dir / filename
        if path.is_file():
            img = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if img is not None:
                loaded[kind] = img
    return loaded


def scan_visible_apples(
    frame_bgr: np.ndarray,
    templates: Mapping[AppleKind, np.ndarray],
    *,
    threshold: float = 0.80,
    scrolled_to_bottom: bool = False,
) -> RefillScreenObservation:
    """Detect visible apple/SQ rows in the AP refill dialog and check if each row is enabled."""
    if frame_bgr.ndim != 3 or frame_bgr.shape[0] < 570 or frame_bgr.shape[1] < 960:
        raise ValueError(f"Expected 1280x720 refill frame, got shape {frame_bgr.shape}")
    rx, ry, rw, rh = RefillCoords720p.ICON_SEARCH_ROI
    search_region = frame_bgr[ry : ry + rh, rx : rx + rw]
    found: list[tuple[int, VisibleAppleOption]] = []
    for kind, tpl in templates.items():
        if (
            tpl is None
            or not tpl.size
            or search_region.shape[0] < tpl.shape[0]
            or search_region.shape[1] < tpl.shape[1]
        ):
            continue
        res = cv2.matchTemplate(search_region, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val < threshold:
            continue
        cy = ry + max_loc[1] + tpl.shape[0] // 2
        # Check brightness of the white card row to detect greyed-out 0-stock apples.
        row_strip = frame_bgr[max(0, cy - 30) : min(frame_bgr.shape[0], cy - 5), 455:760]
        mean_luma = (
            float(cv2.cvtColor(row_strip, cv2.COLOR_BGR2GRAY).mean()) if row_strip.size else 0.0
        )
        available = mean_luma >= 135.0
        found.append(
            (
                cy,
                VisibleAppleOption(
                    kind=kind,
                    click_point=(RefillCoords720p.ROW_CLICK_X, cy),
                    available=available,
                ),
            )
        )
    found.sort(key=lambda item: item[0])
    return RefillScreenObservation(
        visible_options=tuple(opt for _, opt in found),
        scrolled_to_bottom=scrolled_to_bottom,
    )


@dataclass
class RefillSession:
    policy: RefillPolicy
    templates: dict[AppleKind, np.ndarray] = field(default_factory=dict)
    state_machine: RefillStateMachine = field(init=False)
    match_threshold: float = 0.80
    action_delay_sec: float = 0.45
    confirm_settle_sec: float = 1.2
    sleeper: Callable[[float], None] = time.sleep
    stop_event: threading.Event | None = None

    def __post_init__(self) -> None:
        self.state_machine = RefillStateMachine(self.policy)

    def is_stopping(self, context: Context | None = None) -> bool:
        if self.stop_event is not None and self.stop_event.is_set():
            return True
        if context is not None:
            tasker = getattr(context, "tasker", None)
            if tasker is not None and getattr(tasker, "stopping", False) is True:
                return True
        return False

    def sleep(self, seconds: float, context: Context | None = None) -> bool:
        if seconds <= 0:
            return self.is_stopping(context)
        if self.sleeper is not time.sleep:
            self.sleeper(seconds)
            return self.is_stopping(context)
        if self.stop_event is not None:
            if self.stop_event.is_set():
                return True
            if self.stop_event.wait(seconds):
                return True
            return self.is_stopping(context)
        deadline = time.monotonic() + seconds
        while True:
            if self.is_stopping(context):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.05, remaining))

    @classmethod
    def from_refill_dir(
        cls,
        policy: RefillPolicy,
        refill_dir: Path | None,
        *,
        action_delay_sec: float = 0.45,
        stop_event: threading.Event | None = None,
    ) -> RefillSession:
        return cls(
            policy=policy,
            templates=load_refill_templates(refill_dir),
            action_delay_sec=action_delay_sec,
            stop_event=stop_event,
        )


class FgoM45RefillAction(CustomAction):
    """Handles AP refill dialog: consumes allowed apples or stops cleanly when disallowed/empty."""

    def __init__(
        self,
        session: RefillSession,
        on_stop_reason=None,
        refill_allowed_checker: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__()
        self._session = session
        self._on_stop_reason = on_stop_reason
        self._refill_allowed_checker = refill_allowed_checker

    def _stop(self, context: Context, node_name: str, reason: str) -> CustomAction.RunResult:
        if self._on_stop_reason is not None:
            self._on_stop_reason(reason)
        context.override_next(node_name, ["OuterLoop_Stop"])
        return CustomAction.RunResult(success=True)

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if self._refill_allowed_checker is not None and not self._refill_allowed_checker():
            return self._stop(
                context,
                argv.node_name,
                "AP refill skipped (draining remaining AP after target runs)",
            )
        self._session.state_machine.reset_dialog()
        ctrl = context.tasker.controller
        max_steps = self._session.policy.max_scrolls * 2 + 4
        scroll_downs_done = 0

        for _step in range(max_steps):
            if self._session.is_stopping(context):
                return CustomAction.RunResult(success=False)
            if not ctrl.post_screencap().wait().succeeded or ctrl.cached_image is None:
                return CustomAction.RunResult(success=False)
            if self._session.is_stopping(context):
                return CustomAction.RunResult(success=False)
            scrolled_bottom = scroll_downs_done >= self._session.policy.max_scrolls
            obs = scan_visible_apples(
                ctrl.cached_image,
                self._session.templates,
                threshold=self._session.match_threshold,
                scrolled_to_bottom=scrolled_bottom,
            )
            decision = self._session.state_machine.decide(obs)
            logger.info(
                "AP refill decision | kind=%s apple=%s reason=%s used=%d",
                decision.kind.value,
                decision.apple.kind.value if decision.apple else None,
                decision.reason,
                self._session.state_machine.apples_used,
            )

            if decision.kind is RefillActionKind.SELECT_APPLE and decision.apple is not None:
                if self._session.is_stopping(context):
                    return CustomAction.RunResult(success=False)
                ax, ay = decision.apple.click_point
                if not ctrl.post_click(ax, ay).wait().succeeded:
                    return CustomAction.RunResult(success=False)
                if self._session.action_delay_sec > 0:
                    if self._session.sleep(self._session.action_delay_sec, context):
                        return CustomAction.RunResult(success=False)
                cx, cy = RefillCoords720p.CONFIRM_OK_BUTTON
                if not ctrl.post_click(cx, cy).wait().succeeded:
                    return CustomAction.RunResult(success=False)
                if self._session.confirm_settle_sec > 0:
                    if self._session.sleep(self._session.confirm_settle_sec, context):
                        return CustomAction.RunResult(success=False)
                self._session.state_machine.record_refill_used()
                context.override_next(argv.node_name, ["OuterLoop_Start"])
                return CustomAction.RunResult(success=True)

            if decision.kind is RefillActionKind.SCROLL_DOWN:
                if self._session.is_stopping(context):
                    return CustomAction.RunResult(success=False)
                sx, sy = RefillCoords720p.SCROLL_SWIPE_START
                ex, ey = RefillCoords720p.SCROLL_SWIPE_END
                if not ctrl.post_swipe(
                    sx, sy, ex, ey, RefillCoords720p.SCROLL_DURATION_MS
                ).wait().succeeded:
                    return CustomAction.RunResult(success=False)
                scroll_downs_done += 1
                if self._session.action_delay_sec > 0:
                    if self._session.sleep(self._session.action_delay_sec, context):
                        return CustomAction.RunResult(success=False)
                continue

            if decision.kind is RefillActionKind.SCROLL_UP:
                if self._session.is_stopping(context):
                    return CustomAction.RunResult(success=False)
                sx, sy = RefillCoords720p.SCROLL_SWIPE_END
                ex, ey = RefillCoords720p.SCROLL_SWIPE_START
                if not ctrl.post_swipe(
                    sx, sy, ex, ey, RefillCoords720p.SCROLL_DURATION_MS
                ).wait().succeeded:
                    return CustomAction.RunResult(success=False)
                if self._session.action_delay_sec > 0:
                    if self._session.sleep(self._session.action_delay_sec, context):
                        return CustomAction.RunResult(success=False)
                continue

            return self._stop(
                context, argv.node_name, f"AP refill stopped ({decision.reason or 'stopped'})"
            )

        return self._stop(context, argv.node_name, "AP refill stopped (max_scrolls_exceeded)")
