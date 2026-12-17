"""Execution engine wrapping MaaFramework Resource, Tasker, and built-in M1 actions."""

from importlib import import_module

from fgo_maa.engine.telemetry import (
    DropItemRecord,
    GlobalStats,
    RunRecord,
    SessionRecord,
    SessionSummary,
    TelemetryStore,
)

__all__ = [
    "DropItemRecord",
    "GlobalStats",
    "RunRecord",
    "SessionRecord",
    "SessionSummary",
    "TelemetryStore",
    "FgoRunner",
    "RunStats",
    "RunnerConfig",
    "connect_live_controller",
    "crop_template_image",
    "default_resource_dirs",
    "load_resource_stack",
]


def __getattr__(name: str):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module("fgo_maa.engine.runner"), name)
    globals()[name] = value
    return value
