"""Unit tests verifying hard stop interrupts in-flight custom actions immediately (<0.5s)."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np

from fgo_maa.agent.battle_actions import BattleSession, FgoM2BattleTurnAction
from fgo_maa.agent.refill_actions import FgoM45RefillAction, RefillSession
from fgo_maa.agent.support_actions import FgoM3SupportSelectAction, SupportSession
from fgo_maa.domain.plan import (
    BattlePlan,
    ServantSkillAction,
    TurnPlan,
    WavePlan,
)
from fgo_maa.domain.refill_policy import AppleKind, RefillPolicy
from fgo_maa.domain.support_policy import (
    ScrollbarState,
    SupportPolicy,
    SupportScreenSnapshot,
    SupportSelectionMode,
)
from fgo_maa.vision.card_parser import CommandCardParser
from fgo_maa.vision.support_scanner import SupportScreenScanner
from fgo_maa.web.coordinator import RunCoordinator
from fgo_maa.web.schemas import PresetConfig


class _FakeJob:
    def __init__(self, succeeded: bool = True) -> None:
        self.succeeded = succeeded

    def wait(self) -> _FakeJob:
        return self


class _FakeController:
    def __init__(self, frame: np.ndarray) -> None:
        self.cached_image = frame
        self.clicks: list[tuple[int, int]] = []

    def post_screencap(self) -> _FakeJob:
        return _FakeJob(True)

    def post_click(self, x: int, y: int) -> _FakeJob:
        self.clicks.append((x, y))
        return _FakeJob(True)

    def post_swipe(self, *args) -> _FakeJob:
        return _FakeJob(True)


class _FakeContext:
    def __init__(self, frame: np.ndarray) -> None:
        self.controller = _FakeController(frame)
        self.tasker = SimpleNamespace(controller=self.controller, stopping=False)
        self.overridden: list[tuple[str, list[str]]] = []

    def run_recognition(self, node_name: str, img) -> None:
        # Simulate MaaFramework returning None when skill is animating or tasker is stopping.
        return None

    def override_next(self, node_name: str, next_list: list[str]) -> None:
        self.overridden.append((node_name, next_list))


def test_battle_turn_hard_stop_interrupts_idle_wait_immediately() -> None:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    stop_event = threading.Event()
    plan = BattlePlan(
        name="hard-stop-test",
        waves=(
            WavePlan(
                turns=(
                    TurnPlan(
                        actions=(
                            ServantSkillAction(servant=1, skill=1),
                            ServantSkillAction(servant=1, skill=2),
                            ServantSkillAction(servant=1, skill=3),
                        )
                    ),
                )
            ),
        ),
    )
    session = BattleSession(
        plan=plan,
        card_parser=CommandCardParser(),
        action_delay_sec=0.01,
        idle_poll_interval_sec=0.45,
        idle_wait_timeout_sec=18.0,
        stop_event=stop_event,
    )
    action = FgoM2BattleTurnAction(session)
    ctx = _FakeContext(frame)
    argv = SimpleNamespace(node_name="Battle_ClickAttack", box=(1040, 530, 190, 150))

    def _trigger_stop() -> None:
        time.sleep(0.08)
        ctx.tasker.stopping = True
        stop_event.set()

    stopper = threading.Thread(target=_trigger_stop, daemon=True)
    t0 = time.monotonic()
    stopper.start()
    result = action.run(ctx, argv)
    elapsed = time.monotonic() - t0
    stopper.join(timeout=1.0)

    assert result.success is False
    assert elapsed < 0.6, f"Expected immediate hard stop (<0.6s), took {elapsed:.2f}s"
    # Should never reach skill 2 or skill 3 or Attack button.
    assert (162, 579) not in ctx.controller.clicks
    assert (250, 579) not in ctx.controller.clicks


def test_battle_turn_tasker_stopping_flag_without_stop_event() -> None:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    plan = BattlePlan(
        name="tasker-stopping-test",
        waves=(WavePlan(turns=(TurnPlan(actions=(ServantSkillAction(servant=1, skill=1),)),)),),
    )
    session = BattleSession(
        plan=plan,
        card_parser=CommandCardParser(),
        action_delay_sec=0.01,
        idle_poll_interval_sec=0.45,
        idle_wait_timeout_sec=18.0,
    )
    action = FgoM2BattleTurnAction(session)
    ctx = _FakeContext(frame)
    argv = SimpleNamespace(node_name="Battle_ClickAttack", box=(1040, 530, 190, 150))

    def _trigger_stop() -> None:
        time.sleep(0.08)
        ctx.tasker.stopping = True

    stopper = threading.Thread(target=_trigger_stop, daemon=True)
    t0 = time.monotonic()
    stopper.start()
    result = action.run(ctx, argv)
    elapsed = time.monotonic() - t0
    stopper.join(timeout=1.0)

    assert result.success is False
    assert elapsed < 0.6


def test_support_refresh_cooldown_hard_stop_immediately() -> None:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    stop_event = threading.Event()
    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        servant_names=("阿尔托莉雅·卡斯特",),
        max_updates=3,
        refresh_cooldown_sec=10.0,
    )

    class _EmptyBottomScanner(SupportScreenScanner):
        def scan(self, *args, **kwargs) -> SupportScreenSnapshot:
            return SupportScreenSnapshot(rows=(), scrollbar=ScrollbarState.BOTTOM)

    session = SupportSession(
        policy=policy,
        scanner=_EmptyBottomScanner(),
        action_delay_sec=0.01,
        refresh_settle_sec=0.01,
        stop_event=stop_event,
    )
    # Record a recent refresh so the next REFRESH decision requires waiting ~10s cooldown.
    session.state_machine.record_refresh(time.monotonic())
    action = FgoM3SupportSelectAction(session)
    ctx = _FakeContext(frame)
    argv = SimpleNamespace(node_name="Support_SelectFirst", box=(860, 80, 140, 105))

    def _trigger_stop() -> None:
        time.sleep(0.08)
        ctx.tasker.stopping = True
        stop_event.set()

    stopper = threading.Thread(target=_trigger_stop, daemon=True)
    t0 = time.monotonic()
    stopper.start()
    result = action.run(ctx, argv)
    elapsed = time.monotonic() - t0
    stopper.join(timeout=1.0)

    assert result.success is False
    assert elapsed < 0.6, f"Support cooldown hard stop took {elapsed:.2f}s"


def test_refill_action_hard_stop_interrupts_confirm_sleep() -> None:
    frame = np.full((720, 1280, 3), 240, dtype=np.uint8)
    tpl = np.zeros((30, 30, 3), dtype=np.uint8)
    tpl[5:25, 5:25] = (40, 200, 250)
    frame[200:230, 320:350] = tpl
    stop_event = threading.Event()
    session = RefillSession(
        policy=RefillPolicy(enabled=True, preferred_apples=(AppleKind.GOLD,)),
        templates={AppleKind.GOLD: tpl},
        action_delay_sec=0.01,
        confirm_settle_sec=10.0,
        stop_event=stop_event,
    )
    action = FgoM45RefillAction(session)
    ctx = _FakeContext(frame)
    argv = SimpleNamespace(node_name="Refill_DetectedStop", box=(0, 0, 100, 100))

    def _trigger_stop() -> None:
        time.sleep(0.08)
        stop_event.set()

    stopper = threading.Thread(target=_trigger_stop, daemon=True)
    t0 = time.monotonic()
    stopper.start()
    result = action.run(ctx, argv)
    elapsed = time.monotonic() - t0
    stopper.join(timeout=1.0)

    assert result.success is False
    assert elapsed < 0.6


def test_coordinator_hard_stop_invokes_request_stop(tmp_path) -> None:
    started = threading.Event()
    stop_event = threading.Event()
    called_request_stop = threading.Event()

    class _StubRunner:
        def __init__(self, cfg) -> None:
            self.stats = SimpleNamespace(completed_runs=0, turns_played=0, stop_reason="")
            self.tasker = SimpleNamespace(post_stop=lambda: None)

        def request_stop(self, reason: str = "") -> None:
            called_request_stop.set()
            stop_event.set()

        def run_task(self, entry: str = "OuterLoop_Start") -> bool:
            started.set()
            stop_event.wait(5.0)
            return False

        def close(self) -> None:
            pass

    coordinator = RunCoordinator(
        project_root=tmp_path,
        telemetry_db=tmp_path / "t.db",
        log_dir=tmp_path,
        runner_factory=_StubRunner,
    )
    coordinator.start(PresetConfig(name="quick-stop"))
    assert started.wait(2.0)

    t0 = time.monotonic()
    snap = coordinator.stop("hard")
    assert snap.state == "stopping_hard"
    assert called_request_stop.wait(1.0)
    # Wait for worker thread to exit cleanly.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and coordinator.get_state().state != "idle":
        time.sleep(0.02)
    elapsed = time.monotonic() - t0

    assert coordinator.get_state().state == "idle"
    assert elapsed < 0.6
    coordinator.shutdown()
