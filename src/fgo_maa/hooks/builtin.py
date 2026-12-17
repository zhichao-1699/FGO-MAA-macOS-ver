"""Telemetry and injectable notifications for lifecycle events."""

from collections.abc import Callable, Collection, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from fgo_maa.engine.telemetry import DropItemRecord, TelemetryStore
from fgo_maa.hooks.events import HookEvent, HookEventType


def _parse_drops(values: Sequence[Any]) -> list[DropItemRecord]:
    return [
        value
        if isinstance(value, DropItemRecord)
        else DropItemRecord(**value)
        if isinstance(value, dict)
        else DropItemRecord(item_name=value[0], count=value[1])
        for value in values
    ]


class TelemetryHook:
    def __init__(
        self,
        store: TelemetryStore,
        *,
        name: str = "telemetry",
        enabled: bool = True,
    ) -> None:
        self.store = store
        self.name = name
        self.enabled = enabled
        self.active_session_id: str | None = None
        self._reset_run(0.0)

    def _reset_run(self, timestamp: float) -> None:
        self._run_start_ts = timestamp
        self._drops: list[DropItemRecord] = []
        self._turns = 0
        self._waves = 0
        self._teapot_used = False

    def on_event(self, event: HookEvent) -> None:
        payload = event.payload
        match event.event_type:
            case HookEventType.SESSION_START:
                self.active_session_id = self.store.start_session(
                    plan_name=payload.get("plan_name", "unnamed"),
                    server=payload.get("server", "cn"),
                    controller_mode=payload.get("controller_mode", "hybrid"),
                    metadata=payload.get("metadata"),
                    session_id=event.session_id or None,
                )
            case HookEventType.RUN_START:
                self._reset_run(event.timestamp)
            case HookEventType.WAVE_CHANGED:
                self._waves += 1
            case HookEventType.TURN_COMPLETED:
                self._turns += 1
            case HookEventType.PARTY_ENTERED:
                if payload.get("teapot_used"):
                    self._teapot_used = True
            case HookEventType.DROPS_OBSERVED:
                self._drops.extend(_parse_drops(payload.get("drops", ())))
            case HookEventType.RUN_COMPLETED:
                duration = payload.get("duration_sec")
                turns = payload.get("turns")
                waves = payload.get("waves")
                self.store.record_run(
                    self.active_session_id or event.session_id,
                    run_index=event.run_index,
                    duration_sec=max(0.0, event.timestamp - self._run_start_ts)
                    if duration is None
                    else duration,
                    turns=self._turns if turns is None else turns,
                    waves=self._waves if waves is None else int(waves),
                    ap_spent=payload.get("ap_spent", 0),
                    teapot_used=bool(payload.get("teapot_used", self._teapot_used)),
                    status=payload.get("status", "completed"),
                    drops=[*self._drops, *_parse_drops(payload.get("drops", ()))],
                )
                self._reset_run(event.timestamp)
            case HookEventType.SESSION_END:
                if self.active_session_id:
                    self.store.finish_session(
                        self.active_session_id,
                        status=payload.get("status", "completed"),
                        stop_reason=payload.get("stop_reason", ""),
                    )
                    self.active_session_id = None


class NotificationMessage(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    body: str
    event_type: HookEventType
    session_id: str
    run_index: int


class NotifierHook:
    def __init__(
        self,
        *,
        sender: Callable[[NotificationMessage], None] | None = None,
        notify_on: Collection[HookEventType] = (
            HookEventType.SESSION_END,
            HookEventType.ERROR_OCCURRED,
        ),
        name: str = "notifier",
        enabled: bool = True,
    ) -> None:
        self.sender = sender
        self.notify_on = frozenset(notify_on)
        self.name = name
        self.enabled = enabled
        self.sent_messages: list[NotificationMessage] = []

    def on_event(self, event: HookEvent) -> None:
        if event.event_type not in self.notify_on:
            return
        title = {
            HookEventType.SESSION_END: "刷本会话结束",
            HookEventType.ERROR_OCCURRED: "刷本发生错误",
        }.get(event.event_type, f"战斗事件：{event.event_type.value}")
        detail = event.payload.get("message") or event.payload.get("stop_reason", "")
        message = NotificationMessage(
            title=title,
            body=f"会话 {event.session_id or '未指定'}，第 {event.run_index} 局。{detail}",
            event_type=event.event_type,
            session_id=event.session_id,
            run_index=event.run_index,
        )
        self.sent_messages.append(message)
        if self.sender is not None:
            self.sender(message)
