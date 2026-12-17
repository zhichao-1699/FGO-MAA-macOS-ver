"""Public lifecycle hook API."""

from fgo_maa.hooks.builtin import NotificationMessage, NotifierHook, TelemetryHook
from fgo_maa.hooks.events import (
    HookBus,
    HookDispatchError,
    HookEvent,
    HookEventType,
    LifecycleHook,
)
from fgo_maa.hooks.guards import (
    BOND_SLOT_CENTERS_X_720P,
    DROPS_SEARCH_ROI_720P,
    BondGuardConfig,
    BondGuardHook,
    DropStopConfig,
    DropStopHook,
    DropStopTarget,
    StuckCheckResult,
    StuckWatchdog,
    StuckWatchdogConfig,
    count_drop_matches,
    detect_max_bond_slots,
)
from fgo_maa.hooks.teapot import (
    TeapotCoords720p,
    TeapotHook,
    ToggleDetection,
    ToggleMode,
    detect_item_toggle,
    detect_teapot_is_off,
)

__all__ = [
    "BOND_SLOT_CENTERS_X_720P",
    "DROPS_SEARCH_ROI_720P",
    "BondGuardConfig",
    "BondGuardHook",
    "DropStopConfig",
    "DropStopHook",
    "DropStopTarget",
    "StuckCheckResult",
    "StuckWatchdog",
    "StuckWatchdogConfig",
    "count_drop_matches",
    "detect_max_bond_slots",
    "HookBus",
    "HookDispatchError",
    "HookEvent",
    "HookEventType",
    "LifecycleHook",
    "NotificationMessage",
    "NotifierHook",
    "TeapotCoords720p",
    "TeapotHook",
    "TelemetryHook",
    "ToggleDetection",
    "ToggleMode",
    "detect_item_toggle",
    "detect_teapot_is_off",
]
