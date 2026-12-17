"""Deterministic command card ranking and NP click ordering."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from itertools import combinations
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .plan import AttackAction, CardAffinity, CardPriorityRule, CardType


class CommandCardSlot(BaseModel):
    model_config = ConfigDict(frozen=True)

    slot: int = Field(ge=1, le=5)
    card_type: CardType | None = None
    affinity: CardAffinity = CardAffinity.NORMAL
    stunned: bool = False
    servant_slot: int | None = Field(default=None, ge=1, le=3)


class PlannedPick(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["np", "card"]
    slot: int

    @model_validator(mode="after")
    def validate_slot(self) -> Self:
        maximum = 3 if self.kind == "np" else 5
        if not 1 <= self.slot <= maximum:
            raise ValueError(f"{self.kind} slot must be between 1 and {maximum}")
        return self


class CardSelectionPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    picks: tuple[PlannedPick, ...] = Field(min_length=3, max_length=3)
    backup_cards: tuple[Annotated[int, Field(ge=1, le=5)], ...]


def rank_command_cards(
    cards: Sequence[CommandCardSlot],
    priority: CardPriorityRule,
    *,
    servant_priority: Sequence[int] | None = None,
) -> tuple[CommandCardSlot, ...]:
    if len(cards) != 5 or {card.slot for card in cards} != {1, 2, 3, 4, 5}:
        raise ValueError("cards must contain exactly slots 1 through 5")
    ranks = {(item.affinity, item.card_type): index for index, item in enumerate(priority.items)}

    def key(card: CommandCardSlot) -> tuple[int, int, int, int]:
        tier = 2 if card.stunned else (1 if card.card_type is None else 0)
        servant_rank = (
            servant_priority.index(card.servant_slot)
            if servant_priority and card.servant_slot in servant_priority
            else len(servant_priority or ())
        )
        return (
            tier,
            servant_rank,
            ranks.get((card.affinity, card.card_type), 9) if tier == 0 else 9,
            card.slot,
        )

    return tuple(sorted(cards, key=key))


def plan_command_cards(
    cards: Sequence[CommandCardSlot],
    priority: CardPriorityRule,
    attack: AttackAction | None = None,
    *,
    options: AdvancedCardOptions | None = None,
) -> CardSelectionPlan:
    ranked = rank_command_cards(
        cards,
        priority,
        servant_priority=options.servant_priority
        if options and options.use_servant_priority
        else None,
    )
    unique_nps = tuple(dict.fromkeys(attack.nps))[:3] if attack is not None else ()
    before = min(attack.cards_before_np, 3 - len(unique_nps)) if unique_nps else 0
    if options is not None:
        return _advanced_plan(ranked, unique_nps, before, options)
    ordinary = tuple(
        PlannedPick(kind="card", slot=card.slot) for card in ranked[: 3 - len(unique_nps)]
    )
    picks = (
        ordinary[:before]
        + tuple(PlannedPick(kind="np", slot=slot) for slot in unique_nps)
        + ordinary[before:]
    )
    return CardSelectionPlan(
        picks=picks, backup_cards=tuple(card.slot for card in ranked[len(ordinary) :])
    )


class BraveChainMode(StrEnum):
    NONE = "none"
    WITH_NP = "with_np"
    AVOID = "avoid"
    ALWAYS = "always"


class ChainType(StrEnum):
    MIGHTY = "mighty"
    BUSTER = "buster"
    ARTS = "arts"
    QUICK = "quick"
    AVOID = "avoid"


class ShuffleMode(StrEnum):
    NONE = "none"
    NO_EFFECTIVE = "no_effective"
    NO_NP_MATCHING = "no_np_matching"


DEFAULT_CHAIN_PRIORITY: tuple[ChainType, ...] = (
    ChainType.MIGHTY,
    ChainType.ARTS,
    ChainType.BUSTER,
    ChainType.QUICK,
)


class AdvancedCardOptions(BaseModel, frozen=True):
    use_servant_priority: bool = False
    servant_priority: tuple[int, ...] = (1, 2, 3)
    brave_chain: BraveChainMode = BraveChainMode.NONE
    use_chain_priority: bool = False
    chain_priority: tuple[ChainType, ...] = DEFAULT_CHAIN_PRIORITY
    rearrange_cards: bool = False
    np_card_types: dict[int, CardType] = Field(default_factory=dict)
    shuffle_mode: ShuffleMode = ShuffleMode.NONE

    @model_validator(mode="after")
    def validate_slots(self) -> Self:
        if len(set(self.servant_priority)) != len(self.servant_priority) or any(
            slot not in (1, 2, 3) for slot in self.servant_priority
        ):
            raise ValueError("servant priority must contain distinct slots between 1 and 3")
        if any(slot not in (1, 2, 3) for slot in self.np_card_types):
            raise ValueError("NP color keys must be between 1 and 3")
        return self


def should_shuffle_cards(
    cards: Sequence[CommandCardSlot], mode: ShuffleMode, attack: AttackAction | None = None
) -> bool:
    rank_command_cards(cards, CardPriorityRule())
    if mode is ShuffleMode.NO_EFFECTIVE:
        return not any(not c.stunned and c.affinity is CardAffinity.WEAK for c in cards)
    if mode is ShuffleMode.NO_NP_MATCHING and attack and attack.nps:
        return not any(not c.stunned and c.servant_slot in attack.nps for c in cards)
    return False


def _usability(card: CommandCardSlot) -> int:
    return 2 if card.stunned else int(card.card_type is None)


def _is_brave(faces: Sequence[CommandCardSlot], nps: tuple[int, ...]) -> bool:
    owners = [c.servant_slot for c in faces] + list(nps)
    return len(owners) == 3 and owners[0] is not None and len(set(owners)) == 1


def _frontload(
    ranked: Sequence[CommandCardSlot], chosen: Sequence[CommandCardSlot]
) -> list[CommandCardSlot]:
    slots = {c.slot for c in chosen}
    return list(chosen) + [c for c in ranked if c.slot not in slots]


def _advanced_plan(
    ranked: tuple[CommandCardSlot, ...],
    nps: tuple[int, ...],
    before: int,
    options: AdvancedCardOptions,
) -> CardSelectionPlan:
    needed = 3 - len(nps)
    playable = [c for c in ranked if not c.stunned]
    target = None
    if options.brave_chain in (BraveChainMode.WITH_NP, BraveChainMode.ALWAYS):
        if len(nps) == 1 and sum(c.servant_slot == nps[0] for c in playable) >= 2:
            target = nps[0]
        elif not nps and options.brave_chain is BraveChainMode.ALWAYS:
            target = next(
                (
                    c.servant_slot
                    for c in playable
                    if c.servant_slot is not None
                    and sum(p.servant_slot == c.servant_slot for p in playable) >= 3
                ),
                None,
            )
    diverse = len({c.servant_slot for c in playable if c.servant_slot is not None}) >= 2
    chosen = None
    if needed and options.use_chain_priority and all(s in options.np_card_types for s in nps):
        np_types = [options.np_card_types[s] for s in nps]
        candidates = list(combinations([c for c in playable if c.card_type is not None], needed))
        if target is not None:
            # Stable sorting preserves base priority within each EX preference tier.
            candidates.sort(key=lambda cs: not all(c.servant_slot == target for c in cs))
            if options.brave_chain is BraveChainMode.ALWAYS:
                candidates = [cs for cs in candidates if all(c.servant_slot == target for c in cs)]
        for chain in options.chain_priority:
            for faces in candidates:
                colors = np_types + [c.card_type for c in faces]
                matches = (
                    len(set(colors)) == 3
                    if chain is ChainType.MIGHTY
                    else len(set(colors)) == 2
                    if chain is ChainType.AVOID
                    else all(color == chain.value for color in colors)
                )
                if not matches:
                    continue
                if (
                    options.brave_chain is BraveChainMode.AVOID
                    and diverse
                    and _is_brave(faces, nps)
                ):
                    continue
                chosen = faces
                break
            if chosen is not None:
                break
    ordered = list(ranked)
    if chosen is not None:
        ordered = _frontload(ranked, chosen)
    elif needed:
        front_slot = target
        if (
            not options.use_chain_priority
            and nps
            and options.brave_chain in (BraveChainMode.WITH_NP, BraveChainMode.ALWAYS)
        ):
            front_slot = target or nps[0]
        if front_slot is not None:
            ordered = _frontload(ranked, [c for c in playable if c.servant_slot == front_slot])
        elif (
            options.brave_chain is BraveChainMode.AVOID
            and diverse
            and _is_brave(ordered[:needed], nps)
        ):
            replacement = next(
                (
                    c
                    for c in ordered[needed:]
                    if not c.stunned
                    and c.servant_slot is not None
                    and c.servant_slot != ordered[0].servant_slot
                ),
                None,
            )
            if replacement is not None:
                ordered = _frontload(ranked, ordered[: needed - 1] + [replacement])
    if len(nps) == 1 and options.brave_chain in (BraveChainMode.WITH_NP, BraveChainMode.ALWAYS):
        if all(c.servant_slot == nps[0] for c in ordered[:2]):
            backup = next(
                (c for c in ordered[2:] if not c.stunned and c.servant_slot == nps[0]), None
            )
            if backup is not None:
                ordered = _frontload(ordered, ordered[:2] + [backup])
    selected = ordered[:needed]
    if options.rearrange_cards:
        swap = (1, 2) if not nps else (0, 1) if len(nps) == 1 and before in (0, 1) else None
        if swap is not None:
            a, b = swap
            if _usability(selected[b]) <= _usability(selected[a]):
                selected[a], selected[b] = selected[b], selected[a]
    ordinary = tuple(PlannedPick(kind="card", slot=c.slot) for c in selected)
    return CardSelectionPlan(
        picks=ordinary[:before]
        + tuple(PlannedPick(kind="np", slot=s) for s in nps)
        + ordinary[before:],
        backup_cards=tuple(c.slot for c in ordered[needed:]),
    )
