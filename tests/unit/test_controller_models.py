"""Offline unit tests for controller models, titlebar cropping, and frame checks."""

from __future__ import annotations

import numpy as np
import pytest

from fgo_maa.controllers.models import (
    DiscoveredTarget,
    WindowRect,
    analyze_frame,
    extract_playtools_address,
    select_fgo_window,
)


def test_extract_playtools_address() -> None:
    assert (
        extract_playtools_address("命运-冠位指定 [localhost:54321]")
        == "localhost:54321"
    )
    assert (
        extract_playtools_address("Fate/Grand Order [127.0.0.1:61000]")
        == "127.0.0.1:61000"
    )
    assert extract_playtools_address("Safari - GitHub") is None


def test_select_fgo_window_prefers_fgo_with_playtools_address() -> None:
    targets = [
        DiscoveredTarget(1, "com.apple.Safari", "Safari", None),
        DiscoveredTarget(
            2,
            "com.hypergryph.arknights",
            "明日方舟 [localhost:11111]",
            "localhost:11111",
        ),
        DiscoveredTarget(3, "com.bilibili.fatego", "命运-冠位指定", None),
        DiscoveredTarget(
            4,
            "com.bilibili.fatego",
            "命运-冠位指定 [localhost:22222]",
            "localhost:22222",
        ),
    ]
    picked = select_fgo_window(targets)
    assert picked is not None
    assert picked.window_id == 4
    assert picked.playtools_address == "localhost:22222"


def test_select_fgo_window_with_explicit_keyword() -> None:
    targets = [
        DiscoveredTarget(10, "io.playcover.PlayCover", "PlayCover", None),
        DiscoveredTarget(11, "com.bilibili.fatego", "FGO CN [localhost:33333]", "localhost:33333"),
    ]
    picked = select_fgo_window(targets, keyword="fgo cn")
    assert picked is not None
    assert picked.window_id == 11
    assert select_fgo_window(targets, keyword="nonexistent") is None


def test_window_rect_crops_titlebar_at_retina_scale() -> None:
    # Logical window: 1280x748 (28pt titlebar + 1280x720 16:9 content)
    rect = WindowRect(
        win_x=100,
        win_y=100,
        win_width=1280,
        win_height=748,
        content_x=100,
        content_y=128,
        content_width=1280,
        content_height=720,
    )
    assert rect.titlebar_height == 28

    # 2x Retina capture: 2560x1496 -> expected 56px titlebar cropped, leaving 2560x1440
    retina_img = np.zeros((1496, 2560, 3), dtype=np.uint8)
    retina_img[56:, :, :] = 200
    cropped = rect.crop_titlebar(retina_img)
    assert cropped.shape == (1440, 2560, 3)
    assert int(cropped[0, 0, 0]) == 200


def test_window_rect_skips_crop_if_already_content_aspect() -> None:
    rect = WindowRect(0, 0, 1280, 748, 0, 28, 1280, 720)
    already_16_9 = np.zeros((720, 1280, 3), dtype=np.uint8)
    result = rect.crop_titlebar(already_16_9)
    assert result.shape == (720, 1280, 3)


def test_analyze_frame_detects_16_9_and_blank_grey_frame() -> None:
    grey = np.full((720, 1280, 3), 128, dtype=np.uint8)
    report_grey = analyze_frame(grey)
    assert report_grey.is_16_9 is True
    assert report_grey.is_suspicious_blank is True

    rng = np.random.default_rng(42)
    valid = rng.integers(0, 255, size=(1080, 1920, 3), dtype=np.uint8)
    report_valid = analyze_frame(valid)
    assert report_valid.width == 1920
    assert report_valid.height == 1080
    assert report_valid.is_16_9 is True
    assert report_valid.is_suspicious_blank is False

    ipad_4_3 = rng.integers(0, 255, size=(960, 1280, 3), dtype=np.uint8)
    assert analyze_frame(ipad_4_3).is_16_9 is False

    with pytest.raises(ValueError):
        analyze_frame(np.empty((0, 0, 3), dtype=np.uint8))
