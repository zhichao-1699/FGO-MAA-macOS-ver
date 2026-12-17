"""Offline card planning and battle progression contracts."""

import pytest
from pydantic import ValidationError

from fgo_maa.domain import (
    AttackAction,
    BattlePlan,
    BattleState,
    CardAffinity,
    CardPriorityRule,
    CardSelectionPlan,
    CardType,
    CommandCardSlot,
    PlannedPick,
    TurnPlan,
    WavePlan,
    plan_command_cards,
    rank_command_cards,
)


@pytest.fixture
def cards():
    return (
        CommandCardSlot(slot=5, card_type=CardType.BUSTER),
        CommandCardSlot(slot=2, card_type=CardType.ARTS),
        CommandCardSlot(slot=3, card_type=CardType.QUICK, affinity=CardAffinity.WEAK),
        CommandCardSlot(slot=4, card_type=CardType.BUSTER, affinity=CardAffinity.RESIST),
        CommandCardSlot(slot=1, card_type=CardType.BUSTER),
    )


def test_priority_and_ties(cards):
    assert [c.slot for c in rank_command_cards(cards, CardPriorityRule())] == [3, 1, 5, 2, 4]
    arts_first = CardPriorityRule.from_fga_string("WA,A,RA,WB,B,RB,WQ,Q,RQ")
    assert [c.slot for c in rank_command_cards(cards, arts_first)] == [2, 1, 5, 4, 3]


def test_availability_tiers():
    cards = (
        CommandCardSlot(
            slot=1, card_type=CardType.BUSTER, affinity=CardAffinity.WEAK, stunned=True
        ),
        CommandCardSlot(slot=2),
        CommandCardSlot(slot=3, card_type=CardType.QUICK, affinity=CardAffinity.RESIST),
        CommandCardSlot(slot=4, stunned=True),
        CommandCardSlot(slot=5),
    )
    assert [c.slot for c in rank_command_cards(cards, CardPriorityRule())] == [3, 2, 5, 1, 4]


@pytest.mark.parametrize(
    "nps,before,expected",
    [
        ((), 0, (("card", 3), ("card", 1), ("card", 5))),
        ((), 2, (("card", 3), ("card", 1), ("card", 5))),
        ((2,), 0, (("np", 2), ("card", 3), ("card", 1))),
        ((2,), 1, (("card", 3), ("np", 2), ("card", 1))),
        ((2,), 2, (("card", 3), ("card", 1), ("np", 2))),
        ((2, 1), 0, (("np", 2), ("np", 1), ("card", 3))),
        ((2, 1), 1, (("card", 3), ("np", 2), ("np", 1))),
        ((2, 1), 2, (("card", 3), ("np", 2), ("np", 1))),
        ((3, 1, 2), 2, (("np", 3), ("np", 1), ("np", 2))),
        ((2, 2, 1, 2), 2, (("card", 3), ("np", 2), ("np", 1))),
        ((3, 3, 1, 2, 1), 0, (("np", 3), ("np", 1), ("np", 2))),
    ],
)
def test_np_order_and_backups(cards, nps, before, expected):
    result = plan_command_cards(
        cards, CardPriorityRule(), AttackAction(nps=nps, cards_before_np=before)
    )
    assert tuple((pick.kind, pick.slot) for pick in result.picks) == expected
    selected = {slot for kind, slot in expected if kind == "card"}
    assert result.backup_cards == tuple(slot for slot in (3, 1, 5, 2, 4) if slot not in selected)
    assert len(result.backup_cards) == 2 + len(set(nps))


def test_no_attack(cards):
    result = plan_command_cards(cards, CardPriorityRule())
    assert tuple(p.slot for p in result.picks) == (3, 1, 5)
    assert result.backup_cards == (2, 4)


@pytest.mark.parametrize("slots", [(1, 2, 3, 4), (1, 2, 3, 4, 4), (1, 2, 3, 4, 5, 5), ()])
def test_invalid_hand(slots):
    cards = [CommandCardSlot(slot=slot) for slot in slots]
    with pytest.raises(ValueError):
        rank_command_cards(cards, CardPriorityRule())
    with pytest.raises(ValueError):
        plan_command_cards(cards, CardPriorityRule())


@pytest.mark.parametrize("kind,slot", [("np", 0), ("np", 4), ("card", 0), ("card", 6)])
def test_invalid_pick(kind, slot):
    with pytest.raises(ValidationError):
        PlannedPick(kind=kind, slot=slot)


@pytest.mark.parametrize("slot,servant", [(0, None), (6, None), (1, 0), (1, 4)])
def test_invalid_card(slot, servant):
    with pytest.raises(ValidationError):
        CommandCardSlot(slot=slot, servant_slot=servant)


def test_selection_validation_and_frozen_models(cards):
    pick = PlannedPick(kind="np", slot=3)
    for count in (0, 2, 4):
        with pytest.raises(ValidationError):
            CardSelectionPlan(picks=(pick,) * count, backup_cards=())
    with pytest.raises(ValidationError):
        CardSelectionPlan(picks=(pick,) * 3, backup_cards=(6,))
    result = plan_command_cards(cards, CardPriorityRule())
    for model, field, value in (
        (pick, "slot", 1),
        (cards[0], "stunned", True),
        (result, "backup_cards", ()),
    ):
        with pytest.raises(ValidationError):
            setattr(model, field, value)


@pytest.mark.parametrize("first_changed", [False, True])
def test_battle_progression(first_changed):
    priority = CardPriorityRule.from_fga_string("WA,A,RA,WB,B,RB,WQ,Q,RQ")
    action = AttackAction(nps=(1,))
    plan = BattlePlan(
        waves=(
            WavePlan(turns=(TurnPlan(actions=(action,)), TurnPlan()), card_priority=priority),
            WavePlan(turns=(TurnPlan(actions=(AttackAction(nps=(2,)),)),)),
        )
    )
    state = BattleState(plan)
    assert state.plan is plan
    assert (state.wave_index, state.turn_in_wave, state.total_turn) == (-1, -1, 0)
    assert state.skill_confirmation is None
    first = state.begin_turn(stage_changed=first_changed)
    assert (first.wave_index, first.turn_in_wave, first.total_turn) == (0, 0, 1)
    assert first.actions == (action,)
    assert first.card_priority == priority
    with pytest.raises(ValidationError):
        first.total_turn = 99
    for turn in (1, 2):
        context = state.begin_turn(stage_changed=False)
        assert (context.wave_index, context.turn_in_wave, context.total_turn) == (0, turn, turn + 1)
        assert context.actions == ()
        assert context.card_priority == priority
    second = state.begin_turn(stage_changed=True)
    assert (second.wave_index, second.turn_in_wave, second.total_turn) == (1, 0, 4)
    assert second.actions == (AttackAction(nps=(2,)),)
    assert second.card_priority == plan.default_card_priority
    beyond = state.begin_turn(stage_changed=True)
    assert (beyond.wave_index, beyond.turn_in_wave, beyond.total_turn) == (2, 0, 5)
    assert beyond.actions == ()
    assert beyond.card_priority == plan.default_card_priority
    assert first.total_turn == 1


@pytest.mark.parametrize("confirmation", [None, False, True])
def test_reset(confirmation):
    state = BattleState(BattlePlan())
    assert state.begin_turn(stage_changed=False).actions == ()
    state.skill_confirmation = confirmation
    state.reset()
    assert (state.wave_index, state.turn_in_wave, state.total_turn) == (-1, -1, 0)
    assert state.skill_confirmation is confirmation
    assert state.begin_turn(stage_changed=False).total_turn == 1
    state.reset(reset_skill_confirmation=True)
    assert (state.wave_index, state.turn_in_wave, state.total_turn) == (-1, -1, 0)
    assert state.skill_confirmation is None
