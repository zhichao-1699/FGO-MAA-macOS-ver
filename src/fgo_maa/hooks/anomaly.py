"""Global anomaly protection guard (REQ-13): day-reset, FP popup, crash & disconnect."""

from __future__ import annotations

import time
from enum import StrEnum
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from fgo_maa.vision.ocr import OcrBox, OcrEngine


class AnomalyKind(StrEnum):
    DAY_RESET = "day_reset"
    SUPPORT_FP_POPUP = "support_fp_popup"
    LOGIN_BONUS = "login_bonus"
    UNEXPECTED_TITLE = "unexpected_title"
    MAINTENANCE = "maintenance"
    NETWORK_ERROR = "network_error"
    BLANK_OR_CRASH = "blank_or_crash"
    DISCONNECTED = "disconnected"


class AnomalyGuardConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool = True
    stop_on_day_reset: bool = True
    stop_on_support_fp: bool = True
    stop_on_login_bonus: bool = True
    stop_on_unexpected_title: bool = True
    stop_on_maintenance: bool = True
    stop_on_network_error: bool = True
    max_consecutive_network_errors: int = Field(default=2, ge=1, le=10)
    max_consecutive_screencap_failures: int = Field(default=3, ge=1, le=20)
    max_consecutive_blank_frames: int = Field(default=3, ge=1, le=20)
    ocr_check_interval_sec: float = Field(default=8.0, ge=0.0, le=120.0)
    screenshot_dir: Path | None = None


class AnomalyDetection(BaseModel):
    model_config = ConfigDict(frozen=True)

    triggered: bool
    kind: AnomalyKind | None = None
    matched_cue: str = ""
    reason: str = ""
    screenshot_path: str = ""


# High-specificity CN FGO anomaly cues designed for zero false positives on normal screens
# (Support's '友情点+100'/'最后登录', Daily's '每日任务', and normal '返回'/'确认' never match).
DAY_RESET_CUES: tuple[str, ...] = (
    "日期已变更",
    "日期变更",
    "返回标题画面",
    "回到标题画面",
    "将返回标题",
    "服务器日期",
    "新的一天",
)
SUPPORT_FP_CUES: tuple[str, ...] = (
    "获得友情点",
    "助战被使用",
    "被作为助战使用",
    "昨日助战",
    "支援报告",
    "友情点总计",
    "期间内助战",
)
LOGIN_BONUS_CUES: tuple[str, ...] = (
    "连续登录奖励",
    "累计登录奖励",
    "今日登录奖励",
    "登录奖励领取",
)
UNEXPECTED_TITLE_CUES: tuple[str, ...] = (
    "TOUCH SCREEN",
    "点击屏幕开始",
    "点击画面开始",
)
MAINTENANCE_CUES: tuple[str, ...] = (
    "正在维护",
    "维护中",
    "服务器维护",
    "定期维护",
    "更新至最新版本",
    "前往应用商店",
    "有新版本",
)
NETWORK_ERROR_CUES: tuple[str, ...] = (
    "通信失败",
    "通信错误",
    "发生通信错误",
    "连接失败",
    "无法连接到服务器",
    "连接超时",
    "网络异常",
)


def classify_anomaly_ocr(
    boxes: tuple[OcrBox, ...],
    config: AnomalyGuardConfig | None = None,
) -> tuple[AnomalyKind, str] | None:
    """Classify OCR boxes for unexpected FGO anomaly states; returns `(kind, cue)` or `None`."""
    cfg = config or AnomalyGuardConfig()
    if not cfg.enabled or not boxes:
        return None

    joined = " ".join(box.text.strip() for box in boxes if box.text.strip())
    upper = joined.upper()

    rules: tuple[tuple[bool, AnomalyKind, tuple[str, ...]], ...] = (
        (cfg.stop_on_maintenance, AnomalyKind.MAINTENANCE, MAINTENANCE_CUES),
        (cfg.stop_on_day_reset, AnomalyKind.DAY_RESET, DAY_RESET_CUES),
        (cfg.stop_on_support_fp, AnomalyKind.SUPPORT_FP_POPUP, SUPPORT_FP_CUES),
        (cfg.stop_on_login_bonus, AnomalyKind.LOGIN_BONUS, LOGIN_BONUS_CUES),
        (cfg.stop_on_unexpected_title, AnomalyKind.UNEXPECTED_TITLE, UNEXPECTED_TITLE_CUES),
        (cfg.stop_on_network_error, AnomalyKind.NETWORK_ERROR, NETWORK_ERROR_CUES),
    )
    for enabled, kind, cues in rules:
        if not enabled:
            continue
        for cue in cues:
            if cue.upper() in upper:
                return kind, cue
    return None


def is_blank_or_crash_frame(frame_bgr: np.ndarray) -> bool:
    """Return True if frame is solid black, uniform grey, or corrupted (std_dev < 2.0)."""
    if frame_bgr.ndim != 3 or not frame_bgr.size:
        return True
    std_dev = float(frame_bgr.std())
    if std_dev < 2.0:
        return True
    mean_val = float(frame_bgr.mean())
    return mean_val < 3.0 and std_dev < 5.0


class AnomalyGuard:
    """Stateful safety monitor detecting FGO anomalies and capturing diagnostic evidence."""

    def __init__(
        self,
        config: AnomalyGuardConfig | None = None,
        *,
        ocr_engine: OcrEngine | None = None,
    ) -> None:
        self.config = config or AnomalyGuardConfig()
        self.ocr_engine = ocr_engine
        self.reset()

    def reset(self) -> None:
        self.triggered = False
        self.last_detection: AnomalyDetection | None = None
        self._consecutive_screencap_failures = 0
        self._consecutive_blank_frames = 0
        self._consecutive_network_errors = 0
        self._last_ocr_time: float | None = None

    def _save_evidence(self, frame_bgr: np.ndarray | None, kind: AnomalyKind) -> str:
        if frame_bgr is None or not getattr(frame_bgr, "size", 0):
            return ""
        if self.config.screenshot_dir is None:
            return ""
        try:
            self.config.screenshot_dir.mkdir(parents=True, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            path = self.config.screenshot_dir / f"anomaly_{kind.value}_{ts}.png"
            if not cv2.imwrite(str(path), frame_bgr):
                return ""
            return str(path)
        except Exception:
            # Never allow evidence write errors to prevent anomaly stop signaling.
            return ""

    def _trip(
        self,
        kind: AnomalyKind,
        *,
        cue: str = "",
        reason: str,
        frame_bgr: np.ndarray | None = None,
    ) -> AnomalyDetection:
        saved = self._save_evidence(frame_bgr, kind)
        det = AnomalyDetection(
            triggered=True,
            kind=kind,
            matched_cue=cue,
            reason=reason,
            screenshot_path=saved,
        )
        self.triggered = True
        self.last_detection = det
        return det

    def record_controller_failure(
        self, detail: str = "screencap/connection failed"
    ) -> AnomalyDetection:
        """Record a controller disconnect or failed screencap; trips after threshold."""
        if not self.config.enabled:
            return AnomalyDetection(triggered=False)
        self._consecutive_screencap_failures += 1
        if self._consecutive_screencap_failures >= self.config.max_consecutive_screencap_failures:
            return self._trip(
                AnomalyKind.DISCONNECTED,
                cue=detail,
                reason=(
                    f"Anomaly guard stopped (disconnected: {detail} "
                    f"x{self._consecutive_screencap_failures})"
                ),
            )
        return AnomalyDetection(triggered=False)

    def check_frame(
        self,
        frame_bgr: np.ndarray | None,
        *,
        now: float,
        force_ocr: bool = False,
    ) -> AnomalyDetection:
        """Inspect a live frame for crash/blank states and periodic/forced OCR anomalies."""
        if not self.config.enabled:
            return AnomalyDetection(triggered=False)
        if frame_bgr is None or not getattr(frame_bgr, "size", 0):
            return self.record_controller_failure("empty frame")

        self._consecutive_screencap_failures = 0

        if is_blank_or_crash_frame(frame_bgr):
            self._consecutive_blank_frames += 1
            if self._consecutive_blank_frames >= self.config.max_consecutive_blank_frames:
                return self._trip(
                    AnomalyKind.BLANK_OR_CRASH,
                    cue="solid_blank_frame",
                    reason=(
                        f"Anomaly guard stopped (blank_or_crash: "
                        f"{self._consecutive_blank_frames} consecutive blank/black frames)"
                    ),
                    frame_bgr=frame_bgr,
                )
            return AnomalyDetection(triggered=False)
        self._consecutive_blank_frames = 0

        if self.ocr_engine is None:
            return AnomalyDetection(triggered=False)
        due = (
            force_ocr
            or self._last_ocr_time is None
            or (now - self._last_ocr_time) >= self.config.ocr_check_interval_sec
        )
        if not due:
            return AnomalyDetection(triggered=False)

        self._last_ocr_time = now
        try:
            boxes = self.ocr_engine.recognize(frame_bgr)
        except Exception:
            return AnomalyDetection(triggered=False)

        hit = classify_anomaly_ocr(boxes, self.config)
        if hit is None:
            self._consecutive_network_errors = 0
            return AnomalyDetection(triggered=False)

        kind, cue = hit
        if kind is AnomalyKind.NETWORK_ERROR:
            self._consecutive_network_errors += 1
            if self._consecutive_network_errors < self.config.max_consecutive_network_errors:
                return AnomalyDetection(triggered=False)
            return self._trip(
                kind,
                cue=cue,
                reason=(
                    f"Anomaly guard stopped (network_error: matched {cue!r} "
                    f"x{self._consecutive_network_errors})"
                ),
                frame_bgr=frame_bgr,
            )

        self._consecutive_network_errors = 0
        return self._trip(
            kind,
            cue=cue,
            reason=f"Anomaly guard stopped ({kind.value}: matched {cue!r})",
            frame_bgr=frame_bgr,
        )
