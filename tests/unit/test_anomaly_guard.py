"""Unit and fixture tests for global anomaly protection guard (REQ-13)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from fgo_maa.cli import build_parser
from fgo_maa.hooks import (
    AnomalyGuard,
    AnomalyGuardConfig,
    AnomalyKind,
    classify_anomaly_ocr,
    is_blank_or_crash_frame,
)
from fgo_maa.vision.ocr import OcrBox

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class _SeqOcr:
    def __init__(self, responses: list[tuple[OcrBox, ...]]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def recognize(self, image_bgr: np.ndarray) -> tuple[OcrBox, ...]:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        return self._responses[idx]


def _textured_frame() -> np.ndarray:
    rng = np.random.default_rng(42)
    return rng.integers(30, 220, (720, 1280, 3), dtype=np.uint8)


@pytest.mark.parametrize(
    ("text", "expected_kind"),
    [
        ("日期已变更，将返回标题画面。", AnomalyKind.DAY_RESET),
        ("昨日助战被使用，获得友情点 1250", AnomalyKind.SUPPORT_FP_POPUP),
        ("连续登录奖励 第365天", AnomalyKind.LOGIN_BONUS),
        ("TOUCH SCREEN", AnomalyKind.UNEXPECTED_TITLE),
        ("服务器正在维护中，请稍后再试", AnomalyKind.MAINTENANCE),
        ("发生通信错误，请重新尝试", AnomalyKind.NETWORK_ERROR),
    ],
)
def test_classify_anomaly_ocr_detects_all_kinds(text: str, expected_kind: AnomalyKind) -> None:
    hit = classify_anomaly_ocr((OcrBox(text, 300, 260, 500, 40),))
    assert hit is not None
    assert hit[0] is expected_kind


def test_classify_anomaly_ocr_zero_false_positives_on_normal_fgo_screens() -> None:
    normal_screens = [
        # Support screen contains '友情点+100' and '最后登录' — must NEVER trigger!
        (
            OcrBox("助战选择", 1038, 8, 232, 54),
            OcrBox("最后登录", 832, 212, 92, 26),
            OcrBox("1小时前", 986, 212, 94, 32),
            OcrBox("友情点+100", 1088, 266, 92, 24),
            OcrBox("友情点+25", 1088, 466, 92, 24),
        ),
        # Daily quest & Terminal screens
        (
            OcrBox("每日任务", 922, 167, 168, 48),
            OcrBox("上次执行", 626, 122, 64, 24),
            OcrBox("开始任务", 1104, 656, 124, 34),
        ),
        # Repeat quest dialog
        (
            OcrBox("连续出击", 540, 160, 200, 40),
            OcrBox("关闭", 380, 560, 120, 40),
            OcrBox("再次挑战", 760, 560, 140, 40),
        ),
    ]
    for boxes in normal_screens:
        assert classify_anomaly_ocr(boxes) is None


def test_anomaly_guard_network_blank_disconnect_thresholds_and_evidence(tmp_path: Path) -> None:
    frame = _textured_frame()
    black = np.zeros((720, 1280, 3), dtype=np.uint8)
    grey = np.full((720, 1280, 3), 128, dtype=np.uint8)
    assert is_blank_or_crash_frame(black) is True
    assert is_blank_or_crash_frame(grey) is True
    assert is_blank_or_crash_frame(frame) is False

    # 1. Brief 1-2 black transition frames must NOT trip; 3rd consecutive blank frame DOES trip.
    guard = AnomalyGuard(
        AnomalyGuardConfig(max_consecutive_blank_frames=3, screenshot_dir=tmp_path)
    )
    assert not guard.check_frame(black, now=1.0).triggered
    assert not guard.check_frame(black, now=2.0).triggered
    # Normal frame resets counter
    assert not guard.check_frame(frame, now=3.0).triggered
    assert not guard.check_frame(black, now=4.0).triggered
    assert not guard.check_frame(black, now=5.0).triggered
    det = guard.check_frame(black, now=6.0)
    assert det.triggered is True
    assert det.kind is AnomalyKind.BLANK_OR_CRASH
    assert det.screenshot_path and Path(det.screenshot_path).is_file()

    # 2. Network error requires 2 consecutive hits; Day Reset trips immediately with evidence.
    ocr = _SeqOcr(
        [
            (OcrBox("通信失败，请重试", 400, 300, 300, 40),),
            (OcrBox("助战选择", 1038, 8, 232, 54),),
            (OcrBox("日期已变更", 450, 300, 260, 40),),
        ]
    )
    guard2 = AnomalyGuard(
        AnomalyGuardConfig(
            ocr_check_interval_sec=5.0,
            max_consecutive_network_errors=2,
            screenshot_dir=tmp_path,
        ),
        ocr_engine=ocr,
    )
    assert not guard2.check_frame(frame, now=0.0).triggered  # network error #1 -> tolerated
    assert not guard2.check_frame(frame, now=2.0).triggered  # throttled (interval 5s)
    assert ocr.calls == 1
    assert not guard2.check_frame(frame, now=6.0).triggered  # normal -> resets network counter
    assert ocr.calls == 2
    # force_ocr bypasses interval immediately (used when screen stays static >= 4s)
    det_reset = guard2.check_frame(frame, now=7.0, force_ocr=True)
    assert det_reset.triggered is True
    assert det_reset.kind is AnomalyKind.DAY_RESET
    assert det_reset.matched_cue == "日期已变更"
    assert Path(det_reset.screenshot_path).is_file()

    # 3. Consecutive controller/screencap failures trip DISCONNECTED
    guard3 = AnomalyGuard(AnomalyGuardConfig(max_consecutive_screencap_failures=3))
    assert not guard3.record_controller_failure("timeout").triggered
    assert not guard3.record_controller_failure("timeout").triggered
    det_disc = guard3.record_controller_failure("timeout")
    assert det_disc.triggered is True
    assert det_disc.kind is AnomalyKind.DISCONNECTED


def test_cli_no_anomaly_guard_flag_defaults_enabled() -> None:
    parser = build_parser()
    args_default = parser.parse_args(["run"])
    assert args_default.no_anomaly_guard is False
    args_off = parser.parse_args(["run", "--no-anomaly-guard"])
    assert args_off.no_anomaly_guard is True


@pytest.mark.skipif(
    not (PROJECT_ROOT / "tests/fixtures").exists(),
    reason="Local 720p fixtures not present",
)
def test_all_local_fixtures_never_false_positive_as_blank() -> None:
    fixtures = sorted((PROJECT_ROOT / "tests/fixtures").glob("*/*.png"))
    assert fixtures
    for path in fixtures:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        assert img is not None
        assert is_blank_or_crash_frame(img) is False, f"False blank on {path}"
