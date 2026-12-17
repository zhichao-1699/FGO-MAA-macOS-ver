"""Offline contract tests for lifecycle hooks and persistent telemetry."""

import json
import sqlite3
from datetime import datetime

import pytest
from pydantic import ValidationError

from fgo_maa.engine import (
    DropItemRecord,
    GlobalStats,
    RunRecord,
    SessionRecord,
    SessionSummary,
    TelemetryStore,
)
from fgo_maa.hooks import (
    HookBus,
    HookDispatchError,
    HookEvent,
    HookEventType,
    LifecycleHook,
    NotificationMessage,
    NotifierHook,
    TelemetryHook,
)


class RecordingHook:
    def __init__(self, name, calls, *, enabled=True, error=None):
        self.name = name
        self.enabled = enabled
        self.calls = calls
        self.error = error

    def on_event(self, event):
        self.calls.append((self.name, event))
        if self.error is not None:
            raise self.error


def test_bus_registration_order_replacement_and_removal():
    bus = HookBus()
    calls = []
    first = RecordingHook("first", calls)
    disabled = RecordingHook("disabled", calls, enabled=False)
    last = RecordingHook("last", calls)
    assert isinstance(first, LifecycleHook)
    for hook in (first, disabled, last):
        bus.register(hook)
    with pytest.raises(ValueError):
        bus.register(first)
    replacement = RecordingHook("first", calls)
    bus.register(replacement, replace=True)
    assert bus.get("first") is replacement
    assert bus.get("absent") is None
    assert bus.list_hooks() == (replacement, disabled, last)
    event = HookEvent(event_type=HookEventType.RUN_START)
    assert bus.emit(event) == ()
    assert calls == [("first", event), ("last", event)]
    assert bus.unregister("first") is True
    assert bus.unregister("first") is False
    assert bus.list_hooks() == (disabled, last)


def test_bus_isolation_and_strict_original_exception():
    calls = []
    bus = HookBus()
    error = RuntimeError("broken sender")
    bus.register(RecordingHook("bad", calls, error=error))
    bus.register(RecordingHook("good", calls))
    event = HookEvent(event_type=HookEventType.ERROR_OCCURRED)
    assert bus.emit(event) == (
        HookDispatchError(
            hook_name="bad",
            event_type=event.event_type,
            error_type="RuntimeError",
            message="broken sender",
        ),
    )
    assert [name for name, _ in calls] == ["bad", "good"]
    calls.clear()
    with pytest.raises(RuntimeError) as caught:
        bus.emit(event, strict=True)
    assert caught.value is error
    assert [name for name, _ in calls] == ["bad"]


@pytest.fixture
def store():
    with TelemetryStore() as instance:
        yield instance


def test_empty_sessions_and_global_stats(store):
    assert store.get_global_stats() == GlobalStats(
        total_sessions=0,
        total_completed_runs=0,
        total_turns=0,
        total_duration_sec=0,
        avg_run_duration_sec=0,
        total_ap_spent=0,
        total_teapots_used=0,
        drop_totals={},
    )
    sid = store.start_session()
    assert len(sid) == 12
    session = store.get_session(sid)
    assert (session.plan_name, session.server, session.controller_mode) == (
        "unnamed",
        "cn",
        "hybrid",
    )
    assert session.status == "running" and session.finished_at is None
    assert datetime.fromisoformat(session.started_at).utcoffset().total_seconds() == 0
    summary = store.get_session_summary(sid)
    assert summary == SessionSummary(
        session=session,
        completed_runs=0,
        failed_runs=0,
        total_duration_sec=0,
        avg_duration_sec=0,
        min_duration_sec=None,
        max_duration_sec=None,
        total_turns=0,
        total_ap_spent=0,
        teapots_used=0,
        drop_totals={},
        drop_rates={},
    )


def test_multi_session_aggregation_order_and_export(store, tmp_path):
    first = store.start_session(session_id="first", metadata={"关卡": [1, 2]})
    second = store.start_session(session_id="second")
    store.record_run(
        first,
        run_index=2,
        duration_sec=30,
        turns=3,
        waves=3,
        ap_spent=40,
        teapot_used=True,
        drops=[("龙牙", 2), ("骨", 1)],
    )
    store.record_run(
        first,
        run_index=1,
        duration_sec=10,
        turns=1,
        ap_spent=20,
        drops=[DropItemRecord(item_name=" 龙牙 ")],
    )
    store.record_run(
        first, run_index=3, duration_sec=50, turns=2, status="failed", drops=[("骨", 2)]
    )
    store.record_run(second, run_index=1, duration_sec=80, turns=4, ap_spent=40)
    summary = store.get_session_summary(first)
    assert (summary.completed_runs, summary.failed_runs) == (2, 1)
    assert (
        summary.total_duration_sec,
        summary.avg_duration_sec,
        summary.min_duration_sec,
        summary.max_duration_sec,
    ) == (90, 20, 10, 30)
    assert (summary.total_turns, summary.total_ap_spent, summary.teapots_used) == (6, 60, 1)
    assert summary.drop_totals == {"骨": 3, "龙牙": 3}
    assert list(summary.drop_totals) == sorted(summary.drop_totals)
    assert summary.drop_rates == {"骨": 1.5, "龙牙": 1.5}
    assert [run.run_index for run in store.list_runs(first)] == [1, 2, 3]
    assert store.get_global_stats() == GlobalStats(
        total_sessions=2,
        total_completed_runs=3,
        total_turns=10,
        total_duration_sec=170,
        avg_run_duration_sec=40,
        total_ap_spent=100,
        total_teapots_used=1,
        drop_totals={"骨": 3, "龙牙": 3},
    )
    assert [s.session_id for s in store.list_recent_sessions()] == [second, first]
    assert [s.session_id for s in store.list_recent_sessions(limit=1)] == [second]
    assert store.list_recent_sessions(limit=0) == ()
    with pytest.raises(ValueError):
        store.list_recent_sessions(limit=-1)
    store.finish_session(first, status="stopped", stop_reason="用户停止")
    session = store.get_session(first)
    assert session.status == "stopped" and session.stop_reason == "用户停止"
    assert datetime.fromisoformat(session.finished_at).utcoffset().total_seconds() == 0
    output = tmp_path / "export" / "session.jsonl"
    assert store.export_session_jsonl(first, output) == 4
    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert records[0] == {"record_type": "session", **session.model_dump(mode="json")}
    assert records[1:] == [
        {"record_type": "run", **run.model_dump(mode="json")} for run in store.list_runs(first)
    ]


def test_failed_only_summary(store):
    sid = store.start_session()
    store.record_run(sid, run_index=1, duration_sec=12, status="aborted", drops=[("骨", 1)])
    summary = store.get_session_summary(sid)
    assert summary.completed_runs == 0 and summary.failed_runs == 1
    assert summary.avg_duration_sec == 0
    assert summary.min_duration_sec is None and summary.max_duration_sec is None
    assert summary.drop_totals == {"骨": 1} and summary.drop_rates == {}
    assert store.get_global_stats().avg_run_duration_sec == 0


def test_file_persistence_and_pragmas(tmp_path):
    path = tmp_path / "nested" / "stats.sqlite"
    with TelemetryStore(path) as store:
        assert store._connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert store._connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        sid = store.start_session(metadata={"nested": {"a": True}})
        store.record_run(sid, run_index=1, duration_sec=12.5, drops=[("骨", 3)])
        store.finish_session(sid)
        expected = store.get_session_summary(sid)
    with TelemetryStore(str(path)) as reopened:
        assert reopened.get_session_summary(sid) == expected
    reopened.close()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"run_index": 0},
        {"duration_sec": -1},
        {"duration_sec": float("nan")},
        {"duration_sec": float("inf")},
        {"turns": -1},
        {"waves": -1},
        {"ap_spent": -1},
        {"drops": [(" ", 1)]},
        {"drops": [("骨", 0)]},
    ],
)
def test_invalid_run_does_not_write(store, kwargs):
    sid = store.start_session()
    args = {"run_index": 1, "duration_sec": 1, **kwargs}
    with pytest.raises(ValueError):
        store.record_run(sid, **args)
    assert store.list_runs(sid) == ()


def test_unknown_session_errors(store, tmp_path):
    for operation in (
        lambda: store.get_session("missing"),
        lambda: store.finish_session("missing"),
        lambda: store.get_session_summary("missing"),
        lambda: store.record_run("missing", run_index=1, duration_sec=0),
        lambda: store.export_session_jsonl("missing", tmp_path / "missing.jsonl"),
    ):
        with pytest.raises(KeyError):
            operation()
    assert not (tmp_path / "missing.jsonl").exists()


def test_atomic_run_and_drop_transaction(store):
    sid = store.start_session()
    store._connection.executescript("""
        CREATE TRIGGER reject_drop BEFORE INSERT ON drops
        WHEN NEW.item_name = 'reject'
        BEGIN SELECT RAISE(ABORT, 'rejected drop'); END;
    """)
    with pytest.raises(sqlite3.IntegrityError, match="rejected drop"):
        store.record_run(sid, run_index=1, duration_sec=1, drops=[("valid", 1), ("reject", 1)])
    assert store.list_runs(sid) == ()
    assert store._connection.execute("SELECT COUNT(*) FROM drops").fetchone()[0] == 0
    store.record_run(sid, run_index=1, duration_sec=0, drops=[("valid", 1)])
    assert len(store.list_runs(sid)) == 1


def test_telemetry_hook_full_lifecycle_and_reset(store):
    bus = HookBus()
    hook = TelemetryHook(store)
    bus.register(hook)

    def emit(kind, *, timestamp=100, run_index=1, **payload):
        assert (
            bus.emit(
                HookEvent(
                    event_type=kind,
                    timestamp=timestamp,
                    session_id="lifecycle",
                    run_index=run_index,
                    payload=payload,
                )
            )
            == ()
        )

    emit(
        HookEventType.SESSION_START,
        plan_name="3T",
        server="jp",
        controller_mode="macos",
        metadata={"quest": 42},
    )
    assert hook.active_session_id == "lifecycle"
    emit(HookEventType.RUN_START)
    emit(HookEventType.PARTY_ENTERED, teapot_used=True)
    emit(HookEventType.PARTY_ENTERED, teapot_used=False)
    for _ in range(3):
        emit(HookEventType.WAVE_CHANGED)
        emit(HookEventType.TURN_COMPLETED)
    emit(
        HookEventType.DROPS_OBSERVED,
        drops=[DropItemRecord(item_name="骨"), {"item_name": "龙牙", "count": 2}, ("骨", 3)],
    )
    emit(HookEventType.RUN_COMPLETED, timestamp=140, ap_spent=40, drops=[("骨", 1)])
    first = store.list_runs("lifecycle")[0]
    assert (first.duration_sec, first.turns, first.waves, first.ap_spent, first.teapot_used) == (
        40,
        3,
        3,
        40,
        True,
    )
    emit(HookEventType.RUN_START, timestamp=200, run_index=2)
    emit(HookEventType.RUN_COMPLETED, timestamp=190, run_index=2)
    second = store.list_runs("lifecycle")[1]
    assert (second.duration_sec, second.turns, second.waves, second.teapot_used, second.drops) == (
        0,
        0,
        0,
        False,
        (),
    )
    emit(HookEventType.SESSION_END, status="stopped", stop_reason="完成目标")
    assert hook.active_session_id is None
    emit(HookEventType.SESSION_END)
    summary = store.get_session_summary("lifecycle")
    assert summary.completed_runs == 2 and summary.total_duration_sec == 40
    assert summary.drop_totals == {"骨": 5, "龙牙": 2}
    assert summary.drop_rates == {"骨": 2.5, "龙牙": 1}
    assert summary.teapots_used == 1 and summary.total_turns == 3
    assert summary.session.plan_name == "3T" and summary.session.server == "jp"
    assert summary.session.controller_mode == "macos"
    assert summary.session.metadata == {"quest": 42}
    assert summary.session.status == "stopped" and summary.session.stop_reason == "完成目标"


def test_telemetry_hook_generated_session_and_payload_overrides(store):
    bus = HookBus()
    hook = TelemetryHook(store)
    bus.register(hook)
    for kind, payload in (
        (HookEventType.SESSION_START, {}),
        (HookEventType.RUN_START, {}),
        (HookEventType.PARTY_ENTERED, {"teapot_used": True}),
        (HookEventType.TURN_COMPLETED, {}),
        (
            HookEventType.RUN_COMPLETED,
            {"duration_sec": 0, "turns": 0, "teapot_used": False, "status": "failed"},
        ),
    ):
        assert bus.emit(HookEvent(event_type=kind, run_index=1, payload=payload)) == ()
    record = store.list_runs(hook.active_session_id)[0]
    assert record.duration_sec == 0 and record.turns == 0 and not record.teapot_used
    assert record.status == "failed"


def test_notifier_subscription_sender_and_disable():
    sent = []
    hook = NotifierHook(sender=sent.append)
    bus = HookBus()
    bus.register(hook)
    for kind in HookEventType:
        assert (
            bus.emit(
                HookEvent(
                    event_type=kind, session_id="sid", run_index=2, payload={"message": "详情"}
                )
            )
            == ()
        )
    assert sent == hook.sent_messages
    assert [message.event_type for message in sent] == [
        HookEventType.SESSION_END,
        HookEventType.ERROR_OCCURRED,
    ]
    assert sent[0].title == "刷本会话结束"
    assert sent[1].title == "刷本发生错误"
    assert all(m.session_id == "sid" and m.run_index == 2 and "详情" in m.body for m in sent)
    hook.enabled = False
    bus.emit(HookEvent(event_type=HookEventType.ERROR_OCCURRED))
    assert len(sent) == 2
    custom = NotifierHook(notify_on=[HookEventType.RUN_COMPLETED])
    bus.register(custom, replace=True)
    bus.emit(HookEvent(event_type=HookEventType.RUN_COMPLETED))
    assert len(custom.sent_messages) == 1


def test_notifier_sender_failure_is_isolated():
    def fail(message):
        raise OSError("offline")

    bus = HookBus()
    hook = NotifierHook(sender=fail)
    bus.register(hook)
    errors = bus.emit(HookEvent(event_type=HookEventType.SESSION_END))
    assert errors[0].error_type == "OSError"
    assert len(hook.sent_messages) == 1


def test_models_frozen_and_independent_defaults(store):
    event = HookEvent(event_type=HookEventType.SESSION_START)
    assert event.timestamp > 0
    other = HookEvent(event_type=HookEventType.SESSION_START)
    assert event.payload is not other.payload
    sid = store.start_session()
    store.record_run(sid, run_index=1, duration_sec=0)
    models = [
        event,
        HookDispatchError(
            hook_name="a", event_type=event.event_type, error_type="ValueError", message="bad"
        ),
        DropItemRecord(item_name="骨"),
        store.get_session(sid),
        store.list_runs(sid)[0],
        store.get_session_summary(sid),
        store.get_global_stats(),
        NotificationMessage(
            title="a", body="b", event_type=event.event_type, session_id=sid, run_index=0
        ),
    ]
    assert isinstance(models[3], SessionRecord) and isinstance(models[4], RunRecord)
    for model in models:
        field = next(iter(type(model).model_fields))
        with pytest.raises(ValidationError, match="frozen"):
            setattr(model, field, getattr(model, field))
    with pytest.raises(ValueError):
        HookEvent(event_type=HookEventType.RUN_START, run_index=-1)
