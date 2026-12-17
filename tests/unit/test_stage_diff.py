"""Synthetic and optional real-frame wave change regression tests."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from fgo_maa.vision import (
    DEFAULT_MATCH_THRESHOLD,
    DEFAULT_WAVE_ROI,
    StageChangeDetector,
    binarize_wave_region,
    binary_similarity,
)


def wave_frame(number, background=0):
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    x, y, _, _ = DEFAULT_WAVE_ROI
    cv2.putText(
        frame,
        str(number),
        (x + 2, y + 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (255, 255, 255),
        thickness=2,
        lineType=cv2.LINE_8,
    )
    return np.where(frame > 170, 255, background).astype(np.uint8)


def test_wave_sequence_and_reset():
    detector = StageChangeDetector()
    first = detector.check_and_update(wave_frame(1))
    assert first.changed and first.similarity == 0.0
    assert 0 < first.white_ratio < 1
    same = detector.check_and_update(wave_frame(1))
    assert not same.changed and same.similarity == 1.0
    noisy = detector.check_and_update(wave_frame(1, background=150))
    assert not noisy.changed and noisy.similarity == 1.0
    assert noisy.white_ratio == first.white_ratio
    changed = detector.check_and_update(wave_frame(2))
    assert changed.changed and changed.similarity < DEFAULT_MATCH_THRESHOLD
    assert not detector.check_and_update(wave_frame(2)).changed
    detector.reset()
    reset = detector.check_and_update(wave_frame(2))
    assert reset.changed and reset.similarity == 0.0


def test_unchanged_frames_preserve_reference():
    # Each small step matches its predecessor, but drift from the reference must trigger.
    a = np.array([[255] * 10 + [0] * 10], dtype=np.uint8)
    b = a.copy()
    b[0, [0, 10]] = [0, 255]
    c = b.copy()
    c[0, [1, 11]] = [0, 255]
    detector = StageChangeDetector(roi=(0, 0, 20, 1), match_threshold=0.7)
    assert detector.check_and_update(a).changed
    assert not detector.check_and_update(b).changed
    assert binary_similarity(b, c) > 0.7
    result = detector.check_and_update(c)
    assert result.changed
    assert result.similarity == pytest.approx(binary_similarity(a, c))


def test_threshold_and_bgr_conversion():
    gray = np.array([[170, 171, 172, 255]], dtype=np.uint8)
    expected = np.array([[0, 0, 255, 255]], dtype=np.uint8)
    mask = binarize_wave_region(gray, (0, 0, 4, 1))
    np.testing.assert_array_equal(mask, expected)
    assert mask.dtype == np.uint8 and mask.ndim == 2
    bgr = np.array([[[255, 0, 0], [0, 255, 0], [255, 255, 255]]], dtype=np.uint8)
    np.testing.assert_array_equal(binarize_wave_region(bgr, (0, 0, 3, 1)), [[0, 0, 255]])


@pytest.mark.parametrize("a,b,expected", [(0, 0, 1.0), (255, 255, 1.0), (0, 255, 0.0)])
def test_constant_masks(a, b, expected):
    left = np.full((4, 4), a, dtype=np.uint8)
    right = np.full((4, 4), b, dtype=np.uint8)
    assert binary_similarity(left, right) == expected
    detector = StageChangeDetector(roi=(0, 0, 4, 4))
    first = detector.check_and_update(left)
    assert first.white_ratio == a / 255
    assert detector.check_and_update(left).similarity == 1.0


def test_similarity_nonconstant_and_mismatch():
    mask = np.array([[0, 255], [255, 0]], dtype=np.uint8)
    for constant in (np.zeros_like(mask), np.full_like(mask, 255)):
        assert binary_similarity(mask, constant) == 0.0
        assert binary_similarity(constant, mask) == 0.0
    assert binary_similarity(mask, 255 - mask) == pytest.approx(-1.0)
    with pytest.raises(ValueError):
        binary_similarity(mask, np.zeros((3, 3), dtype=np.uint8))


@pytest.mark.parametrize(
    "roi",
    [
        (-1, 0, 1, 1),
        (0, -1, 1, 1),
        (0, 0, 0, 1),
        (0, 0, 1, -1),
        (3, 0, 2, 1),
        (0, 3, 1, 2),
        (0, 0, 1),
        (0.5, 0, 1, 1),
    ],
)
def test_invalid_roi(roi):
    with pytest.raises(ValueError):
        binarize_wave_region(np.zeros((4, 4), dtype=np.uint8), roi)


@pytest.mark.parametrize("threshold", [0.0, 1.0, -0.1, 1.1, float("nan")])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError):
        binarize_wave_region(np.zeros((4, 4), dtype=np.uint8), (0, 0, 4, 4), threshold)


@pytest.mark.parametrize(
    "frame", [None, np.zeros((0, 4)), np.zeros((4,)), np.zeros((1, 1, 1, 1)), np.zeros((4, 4, 4))]
)
def test_invalid_image(frame):
    with pytest.raises(ValueError):
        binarize_wave_region(frame, (0, 0, 1, 1))


def test_real_battle_frames():
    directory = Path(__file__).resolve().parents[1] / "fixtures" / "battle_idle"
    paths = [directory / f"battle_idle_{number:02d}.png" for number in (1, 2)]
    if not all(path.is_file() for path in paths):
        pytest.skip("optional battle_idle_01/02 PNG fixtures are not available")
    frames = [cv2.imread(str(path)) for path in paths]
    assert all(frame is not None for frame in frames)
    detector = StageChangeDetector()
    assert detector.check_and_update(frames[0]).changed
    same = detector.check_and_update(frames[0])
    assert not same.changed and same.similarity == 1.0
    changed = detector.check_and_update(frames[1])
    assert changed.changed and changed.similarity < 0.82
