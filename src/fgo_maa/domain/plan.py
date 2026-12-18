"""Framework-independent, immutable battle plan values."""

from __future__ import annotations

import re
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


class CommandSpellEffect(StrEnum):
    NP_CHARGE = "np_charge"
    HEAL = "heal"
    REVIVE = "revive"


class CommandSpellAction(_FrozenModel):
    kind: Literal["command_spell"] = "command_spell"
    effect: CommandSpellEffect = CommandSpellEffect.NP_CHARGE
    spell: int = 1
    target: SkillTarget | None = None


class OrderChangeAction(_FrozenModel):
    kind: Literal["order_change"] = "order_change"
    starting: int = Field(ge=1, le=3)
    sub: int = Field(ge=1, le=3)


class TargetEnemyAction(_FrozenModel):
    kind: Literal["target_enemy"] = "target_enemy"
    enemy: int = Field(ge=1, le=6)
    six_enemy_layout: bool = False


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


def _normalize_card_pattern(pattern: str) -> str:
    pattern = "".join(pattern.split()).upper()
    if not re.fullmatch(r"(?:[123*][BAQ*]|\*)", pattern):
        raise ValueError(f"invalid card pattern: {pattern!r}")
    return pattern


class CritCompareOp(StrEnum):
    GE = "ge"
    LE = "le"


class CardSlotRuleType(StrEnum):
    NP = "np"
    CARD = "card"
    ANY = "any"


class CardSlotRule(_FrozenModel):
    rule_type: CardSlotRuleType = CardSlotRuleType.ANY
    np_slots: tuple[Annotated[int, Field(ge=1, le=3)], ...] = ()
    card_patterns: tuple[str, ...] = ()
    crit_threshold: int = Field(default=0, ge=0, le=100)
    crit_op: CritCompareOp = CritCompareOp.GE
    command_codes: tuple[str, ...] = ()

    @field_validator("card_patterns")
    @classmethod
    def validate_patterns(cls, patterns: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_normalize_card_pattern(pattern) for pattern in patterns)


class CardStrategy(_FrozenModel):
    name: str = ""
    slot1: CardSlotRule = Field(default_factory=CardSlotRule)
    slot2: CardSlotRule = Field(default_factory=CardSlotRule)
    slot3: CardSlotRule = Field(default_factory=CardSlotRule)
    color_first: bool = True
    breakpoints: tuple[bool, bool] = (False, False)


class HandCondition(_FrozenModel):
    required_cards: tuple[str, ...] = ()
    min_matching_cards: int = Field(default=1, ge=0, le=5)
    min_total_stars: int | None = Field(default=None, ge=0, le=99)
    max_total_stars: int | None = Field(default=None, ge=0, le=99)
    min_card_crit: int | None = Field(default=None, ge=0, le=100)
    required_ready_nps: tuple[Annotated[int, Field(ge=1, le=3)], ...] = ()

    @field_validator("required_cards")
    @classmethod
    def validate_patterns(cls, patterns: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_normalize_card_pattern(pattern) for pattern in patterns)


class ConditionalSkillBlock(_FrozenModel):
    condition: HandCondition
    actions: tuple[TurnAction, ...] = ()
    stop_on_match: bool = False


class TurnPlan(_FrozenModel):
    conditional_blocks: tuple[ConditionalSkillBlock, ...] = ()
    card_strategies: tuple[CardStrategy, ...] = ()
    actions: tuple[TurnAction, ...] = ()


class WavePlan(_FrozenModel):
    extra_actions: tuple[TurnAction, ...] = ()
    extra_card_options: AdvancedCardOptions | None = None
    extra_card_strategies: tuple[CardStrategy, ...] = ()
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

    def is_extra_turn(self, wave_index: int, turn_index: int) -> bool:
        return 0 <= wave_index < len(self.waves) and turn_index >= len(self.waves[wave_index].turns)

    def turn_plan_for(self, wave_index: int, turn_index: int) -> TurnPlan | None:
        if 0 <= wave_index < len(self.waves):
            turns = self.waves[wave_index].turns
            if 0 <= turn_index < len(turns):
                return turns[turn_index]
        return None

    def extra_actions_for(self, wave_index: int) -> tuple[TurnAction, ...]:
        return self.waves[wave_index].extra_actions if 0 <= wave_index < len(self.waves) else ()

    def card_strategies_for(self, wave_index: int, turn_index: int) -> tuple[CardStrategy, ...]:
        turn = self.turn_plan_for(wave_index, turn_index)
        if turn is not None:
            return turn.card_strategies
        if self.is_extra_turn(wave_index, turn_index):
            return self.waves[wave_index].extra_card_strategies
        return ()

    def card_options_for(
        self, wave_index: int, *, extra_turn: bool = False
    ) -> AdvancedCardOptions | None:
        if 0 <= wave_index < len(self.waves):
            wave = self.waves[wave_index]
            if extra_turn and wave.extra_card_options is not None:
                return wave.extra_card_options
            return wave.card_options or self.default_card_options
        return self.default_card_options

    def needs_servant_tracking(self) -> bool:
        if any(
            wave.extra_card_strategies
            or any(turn.conditional_blocks or turn.card_strategies for turn in wave.turns)
            for wave in self.waves
        ):
            return True
        candidates = [self.default_card_options]
        for wave in self.waves:
            candidates.extend((wave.card_options, wave.extra_card_options))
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
