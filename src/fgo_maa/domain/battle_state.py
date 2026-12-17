"""Per-battle turn counters and immutable plan context."""

from pydantic import BaseModel, ConfigDict

from .plan import AdvancedCardOptions, BattlePlan, CardPriorityRule, TurnAction


class TurnContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    wave_index: int
    turn_in_wave: int
    total_turn: int
    actions: tuple[TurnAction, ...]
    card_priority: CardPriorityRule
    card_options: AdvancedCardOptions | None = None


class BattleState:
    def __init__(self, plan: BattlePlan) -> None:
        self.plan = plan
        self.skill_confirmation: bool | None = None
        self.reset()

    def begin_turn(self, *, stage_changed: bool) -> TurnContext:
        if self.wave_index < 0 or stage_changed:
            self.wave_index += 1
            self.turn_in_wave = 0
        else:
            self.turn_in_wave += 1
        self.total_turn += 1
        return TurnContext(
            wave_index=self.wave_index,
            turn_in_wave=self.turn_in_wave,
            total_turn=self.total_turn,
            actions=self.plan.actions_for(self.wave_index, self.turn_in_wave),
            card_priority=self.plan.card_priority_for(self.wave_index),
            card_options=self.plan.card_options_for(self.wave_index),
        )

    def reset(self, *, reset_skill_confirmation: bool = False) -> None:
        self.wave_index = -1
        self.turn_in_wave = -1
        self.total_turn = 0
        if reset_skill_confirmation:
            self.skill_confirmation = None
