"""Pure task decisions; callers record only successfully executed actions."""

import re
import unicodedata
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from .base import TaskKind, TaskResult


class LotteryActionKind(StrEnum):
    SPIN = "spin"
    RESET_BOX = "reset_box"
    OPEN_GIFT_BOX = "open_gift_box"
    STOP = "stop"


class LotteryConfig(BaseModel, frozen=True):
    target_boxes: int = Field(default=10, ge=1, le=5000)
    reset_when_grand_prize_obtained: bool = False
    auto_open_gift_box: bool = True
    max_gift_box_trips: int = Field(default=20, ge=0, le=500)


class LotteryObservation(BaseModel, frozen=True):
    can_spin: bool = True
    can_reset: bool = False
    grand_prize_obtained: bool = False
    box_empty: bool = False
    gift_box_full: bool = False


class LotteryDecision(BaseModel, frozen=True):
    kind: LotteryActionKind
    reason: str = ""


class LotteryStateMachine:
    def __init__(self, config: LotteryConfig) -> None:
        self.config = config
        self.boxes_completed = 0
        self.spins_performed = 0
        self.gift_box_trips = 0

    def decide(self, obs: LotteryObservation) -> LotteryDecision:
        if self.boxes_completed >= self.config.target_boxes:
            return LotteryDecision(kind=LotteryActionKind.STOP, reason="target_boxes_reached")
        if obs.gift_box_full:
            if (
                self.config.auto_open_gift_box
                and self.gift_box_trips < self.config.max_gift_box_trips
            ):
                return LotteryDecision(kind=LotteryActionKind.OPEN_GIFT_BOX)
            return LotteryDecision(kind=LotteryActionKind.STOP, reason="gift_box_full")
        reset = obs.box_empty or (
            self.config.reset_when_grand_prize_obtained and obs.grand_prize_obtained
        )
        if reset:
            if (
                obs.box_empty or obs.can_reset
            ) and self.boxes_completed + 1 >= self.config.target_boxes:
                return LotteryDecision(kind=LotteryActionKind.STOP, reason="target_boxes_reached")
            if obs.can_reset:
                return LotteryDecision(kind=LotteryActionKind.RESET_BOX)
        if obs.can_spin:
            return LotteryDecision(kind=LotteryActionKind.SPIN)
        return LotteryDecision(
            kind=LotteryActionKind.STOP, reason="insufficient_currency_or_blocked"
        )

    def record_spin(self, count: int = 1) -> None:
        if type(count) is not int or count < 0:
            raise ValueError("spin count must be a nonnegative integer")
        self.spins_performed += count

    def record_box_reset(self) -> None:
        self.boxes_completed += 1

    def record_gift_box_trip(self) -> None:
        self.gift_box_trips += 1


class GiftItemCategory(StrEnum):
    EMBER_GOLD = "ember_gold"
    EMBER_SILVER = "ember_silver"
    APPLE = "apple"
    OTHER = "other"


class GiftBoxFilterConfig(BaseModel, frozen=True):
    max_ember_stack: int = Field(default=4, ge=0, le=100)
    claim_gold_embers: bool = True
    claim_silver_embers: bool = True
    claim_apples: bool = False
    claim_other: bool = False
    max_claims: int = Field(default=200, ge=1, le=5000)
    max_null_swipes: int = Field(default=3, ge=1, le=20)


class GiftItemObservation(BaseModel, frozen=True):
    category: GiftItemCategory
    stack_text: str = ""
    stack_count: int | None = None


def parse_gift_stack_count(ocr_text: str) -> int | None:
    text = unicodedata.normalize("NFKC", ocr_text)
    match = re.search(r"[0-9]+", text)
    if match is None:
        match = re.search(r"[xX×]\s*([OolIS]+)(?!\w)", text)
        if match is None:
            return None
        digits = match.group(1).translate(str.maketrans("OolIS", "00115"))
    else:
        digits = match.group()
    # Avoid converting an arbitrarily long OCR run into an integer.
    digits = digits.lstrip("0")
    if not digits or len(digits) > 3:
        return None
    return int(digits)


def should_claim_gift_item(item: GiftItemObservation, config: GiftBoxFilterConfig) -> bool:
    if item.category == GiftItemCategory.APPLE:
        return config.claim_apples
    if item.category == GiftItemCategory.OTHER:
        return config.claim_other
    enabled = (
        config.claim_gold_embers
        if item.category == GiftItemCategory.EMBER_GOLD
        else config.claim_silver_embers
    )
    if not enabled:
        return False
    if config.max_ember_stack == 0:
        return True
    count = item.stack_count
    if count is None:
        count = parse_gift_stack_count(item.stack_text)
    return count is not None and 1 <= count <= min(config.max_ember_stack, 999)


class GiftBoxPlanner:
    """Filter items while enforcing claim and consecutive empty-swipe budgets."""

    def __init__(self, config: GiftBoxFilterConfig) -> None:
        self.config = config
        self.claims = 0
        self.null_swipes = 0

    @property
    def done(self) -> bool:
        return (
            self.claims >= self.config.max_claims or self.null_swipes >= self.config.max_null_swipes
        )

    def should_claim(self, item: GiftItemObservation) -> bool:
        return not self.done and should_claim_gift_item(item, self.config)

    def record_claim(self) -> None:
        self.claims += 1
        self.null_swipes = 0

    def record_null_swipe(self) -> None:
        self.null_swipes += 1


class SkillCategory(StrEnum):
    NORMAL = "normal"
    APPEND = "append"


class SkillTargetSpec(BaseModel, frozen=True):
    category: SkillCategory
    slot: int
    current_level: int = Field(ge=1, le=10)
    target_level: int = Field(ge=1, le=10)

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        limit = 3 if self.category == SkillCategory.NORMAL else 5
        if not 1 <= self.slot <= limit:
            raise ValueError(f"slot must be between 1 and {limit}")
        if self.target_level < self.current_level:
            raise ValueError("target level must not be below current level")
        return self


class SkillUpgradeConfig(BaseModel, frozen=True):
    targets: tuple[SkillTargetSpec, ...] = ()


class SkillUpgradeActionKind(StrEnum):
    SWITCH_TAB = "switch_tab"
    SELECT_SKILL = "select_skill"
    CLICK_ENHANCE = "click_enhance"
    SKIP_SKILL = "skip_skill"
    DONE = "done"


class SkillUpgradeDecision(BaseModel, frozen=True):
    kind: SkillUpgradeActionKind
    category: SkillCategory | None = None
    slot: int | None = None
    reason: str = ""


class SkillUpgradeStateMachine:
    def __init__(
        self,
        targets: Sequence[SkillTargetSpec],
        *,
        active_tab: SkillCategory = SkillCategory.NORMAL,
    ) -> None:
        self.targets = tuple(targets)
        self.active_tab = active_tab
        self.selected_skill: tuple[SkillCategory, int] | None = None
        self.levels = {(t.category, t.slot): t.current_level for t in self.targets}
        self.skipped: set[tuple[SkillCategory, int]] = set()
        self.enhancements_done = 0

    def next_decision(self, *, can_enhance_current: bool = True) -> SkillUpgradeDecision:
        for target in self.targets:
            key = (target.category, target.slot)
            if key in self.skipped or self.levels[key] >= target.target_level:
                continue
            if self.active_tab != target.category:
                return SkillUpgradeDecision(
                    kind=SkillUpgradeActionKind.SWITCH_TAB, category=target.category
                )
            if self.selected_skill != key:
                kind = SkillUpgradeActionKind.SELECT_SKILL
            elif not can_enhance_current:
                return SkillUpgradeDecision(
                    kind=SkillUpgradeActionKind.SKIP_SKILL,
                    category=target.category,
                    slot=target.slot,
                    reason="insufficient_materials_or_qp",
                )
            else:
                kind = SkillUpgradeActionKind.CLICK_ENHANCE
            return SkillUpgradeDecision(kind=kind, category=target.category, slot=target.slot)
        return SkillUpgradeDecision(kind=SkillUpgradeActionKind.DONE)

    def record_tab_switched(self, category: SkillCategory) -> None:
        self.active_tab = category
        self.selected_skill = None

    def record_skill_selected(self, category: SkillCategory, slot: int) -> None:
        if (category, slot) not in self.levels:
            raise ValueError("skill is not in configured targets")
        self.selected_skill = (category, slot)

    def record_enhanced(self) -> None:
        if self.selected_skill is None:
            raise ValueError("no skill selected")
        if self.levels[self.selected_skill] >= 10:
            raise ValueError("skill already at maximum level")
        self.levels[self.selected_skill] += 1
        self.enhancements_done += 1

    def record_skipped(self, category: SkillCategory, slot: int) -> None:
        self.skipped.add((category, slot))
        if self.selected_skill == (category, slot):
            self.selected_skill = None


class QueueFailurePolicy(StrEnum):
    STOP = "stop"
    SKIP = "skip"


class DailyQueueItem(BaseModel, frozen=True):
    name: str = Field(min_length=1)
    kind: TaskKind = TaskKind.BATTLE
    plan_path: str | None = None
    fga_cmd: str | None = None
    max_runs: int = Field(default=1, ge=1, le=500)
    ap_per_run: int = Field(default=40, ge=0, le=200)
    teapot: bool = False
    enabled: bool = True
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def nonblank_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value


class DailyQueueConfig(BaseModel, frozen=True):
    name: str = "daily-queue"
    items: tuple[DailyQueueItem, ...] = ()
    ap_budget: int | None = Field(default=None, ge=0)
    on_failure: QueueFailurePolicy = QueueFailurePolicy.SKIP


class PlannedQueueStep(BaseModel, frozen=True):
    item: DailyQueueItem
    planned_runs: int
    estimated_ap: int


class DailyQueuePlanner:
    @staticmethod
    def plan_steps(config: DailyQueueConfig) -> tuple[PlannedQueueStep, ...]:
        remaining = config.ap_budget
        steps = []
        for item in config.items:
            if not item.enabled:
                continue
            runs = item.max_runs
            if remaining is not None and item.ap_per_run:
                runs = min(runs, remaining // item.ap_per_run)
            if runs == 0:
                continue
            cost = runs * item.ap_per_run
            steps.append(PlannedQueueStep(item=item, planned_runs=runs, estimated_ap=cost))
            if remaining is not None:
                remaining -= cost
        return tuple(steps)

    @staticmethod
    def should_continue_after_result(config: DailyQueueConfig, result: TaskResult) -> bool:
        return result.succeeded or config.on_failure == QueueFailurePolicy.SKIP
