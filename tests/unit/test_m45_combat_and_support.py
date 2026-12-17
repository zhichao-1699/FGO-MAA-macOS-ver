"""Offline contract coverage for combat strategies and enhanced support selection."""

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from fgo_maa.domain import (
    AdvancedCardOptions,
    BattlePlan,
    BattleState,
    CardPriorityRule,
    CardSlotRule,
    CardSlotRuleType,
    CardStrategy,
    CommandCardSlot,
    CommandSpellAction,
    CommandSpellEffect,
    ConditionalSkillBlock,
    CritCompareOp,
    GrandBondCeEffect,
    HandCondition,
    SupportPolicy,
    SupportRowCandidate,
    TurnPlan,
    WavePlan,
    matches_card_pattern,
    matches_hand_condition,
    matches_support_policy,
    select_by_card_strategies,
)
from fgo_maa.vision.support_scanner import SupportScreenScanner, TemplateWithMask


@pytest.fixture
def hand():
    return tuple(
        CommandCardSlot(slot=i, servant_slot=owner, card_type=color, crit_rate=crit)
        for i, (owner, color, crit) in enumerate(
            [
                (1, "buster", 80),
                (1, "arts", 90),
                (2, "arts", 20),
                (3, "arts", None),
                (1, "buster", 100),
            ],
            start=1,
        )
    )


def face(*patterns, **kwargs):
    return CardSlotRule(rule_type="card", card_patterns=patterns, **kwargs)


def select(hand, *strategies, ready_nps=None, priority=None):
    return select_by_card_strategies(
        hand, strategies, priority or CardPriorityRule(), ready_nps=ready_nps
    )


def slots(result):
    return [(p.kind, p.slot) for p in result.picks]


@pytest.mark.parametrize("effect", list(CommandSpellEffect))
def test_command_spell_effect(effect):
    assert CommandSpellAction().effect is CommandSpellEffect.NP_CHARGE
    action = CommandSpellAction(effect=effect, spell=2, target="servant_1")
    assert CommandSpellAction.model_validate_json(action.model_dump_json()) == action
    assert action.effect is effect and action.spell == 2


@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("1B", True),
        (" * b ", True),
        ("1*", True),
        ("*", True),
        ("**", True),
        ("2B", False),
        ("1A", False),
    ],
)
def test_patterns(hand, pattern, expected):
    assert matches_card_pattern(hand[0], pattern) is expected
    assert not matches_card_pattern(hand[0].model_copy(update={"stunned": True}), pattern)


@pytest.mark.parametrize("pattern", ["", "B", "4B", "1R", "123", "*X"])
def test_invalid_patterns(hand, pattern):
    with pytest.raises(ValueError):
        matches_card_pattern(hand[0], pattern)
    with pytest.raises(ValidationError):
        face(pattern)
    with pytest.raises(ValidationError):
        HandCondition(required_cards=(pattern,))


def test_model_normalization_and_validation():
    assert face("1b", "*q").card_patterns == ("1B", "*Q")
    assert HandCondition(required_cards=("1a",)).required_cards == ("1A",)
    assert CardSlotRule().rule_type is CardSlotRuleType.ANY
    strategy = CardStrategy(color_first=False, breakpoints=(True, False))
    assert CardStrategy.model_validate_json(strategy.model_dump_json()) == strategy
    with pytest.raises(ValidationError):
        strategy.name = "mutable"
    for model, kwargs in [
        (CardSlotRule, {"np_slots": (0,)}),
        (HandCondition, {"required_ready_nps": (4,)}),
        (HandCondition, {"min_matching_cards": 6}),
        (HandCondition, {"min_total_stars": 100}),
        (HandCondition, {"max_total_stars": -1}),
        (HandCondition, {"min_card_crit": 101}),
        (CardSlotRule, {"crit_threshold": -1}),
        (CommandCardSlot, {"slot": 1, "crit_rate": 101}),
        (SupportPolicy, {"min_np_level": 6}),
        (SupportPolicy, {"min_servant_level": 121}),
        (SupportPolicy, {"append_skill_max": (True,)}),
    ]:
        with pytest.raises(ValidationError):
            model(**kwargs)


def test_hand_conditions(hand):
    condition = HandCondition(
        required_cards=("1B", "1*"),
        min_matching_cards=3,
        min_total_stars=10,
        max_total_stars=30,
        min_card_crit=80,
        required_ready_nps=(1, 3),
    )
    assert matches_hand_condition(hand, condition, total_stars=10, ready_nps=(3, 1, 2))
    assert matches_hand_condition(hand, condition, total_stars=30, ready_nps=(1, 3))
    for stars in (None, 9, 31):
        assert not matches_hand_condition(hand, condition, total_stars=stars, ready_nps=(1, 3))
    assert not matches_hand_condition(hand, condition, total_stars=20, ready_nps=(1,))
    assert not matches_hand_condition(
        hand,
        condition.model_copy(update={"min_matching_cards": 4}),
        total_stars=20,
        ready_nps=(1, 3),
    )
    for index, change in [(0, {"stunned": True}), (1, {"crit_rate": None})]:
        changed = list(hand)
        changed[index] = changed[index].model_copy(update=change)
        assert not matches_hand_condition(changed, condition, total_stars=20, ready_nps=(1, 3))
    assert matches_hand_condition(hand, HandCondition())
    assert matches_hand_condition(hand, HandCondition(required_cards=("2Q",), min_matching_cards=0))
    assert not matches_hand_condition(hand, HandCondition(required_cards=("2Q",)))
    assert not matches_hand_condition(hand, HandCondition(required_cards=("3A",), min_card_crit=0))


@pytest.mark.parametrize("invalid", [(), (1, 2, 3, 4), (1, 2, 3, 4, 4)])
def test_hand_slot_validation(invalid):
    cards = [CommandCardSlot(slot=s) for s in invalid]
    with pytest.raises(ValueError):
        matches_hand_condition(cards, HandCondition())
    with pytest.raises(ValueError):
        select(cards)


def test_np_strategy_and_fallback(hand):
    first = CardStrategy(
        slot1=CardSlotRule(rule_type="np", np_slots=(1,)),
        slot2=face("1B", "1A"),
        slot3=face("1A", "1B"),
    )
    arts = CardStrategy(slot1=face("*A"), slot2=face("*A"), slot3=face("*A"))
    result = select(hand, first, arts, ready_nps=(1,))
    assert slots(result) == [("np", 1), ("card", 1), ("card", 2)]
    assert result.backup_cards == (5, 3, 4)
    assert slots(select(hand, first, arts, ready_nps=())) == [("card", 2), ("card", 3), ("card", 4)]
    assert select(hand, first, ready_nps=()) is None
    assert slots(select(hand, first))[0] == ("np", 1)
    assert select(hand) is None


def test_crit_rules_and_stable_priority(hand):
    strategy = CardStrategy(
        slot1=face("*", crit_threshold=80),
        slot2=face("*", crit_op=CritCompareOp.LE, crit_threshold=20),
    )
    assert slots(select(hand, strategy)) == [("card", 5), ("card", 3), ("card", 1)]
    # Pattern order precedes crit ranking; tied crit values preserve base priority.
    assert slots(select(hand, CardStrategy(slot1=face("*A", "*B", crit_threshold=80))))[0] == (
        "card",
        2,
    )
    tied = [c.model_copy(update={"crit_rate": 80}) for c in hand]
    assert slots(select(tied, CardStrategy(slot1=face("*", crit_threshold=80))))[0] == ("card", 1)
    assert select(hand, CardStrategy(slot1=face("*", crit_op="le"))) is None
    assert slots(select(hand, CardStrategy(slot1=face("3A"))))[0] == ("card", 4)
    assert select(hand, CardStrategy(slot1=face("3A", crit_op="le", crit_threshold=100))) is None
    assert select(hand, CardStrategy(slot1=face("3A", crit_threshold=1))) is None
    zero = list(hand)
    zero[3] = zero[3].model_copy(update={"crit_rate": 0})
    assert slots(select(zero, CardStrategy(slot1=face("*", crit_op="le"))))[0] == ("card", 4)


def test_uniqueness_and_any_fallback(hand):
    np_rule = CardSlotRule(rule_type="np", np_slots=(1, 1, 2, 3))
    assert slots(select(hand, CardStrategy(slot1=np_rule, slot2=np_rule, slot3=np_rule))) == [
        ("np", 1),
        ("np", 2),
        ("np", 3),
    ]
    assert (
        select(hand, CardStrategy(slot1=np_rule, slot2=np_rule, slot3=np_rule), ready_nps=(1, 2))
        is None
    )
    duplicate = CardStrategy(slot1=face("2A"), slot2=face("2A"))
    assert select(hand, duplicate) is None
    priority = CardPriorityRule.from_fga_string("WA,WQ,WB,A,Q,B,RA,RQ,RB")
    assert slots(select(hand, duplicate, CardStrategy(), priority=priority)) == [
        ("card", 2),
        ("card", 3),
        ("card", 4),
    ]
    assert slots(select(hand, CardStrategy(slot1=CardSlotRule(crit_threshold=100))))[0] == (
        "card",
        5,
    )
    assert slots(select(hand, CardStrategy(slot1=CardSlotRule(crit_op="le"))))[0] == ("card", 1)
    stunned = [c.model_copy(update={"stunned": True}) for c in hand]
    assert select(stunned, CardStrategy(slot1=face("*"))) is None


def test_extra_turn_context_and_plan_helpers():
    block = ConditionalSkillBlock(
        condition=HandCondition(required_cards=("1B",)),
        actions=(CommandSpellAction(effect="heal"),),
        stop_on_match=True,
    )
    strategy = CardStrategy(name="extra")
    extra_options = AdvancedCardOptions(use_servant_priority=True)
    normal_options = AdvancedCardOptions(rearrange_cards=True)
    wave = WavePlan(
        turns=(
            TurnPlan(conditional_blocks=(block,), card_strategies=(CardStrategy(),)),
            TurnPlan(),
        ),
        card_options=normal_options,
        extra_actions=(CommandSpellAction(effect="revive"),),
        extra_card_options=extra_options,
        extra_card_strategies=(strategy,),
    )
    plan = BattlePlan(waves=(wave,), default_card_options=AdvancedCardOptions())
    assert BattlePlan.model_validate_json(plan.model_dump_json()) == plan
    state = BattleState(plan)
    first = state.begin_turn(stage_changed=False)
    assert first.conditional_blocks == (block,) and first.card_strategies == (CardStrategy(),)
    assert not first.is_extra_turn and first.card_options == normal_options
    assert not state.begin_turn(stage_changed=False).is_extra_turn
    for _ in range(2):
        extra = state.begin_turn(stage_changed=False)
        assert extra.is_extra_turn and extra.actions == wave.extra_actions
        assert extra.card_options == extra_options and extra.card_strategies == (strategy,)
        assert extra.conditional_blocks == ()
    beyond = state.begin_turn(stage_changed=True)
    assert not beyond.is_extra_turn and beyond.actions == ()
    assert beyond.card_options == plan.default_card_options
    for w, t in [(-1, 0), (1, 0), (0, -1), (0, 2)]:
        assert plan.turn_plan_for(w, t) is None
        assert plan.is_extra_turn(w, t) is (w == 0 and t == 2)
    assert plan.card_strategies_for(-1, 0) == plan.card_strategies_for(0, -1) == ()
    assert plan.extra_actions_for(-1) == plan.extra_actions_for(1) == ()
    assert plan.card_options_for(0) == normal_options
    fallback = BattlePlan(waves=(WavePlan(card_options=normal_options),))
    assert fallback.card_options_for(0, extra_turn=True) == normal_options
    assert BattlePlan(waves=(WavePlan(),)).is_extra_turn(0, 0)


@pytest.mark.parametrize(
    "wave",
    [
        WavePlan(
            turns=(
                TurnPlan(conditional_blocks=(ConditionalSkillBlock(condition=HandCondition()),)),
            )
        ),
        WavePlan(turns=(TurnPlan(card_strategies=(CardStrategy(),)),)),
        WavePlan(extra_card_strategies=(CardStrategy(),)),
        WavePlan(extra_card_options=AdvancedCardOptions(use_servant_priority=True)),
    ],
)
def test_new_tracking_requirements(wave):
    assert BattlePlan(waves=(wave,)).needs_servant_tracking()
    assert not BattlePlan(
        waves=(WavePlan(extra_card_options=AdvancedCardOptions()),)
    ).needs_servant_tracking()


def row(**kwargs):
    return SupportRowCandidate(
        row_index=0, click_point=(510, 255), row_box=(48, 163, 1145, 185), **kwargs
    )


@pytest.mark.parametrize(
    "policy, field, bad, good",
    [
        (SupportPolicy(min_np_level=2), "np_level", [None, 1], 2),
        (SupportPolicy(min_servant_level=100), "servant_level", [None, 99], 100),
    ],
)
def test_support_level_thresholds(policy, field, bad, good):
    assert matches_support_policy(row(), SupportPolicy())
    for value in bad:
        assert not matches_support_policy(row(**{field: value}), policy)
    assert matches_support_policy(row(**{field: good}), policy)


def test_all_eight_skills():
    policy = SupportPolicy(skill_max=(True,) * 3, append_skill_max=(True,) * 5)
    candidate = row(skills_maxed=(True,) * 3, append_skills_maxed=(True,) * 5)
    assert matches_support_policy(candidate, policy)
    for field, length in [("skills_maxed", 3), ("append_skills_maxed", 5)]:
        for i in range(length):
            assert not matches_support_policy(
                candidate.model_copy(update={field: tuple(j != i for j in range(length))}), policy
            )


def test_grand_support_policy():
    policy = SupportPolicy(
        grand_servant=True,
        grand_bond_ce_effect="np_50",
        craft_essences=("normal", "reward"),
        mlb_only=True,
        require_both_normal_and_reward_ce=True,
    )
    candidate = row(
        is_grand=True,
        grand_normal_ce="normal",
        grand_reward_ce="reward",
        grand_normal_mlb=True,
        grand_reward_mlb=True,
        grand_bond_ce_effect="np_50",
    )
    assert matches_support_policy(candidate, policy)
    for field, value in [
        ("is_grand", False),
        ("grand_normal_ce", None),
        ("grand_reward_ce", "wrong"),
        ("grand_normal_mlb", False),
        ("grand_reward_mlb", False),
        ("grand_bond_ce_effect", GrandBondCeEffect.DEFAULT),
    ]:
        assert not matches_support_policy(candidate.model_copy(update={field: value}), policy)
    either = SupportPolicy(craft_essences=("normal",), mlb_only=True)
    assert matches_support_policy(candidate, either)
    assert matches_support_policy(
        candidate, SupportPolicy(craft_essences=("reward",), mlb_only=True)
    )
    legacy = row(is_grand=True, matched_ce="normal", is_mlb=True, grand_reward_ce="other")
    assert matches_support_policy(legacy, either)
    assert matches_support_policy(row(is_grand=True, matched_ce="normal", is_mlb=True), either)
    assert not matches_support_policy(row(matched_ce="normal", is_mlb=False), either)
    assert not matches_support_policy(row(), SupportPolicy(require_both_normal_and_reward_ce=True))
    assert matches_support_policy(candidate, SupportPolicy(grand_bond_ce_effect="default"))
    assert matches_support_policy(candidate, SupportPolicy(grand_servant=True))


def texture(seed):
    return np.random.default_rng(seed).integers(0, 256, (12, 20, 3), dtype=np.uint8)


def paste(frame, image, x, y):
    frame[y : y + image.shape[0], x : x + image.shape[1]] = image


@pytest.mark.parametrize("effect", list(GrandBondCeEffect))
def test_synthetic_grand_scan(effect):
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    confirm, indicator, normal, reward, mlb, np_effect, default_effect = [
        texture(i) for i in range(7)
    ]
    for y in (180, 380):
        paste(frame, confirm, 1080, y)
        paste(frame, normal, 220, y + 40)
        paste(frame, reward, 220, y + 130)
        paste(frame, mlb, 350, y + 60)
        if effect is not GrandBondCeEffect.IGNORE:
            paste(
                frame,
                np_effect if effect is GrandBondCeEffect.NP_50 else default_effect,
                220,
                y + 90,
            )
    paste(frame, indicator, 400, 200)
    paste(frame, mlb, 350, 330)
    scanner = SupportScreenScanner(
        confirm_template=TemplateWithMask(confirm),
        grand_indicator_template=TemplateWithMask(indicator),
        mlb_template=TemplateWithMask(mlb),
        grand_bond_np_template=TemplateWithMask(np_effect),
        grand_bond_default_template=TemplateWithMask(default_effect),
    )
    grand, ordinary = scanner.scan(frame, ce_templates={"normal": normal, "reward": reward}).rows
    assert (
        grand.is_grand and grand.grand_normal_ce == "normal" and grand.grand_reward_ce == "reward"
    )
    assert grand.grand_normal_mlb and grand.grand_reward_mlb
    assert grand.grand_bond_ce_effect is effect
    assert not ordinary.is_grand and ordinary.grand_normal_ce is None
    assert ordinary.grand_reward_ce is None and not ordinary.grand_normal_mlb
    assert ordinary.grand_bond_ce_effect is GrandBondCeEffect.IGNORE
    assert grand.np_level is None and grand.servant_level is None
    # A missing reward star must not inherit the normal slot's MLB result.
    frame[330:342, 350:370] = 0
    grand = scanner.scan(frame, ce_templates={"normal": normal, "reward": reward}).rows[0]
    assert grand.grand_normal_mlb and not grand.grand_reward_mlb


def test_optional_grand_templates(tmp_path):
    scanner = SupportScreenScanner.from_support_dir(tmp_path)
    assert scanner.grand_indicator_template is None and scanner.grand_bond_np_template is None
    for i, name in enumerate(("grand_indicator", "grand_bond_np", "grand_bond_default")):
        assert cv2.imwrite(str(tmp_path / f"{name}.png"), texture(i))
    scanner = SupportScreenScanner.from_support_dir(tmp_path, grand_threshold=0.9)
    assert scanner.grand_threshold == 0.9
    assert scanner.grand_indicator_template is not None
    assert scanner.grand_bond_np_template is not None
    assert scanner.grand_bond_default_template is not None
