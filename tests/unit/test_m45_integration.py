"""Offline integration tests for M4.5 refill, guards, conditional battle bridge, and CLI."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from fgo_maa.agent.battle_actions import (
    BattleCoords720p,
    BattleSession,
    FgoM2BattleTurnAction,
    FgoM2PickCardsAction,
)
from fgo_maa.agent.refill_actions import (
    FgoM45RefillAction,
    RefillCoords720p,
    RefillSession,
    scan_visible_apples,
)
from fgo_maa.cli import main as cli_main
from fgo_maa.domain.card_planner import CommandCardSlot
from fgo_maa.domain.plan import (
    BattlePlan,
    CardSlotRule,
    CardSlotRuleType,
    CardStrategy,
    CardType,
    CommandSpellAction,
    CommandSpellEffect,
    ConditionalSkillBlock,
    HandCondition,
    ServantSkillAction,
    SkillTarget,
    TurnPlan,
    WavePlan,
)
from fgo_maa.domain.refill_policy import AppleKind, RefillPolicy
from fgo_maa.engine import TelemetryStore
from fgo_maa.engine.runner import (
    RunStats,
    _M1RepeatQuotaAction,
    _M45ResultBondAction,
    _M45ResultDropsAction,
)
from fgo_maa.hooks import (
    BondGuardConfig,
    BondGuardHook,
    DropStopConfig,
    DropStopHook,
    DropStopTarget,
    HookBus,
    HookEvent,
    HookEventType,
    TelemetryHook,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AP_FIXTURE = PROJECT_ROOT / "tests/fixtures/ap_refill/ap_refill_01.png"
BOND_FIXTURE = PROJECT_ROOT / "tests/fixtures/result_bond/result_bond_01.png"
DROPS_FIXTURE = PROJECT_ROOT / "tests/fixtures/drops/drops_01.png"
REFILL_TPL_DIR = PROJECT_ROOT / "assets/resource/server/cn/image/refill"
OUTER_TPL_DIR = PROJECT_ROOT / "assets/resource/server/cn/image/outer"


class _Job:
    def __init__(self, succeeded: bool = True) -> None:
        self.succeeded = succeeded

    def wait(self) -> _Job:
        return self


class _FakeController:
    def __init__(self, frames: list[np.ndarray]) -> None:
        self._frames = list(frames)
        self._idx = 0
        self.cached_image: np.ndarray | None = None
        self.clicks: list[tuple[int, int]] = []
        self.swipes: list[tuple[int, int, int, int, int]] = []

    def post_screencap(self) -> _Job:
        self.cached_image = self._frames[min(self._idx, len(self._frames) - 1)]
        self._idx += 1
        return _Job(True)

    def post_click(self, x: int, y: int) -> _Job:
        self.clicks.append((x, y))
        return _Job(True)

    def post_swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> _Job:
        self.swipes.append((x1, y1, x2, y2, duration))
        return _Job(True)


class _FakeContext:
    def __init__(self, controller: _FakeController) -> None:
        self.tasker = SimpleNamespace(controller=controller)
        self.overridden: list[tuple[str, list[str]]] = []

    def run_recognition(self, node_name: str, _image: np.ndarray):
        if node_name == "Battle_ClickAttack":
            return SimpleNamespace(hit=True)
        return SimpleNamespace(hit=False)

    def override_next(self, node_name: str, next_list: list[str]) -> bool:
        self.overridden.append((node_name, next_list))
        return True


class _StaticParser:
    def __init__(self, hand: tuple[CommandCardSlot, ...]) -> None:
        self._hand = hand

    def parse(self, _img: np.ndarray) -> tuple[CommandCardSlot, ...]:
        return self._hand


def test_refill_action_live_fixture_picks_gold_apple_and_confirms():
    if not AP_FIXTURE.exists() or not REFILL_TPL_DIR.exists():
        pytest.skip("Real AP refill fixture/templates not present")
    frame = cv2.imread(str(AP_FIXTURE), cv2.IMREAD_COLOR)
    assert frame is not None

    policy = RefillPolicy(
        enabled=True,
        preferred_apples=(AppleKind.GOLD, AppleKind.SILVER),
        max_apples=2,
    )
    session = RefillSession.from_refill_dir(policy, REFILL_TPL_DIR, action_delay_sec=0.0)
    session.confirm_settle_sec = 0.0

    obs = scan_visible_apples(frame, session.templates)
    kinds = [opt.kind for opt in obs.visible_options]
    assert AppleKind.GOLD in kinds and AppleKind.SILVER in kinds

    ctrl = _FakeController([frame])
    ctx = _FakeContext(ctrl)
    res = FgoM45RefillAction(session).run(
        ctx, SimpleNamespace(node_name="Refill_DetectedStop", box=(0, 0, 10, 10))
    )
    assert res.success is True
    assert session.state_machine.apples_used == 1
    assert ctrl.clicks[0][0] == RefillCoords720p.ROW_CLICK_X
    assert 300 <= ctrl.clicks[0][1] <= 350  # Gold apple row center
    assert ctrl.clicks[1] == RefillCoords720p.CONFIRM_OK_BUTTON
    assert ctx.overridden == [("Refill_DetectedStop", ["OuterLoop_Start"])]


def test_conditional_skill_peek_command_spell_heal_and_card_strategy():
    plan = BattlePlan(
        name="m45-conditional",
        waves=(
            WavePlan(
                turns=(
                    TurnPlan(
                        actions=(
                            CommandSpellAction(
                                effect=CommandSpellEffect.HEAL, target=SkillTarget.SERVANT_1
                            ),
                        ),
                        conditional_blocks=(
                            ConditionalSkillBlock(
                                condition=HandCondition(required_cards=("1B",)),
                                actions=(
                                    ServantSkillAction(
                                        servant=2, skill=1, targets=(SkillTarget.SERVANT_1,)
                                    ),
                                ),
                            ),
                        ),
                        card_strategies=(
                            CardStrategy(
                                name="1B-first",
                                slot1=CardSlotRule(
                                    rule_type=CardSlotRuleType.CARD, card_patterns=("1B",)
                                ),
                                slot2=CardSlotRule(rule_type=CardSlotRuleType.ANY),
                                slot3=CardSlotRule(rule_type=CardSlotRuleType.ANY),
                            ),
                        ),
                    ),
                )
            ),
        ),
    )
    hand = (
        CommandCardSlot(slot=1, card_type=CardType.ARTS, servant_slot=2),
        CommandCardSlot(slot=2, card_type=CardType.QUICK, servant_slot=3),
        CommandCardSlot(slot=3, card_type=CardType.BUSTER, servant_slot=1),
        CommandCardSlot(slot=4, card_type=CardType.ARTS, servant_slot=3),
        CommandCardSlot(slot=5, card_type=CardType.QUICK, servant_slot=2),
    )
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    session = BattleSession(
        plan=plan,
        card_parser=_StaticParser(hand),  # type: ignore[arg-type]
        action_delay_sec=0.0,
        idle_poll_interval_sec=0.0,
        enable_details_capture=False,
        no_speedup_tap=True,
    )
    ctrl = _FakeController([frame] * 10)
    ctx = _FakeContext(ctrl)

    turn_res = FgoM2BattleTurnAction(session).run(
        ctx, SimpleNamespace(node_name="Battle_ClickAttack", box=(1100, 580, 100, 100))
    )
    assert turn_res.success is True
    # Command spell HEAL button was tapped
    assert BattleCoords720p.COMMAND_SPELL_HEAL in ctrl.clicks
    # Peeked cards -> saw 1B -> went back -> cast S2.1 on S1 -> clicked Attack again
    assert BattleCoords720p.ATTACK_BACK_BUTTON in ctrl.clicks
    assert BattleCoords720p.SERVANT_SKILLS[(2, 1)] in ctrl.clicks
    # no_speedup_tap=True prevented SPEEDUP_DISMISS clicks
    assert BattleCoords720p.SPEEDUP_DISMISS not in ctrl.clicks

    ctrl.clicks.clear()
    pick_res = FgoM2PickCardsAction(session).run(
        ctx, SimpleNamespace(node_name="Battle_SelectTempCards", box=(1120, 645, 160, 75))
    )
    assert pick_res.success is True
    # Card strategy picked slot 3 (1B) first!
    assert ctrl.clicks[0] == BattleCoords720p.FACE_CARDS[3]


def test_bond_and_drop_guards_stop_repeat_without_double_counting():
    if not BOND_FIXTURE.exists() or not DROPS_FIXTURE.exists():
        pytest.skip("Real bond/drops fixtures not present")
    bond_img = cv2.imread(str(BOND_FIXTURE), cv2.IMREAD_COLOR)
    drops_img = cv2.imread(str(DROPS_FIXTURE), cv2.IMREAD_COLOR)
    assert bond_img is not None and drops_img is not None
    bone_tpl = drops_img[105:195, 312:392]

    bond_hook = BondGuardHook.from_outer_dir(
        OUTER_TPL_DIR, BondGuardConfig(enabled=True, ignore_slots=(1,))
    )
    drop_hook = DropStopHook(
        DropStopConfig(enabled=True, targets=(DropStopTarget(name="凶骨", target_count=1),)),
        templates={"凶骨": bone_tpl},
    )
    bus = HookBus()
    store = TelemetryStore(":memory:")
    t_hook = TelemetryHook(store)
    bus.register(t_hook)
    bus.register(bond_hook)
    bus.register(drop_hook)
    bus.emit(HookEvent(event_type=HookEventType.SESSION_START, payload={"plan_name": "guard-test"}))
    sid = t_hook.active_session_id or ""
    bus.emit(HookEvent(event_type=HookEventType.RUN_START, session_id=sid, run_index=1))

    # Bond slot 1 is ignored -> bond_hook must NOT stop
    ctrl_b = _FakeController([bond_img])
    _M45ResultBondAction(bond_hook).run(
        _FakeContext(ctrl_b), SimpleNamespace(node_name="Result_Bond", box=(0, 0, 10, 10))
    )
    assert bond_hook.stop_requested is False

    # Drops screen detects 1 bone -> emits DROPS_OBSERVED once -> count == 1 (not 2!) & stops
    ctrl_d = _FakeController([drops_img])
    _M45ResultDropsAction(drop_hook, bus, lambda: sid, lambda: 1).run(
        _FakeContext(ctrl_d),
        SimpleNamespace(node_name="Result_DropsNext", box=(1000, 620, 100, 50)),
    )
    assert drop_hook.counts["凶骨"] == 1
    assert drop_hook.stop_requested is True

    # Repeat action must honor drop_stop guard and stop cleanly even with max_runs=5
    stats = RunStats()
    ctrl_r = _FakeController([drops_img])
    ctx_r = _FakeContext(ctrl_r)
    _M1RepeatQuotaAction(
        stats,
        max_runs=5,
        stop_guard_checker=lambda: drop_hook.stop_reason if drop_hook.stop_requested else "",
    ).run(ctx_r, SimpleNamespace(node_name="Result_RepeatQuest", box=(700, 550, 200, 60)))
    assert ctx_r.overridden == [("Result_RepeatQuest", ["OuterLoop_Stop"])]
    assert "凶骨" in stats.stop_reason
    store.close()


def test_cli_m45_flags_and_lookup():
    example = PROJECT_ROOT / "scripts/example_3t.yaml"
    assert (
        cli_main(
            [
                "run",
                "--project-root",
                str(PROJECT_ROOT),
                "--plan",
                str(example),
                "--refill",
                "gold,silver",
                "--max-apples",
                "3",
                "--stop-on-max-bond",
                "--ignore-bond-slots",
                "1",
                "--stuck-timeout",
                "30",
                "--jitter-px",
                "4",
                "--no-speedup-tap",
                "--dry-check",
            ]
        )
        == 0
    )

    bb_db = PROJECT_ROOT / "refs/BBC/BBchannel/servant_info_CH.json"
    if bb_db.is_file():
        assert (
            cli_main(["lookup", "学妹", "--project-root", str(PROJECT_ROOT), "--limit", "3"]) == 0
        )
