"""Immutable lifecycle messages and synchronous, isolated hook dispatch."""

import time
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class HookEventType(StrEnum):
    SESSION_START = "session_start"
    RUN_START = "run_start"
    SUPPORT_SELECTED = "support_selected"
    PARTY_ENTERED = "party_entered"
    WAVE_CHANGED = "wave_changed"
    TURN_STARTED = "turn_started"
    TURN_COMPLETED = "turn_completed"
    BOND_OBSERVED = "bond_observed"
    DROPS_OBSERVED = "drops_observed"
    RUN_COMPLETED = "run_completed"
    SESSION_END = "session_end"
    ERROR_OCCURRED = "error_occurred"


class HookEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_type: HookEventType
    timestamp: float = Field(default_factory=time.time)
    session_id: str = ""
    run_index: int = Field(default=0, ge=0)
    wave_index: int | None = None
    turn_index: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class HookDispatchError(BaseModel):
    model_config = ConfigDict(frozen=True)

    hook_name: str
    event_type: HookEventType
    error_type: str
    message: str


@runtime_checkable
class LifecycleHook(Protocol):
    name: str
    enabled: bool

    def on_event(self, event: HookEvent) -> None: ...


class HookBus:
    def __init__(self) -> None:
        self._hooks: dict[str, LifecycleHook] = {}

    def register(self, hook: LifecycleHook, *, replace: bool = False) -> None:
        if hook.name in self._hooks and not replace:
            raise ValueError(f"Hook already registered: {hook.name}")
        self._hooks[hook.name] = hook

    def unregister(self, name: str) -> bool:
        return self._hooks.pop(name, None) is not None

    def get(self, name: str) -> LifecycleHook | None:
        return self._hooks.get(name)

    def list_hooks(self) -> tuple[LifecycleHook, ...]:
        return tuple(self._hooks.values())

    def emit(self, event: HookEvent, *, strict: bool = False) -> tuple[HookDispatchError, ...]:
        errors = []
        for hook in self.list_hooks():
            if hook.enabled is not True:
                continue
            try:
                hook.on_event(event)
            except Exception as exc:
                if strict:
                    raise
                errors.append(
                    HookDispatchError(
                        hook_name=hook.name,
                        event_type=event.event_type,
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
        return tuple(errors)
