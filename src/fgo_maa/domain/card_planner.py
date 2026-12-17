"""Deterministic command card ranking and NP click ordering."""

from collections.abc import Sequence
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
    cards: Sequence[CommandCardSlot], priority: CardPriorityRule
) -> tuple[CommandCardSlot, ...]:
    if len(cards) != 5 or {card.slot for card in cards} != {1, 2, 3, 4, 5}:
        raise ValueError("cards must contain exactly slots 1 through 5")
    ranks = {(item.affinity, item.card_type): index for index, item in enumerate(priority.items)}

    def key(card: CommandCardSlot) -> tuple[int, int, int]:
        tier = 2 if card.stunned else (1 if card.card_type is None else 0)
        return tier, ranks[(card.affinity, card.card_type)] if tier == 0 else 9, card.slot

    return tuple(sorted(cards, key=key))


def plan_command_cards(
    cards: Sequence[CommandCardSlot],
    priority: CardPriorityRule,
    attack: AttackAction | None = None,
) -> CardSelectionPlan:
    ranked = rank_command_cards(cards, priority)
    unique_nps = tuple(dict.fromkeys(attack.nps))[:3] if attack is not None else ()
    before = min(attack.cards_before_np, 3 - len(unique_nps)) if unique_nps else 0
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
