"""Public lifecycle hook API."""

from fgo_maa.hooks.builtin import NotificationMessage, NotifierHook, TelemetryHook
from fgo_maa.hooks.events import (
    HookBus,
    HookDispatchError,
    HookEvent,
    HookEventType,
    LifecycleHook,
)
from fgo_maa.hooks.teapot import TeapotCoords720p, TeapotHook, detect_teapot_is_off

__all__ = [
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
    "detect_teapot_is_off",
]
