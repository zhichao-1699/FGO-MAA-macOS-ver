"""Framework-independent image analysis."""

from .card_parser import (
    CARD_CENTERS_X_720P,
    CommandCardParser,
    classify_card_color_hsv,
)
from .servant_tracker import DynamicServantTracker, IdleObservation, ServantTrackerCoords720p
from .stage_diff import (
    DEFAULT_MATCH_THRESHOLD,
    DEFAULT_WAVE_ROI,
    DEFAULT_WHITE_THRESHOLD,
    StageChangeDetector,
    StageCheckResult,
    binarize_wave_region,
    binary_similarity,
)
from .support_scanner import (
    SupportLayout720p,
    SupportRowAnchor,
    SupportScreenScanner,
    TemplateWithMask,
    crop_friend_lock,
    detect_scrollbar_state,
    find_row_anchors,
    load_template_with_mask,
    match_template_score,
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
    "SupportLayout720p",
    "SupportRowAnchor",
    "SupportScreenScanner",
    "TemplateWithMask",
    "crop_friend_lock",
    "detect_scrollbar_state",
    "find_row_anchors",
    "load_template_with_mask",
    "match_template_score",
]

__all__ += ["DynamicServantTracker", "IdleObservation", "ServantTrackerCoords720p"]
