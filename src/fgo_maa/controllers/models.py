"""Data models and pure helpers for PlayCover / macOS controller discovery and frame checks."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

PLAYTOOLS_ADDR_PATTERN = re.compile(r"\[((?:localhost|127\.0\.0\.1|\d+(?:\.\d+){3}):\d+)\]")
DEFAULT_FGO_KEYWORDS = (
    "fate/grand order",
    "fgo",
    "fatego",
    "com.bilibili.fatego",
    "com.aniplex.fategrandorder",
)
ASPECT_16_9 = 16.0 / 9.0
ASPECT_TOLERANCE = 0.02


class ControllerMode(StrEnum):
    """Supported control channels on Apple Silicon macOS."""

    HYBRID = "hybrid"
    PLAYCOVER = "playcover"
    MACOS = "macos"


@dataclass(frozen=True)
class WindowRect:
    """Window and content bounds returned by MaaTools `RECT` (8 big-endian int16 values).

    Layout matches MAA's `PlayToolsController` / `MacSCKHelper.mm`:
    `[win_x, win_y, win_w, win_h, content_x, content_y, content_w, content_h]`.
    """

    win_x: int
    win_y: int
    win_width: int
    win_height: int
    content_x: int
    content_y: int
    content_width: int
    content_height: int

    @property
    def titlebar_height(self) -> int:
        return max(0, self.win_height - self.content_height)

    def crop_titlebar(self, image: np.ndarray) -> np.ndarray:
        """Crop the macOS titlebar from a full-window ScreenCaptureKit capture.

        Scales the logical titlebar ratio against the captured pixel height so both
        1x and 2x Retina captures crop accurately.
        """
        if image.ndim < 2 or self.win_height <= 0 or self.titlebar_height <= 0:
            return image
        img_h = image.shape[0]
        # Guard against already-cropped images whose aspect matches content rather than window.
        win_ratio = self.win_width / self.win_height if self.win_height > 0 else 0.0
        content_ratio = self.content_width / self.content_height if self.content_height > 0 else 0.0
        img_ratio = image.shape[1] / img_h if img_h > 0 else 0.0
        if abs(img_ratio - content_ratio) < abs(img_ratio - win_ratio):
            return image

        crop_top = round(img_h * (self.titlebar_height / self.win_height))
        if crop_top <= 0 or crop_top >= img_h:
            return image
        return np.ascontiguousarray(image[crop_top:, :, :])


@dataclass(frozen=True)
class DiscoveredTarget:
    """A desktop window discovered via MaaToolkit, optionally enriched with PlayTools address."""

    window_id: int
    bundle_id: str
    window_title: str
    playtools_address: str | None = None


@dataclass(frozen=True)
class FrameReport:
    """Diagnostic metrics for a captured game frame."""

    width: int
    height: int
    aspect_ratio: float
    is_16_9: bool
    mean_brightness: float
    std_dev: float
    is_suspicious_blank: bool


def extract_playtools_address(window_title: str) -> str | None:
    """Extract `localhost:<port>` from a PlayCover window title like `FGO [localhost:54321]`."""
    match = PLAYTOOLS_ADDR_PATTERN.search(window_title)
    return match.group(1) if match else None


def select_fgo_window(
    targets: Iterable[DiscoveredTarget],
    keyword: str | None = None,
) -> DiscoveredTarget | None:
    """Pick the most likely PlayCover FGO window from discovered desktop windows."""
    candidates = list(targets)
    if not candidates:
        return None

    if keyword:
        needle = keyword.lower()
        for item in candidates:
            haystack = f"{item.bundle_id} {item.window_title}".lower()
            if needle in haystack:
                return item
        return None

    # Prefer windows with authentic FGO bundle IDs or PlayTools endpoints.
    # Never match unrelated desktop apps (browsers/IDEs/terminals) whose title merely mentions FGO.
    fgo_bundle_hints = (
        "com.bilibili.fatego",
        "com.aniplex.fategrandorder",
        "io.playcover.",
    )
    scored: list[tuple[int, DiscoveredTarget]] = []
    for item in candidates:
        bundle_lower = item.bundle_id.lower()
        haystack = f"{item.bundle_id} {item.window_title}".lower()
        is_fgo_bundle = any(hint in bundle_lower for hint in fgo_bundle_hints)
        fgo_hit = any(k in haystack for k in DEFAULT_FGO_KEYWORDS)
        has_addr = item.playtools_address is not None
        if is_fgo_bundle and has_addr:
            scored.append((4, item))
        elif fgo_hit and has_addr:
            scored.append((3, item))
        elif is_fgo_bundle:
            scored.append((2, item))
        elif has_addr:
            scored.append((1, item))

    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[0][1]


def analyze_frame(image: np.ndarray) -> FrameReport:
    """Inspect a BGR frame for resolution, 16:9 compliance, and blank/grey anomalies."""
    if image.ndim < 2 or image.shape[0] == 0 or image.shape[1] == 0:
        raise ValueError(f"Invalid empty frame with shape {image.shape}")

    height, width = int(image.shape[0]), int(image.shape[1])
    aspect_ratio = width / height
    is_16_9 = abs(aspect_ratio - ASPECT_16_9) <= ASPECT_TOLERANCE
    mean_brightness = float(np.mean(image))
    std_dev = float(np.std(image))
    # Solid grey/black/white failure frames on macOS 27 (even with rounded corners)
    # exhibit very low std_dev (~2.8 observed on PlayTools SCRN).
    is_suspicious_blank = std_dev < 5.0
    return FrameReport(
        width=width,
        height=height,
        aspect_ratio=aspect_ratio,
        is_16_9=is_16_9,
        mean_brightness=mean_brightness,
        std_dev=std_dev,
        is_suspicious_blank=is_suspicious_blank,
    )
