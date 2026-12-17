"""Framework-independent task metadata and registration."""

from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class TaskKind(StrEnum):
    BATTLE = "battle"
    LOTTERY = "lottery"
    GIFT_BOX = "gift_box"
    SKILL_UPGRADE = "skill_upgrade"
    DAILY_QUEUE = "daily_queue"


class TaskResult(BaseModel, frozen=True):
    task_name: str
    kind: TaskKind
    succeeded: bool
    items_processed: int = Field(default=0, ge=0)
    stop_reason: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)


@runtime_checkable
class TaskPlugin(Protocol):
    name: str
    kind: TaskKind
    description: str


class TaskRegistry:
    def __init__(self) -> None:
        self._plugins: dict[str, TaskPlugin] = {}

    def register(self, plugin: TaskPlugin, *, replace: bool = False) -> None:
        if plugin.name in self._plugins and not replace:
            raise ValueError(f"task already registered: {plugin.name}")
        self._plugins[plugin.name] = plugin

    def unregister(self, name: str) -> bool:
        return self._plugins.pop(name, None) is not None

    def get(self, name: str) -> TaskPlugin | None:
        return self._plugins.get(name)

    def list_plugins(self, *, kind: TaskKind | None = None) -> tuple[TaskPlugin, ...]:
        return tuple(p for p in self._plugins.values() if kind is None or p.kind == kind)
