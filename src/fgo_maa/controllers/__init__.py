"""Multi-channel controller layer for PlayCover FGO on Apple Silicon macOS."""

from fgo_maa.controllers.factory import (
    HybridPlayCoverController,
    create_controller,
    discover_playcover_windows,
)
from fgo_maa.controllers.launcher import (
    LaunchConfig,
    LaunchResult,
    advance_boot_to_home,
    classify_boot_screen,
    launch_playcover_app,
    wait_for_fgo_window,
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
    "LaunchConfig",
    "LaunchResult",
    "PlayToolsClient",
    "PlayToolsError",
    "TouchPhase",
    "WindowRect",
    "advance_boot_to_home",
    "analyze_frame",
    "classify_boot_screen",
    "create_controller",
    "discover_playcover_windows",
    "extract_playtools_address",
    "launch_playcover_app",
    "select_fgo_window",
    "wait_for_fgo_window",
]
