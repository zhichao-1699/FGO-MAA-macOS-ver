"""Advanced planning contracts and interactions with legacy ranking."""

import pytest
from pydantic import ValidationError

from fgo_maa.domain import (
    AdvancedCardOptions,
    AttackAction,
    BraveChainMode,
    CardAffinity,
    CardPriorityRule,
    CardType,
    ChainType,
    CommandCardSlot,
    ShuffleMode,
    plan_command_cards,
    rank_command_cards,
    should_shuffle_cards,
)

B, A, Q = CardType.BUSTER, CardType.ARTS, CardType.QUICK


def hand(colors=(B, B, B, A, Q), owners=(1, 1, 1, 2, 3)):
    return tuple(
        CommandCardSlot(slot=i, card_type=c, servant_slot=s)
        for i, (c, s) in enumerate(zip(colors, owners, strict=True), 1)
    )


def plan(cards, nps=(), before=0, **options):
    return plan_command_cards(
        cards,
        CardPriorityRule(),
        AttackAction(nps=nps, cards_before_np=before),
        options=AdvancedCardOptions(**options),
    )


def faces(result):
    return tuple(p.slot for p in result.picks if p.kind == "card")


@pytest.mark.parametrize("nps", [(), (1,), (1, 2), (3, 1, 2), (1, 1, 2)])
@pytest.mark.parametrize("before", [0, 1, 2])
def test_legacy_defaults(nps, before):
    cards = hand()
    attack = AttackAction(nps=nps, cards_before_np=before)
    legacy = plan_command_cards(cards, CardPriorityRule(), attack)
    assert legacy == plan_command_cards(cards, CardPriorityRule(), attack, options=None)
    assert legacy == plan(cards, nps, before)
    assert rank_command_cards(cards, CardPriorityRule()) == rank_command_cards(
        cards, CardPriorityRule(), servant_priority=None
    )


def test_servant_priority_and_availability():
    cards = list(hand((B, A, B, None, Q), (1, 3, 3, 3, 2)))
    cards[0] = cards[0].model_copy(update={"affinity": CardAffinity.WEAK})
    cards[2] = cards[2].model_copy(update={"stunned": True})
    assert tuple(
        c.slot for c in rank_command_cards(cards, CardPriorityRule(), servant_priority=(3, 1, 2))
    ) == (2, 1, 5, 4, 3)
    assert faces(plan(cards, use_servant_priority=True, servant_priority=(3,))) == (2, 1, 5)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"servant_priority": (1, 1)},
        {"servant_priority": (0,)},
        {"servant_priority": (4,)},
        {"np_card_types": {4: A}},
    ],
)
def test_invalid_options(kwargs):
    with pytest.raises(ValidationError):
        AdvancedCardOptions(**kwargs)


def test_options_frozen():
    with pytest.raises(ValidationError):
        AdvancedCardOptions().rearrange_cards = True


@pytest.mark.parametrize(
    "color,chain", [(B, ChainType.BUSTER), (A, ChainType.ARTS), (Q, ChainType.QUICK)]
)
@pytest.mark.parametrize("nps", [(), (2,)])
def test_color_chains(color, chain, nps):
    cards = hand((B, color, color, color, Q))
    result = plan(
        cards, nps, use_chain_priority=True, chain_priority=(chain,), np_card_types={2: color}
    )
    assert all(cards[s - 1].card_type == color for s in faces(result))


def test_incompatible_or_unknown_np_skips_color_chain():
    cards = hand((B, A, A, A, Q))
    for colors in ({1: B}, {}):
        assert faces(
            plan(
                cards,
                (1,),
                use_chain_priority=True,
                chain_priority=(ChainType.ARTS,),
                np_card_types=colors,
            )
        ) == (1, 2)


@pytest.mark.parametrize(
    "nps,types,expected",
    [
        ((), {}, (1, 4, 5)),
        ((1,), {1: B}, (4, 5)),
        ((1, 2), {1: B, 2: B}, (1,)),
    ],
)
def test_mighty(nps, types, expected):
    assert (
        faces(
            plan(
                hand(),
                nps,
                use_chain_priority=True,
                chain_priority=(ChainType.MIGHTY,),
                np_card_types=types,
            )
        )
        == expected
    )


def test_brave_np_backup_and_partial_match():
    cards = hand((B, A, Q, B, B), (1, 1, 1, 2, 3))
    result = plan(cards, (1,), brave_chain=BraveChainMode.WITH_NP)
    assert faces(result) == (1, 2)
    assert result.backup_cards == (3, 4, 5)
    assert faces(plan(cards, (3,), brave_chain=BraveChainMode.WITH_NP)) == (5, 1)
    assert faces(plan(cards, (3,), brave_chain=BraveChainMode.ALWAYS)) == (5, 1)


def test_always_and_brave_chain_color_interaction():
    cards = hand((B, B, A, Q, A), (2, 1, 1, 1, 3))
    for chain in (False, True):
        assert faces(plan(cards, brave_chain=BraveChainMode.ALWAYS, use_chain_priority=chain)) == (
            2,
            3,
            4,
        )
    cards = hand((B, A, A, A, Q), (2, 1, 1, 1, 3))
    assert faces(plan(cards, brave_chain=BraveChainMode.ALWAYS, use_chain_priority=True)) == (
        2,
        3,
        4,
    )


def test_with_np_chain_preference_and_always_fallback():
    cards = hand((B, A, B, Q, B), (1, 1, 1, 2, 3))
    for mode, expected in [(BraveChainMode.WITH_NP, (2, 4)), (BraveChainMode.ALWAYS, (1, 3))]:
        assert (
            faces(
                plan(
                    cards,
                    (1,),
                    brave_chain=mode,
                    use_chain_priority=True,
                    chain_priority=(ChainType.MIGHTY,),
                    np_card_types={1: B},
                )
            )
            == expected
        )


@pytest.mark.parametrize("chain", [False, True])
def test_avoid_brave(chain):
    cards = hand((B, B, B, B, Q))
    assert faces(
        plan(
            cards,
            brave_chain=BraveChainMode.AVOID,
            use_chain_priority=chain,
            chain_priority=(ChainType.BUSTER,),
        )
    ) == (1, 2, 4)
    assert faces(plan(hand(owners=(1, 1, 1, 1, 1)), brave_chain=BraveChainMode.AVOID)) == (1, 2, 3)
    assert faces(plan(cards, (1,), brave_chain=BraveChainMode.AVOID)) == (1, 4)


def test_avoid_color_chains():
    result = plan(hand(), use_chain_priority=True, chain_priority=(ChainType.AVOID,))
    assert faces(result) == (1, 2, 4)


@pytest.mark.parametrize(
    "nps,before,expected",
    [
        ((), 0, (1, 3, 2)),
        ((1,), 0, (1, 2, 1)),
        ((1,), 1, (2, 1, 1)),
        ((1,), 2, (1, 2, 1)),
    ],
)
def test_rearrange(nps, before, expected):
    assert tuple(p.slot for p in plan(hand(), nps, before, rearrange_cards=True).picks) == expected


@pytest.mark.parametrize("unknown", [False, True])
@pytest.mark.parametrize("nps", [(), (1,)])
def test_rearrange_availability_guard(unknown, nps):
    cards = list(hand())
    for i in range(2 if not nps else 1, 5):
        cards[i] = cards[i].model_copy(update={"card_type": None} if unknown else {"stunned": True})
    assert plan(cards, nps, rearrange_cards=True) == plan(cards, nps)


def test_shuffle_modes():
    cards = list(hand())
    assert not should_shuffle_cards(cards, ShuffleMode.NONE)
    assert should_shuffle_cards(cards, ShuffleMode.NO_EFFECTIVE)
    cards[0] = cards[0].model_copy(update={"affinity": CardAffinity.WEAK, "stunned": True})
    assert should_shuffle_cards(cards, ShuffleMode.NO_EFFECTIVE)
    cards[0] = cards[0].model_copy(update={"stunned": False})
    assert not should_shuffle_cards(cards, ShuffleMode.NO_EFFECTIVE)
    assert not should_shuffle_cards(cards, ShuffleMode.NO_NP_MATCHING)
    assert not should_shuffle_cards(cards, ShuffleMode.NO_NP_MATCHING, AttackAction())
    cards = hand(owners=(1, 1, 1, 2, 2))
    assert should_shuffle_cards(cards, ShuffleMode.NO_NP_MATCHING, AttackAction(nps=(3,)))
    assert not should_shuffle_cards(cards, ShuffleMode.NO_NP_MATCHING, AttackAction(nps=(2,)))
    for mode in ShuffleMode:
        with pytest.raises(ValueError):
            should_shuffle_cards(cards[:4], mode)


def test_chain_avoid_fallback_and_stunned_ex_cards():
    cards = list(hand((B, B, B, A, Q)))
    # Only one servant can supply a Buster chain, so avoid EX falls back to mixed colors.
    assert faces(
        plan(
            cards,
            use_chain_priority=True,
            chain_priority=(ChainType.BUSTER,),
            brave_chain=BraveChainMode.AVOID,
        )
    ) == (1, 2, 4)
    cards[2] = cards[2].model_copy(update={"stunned": True})
    result = plan(cards, (1,), brave_chain=BraveChainMode.WITH_NP)
    assert faces(result) == (1, 2)
    assert result.backup_cards == (4, 5, 3)
    # A stunned card belonging to the NP owner cannot prevent a shuffle.
    cards = [c.model_copy(update={"stunned": c.servant_slot == 1}) for c in cards]
    assert should_shuffle_cards(cards, ShuffleMode.NO_NP_MATCHING, AttackAction(nps=(1,)))


def test_three_nps_ignore_advanced_options():
    result = plan(
        hand(),
        (3, 2, 1, 3),
        use_chain_priority=True,
        brave_chain=BraveChainMode.ALWAYS,
        rearrange_cards=True,
    )
    assert tuple((p.kind, p.slot) for p in result.picks) == (("np", 3), ("np", 2), ("np", 1))
    assert result.backup_cards == (1, 2, 3, 4, 5)
