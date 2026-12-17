"""Framework-independent, immutable battle plan values."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .support_policy import SupportPolicy


class PlanParseError(ValueError):
    """A battle plan could not be parsed or validated."""


class CardType(StrEnum):
    BUSTER = "buster"
    ARTS = "arts"
    QUICK = "quick"


class CardAffinity(StrEnum):
    WEAK = "weak"
    NORMAL = "normal"
    RESIST = "resist"


class SkillTarget(StrEnum):
    SERVANT_1 = "servant_1"
    SERVANT_2 = "servant_2"
    SERVANT_3 = "servant_3"
    LEFT = "left"
    RIGHT = "right"
    TRANSFORM = "transform"
    CHOICE_2_A = "choice_2_a"
    CHOICE_2_B = "choice_2_b"
    CHOICE_3_A = "choice_3_a"
    CHOICE_3_B = "choice_3_b"
    CHOICE_3_C = "choice_3_c"


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class CardPriorityItem(_FrozenModel):
    affinity: CardAffinity
    card_type: CardType


DEFAULT_CARD_PRIORITY: tuple[CardPriorityItem, ...] = tuple(
    CardPriorityItem(affinity=affinity, card_type=card_type)
    for affinity in CardAffinity
    for card_type in CardType
)


class CardPriorityRule(_FrozenModel):
    items: tuple[CardPriorityItem, ...] = DEFAULT_CARD_PRIORITY

    @field_validator("items")
    @classmethod
    def validate_items(cls, items: tuple[CardPriorityItem, ...]) -> tuple[CardPriorityItem, ...]:
        if len(items) != 9 or len({(item.affinity, item.card_type) for item in items}) != 9:
            raise ValueError("card priority must contain all 9 distinct affinity/card combinations")
        return items

    @classmethod
    def from_fga_string(cls, raw: str) -> CardPriorityRule:
        if not isinstance(raw, str):
            raise PlanParseError("card priority must be a string")
        affinities = {"W": CardAffinity.WEAK, "X": CardAffinity.NORMAL, "R": CardAffinity.RESIST}
        colors = {"B": CardType.BUSTER, "A": CardType.ARTS, "Q": CardType.QUICK}
        items: list[CardPriorityItem] = []
        for token in raw.upper().split(","):
            token = token.strip()
            if len(token) == 1:
                token = "X" + token
            if len(token) != 2 or token[0] not in affinities or token[1] not in colors:
                raise PlanParseError(f"invalid card priority token: {token!r}")
            items.append(
                CardPriorityItem(affinity=affinities[token[0]], card_type=colors[token[1]])
            )
        try:
            return cls(items=tuple(items))
        except ValidationError as exc:
            raise PlanParseError(f"invalid card priority: {exc}") from exc

    def to_fga_string(self) -> str:
        prefixes = {CardAffinity.WEAK: "W", CardAffinity.NORMAL: "", CardAffinity.RESIST: "R"}
        return ", ".join(prefixes[item.affinity] + item.card_type[0].upper() for item in self.items)


class ServantSkillAction(_FrozenModel):
    kind: Literal["servant_skill"] = "servant_skill"
    servant: int = Field(ge=1, le=3)
    skill: int = Field(ge=1, le=3)
    targets: tuple[SkillTarget, ...] = ()


class MasterSkillAction(_FrozenModel):
    kind: Literal["master_skill"] = "master_skill"
    skill: int = Field(ge=1, le=3)
    target: SkillTarget | None = None


class CommandSpellAction(_FrozenModel):
    kind: Literal["command_spell"] = "command_spell"
    spell: int = 1
    target: SkillTarget | None = None


class OrderChangeAction(_FrozenModel):
    kind: Literal["order_change"] = "order_change"
    starting: int = Field(ge=1, le=3)
    sub: int = Field(ge=1, le=3)


class TargetEnemyAction(_FrozenModel):
    kind: Literal["target_enemy"] = "target_enemy"
    enemy: int = Field(ge=1, le=3)


class AttackAction(_FrozenModel):
    kind: Literal["attack"] = "attack"
    nps: tuple[Annotated[int, Field(ge=1, le=3)], ...] = ()
    cards_before_np: int = Field(default=0, ge=0, le=2)

    def merge(self, other: AttackAction) -> AttackAction:
        return AttackAction(
            nps=self.nps + other.nps,
            cards_before_np=other.cards_before_np or self.cards_before_np,
        )


class NoOpAction(_FrozenModel):
    kind: Literal["noop"] = "noop"


TurnAction = Annotated[
    ServantSkillAction
    | MasterSkillAction
    | CommandSpellAction
    | OrderChangeAction
    | TargetEnemyAction
    | AttackAction
    | NoOpAction,
    Field(discriminator="kind"),
]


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


class AdvancedCardOptions(_FrozenModel):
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


class TurnPlan(_FrozenModel):
    actions: tuple[TurnAction, ...] = ()


class WavePlan(_FrozenModel):
    turns: tuple[TurnPlan, ...] = ()
    card_priority: CardPriorityRule | None = None
    card_options: AdvancedCardOptions | None = None


class BattlePlan(_FrozenModel):
    name: str = "unnamed"
    notes: str = ""
    party: int | None = Field(default=None, ge=1, le=15)
    waves: tuple[WavePlan, ...] = ()
    default_card_priority: CardPriorityRule = Field(default_factory=CardPriorityRule)
    default_card_options: AdvancedCardOptions | None = None
    support: SupportPolicy | None = None
    extensions: dict[str, Any] = Field(default_factory=dict)

    def actions_for(self, wave_index: int, turn_index: int) -> tuple[TurnAction, ...]:
        if 0 <= wave_index < len(self.waves):
            turns = self.waves[wave_index].turns
            if 0 <= turn_index < len(turns):
                return turns[turn_index].actions
        return ()

    def card_priority_for(self, wave_index: int) -> CardPriorityRule:
        if 0 <= wave_index < len(self.waves):
            return self.waves[wave_index].card_priority or self.default_card_priority
        return self.default_card_priority

    def card_options_for(self, wave_index: int) -> AdvancedCardOptions | None:
        if 0 <= wave_index < len(self.waves):
            return self.waves[wave_index].card_options or self.default_card_options
        return self.default_card_options

    def needs_servant_tracking(self) -> bool:
        candidates = [self.default_card_options, *(wave.card_options for wave in self.waves)]
        for opt in candidates:
            if opt is None:
                continue
            if (
                opt.use_servant_priority
                or opt.brave_chain is not BraveChainMode.NONE
                or opt.use_chain_priority
                or opt.shuffle_mode is ShuffleMode.NO_NP_MATCHING
            ):
                return True
        return False
