"""Offline task registry, decision, and budget contracts."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from fgo_maa.tasks import (
    DailyQueueConfig,
    DailyQueueItem,
    DailyQueuePlanner,
    GiftBoxFilterConfig,
    GiftBoxPlanner,
    GiftItemCategory,
    GiftItemObservation,
    LotteryConfig,
    LotteryObservation,
    LotteryStateMachine,
    SkillCategory,
    SkillTargetSpec,
    SkillUpgradeConfig,
    SkillUpgradeStateMachine,
    TaskKind,
    TaskPlugin,
    TaskRegistry,
    TaskResult,
    parse_gift_stack_count,
    should_claim_gift_item,
)


def test_registry():
    registry = TaskRegistry()
    battle = SimpleNamespace(name="battle", kind=TaskKind.BATTLE, description="test")
    gift = SimpleNamespace(name="gift", kind=TaskKind.GIFT_BOX, description="test")
    assert isinstance(battle, TaskPlugin)
    registry.register(battle)
    registry.register(gift)
    with pytest.raises(ValueError):
        registry.register(battle)
    replacement = SimpleNamespace(name="battle", kind=TaskKind.LOTTERY, description="new")
    registry.register(replacement, replace=True)
    assert registry.get("battle") is replacement
    assert registry.list_plugins() == (replacement, gift)
    assert registry.list_plugins(kind=TaskKind.GIFT_BOX) == (gift,)
    assert registry.list_plugins(kind=TaskKind.BATTLE) == ()
    assert registry.unregister("battle")
    assert not registry.unregister("battle")
    assert registry.get("missing") is None


def test_lottery_lifecycle():
    machine = LotteryStateMachine(LotteryConfig(target_boxes=2))
    assert machine.decide(LotteryObservation()).kind == "spin"
    assert machine.spins_performed == 0
    machine.record_spin(10)
    assert machine.spins_performed == 10
    empty = LotteryObservation(box_empty=True, can_reset=True)
    assert machine.decide(empty).kind == "reset_box"
    assert machine.boxes_completed == 0
    machine.record_box_reset()
    assert machine.decide(empty).reason == "target_boxes_reached"
    assert machine.decide(LotteryObservation(box_empty=True)).reason == "target_boxes_reached"
    machine.record_box_reset()
    assert machine.decide(LotteryObservation()).reason == "target_boxes_reached"
    with pytest.raises(ValueError):
        machine.record_spin(-1)


def test_lottery_prize_and_blocked():
    prize = LotteryObservation(grand_prize_obtained=True, can_reset=True)
    normal = LotteryStateMachine(LotteryConfig())
    early = LotteryStateMachine(LotteryConfig(reset_when_grand_prize_obtained=True))
    assert normal.decide(prize).kind == "spin"
    assert early.decide(prize).kind == "reset_box"
    assert early.decide(LotteryObservation(grand_prize_obtained=True)).kind == "spin"
    final = LotteryStateMachine(LotteryConfig(target_boxes=1, reset_when_grand_prize_obtained=True))
    assert final.decide(prize).reason == "target_boxes_reached"
    assert normal.decide(LotteryObservation(can_spin=False)).reason == (
        "insufficient_currency_or_blocked"
    )


@pytest.mark.parametrize(("auto", "trips"), [(True, 1), (False, 1), (True, 0)])
def test_gift_box_trips(auto, trips):
    machine = LotteryStateMachine(LotteryConfig(auto_open_gift_box=auto, max_gift_box_trips=trips))
    full = LotteryObservation(gift_box_full=True, box_empty=True, can_reset=True)
    if auto and trips:
        assert machine.decide(full).kind == "open_gift_box"
        assert machine.gift_box_trips == 0
        machine.record_gift_box_trip()
    assert machine.decide(full).reason == "gift_box_full"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("×3", 3),
        ("x 10", 10),
        ("５个", 5),
        ("X 12", 12),
        ("3个", 3),
        ("× 1", 1),
        ("×S", 5),
        ("×l", 1),
        ("xI", 1),
        ("×O", None),
        ("xo", None),
        ("S", None),
        ("乱码", None),
        ("", None),
        ("×0", None),
        ("1000个", None),
        ("999个", 999),
        ("xS 12", 12),
        ("Ｏ", None),
        ("x ００３", 3),
    ],
)
def test_ocr(text, expected):
    assert parse_gift_stack_count(text) == expected


@pytest.mark.parametrize("category", [GiftItemCategory.EMBER_GOLD, GiftItemCategory.EMBER_SILVER])
def test_safe_ember_filter(category):
    config = GiftBoxFilterConfig()
    for text in ("×50", "乱码", "×0", "1000"):
        assert not should_claim_gift_item(
            GiftItemObservation(category=category, stack_text=text), config
        )
    assert should_claim_gift_item(GiftItemObservation(category=category, stack_text="×3"), config)
    assert should_claim_gift_item(
        GiftItemObservation(category=category, stack_text="×50", stack_count=2), config
    )
    assert not should_claim_gift_item(
        GiftItemObservation(category=category, stack_count=-1), config
    )
    assert should_claim_gift_item(
        GiftItemObservation(category=category), GiftBoxFilterConfig(max_ember_stack=0)
    )
    assert not should_claim_gift_item(
        GiftItemObservation(category=category, stack_count=1),
        GiftBoxFilterConfig(claim_gold_embers=False, claim_silver_embers=False),
    )


@pytest.mark.parametrize("category", ["apple", "other"])
def test_other_gifts(category):
    item = GiftItemObservation(category=category)
    assert not should_claim_gift_item(item, GiftBoxFilterConfig())
    assert should_claim_gift_item(item, GiftBoxFilterConfig(claim_apples=True, claim_other=True))


def test_gift_planner_budgets():
    planner = GiftBoxPlanner(GiftBoxFilterConfig(max_claims=2, max_null_swipes=2))
    item = GiftItemObservation(category="ember_gold", stack_text="×1")
    planner.record_null_swipe()
    assert planner.should_claim(item)
    planner.record_claim()
    assert planner.null_swipes == 0
    planner.record_claim()
    assert planner.done
    assert not planner.should_claim(item)
    empty = GiftBoxPlanner(GiftBoxFilterConfig(max_null_swipes=1))
    empty.record_null_swipe()
    assert empty.done


def test_skill_upgrade_full_sequence():
    targets = [
        SkillTargetSpec(category="normal", slot=1, current_level=8, target_level=10),
        SkillTargetSpec(category="append", slot=5, current_level=1, target_level=2),
        SkillTargetSpec(category="normal", slot=3, current_level=1, target_level=2),
    ]
    config = SkillUpgradeConfig(targets=tuple(targets))
    machine = SkillUpgradeStateMachine(config.targets)
    assert machine.next_decision().kind == "select_skill"
    machine.record_skill_selected(SkillCategory.NORMAL, 1)
    for _ in range(2):
        assert machine.next_decision().kind == "click_enhance"
        machine.record_enhanced()
    assert machine.levels[(SkillCategory.NORMAL, 1)] == 10
    assert machine.next_decision().kind == "switch_tab"
    machine.record_tab_switched(SkillCategory.APPEND)
    assert machine.selected_skill is None
    assert machine.next_decision(can_enhance_current=False).kind == "select_skill"
    machine.record_skill_selected(SkillCategory.APPEND, 5)
    skip = machine.next_decision(can_enhance_current=False)
    assert skip.kind == "skip_skill"
    assert skip.reason == "insufficient_materials_or_qp"
    assert not machine.skipped
    machine.record_skipped(SkillCategory.APPEND, 5)
    assert machine.selected_skill is None
    assert machine.next_decision().category == SkillCategory.NORMAL
    machine.record_tab_switched(SkillCategory.NORMAL)
    assert machine.next_decision().slot == 3
    machine.record_skill_selected(SkillCategory.NORMAL, 3)
    machine.record_enhanced()
    assert machine.next_decision().kind == "done"
    assert machine.enhancements_done == 3
    assert SkillUpgradeStateMachine([]).next_decision().kind == "done"


@pytest.mark.parametrize(
    ("category", "slot", "current", "target"),
    [
        ("normal", 4, 1, 10),
        ("append", 6, 1, 10),
        ("normal", 0, 1, 10),
        ("normal", 1, 0, 10),
        ("normal", 1, 1, 11),
        ("normal", 1, 5, 4),
    ],
)
def test_skill_validation(category, slot, current, target):
    with pytest.raises(ValidationError):
        SkillTargetSpec(category=category, slot=slot, current_level=current, target_level=target)


def test_skill_invalid_records():
    machine = SkillUpgradeStateMachine(
        [SkillTargetSpec(category="append", slot=5, current_level=10, target_level=10)]
    )
    with pytest.raises(ValueError):
        machine.record_enhanced()
    with pytest.raises(ValueError):
        machine.record_skill_selected(SkillCategory.NORMAL, 1)
    machine.record_skill_selected(SkillCategory.APPEND, 5)
    with pytest.raises(ValueError):
        machine.record_enhanced()


def test_queue_budget():
    items = (
        DailyQueueItem(name="disabled", enabled=False),
        DailyQueueItem(name="battle", max_runs=3),
        DailyQueueItem(name="too expensive", ap_per_run=100),
        DailyQueueItem(name="cheap", ap_per_run=10, max_runs=5),
        DailyQueueItem(name="gift", kind=TaskKind.GIFT_BOX, ap_per_run=0, max_runs=2),
    )
    steps = DailyQueuePlanner.plan_steps(DailyQueueConfig(items=items, ap_budget=95))
    assert [(s.item.name, s.planned_runs, s.estimated_ap) for s in steps] == [
        ("battle", 2, 80),
        ("cheap", 1, 10),
        ("gift", 2, 0),
    ]
    assert [
        s.planned_runs for s in DailyQueuePlanner.plan_steps(DailyQueueConfig(items=items))
    ] == [3, 1, 5, 2]
    assert [
        s.item.name
        for s in DailyQueuePlanner.plan_steps(DailyQueueConfig(items=items, ap_budget=0))
    ] == ["gift"]
    assert items[1].max_runs == 3
    assert DailyQueuePlanner.plan_steps(DailyQueueConfig()) == ()


@pytest.mark.parametrize("policy", ["stop", "skip"])
@pytest.mark.parametrize("succeeded", [True, False])
def test_failure_policy(policy, succeeded):
    result = TaskResult(task_name="test", kind=TaskKind.BATTLE, succeeded=succeeded)
    assert DailyQueuePlanner.should_continue_after_result(
        DailyQueueConfig(on_failure=policy), result
    ) == (succeeded or policy == "skip")


@pytest.mark.parametrize(
    ("model", "kwargs"),
    [
        (LotteryConfig, {"target_boxes": 0}),
        (LotteryConfig, {"max_gift_box_trips": 501}),
        (GiftBoxFilterConfig, {"max_ember_stack": -1}),
        (GiftBoxFilterConfig, {"max_claims": 0}),
        (GiftBoxFilterConfig, {"max_null_swipes": 21}),
        (DailyQueueItem, {"name": ""}),
        (DailyQueueItem, {"name": " "}),
        (DailyQueueItem, {"name": "x", "max_runs": 501}),
        (DailyQueueConfig, {"ap_budget": -1}),
        (
            TaskResult,
            {"task_name": "x", "kind": "battle", "succeeded": True, "items_processed": -1},
        ),
    ],
)
def test_config_validation(model, kwargs):
    with pytest.raises(ValidationError):
        model(**kwargs)


def test_frozen_result_and_independent_defaults():
    result = TaskResult(task_name="x", kind="battle", succeeded=True)
    with pytest.raises(ValidationError):
        result.succeeded = False
    result.metrics["count"] = 1
    assert TaskResult(task_name="y", kind="battle", succeeded=True).metrics == {}
