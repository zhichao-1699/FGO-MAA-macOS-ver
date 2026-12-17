"""Framework-independent image analysis."""

from .card_parser import (
    CARD_CENTERS_X_720P,
    CommandCardParser,
    classify_card_color_hsv,
)
from .stage_diff import (
    DEFAULT_MATCH_THRESHOLD,
    DEFAULT_WAVE_ROI,
    DEFAULT_WHITE_THRESHOLD,
    StageChangeDetector,
    StageCheckResult,
    binarize_wave_region,
    binary_similarity,
)

__all__ = [
    "CARD_CENTERS_X_720P",
    "CommandCardParser",
    "DEFAULT_MATCH_THRESHOLD",
    "DEFAULT_WAVE_ROI",
    "DEFAULT_WHITE_THRESHOLD",
    "StageChangeDetector",
    "StageCheckResult",
    "binarize_wave_region",
    "binary_similarity",
    "classify_card_color_hsv",
]
