"""Offline, quota-aware AP refill decisions with an explicit quartz safety lock."""

from enum import StrEnum

from pydantic import BaseModel, Field


class AppleKind(StrEnum):
    GOLD = "gold"
    SILVER = "silver"
    BRONZE = "bronze"
    COBALT = "cobalt"
    SAINT_QUARTZ = "saint_quartz"


class RefillActionKind(StrEnum):
    SELECT_APPLE = "select_apple"
    SCROLL_DOWN = "scroll_down"
    STOP = "stop"


class RefillPolicy(BaseModel, frozen=True):
    enabled: bool = False
    preferred_apples: tuple[AppleKind, ...] = (AppleKind.GOLD,)
    allow_fallback: bool = True
    max_apples: int = Field(default=0, ge=0, le=999)
    allow_saint_quartz: bool = False
    max_scrolls: int = Field(default=2, ge=0, le=6)


class VisibleAppleOption(BaseModel, frozen=True):
    kind: AppleKind
    click_point: tuple[int, int]
    available: bool = True


class RefillScreenObservation(BaseModel, frozen=True):
    visible_options: tuple[VisibleAppleOption, ...] = ()
    scrolled_to_bottom: bool = False


class RefillDecision(BaseModel, frozen=True):
    kind: RefillActionKind
    apple: VisibleAppleOption | None = None
    reason: str = ""


class RefillStateMachine:
    def __init__(self, policy: RefillPolicy) -> None:
        self.policy = policy
        self.apples_used = 0
        self.scrolls_in_dialog = 0

    def allowed_apple_order(self) -> tuple[AppleKind, ...]:
        allowed = tuple(
            dict.fromkeys(
                kind
                for kind in self.policy.preferred_apples
                if kind != AppleKind.SAINT_QUARTZ or self.policy.allow_saint_quartz
            )
        )
        return allowed if self.policy.allow_fallback else allowed[:1]

    def reset_dialog(self) -> None:
        self.scrolls_in_dialog = 0

    def record_refill_used(self) -> None:
        self.apples_used += 1
        self.reset_dialog()

    def decide(self, obs: RefillScreenObservation) -> RefillDecision:
        if not self.policy.enabled:
            return RefillDecision(kind=RefillActionKind.STOP, reason="refill_disabled")
        if self.policy.max_apples > 0 and self.apples_used >= self.policy.max_apples:
            return RefillDecision(kind=RefillActionKind.STOP, reason="max_apples_reached")
        allowed = self.allowed_apple_order()
        if not allowed:
            return RefillDecision(kind=RefillActionKind.STOP, reason="no_allowed_apples")
        visible = {option.kind: option for option in obs.visible_options}
        for kind in allowed:
            if kind in visible:
                if visible[kind].available:
                    return RefillDecision(kind=RefillActionKind.SELECT_APPLE, apple=visible[kind])
            elif not obs.scrolled_to_bottom and self.scrolls_in_dialog < self.policy.max_scrolls:
                self.scrolls_in_dialog += 1
                return RefillDecision(
                    kind=RefillActionKind.SCROLL_DOWN, reason=f"search_{kind.value}"
                )
        return RefillDecision(kind=RefillActionKind.STOP, reason="no_available_apples")
