"""Framework-independent image analysis."""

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
    "DEFAULT_MATCH_THRESHOLD",
    "DEFAULT_WAVE_ROI",
    "DEFAULT_WHITE_THRESHOLD",
    "StageChangeDetector",
    "StageCheckResult",
    "binarize_wave_region",
    "binary_similarity",
]
