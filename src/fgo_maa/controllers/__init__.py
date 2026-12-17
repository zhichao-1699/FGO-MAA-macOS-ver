"""Multi-channel controller layer for PlayCover FGO on Apple Silicon macOS."""

from fgo_maa.controllers.factory import (
    HybridPlayCoverController,
    create_controller,
    discover_playcover_windows,
)
from fgo_maa.controllers.models import (
    ControllerMode,
    DiscoveredTarget,
    FrameReport,
    WindowRect,
    analyze_frame,
    extract_playtools_address,
    select_fgo_window,
)
from fgo_maa.controllers.playtools import PlayToolsClient, PlayToolsError, TouchPhase

__all__ = [
    "ControllerMode",
    "DiscoveredTarget",
    "FrameReport",
    "HybridPlayCoverController",
    "PlayToolsClient",
    "PlayToolsError",
    "TouchPhase",
    "WindowRect",
    "analyze_frame",
    "create_controller",
    "discover_playcover_windows",
    "extract_playtools_address",
    "select_fgo_window",
]
