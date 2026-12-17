"""Detect wave changes using thresholded white pixels, without OCR."""

from dataclasses import dataclass

import cv2
import numpy as np

DEFAULT_WAVE_ROI: tuple[int, int, int, int] = (875, 10, 36, 30)
DEFAULT_WHITE_THRESHOLD: float = 0.67
DEFAULT_MATCH_THRESHOLD: float = 0.82


@dataclass(frozen=True)
class StageCheckResult:
    changed: bool
    similarity: float
    white_ratio: float


def binarize_wave_region(
    frame_bgr: np.ndarray,
    roi: tuple[int, int, int, int] = DEFAULT_WAVE_ROI,
    white_threshold: float = DEFAULT_WHITE_THRESHOLD,
) -> np.ndarray:
    if (
        not isinstance(frame_bgr, np.ndarray)
        or frame_bgr.size == 0
        or frame_bgr.ndim not in (2, 3)
        or (frame_bgr.ndim == 3 and frame_bgr.shape[2] != 3)
    ):
        raise ValueError("frame must be a nonempty grayscale or three-channel BGR image")
    if not 0.0 < white_threshold < 1.0:
        raise ValueError("white_threshold must be between 0 and 1, exclusively")
    if len(roi) != 4 or any(not isinstance(value, (int, np.integer)) for value in roi):
        raise ValueError("roi must contain four integers")
    x, y, w, h = roi
    height, width = frame_bgr.shape[:2]
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
        raise ValueError("roi must have positive dimensions and lie within the frame")
    region = frame_bgr[y : y + h, x : x + w]
    if region.ndim == 3:
        region = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(region, int(round(255 * white_threshold)), 255, cv2.THRESH_BINARY)
    return mask.astype(np.uint8)


def binary_similarity(mask_a: np.ndarray, mask_b: np.ndarray) -> float:
    if mask_a.shape != mask_b.shape:
        raise ValueError("masks must have the same shape")
    if np.array_equal(mask_a, mask_b):
        return 1.0
    if np.std(mask_a) == 0 or np.std(mask_b) == 0:
        return 0.0
    similarity = cv2.matchTemplate(mask_a, mask_b, cv2.TM_CCOEFF_NORMED).max()
    return float(np.clip(similarity, -1.0, 1.0))


class StageChangeDetector:
    def __init__(
        self,
        roi: tuple[int, int, int, int] = DEFAULT_WAVE_ROI,
        white_threshold: float = DEFAULT_WHITE_THRESHOLD,
        match_threshold: float = DEFAULT_MATCH_THRESHOLD,
    ) -> None:
        self.roi = roi
        self.white_threshold = white_threshold
        self.match_threshold = match_threshold
        self.reset()

    def reset(self) -> None:
        self._previous: np.ndarray | None = None

    def check_and_update(self, frame_bgr: np.ndarray) -> StageCheckResult:
        current = binarize_wave_region(frame_bgr, self.roi, self.white_threshold)
        white_ratio = float(np.count_nonzero(current) / current.size)
        similarity = 0.0 if self._previous is None else binary_similarity(self._previous, current)
        changed = self._previous is None or similarity < self.match_threshold
        if changed:
            self._previous = current
        return StageCheckResult(changed, similarity, white_ratio)
