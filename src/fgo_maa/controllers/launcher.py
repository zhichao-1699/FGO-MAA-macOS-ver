"""Optional auto-launcher for PlayCover CN FGO: opens app, handles update popups, enters home."""

from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from fgo_maa.controllers.factory import discover_playcover_windows
from fgo_maa.controllers.models import DiscoveredTarget, select_fgo_window
from fgo_maa.vision.ocr import AppleVisionOcrEngine, OcrBox, OcrEngine

logger = logging.getLogger(__name__)

# Keywords indicating the game has reached home / terminal / quest / support / battle UI.
HOME_SCREEN_KEYWORDS: tuple[str, ...] = (
    "迦勒底之门",
    "每日任务",
    "助战选择",
    "队伍确认",
    "白纸化地球",
    "冠位戴冠战",
    "上次执行",
    "开始任务",
    "终端",
    "菜单",
)

# Keywords for interactive update / download / confirmation buttons during boot.
CONFIRM_BUTTON_KEYWORDS: tuple[str, ...] = (
    "确定",
    "决定",
    "确认",
    "下载",
    "更新",
    "同意",
    "关闭",
    "跳过",
    "是",
    "OK",
)

# Keywords indicating a notice / resource-update dialog is active (click confirm over tap).
DIALOG_CONTEXT_KEYWORDS: tuple[str, ...] = (
    "更新",
    "下载",
    "资源",
    "数据",
    "公告",
    "确认",
    "重试",
    "连接",
    "网络",
)

# Keywords indicating the game is actively loading/connecting (wait instead of spamming taps).
LOADING_SCREEN_KEYWORDS: tuple[str, ...] = (
    "重连中",
    "连接中",
    "加载中",
    "下载中",
    "CONNECTING",
    "LOADING",
)

TITLE_TAP_POINT_720P: tuple[int, int] = (640, 560)


@dataclass(frozen=True)
class LaunchConfig:
    bundle_id: str = "com.bilibili.fatego"
    window_keyword: str | None = None
    window_wait_timeout_sec: float = 45.0
    enter_home_timeout_sec: float = 120.0
    poll_interval_sec: float = 2.0
    title_tap_point: tuple[int, int] = TITLE_TAP_POINT_720P
    launch_if_missing: bool = True


@dataclass(frozen=True)
class LaunchResult:
    entered_home: bool
    reason: str
    taps_sent: int = 0
    confirmations_clicked: int = 0
    matched_keyword: str = ""
    target: DiscoveredTarget | None = None


def _box_center(box: OcrBox) -> tuple[int, int]:
    return (box.x + box.w // 2, box.y + box.h // 2)


def classify_boot_screen(boxes: tuple[OcrBox, ...]) -> tuple[str, tuple[int, int] | None, str]:
    """Classify a boot/title frame from OCR boxes into ('home' | 'confirm' | 'tap', point, cue).

    Priority:
    1. If a dialog context keyword (update/download/notice/retry) is present AND a confirm/close
       button box exists in the lower half of the screen, click that button.
    2. If any home/terminal/quest/support keyword is visible (and no blocking update dialog),
       report 'home'.
    3. Otherwise tap the safe title screen point to advance past logos/title/login bonus.
    """
    full_text = " ".join(box.text for box in boxes)
    has_dialog_cue = any(kw in full_text for kw in DIALOG_CONTEXT_KEYWORDS)

    if has_dialog_cue:
        # Prefer confirm/download buttons; allow top-right/bottom '关闭' on announcement popups.
        candidates: list[tuple[int, OcrBox, str]] = []
        for box in boxes:
            cleaned = box.text.strip()
            for rank, kw in enumerate(CONFIRM_BUTTON_KEYWORDS):
                if kw == cleaned or (len(cleaned) <= 6 and kw in cleaned):
                    if box.y >= 320 or kw in ("关闭", "跳过"):
                        candidates.append((rank, box, kw))
                    break
        if candidates:
            candidates.sort(key=lambda item: (item[0], -item[1].x))
            _, chosen, kw = candidates[0]
            return "confirm", _box_center(chosen), kw

    for kw in HOME_SCREEN_KEYWORDS:
        if kw in full_text:
            return "home", None, kw

    for kw in LOADING_SCREEN_KEYWORDS:
        if kw in full_text:
            return "wait", None, kw

    return "tap", TITLE_TAP_POINT_720P, "title_advance"


def launch_playcover_app(
    bundle_id: str = "com.bilibili.fatego",
    *,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> bool:
    """Open the PlayCover-wrapped iOS app via its container path or LaunchServices bundle ID."""
    app_bundle = (
        Path.home()
        / "Library"
        / "Containers"
        / "io.playcover.PlayCover"
        / "Applications"
        / f"{bundle_id}.app"
    )
    commands: list[list[str]] = []
    if app_bundle.exists():
        commands.append(["open", "-a", str(app_bundle)])
    commands.append(["open", "-b", bundle_id])

    for cmd in commands:
        try:
            proc = runner(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
            if proc.returncode == 0:
                return True
            logger.warning(
                "%s returned %d: %s",
                " ".join(cmd),
                proc.returncode,
                (proc.stderr or "").strip(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("Failed to run %s: %s", " ".join(cmd), exc)
    return False


def wait_for_fgo_window(
    *,
    window_keyword: str | None = None,
    timeout_sec: float = 45.0,
    poll_interval_sec: float = 1.5,
    discover_fn: Callable[[], list[DiscoveredTarget]] = discover_playcover_windows,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> DiscoveredTarget | None:
    """Poll desktop windows until PlayCover FGO with a MaaTools endpoint is ready."""
    deadline = clock() + max(0.0, timeout_sec)
    while True:
        target = select_fgo_window(discover_fn(), keyword=window_keyword)
        if target is not None and target.playtools_address:
            return target
        if clock() >= deadline:
            return target
        if poll_interval_sec > 0:
            sleeper(poll_interval_sec)


def advance_boot_to_home(
    *,
    screencap_fn: Callable[[], np.ndarray | None],
    click_fn: Callable[[int, int], bool],
    ocr_engine: OcrEngine | None = None,
    config: LaunchConfig | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> LaunchResult:
    """Tap through FGO logos, update/download confirmations, and login notices until home."""
    cfg = config or LaunchConfig()
    engine = ocr_engine if ocr_engine is not None else AppleVisionOcrEngine()
    deadline = clock() + max(0.0, cfg.enter_home_timeout_sec)
    taps = 0
    confirms = 0

    while True:
        try:
            frame = screencap_fn()
        except Exception as exc:
            logger.debug("Transient screencap error during boot: %s", exc)
            frame = None
        if frame is not None and frame.size:
            boxes = engine.recognize(frame)
            action, point, cue = classify_boot_screen(boxes)
            if action == "home":
                return LaunchResult(
                    entered_home=True,
                    reason=f"Reached game UI ({cue})",
                    taps_sent=taps,
                    confirmations_clicked=confirms,
                    matched_keyword=cue,
                )
            if action == "wait":
                logger.debug("Boot screen loading (%s), waiting...", cue)
            elif action == "confirm" and point is not None:
                logger.info("Clicking boot confirmation (%s) at %s", cue, point)
                if click_fn(*point):
                    confirms += 1
                    taps += 1
            else:
                tx, ty = point or cfg.title_tap_point
                if click_fn(tx, ty):
                    taps += 1

        if clock() >= deadline:
            return LaunchResult(
                entered_home=False,
                reason=f"Timed out after {cfg.enter_home_timeout_sec:.0f}s waiting for home screen",
                taps_sent=taps,
                confirmations_clicked=confirms,
            )
        if cfg.poll_interval_sec > 0:
            sleeper(cfg.poll_interval_sec)
