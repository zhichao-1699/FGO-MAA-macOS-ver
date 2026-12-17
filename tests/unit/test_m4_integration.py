"""Offline integration tests for M4 TeapotHook, plugins, Runner hooks/telemetry, and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from fgo_maa.cli import main as cli_main
from fgo_maa.engine import TelemetryStore
from fgo_maa.engine.runner import _M4PartyStartAction
from fgo_maa.hooks import (
    HookBus,
    HookEvent,
    HookEventType,
    TeapotCoords720p,
    TeapotHook,
    TelemetryHook,
    detect_teapot_is_off,
)
from fgo_maa.tasks import (
    DailyQueueConfig,
    DailyQueueItem,
    DailyQueueTaskPlugin,
    GiftBoxFilterConfig,
    GiftBoxTaskPlugin,
    GiftItemCategory,
    GiftItemObservation,
    TaskKind,
    TaskResult,
    create_default_task_registry,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PARTY_FIXTURE = PROJECT_ROOT / "tests/fixtures/party/party_01.png"
OUTER_DIR = PROJECT_ROOT / "assets/resource/server/cn/image/outer"


class _Job:
    def __init__(self, succeeded: bool = True) -> None:
        self.succeeded = succeeded

    def wait(self) -> _Job:
        return self


class _FakeController:
    def __init__(self, frame: np.ndarray) -> None:
        self.cached_image = frame
        self.clicks: list[tuple[int, int]] = []

    def post_screencap(self) -> _Job:
        return _Job(True)

    def post_click(self, x: int, y: int) -> _Job:
        self.clicks.append((x, y))
        return _Job(True)


def _synthetic_party_frame(*, teapot_off: bool) -> np.ndarray:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    x, y, w, h = TeapotCoords720p.TOGGLE_ROI
    # BGR: blue circle when OFF, warm amber when ON
    frame[y + 6 : y + h - 6, x + 6 : x + w - 6] = (210, 120, 15) if teapot_off else (20, 165, 240)
    return frame


def test_teapot_hook_enables_and_disables_on_quota():
    hook = TeapotHook(enabled=True, max_teapots=1)
    clicks: list[tuple[int, int]] = []

    def click(x: int, y: int) -> bool:
        clicks.append((x, y))
        return True

    # Run 1: OFF -> clicks to turn ON
    assert hook.ensure_teapot_state(_synthetic_party_frame(teapot_off=True), click_fn=click) is True
    assert clicks == [TeapotCoords720p.TOGGLE_BUTTON]

    # Complete Run 1 -> consumes 1 teapot (quota now exhausted)
    hook.on_event(HookEvent(event_type=HookEventType.RUN_COMPLETED, run_index=1))
    assert hook.teapots_used == 1
    assert hook.has_quota is False

    # Run 2: game remembered ON -> hook toggles it back OFF to protect teapots
    clicks.clear()
    assert (
        hook.ensure_teapot_state(_synthetic_party_frame(teapot_off=False), click_fn=click) is False
    )
    assert clicks == [TeapotCoords720p.TOGGLE_BUTTON]


def test_teapot_detector_on_live_party_fixture():
    if not PARTY_FIXTURE.exists() or not (OUTER_DIR / "teapot_off.png").exists():
        pytest.skip("Real party fixture or teapot_off.png not present")
    party_img = cv2.imread(str(PARTY_FIXTURE), cv2.IMREAD_COLOR)
    assert party_img is not None

    hook = TeapotHook.from_outer_dir(OUTER_DIR, enabled=True, max_teapots=2)
    assert detect_teapot_is_off(party_img, off_template=hook.off_template) is True
    # Also verify HSV fallback without template agrees on the live frame
    assert detect_teapot_is_off(party_img, off_template=None) is True

    # Verify _M4PartyStartAction clicks teapot toggle then Start Quest and emits PARTY_ENTERED
    bus = HookBus()
    store = TelemetryStore(":memory:")
    t_hook = TelemetryHook(store)
    bus.register(t_hook)
    bus.register(hook)

    bus.emit(HookEvent(event_type=HookEventType.SESSION_START, payload={"plan_name": "teapot-e2e"}))
    sid = t_hook.active_session_id or ""
    bus.emit(HookEvent(event_type=HookEventType.RUN_START, session_id=sid, run_index=1))

    ctrl = _FakeController(party_img)
    ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctrl))
    action = _M4PartyStartAction(hook, bus, lambda: sid, lambda: 1)
    res = action.run(ctx, SimpleNamespace(node_name="Party_StartQuest", box=(1080, 620, 180, 80)))
    assert res.success is True
    assert len(ctrl.clicks) == 2
    assert abs(ctrl.clicks[0][0] - TeapotCoords720p.TOGGLE_BUTTON[0]) <= 2
    assert abs(ctrl.clicks[0][1] - TeapotCoords720p.TOGGLE_BUTTON[1]) <= 2
    assert ctrl.clicks[1] == (1170, 660)

    bus.emit(
        HookEvent(
            event_type=HookEventType.RUN_COMPLETED,
            session_id=sid,
            run_index=1,
            payload={"duration_sec": 42.5, "turns": 3},
        )
    )
    summary = store.get_session_summary(sid)
    assert summary.completed_runs == 1
    assert summary.teapots_used == 1
    assert hook.teapots_used == 1
    store.close()


def test_task_plugins_registry_and_queue_execution():
    registry = create_default_task_registry()
    names = {p.name for p in registry.list_plugins()}
    assert {"lottery", "gift_box", "skill_upgrade", "daily_queue"} <= names

    gb = registry.get("gift_box")
    assert isinstance(gb, GiftBoxTaskPlugin)
    gb_res = gb.simulate(
        GiftBoxFilterConfig(max_ember_stack=4),
        (
            GiftItemObservation(category=GiftItemCategory.EMBER_GOLD, stack_text="×3"),
            GiftItemObservation(category=GiftItemCategory.EMBER_GOLD, stack_text="×50"),
            GiftItemObservation(category=GiftItemCategory.APPLE, stack_text="×1"),
        ),
    )
    assert gb_res.items_processed == 1

    dq = registry.get("daily_queue")
    assert isinstance(dq, DailyQueueTaskPlugin)
    cfg = DailyQueueConfig(
        name="evening",
        ap_budget=100,
        items=(
            DailyQueueItem(name="embers", max_runs=2, ap_per_run=40),
            DailyQueueItem(name="mats", max_runs=3, ap_per_run=40),
            DailyQueueItem(name="clean-box", kind=TaskKind.GIFT_BOX, max_runs=1, ap_per_run=0),
        ),
    )
    executed: list[tuple[str, int]] = []

    def fake_exec(name: str, runs: int) -> TaskResult:
        executed.append((name, runs))
        return TaskResult(task_name=name, kind=TaskKind.BATTLE, succeeded=True)

    q_res = dq.execute_queue(cfg, fake_exec)
    assert q_res.succeeded is True
    assert executed == [("embers", 2), ("clean-box", 1)]


def test_cli_chaldea_validate_stats_and_task_subcommands(tmp_path: Path):
    # 1. Chaldea JSON auto-detection in `validate-plan`
    chaldea_file = tmp_path / "laplace_3t.json"
    chaldea_file.write_text(
        json.dumps(
            {
                "source": "chaldea-laplace",
                "title": "Chaldea 3T",
                "turns": [
                    {
                        "wave": 1,
                        "actions": [
                            {"type": "skill", "servant": 1, "skill": 1, "target": 3},
                            {"type": "np", "servant": 3},
                        ],
                    },
                    {"wave": 2, "actions": [{"type": "np", "servant": 3}]},
                    {"wave": 3, "actions": [{"type": "np", "servant": 3}]},
                ],
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(["validate-plan", "--plan", str(chaldea_file)]) == 0

    # 2. Telemetry stats + JSONL export CLI
    db_path = tmp_path / "telemetry.db"
    jsonl_path = tmp_path / "session.jsonl"
    with TelemetryStore(db_path) as store:
        sid = store.start_session(plan_name="Chaldea 3T")
        store.record_run(
            sid,
            run_index=1,
            duration_sec=51.2,
            turns=3,
            waves=3,
            ap_spent=40,
            teapot_used=True,
            drops=[("黑兽脂", 2)],
        )
        store.finish_session(sid, status="completed", stop_reason="Reached max_runs (1/1)")

    assert cli_main(["stats", "--db", str(db_path)]) == 0
    assert (
        cli_main(
            [
                "stats",
                "--db",
                str(db_path),
                "--session",
                sid,
                "--export-jsonl",
                str(jsonl_path),
            ]
        )
        == 0
    )
    assert jsonl_path.exists()
    assert len(jsonl_path.read_text(encoding="utf-8").splitlines()) == 2

    # 3. Task CLI subcommands
    assert cli_main(["task", "list"]) == 0
    assert cli_main(["task", "plan-lottery", "--boxes", "25", "--reset-on-grand-prize"]) == 0
    assert (
        cli_main(
            [
                "task",
                "plan-skills",
                "--target",
                "normal:1:1->10",
                "--target",
                "append:2:1->10",
            ]
        )
        == 0
    )
    example_queue = PROJECT_ROOT / "scripts/example_daily_queue.yaml"
    assert cli_main(["task", "plan-queue", str(example_queue)]) == 0
