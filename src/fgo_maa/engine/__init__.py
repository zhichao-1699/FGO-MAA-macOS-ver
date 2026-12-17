"""Execution engine wrapping MaaFramework Resource, Tasker, and built-in M1 actions."""

from fgo_maa.engine.runner import (
    FgoRunner,
    RunnerConfig,
    RunStats,
    connect_live_controller,
    crop_template_image,
    default_resource_dirs,
    load_resource_stack,
)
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
