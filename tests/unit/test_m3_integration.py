"""Offline integration tests for M3 support bridge, servant tracking, and CLI/importers."""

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
from fgo_maa.agent.support_actions import (
    FgoM3SupportSelectAction,
    SupportCoords720p,
    SupportSession,
)
from fgo_maa.cli import main as cli_main
from fgo_maa.domain.card_planner import CommandCardSlot
from fgo_maa.domain.plan import (
    AdvancedCardOptions,
    AttackAction,
    BattlePlan,
    BraveChainMode,
    CardAffinity,
    CardType,
    OrderChangeAction,
    ServantSkillAction,
    ShuffleMode,
    SkillTarget,
    TurnPlan,
    WavePlan,
)
from fgo_maa.domain.support_policy import (
    ScrollbarState,
    SupportClass,
    SupportFallbackMode,
    SupportPolicy,
    SupportRowCandidate,
    SupportScreenSnapshot,
    SupportSelectionMode,
)
from fgo_maa.engine.runner import _needs_smart_support
from fgo_maa.importers import import_fga_config, load_plan_yaml
from fgo_maa.vision.servant_tracker import DynamicServantTracker, ServantTrackerCoords720p

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SUPPORT_FIXTURE = PROJECT_ROOT / "tests/fixtures/support/support_01.png"
SUPPORT_TEMPLATE_DIR = PROJECT_ROOT / "assets/resource/server/cn/image/support"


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
        if self._frames:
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
    def __init__(self, controller: _FakeController, *, idle_hit: bool = True) -> None:
        self.tasker = SimpleNamespace(controller=controller)
        self.overridden_next: list[tuple[str, list[str]]] = []
        self._idle_hit = idle_hit

    def run_recognition(self, node_name: str, _image: np.ndarray):
        if node_name == "Battle_ClickAttack":
            return SimpleNamespace(hit=self._idle_hit)
        return SimpleNamespace(hit=False)

    def override_next(self, node_name: str, next_list: list[str]) -> bool:
        self.overridden_next.append((node_name, next_list))
        return True


class _FakeScanner:
    def __init__(self, snapshots: list[SupportScreenSnapshot]) -> None:
        self._snapshots = list(snapshots)
        self.calls = 0

    def scan(self, _frame, **_kwargs) -> SupportScreenSnapshot:
        snap = self._snapshots[min(self.calls, len(self._snapshots) - 1)]
        self.calls += 1
        return snap


class _StaticCardParser:
    def __init__(self, hands: list[tuple[CommandCardSlot, ...]]) -> None:
        self._hands = list(hands)
        self.calls = 0

    def parse(self, _frame: np.ndarray) -> tuple[CommandCardSlot, ...]:
        hand = self._hands[min(self.calls, len(self._hands) - 1)]
        self.calls += 1
        return hand


def test_support_action_scroll_refresh_cooldown_and_select():
    fake_now = [100.0]
    slept: list[float] = []

    def clock() -> float:
        return fake_now[0]

    def sleeper(sec: float) -> None:
        slept.append(sec)
        fake_now[0] += sec

    row_miss = SupportRowCandidate(
        row_index=0, click_point=(510, 290), row_box=(48, 195, 1145, 185), is_friend=True
    )
    row_hit = SupportRowCandidate(
        row_index=1,
        click_point=(510, 490),
        row_box=(48, 395, 1145, 185),
        matched_servant="castoria",
        is_friend=True,
        is_mlb=True,
        skills_maxed=(True, True, True),
    )
    scanner = _FakeScanner(
        [
            SupportScreenSnapshot(rows=(row_miss,), scrollbar=ScrollbarState.TOP),
            SupportScreenSnapshot(rows=(row_miss,), scrollbar=ScrollbarState.BOTTOM),
            SupportScreenSnapshot(rows=(row_miss, row_hit), scrollbar=ScrollbarState.TOP),
        ]
    )
    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        support_class=SupportClass.CASTER,
        servants=("castoria",),
        mlb_only=True,
        friends_only=True,
        skill_max=(True, True, True),
        swipes_per_update=2,
        max_updates=2,
        refresh_cooldown_sec=10.0,
    )
    session = SupportSession(
        policy=policy,
        scanner=scanner,  # type: ignore[arg-type]
        action_delay_sec=0.0,
        scroll_settle_sec=0.0,
        refresh_settle_sec=0.0,
        clock=clock,
        sleeper=sleeper,
    )
    # Pretend a refresh happened 3s ago to test 7s cooldown wait
    session.state_machine.last_refresh_time = 97.0

    ctrl = _FakeController([np.zeros((720, 1280, 3), dtype=np.uint8)])
    ctx = _FakeContext(ctrl)
    action = FgoM3SupportSelectAction(session)
    res = action.run(ctx, SimpleNamespace(node_name="Support_SelectFirst", box=(0, 0, 10, 10)))

    assert res.success is True
    assert len(ctrl.swipes) == 1
    assert any(pytest.approx(7.0) == s for s in slept)
    # Initial caster tab + refresh + confirm yes + caster tab after refresh + matched row click
    assert ctrl.clicks[0] == SupportCoords720p.CLASS_TABS[SupportClass.CASTER]
    assert SupportCoords720p.REFRESH_BUTTON in ctrl.clicks
    assert SupportCoords720p.REFRESH_CONFIRM_YES in ctrl.clicks
    assert ctrl.clicks[-1] == (510, 490)


def test_support_action_abort_overrides_to_stop():
    scanner = _FakeScanner([SupportScreenSnapshot(rows=(), scrollbar=ScrollbarState.ABSENT)])
    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        servants=("castoria",),
        max_updates=0,
        fallback=SupportFallbackMode.ABORT,
    )
    reasons: list[str] = []
    session = SupportSession(
        policy=policy,
        scanner=scanner,  # type: ignore[arg-type]
        action_delay_sec=0.0,
        scroll_settle_sec=0.0,
        refresh_settle_sec=0.0,
    )
    ctrl = _FakeController([np.zeros((720, 1280, 3), dtype=np.uint8)])
    ctx = _FakeContext(ctrl)
    res = FgoM3SupportSelectAction(session, on_stop_reason=reasons.append).run(
        ctx, SimpleNamespace(node_name="Support_SelectFirst", box=(0, 0, 10, 10))
    )
    assert res.success is True
    assert ctx.overridden_next == [("Support_SelectFirst", ["OuterLoop_Stop"])]
    assert reasons and "abort" in reasons[0]


def test_support_action_live_fixture_picks_matching_row():
    if not SUPPORT_FIXTURE.exists() or not SUPPORT_TEMPLATE_DIR.exists():
        pytest.skip("Real support fixture/templates not present")
    frame = cv2.imread(str(SUPPORT_FIXTURE), cv2.IMREAD_COLOR)
    assert frame is not None

    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        friends_only=True,
        mlb_only=True,
        skill_max=(True, True, True),
    )
    session = SupportSession.from_dirs(
        policy,
        support_image_dir=SUPPORT_TEMPLATE_DIR,
        action_delay_sec=0.0,
        scroll_settle_sec=0.0,
        refresh_settle_sec=0.0,
    )
    ctrl = _FakeController([frame])
    ctx = _FakeContext(ctrl)
    res = FgoM3SupportSelectAction(session).run(
        ctx, SimpleNamespace(node_name="Support_SelectFirst", box=(0, 0, 10, 10))
    )
    assert res.success is True
    # Row 1 in support_01.png satisfies friend + MLB + 10/10/10
    assert ctrl.clicks == [(510, 287)]


def test_battle_bridge_reduced_party_target_order_change_and_shuffle():
    plan = BattlePlan(
        name="m3-bridge-test",
        waves=(
            WavePlan(
                turns=(
                    TurnPlan(
                        actions=(
                            ServantSkillAction(
                                servant=1, skill=1, targets=(SkillTarget.SERVANT_3,)
                            ),
                            OrderChangeAction(starting=1, sub=1),
                            AttackAction(nps=(3,)),
                        )
                    ),
                ),
                card_options=AdvancedCardOptions(
                    brave_chain=BraveChainMode.WITH_NP,
                    rearrange_cards=True,
                    shuffle_mode=ShuffleMode.NO_NP_MATCHING,
                ),
            ),
        ),
    )

    hand_before_shuffle = (
        CommandCardSlot(slot=1, card_type=CardType.BUSTER, servant_slot=1),
        CommandCardSlot(slot=2, card_type=CardType.ARTS, servant_slot=1),
        CommandCardSlot(slot=3, card_type=CardType.QUICK, servant_slot=2),
        CommandCardSlot(slot=4, card_type=CardType.BUSTER, servant_slot=2),
        CommandCardSlot(slot=5, card_type=CardType.ARTS, servant_slot=1),
    )
    hand_after_shuffle = (
        CommandCardSlot(slot=1, card_type=CardType.QUICK, servant_slot=1),
        CommandCardSlot(
            slot=2, card_type=CardType.BUSTER, affinity=CardAffinity.WEAK, servant_slot=3
        ),
        CommandCardSlot(slot=3, card_type=CardType.ARTS, servant_slot=3),
        CommandCardSlot(slot=4, card_type=CardType.QUICK, servant_slot=2),
        CommandCardSlot(slot=5, card_type=CardType.ARTS, servant_slot=2),
    )

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    session = BattleSession(
        plan=plan,
        card_parser=_StaticCardParser([hand_before_shuffle, hand_after_shuffle]),  # type: ignore[arg-type]
        action_delay_sec=0.0,
        idle_poll_interval_sec=0.0,
        enable_details_capture=False,
    )
    # Simulate Servant 2 defeated so only {1, 3} remain -> target SERVANT_3 must click RIGHT!
    session.servant_tracker.state.mark_absent(2)
    # Restore a sub in queue to also test order change update
    session.servant_tracker.state.sub_queue.append(session.servant_tracker.state.deployed[3])

    ctrl = _FakeController([frame] * 10)
    ctx = _FakeContext(ctrl, idle_hit=True)

    turn_res = FgoM2BattleTurnAction(session).run(
        ctx, SimpleNamespace(node_name="Battle_ClickAttack", box=(1100, 580, 100, 100))
    )
    assert turn_res.success is True
    # Skill target SERVANT_3 with only {1, 3} present must click SkillTarget.RIGHT!
    assert BattleCoords720p.SKILL_TARGETS[SkillTarget.RIGHT] in ctrl.clicks

    ctrl.clicks.clear()
    pick_res = FgoM2PickCardsAction(session).run(
        ctx, SimpleNamespace(node_name="Battle_SelectTempCards", box=(1120, 645, 160, 75))
    )
    assert pick_res.success is True
    assert session.shuffled_this_run is True
    # Shuffle flow clicked back, master toggle, master skill 3, attack, then NP3 + rearranged C3, C2
    assert BattleCoords720p.ATTACK_BACK_BUTTON in ctrl.clicks
    assert BattleCoords720p.MASTER_SKILLS[3] in ctrl.clicks
    assert ctrl.clicks[-3:] == [
        BattleCoords720p.NP_CARDS[3],
        BattleCoords720p.FACE_CARDS[3],  # 2nd best card of S3 first
        BattleCoords720p.FACE_CARDS[2],  # Strongest WB card of S3 in 3rd slot (rearranged)
    ]


def test_servant_tracker_clears_cached_np_types_on_new_support_and_respects_no_badge_tpl():
    # Verify our two review fixes in DynamicServantTracker
    tracker = DynamicServantTracker()
    frame1 = np.zeros((720, 1280, 3), dtype=np.uint8)
    x, y, w, h = ServantTrackerCoords720p.PORTRAIT_CHECK_ROIS[3]
    frame1[y : y + h, x : x + w] = np.arange(w * h * 3, dtype=np.uint8).reshape(h, w, 3)

    tracker.observe_battle_idle(frame1)
    tracker.state.set_support_field_slot(3)
    # Without idle_support_badge_template, same portrait must NOT falsely promote a sub
    obs = tracker.observe_battle_idle(frame1)
    assert obs.changed_slots == ()

    # With idle_support_badge_template, changing support clears cached form_np_types
    badge = np.full((28, 104, 3), 240, dtype=np.uint8)
    badge[5:20, 10:90] = (0, 0, 220)
    tracker2 = DynamicServantTracker(idle_support_badge_template=badge)
    bx, by, _, _ = ServantTrackerCoords720p.IDLE_SUPPORT_BADGE_ROIS[3]
    frame1[by : by + 28, bx : bx + 104] = badge
    tracker2.observe_battle_idle(frame1)
    sup_team = tracker2.state.deployed[3]
    tracker2.state.set_np_card_type(sup_team, CardType.ARTS)
    assert tracker2.state.effective_np_card_type(3) is CardType.ARTS

    frame2 = frame1.copy()
    frame2[y : y + h, x : x + w] = 255 - frame1[y : y + h, x : x + w]
    obs2 = tracker2.observe_battle_idle(frame2)
    assert obs2.changed_slots == (3,)
    assert tracker2.state.effective_np_card_type(3) is None


def test_fga_importer_and_yaml_support_and_card_options(tmp_path: Path):
    plan = import_fga_config(
        {
            "autoskill_name": "M3-FGA",
            "autoskill_cmd": "a14,#,5,#,6",
            "support_selection_mode": "preferred",
            "support_class": "caster",
            "support_also_check_all": True,
            "support_servants": ["castoria"],
            "support_ces": "teatime",
            "support_mlb": True,
            "support_friends_only": True,
            "support_skill_max": [True, True, True],
            "brave_chains": "withnp",
            "rearrange_cards": True,
            "shuffle_cards": "no_np_matching",
            "use_servant_priority": True,
            "servant_priority": [3, 1, 2],
        }
    )
    assert plan.support is not None
    assert plan.support.mode is SupportSelectionMode.PREFERRED
    assert plan.support.support_class is SupportClass.CASTER
    assert plan.support.servants == ("castoria",)
    assert plan.support.craft_essences == ("teatime",)
    assert plan.support.mlb_only is True
    assert _needs_smart_support(plan.support) is True

    assert plan.default_card_options is not None
    assert plan.default_card_options.brave_chain is BraveChainMode.WITH_NP
    assert plan.default_card_options.rearrange_cards is True
    assert plan.default_card_options.shuffle_mode is ShuffleMode.NO_NP_MATCHING
    assert plan.default_card_options.servant_priority == (3, 1, 2)
    assert plan.needs_servant_tracking() is True

    # Also verify example_3t.yaml parses cleanly and CLI validate-plan exits 0
    example = PROJECT_ROOT / "scripts/example_3t.yaml"
    loaded = load_plan_yaml(example)
    assert loaded.name
    assert cli_main(["validate-plan", "--plan", str(example)]) == 0
    assert (
        cli_main(
            [
                "run",
                "--project-root",
                str(PROJECT_ROOT),
                "--plan",
                str(example),
                "--support-mode",
                "preferred",
                "--support-class",
                "caster",
                "--support-mlb",
                "--dry-check",
            ]
        )
        == 0
    )
