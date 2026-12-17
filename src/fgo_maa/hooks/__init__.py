"""Public lifecycle hook API."""

from fgo_maa.hooks.builtin import NotificationMessage, NotifierHook, TelemetryHook
from fgo_maa.hooks.events import (
    HookBus,
    HookDispatchError,
    HookEvent,
    HookEventType,
    LifecycleHook,
)

__all__ = [
    "HookBus",
    "HookDispatchError",
    "HookEvent",
    "HookEventType",
    "LifecycleHook",
    "NotificationMessage",
    "NotifierHook",
    "TelemetryHook",
]
