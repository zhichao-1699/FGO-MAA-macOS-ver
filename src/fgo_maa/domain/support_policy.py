"""Pure support selection rules and refresh bookkeeping."""

import unicodedata
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SupportSelectionMode(StrEnum):
    FIRST = "first"
    PREFERRED = "preferred"
    MANUAL = "manual"


class SupportFallbackMode(StrEnum):
    MANUAL = "manual"
    ABORT = "abort"


class SupportClass(StrEnum):
    NONE = "none"
    ALL = "all"
    SABER = "saber"
    ARCHER = "archer"
    LANCER = "lancer"
    RIDER = "rider"
    CASTER = "caster"
    ASSASSIN = "assassin"
    BERSERKER = "berserker"
    EXTRA = "extra"
    MIX = "mix"


class ScrollbarState(StrEnum):
    TOP = "top"
    MOVED = "moved"
    BOTTOM = "bottom"
    ABSENT = "absent"


class SupportActionKind(StrEnum):
    SELECT_ROW = "select_row"
    SCROLL_DOWN = "scroll_down"
    SWITCH_CLASS = "switch_class"
    REFRESH = "refresh"
    FALLBACK_FIRST = "fallback_first"
    WAIT_MANUAL = "wait_manual"
    ABORT = "abort"


class GrandBondCeEffect(StrEnum):
    IGNORE = "ignore"
    DEFAULT = "default"
    NP_50 = "np_50"


class MlbFilterMode(StrEnum):
    ANY = "any"
    MLB_ONLY = "mlb_only"
    NON_MLB_ONLY = "non_mlb_only"


class SkillDisplayMode(StrEnum):
    ACTIVE = "active"
    APPEND = "append"
    UNKNOWN = "unknown"


class SupportPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    mode: SupportSelectionMode = SupportSelectionMode.FIRST
    support_class: SupportClass = SupportClass.NONE
    also_check_all: bool = False
    servants: tuple[str, ...] = ()
    craft_essences: tuple[str, ...] = ()
    grand_normal_ces: tuple[str, ...] = ()
    grand_reward_ces: tuple[str, ...] = ()
    mlb_only: bool = False
    mlb_mode: MlbFilterMode = MlbFilterMode.ANY
    servant_names: tuple[str, ...] = ()
    np_names: tuple[str, ...] = ()
    ascension_portraits: tuple[str, ...] = ()
    min_class_score: int = Field(default=0, ge=0, le=999)
    min_grand_score: int = Field(default=0, ge=0, le=999)
    min_append_levels: tuple[int, int, int, int, int] = (0,) * 5

    friends_only: bool = False
    skill_max: tuple[bool, bool, bool] = (False, False, False)
    min_skill_levels: tuple[int, int, int] = (0, 0, 0)
    swipes_per_update: int = Field(default=25, ge=0, le=30)
    max_updates: int = Field(default=5, ge=0, le=30)
    refresh_cooldown_sec: float = Field(default=10.0, ge=0.0, le=60.0)
    fallback: SupportFallbackMode = SupportFallbackMode.MANUAL
    min_np_level: int = Field(default=1, ge=1, le=5)
    min_servant_level: int = Field(default=1, ge=1, le=120)
    append_skill_max: tuple[bool, bool, bool, bool, bool] = (False,) * 5
    grand_servant: bool = False
    grand_bond_ce_effect: GrandBondCeEffect = GrandBondCeEffect.IGNORE
    require_both_normal_and_reward_ce: bool = False

    @model_validator(mode="after")
    def synchronize_mlb(self):
        if self.mlb_only and self.mlb_mode == MlbFilterMode.NON_MLB_ONLY:
            raise ValueError("mlb_only conflicts with non_mlb_only")
        if self.mlb_only or self.mlb_mode == MlbFilterMode.MLB_ONLY:
            object.__setattr__(self, "mlb_mode", MlbFilterMode.MLB_ONLY)
            object.__setattr__(self, "mlb_only", True)
        if any(not 0 <= level <= 10 for level in self.min_skill_levels):
            raise ValueError("min_skill_levels must be in 0..10")
        if any(not 0 <= level <= 10 for level in self.min_append_levels):
            raise ValueError("min_append_levels must be in 0..10")
        return self


class SupportRowCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_index: int = Field(ge=0)
    click_point: tuple[int, int]
    row_box: tuple[int, int, int, int]
    matched_servant: str | None = None
    servant_score: float = 0.0
    servant_name: str = ""
    np_name: str = ""
    class_score: int | None = Field(default=None, ge=0, le=999)
    grand_score: int | None = Field(default=None, ge=0, le=999)
    append_levels: tuple[int, int, int, int, int] | None = None

    matched_ce: str | None = None
    ce_score: float = 0.0
    is_mlb: bool = False
    is_friend: bool = False
    skills_maxed: tuple[bool, bool, bool] = (False, False, False)
    skill_levels: tuple[int, int, int] | None = None
    np_level: int | None = Field(default=None, ge=1, le=5)
    servant_level: int | None = Field(default=None, ge=1, le=120)
    append_skills_maxed: tuple[bool, bool, bool, bool, bool] = (False,) * 5
    is_grand: bool = False
    grand_normal_ce: str | None = None
    grand_reward_ce: str | None = None
    grand_normal_mlb: bool = False
    grand_reward_mlb: bool = False
    grand_bond_ce_effect: GrandBondCeEffect = GrandBondCeEffect.IGNORE


class SupportScreenSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    rows: tuple[SupportRowCandidate, ...] = ()
    scrollbar: ScrollbarState = ScrollbarState.TOP
    no_supports_found: bool = False
    skill_display_mode: SkillDisplayMode = SkillDisplayMode.UNKNOWN


class SupportDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: SupportActionKind
    row: SupportRowCandidate | None = None
    target_class: SupportClass | None = None
    wait_seconds: float = 0.0
    reason: str = ""


def _matches_np_query(query: str, actual: str) -> bool:
    nq = "".join(c for c in unicodedata.normalize("NFKC", query).casefold() if c.isalnum())
    na = "".join(c for c in unicodedata.normalize("NFKC", actual).casefold() if c.isalnum())
    if not nq or not na:
        return False
    if nq in na:
        return True
    # Tolerate 1-char OCR confusion on longer NP names (e.g. '月所未知' vs '月所末知'),
    # while keeping distinct NPs (e.g. Melusine ST vs AoE at 5/9=0.56) strictly rejected.
    if len(nq) >= 4 and len(na) >= len(nq):
        best = max(
            sum(a == b for a, b in zip(nq, na[i : i + len(nq)], strict=True))
            for i in range(len(na) - len(nq) + 1)
        )
        return (best / len(nq)) >= 0.80
    return False


def policy_skill_requirements(policy: SupportPolicy) -> tuple[bool, bool]:
    """Return `(needs_active_skills, needs_append_skills)` for `policy`."""
    needs_active = any(policy.skill_max) or any(level > 0 for level in policy.min_skill_levels)
    needs_append = any(policy.append_skill_max) or any(
        level > 0 for level in policy.min_append_levels
    )
    return needs_active, needs_append


def matches_support_policy(row: SupportRowCandidate, policy: SupportPolicy) -> bool:
    """Return True if a scanned support row satisfies every requirement in `policy`."""

    def normalize(text: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())

    if policy.servant_names and not any(
        normalize(query) and normalize(query) in normalize(row.servant_name)
        for query in policy.servant_names
    ):
        return False
    if policy.np_names and not any(
        _matches_np_query(query, row.np_name) for query in policy.np_names
    ):
        return False
    if policy.ascension_portraits and row.matched_servant not in policy.ascension_portraits:
        return False
    if policy.min_class_score and (
        row.class_score is None or row.class_score < policy.min_class_score
    ):
        return False
    if policy.min_grand_score and (
        row.grand_score is None or row.grand_score < policy.min_grand_score
    ):
        return False
    effective_skill_levels = (
        row.skill_levels
        if row.skill_levels is not None
        else tuple(10 if maxed else 0 for maxed in row.skills_maxed)
    )
    if any(
        required > actual
        for required, actual in zip(policy.min_skill_levels, effective_skill_levels, strict=True)
    ):
        return False
    effective_append_levels = (
        row.append_levels
        if row.append_levels is not None
        else tuple(10 if maxed else 0 for maxed in row.append_skills_maxed)
    )
    if any(
        required > actual
        for required, actual in zip(policy.min_append_levels, effective_append_levels, strict=True)
    ):
        return False
    if policy.mlb_mode == MlbFilterMode.NON_MLB_ONLY:
        if row.is_grand and (policy.grand_normal_ces or policy.grand_reward_ces):
            if (
                policy.grand_normal_ces
                and row.grand_normal_ce in policy.grand_normal_ces
                and row.grand_normal_mlb
            ):
                return False
            if (
                policy.grand_reward_ces
                and row.grand_reward_ce in policy.grand_reward_ces
                and row.grand_reward_mlb
            ):
                return False
        else:
            active = [(row.matched_ce, row.is_mlb)]
            if row.is_grand:
                active.extend(
                    (
                        (row.grand_normal_ce, row.grand_normal_mlb),
                        (row.grand_reward_ce, row.grand_reward_mlb),
                    )
                )
            if any(
                mlb
                for ce, mlb in active
                if not policy.craft_essences or ce in policy.craft_essences
            ):
                return False
    if (
        (policy.friends_only and not row.is_friend)
        or (policy.servants and row.matched_servant not in policy.servants)
        or any(
            required and not (actual or (lvl >= 10))
            for required, actual, lvl in zip(
                policy.skill_max, row.skills_maxed, effective_skill_levels, strict=True
            )
        )
        or (
            policy.min_np_level > 1 and (row.np_level is None or row.np_level < policy.min_np_level)
        )
        or (
            policy.min_servant_level > 1
            and (row.servant_level is None or row.servant_level < policy.min_servant_level)
        )
        or any(
            required and not (actual or (lvl >= 10))
            for required, actual, lvl in zip(
                policy.append_skill_max,
                row.append_skills_maxed,
                effective_append_levels,
                strict=True,
            )
        )
        or (policy.grand_servant and not row.is_grand)
        or (
            policy.grand_servant
            and policy.grand_bond_ce_effect is not GrandBondCeEffect.IGNORE
            and row.grand_bond_ce_effect is not policy.grand_bond_ce_effect
        )
        or (policy.require_both_normal_and_reward_ce and not row.is_grand)
        or ((policy.grand_normal_ces or policy.grand_reward_ces) and not row.is_grand)
    ):
        return False
    if row.is_grand:
        if policy.grand_normal_ces or policy.grand_reward_ces:
            has_n = bool(policy.grand_normal_ces)
            has_r = bool(policy.grand_reward_ces)
            normal_ok = (
                row.grand_normal_ce in policy.grand_normal_ces
                and (not policy.mlb_only or row.grand_normal_mlb)
                if has_n
                else False
            )
            reward_ok = (
                row.grand_reward_ce in policy.grand_reward_ces
                and (not policy.mlb_only or row.grand_reward_mlb)
                if has_r
                else False
            )
            if has_n and has_r:
                # Dual-slot Grand support: BOTH normal and reward CEs must match their
                # respective candidate lists; never accept a single-slot hit.
                return normal_ok and reward_ok
            if has_n:
                return normal_ok
            return reward_ok
        if policy.craft_essences:
            normal_ok = row.grand_normal_ce in policy.craft_essences and (
                not policy.mlb_only or row.grand_normal_mlb
            )
            reward_ok = row.grand_reward_ce in policy.craft_essences and (
                not policy.mlb_only or row.grand_reward_mlb
            )
            if policy.require_both_normal_and_reward_ce:
                return normal_ok and reward_ok
            return (
                normal_ok
                or reward_ok
                or (row.matched_ce in policy.craft_essences and (not policy.mlb_only or row.is_mlb))
            )
        if policy.require_both_normal_and_reward_ce:
            return not policy.mlb_only or (row.grand_normal_mlb and row.grand_reward_mlb)
        return not policy.mlb_only or row.grand_normal_mlb or row.grand_reward_mlb or row.is_mlb
    return not (
        (policy.craft_essences and row.matched_ce not in policy.craft_essences)
        or (policy.mlb_only and not row.is_mlb)
    )


def support_ce_priority_rank(
    row: SupportRowCandidate, policy: SupportPolicy
) -> tuple[int, int, int]:
    """Return ordered CE preference rank (lower is better) from front-to-back candidate lists."""
    inf = 999
    if row.is_grand and (policy.grand_normal_ces or policy.grand_reward_ces):
        n_rank = (
            policy.grand_normal_ces.index(row.grand_normal_ce)
            if (
                policy.grand_normal_ces
                and row.grand_normal_ce in policy.grand_normal_ces
                and (not policy.mlb_only or row.grand_normal_mlb)
            )
            else inf
        )
        r_rank = (
            policy.grand_reward_ces.index(row.grand_reward_ce)
            if (
                policy.grand_reward_ces
                and row.grand_reward_ce in policy.grand_reward_ces
                and (not policy.mlb_only or row.grand_reward_mlb)
            )
            else inf
        )
        if policy.grand_normal_ces and policy.grand_reward_ces:
            return (n_rank + r_rank, n_rank, r_rank)
        return (0, min(n_rank, r_rank), n_rank)
    if policy.craft_essences:
        if row.is_grand:
            n_rank = (
                policy.craft_essences.index(row.grand_normal_ce)
                if row.grand_normal_ce in policy.craft_essences
                else inf
            )
            r_rank = (
                policy.craft_essences.index(row.grand_reward_ce)
                if row.grand_reward_ce in policy.craft_essences
                else inf
            )
            return (0, min(n_rank, r_rank), n_rank)
        c_rank = (
            policy.craft_essences.index(row.matched_ce)
            if row.matched_ce in policy.craft_essences
            else inf
        )
        return (0, c_rank, c_rank)
    return (0, 0, 0)


class SupportSelectionStateMachine:
    """Decisions consume swipe budgets; only confirmed refreshes consume updates."""

    def __init__(self, policy: SupportPolicy) -> None:
        self.policy = policy
        self.last_refresh_time: float | None = None
        self.reset()

    def reset(self, *, reset_cooldown: bool = False) -> None:
        self.swipes_in_current_pass = 0
        self.updates_performed = 0
        self.on_all_tab = False
        if reset_cooldown:
            self.last_refresh_time = None

    def refresh_wait_seconds(self, now: float) -> float:
        if self.last_refresh_time is None:
            return 0.0
        return max(0.0, self.policy.refresh_cooldown_sec - max(0.0, now - self.last_refresh_time))

    def record_refresh(self, now: float) -> None:
        self.last_refresh_time = now
        self.updates_performed += 1
        self.swipes_in_current_pass = 0
        self.on_all_tab = False

    def decide(self, snapshot: SupportScreenSnapshot, *, now: float) -> SupportDecision:
        if self.policy.mode == SupportSelectionMode.MANUAL:
            return SupportDecision(kind=SupportActionKind.WAIT_MANUAL, reason="manual_mode")
        if self.policy.mode == SupportSelectionMode.FIRST:
            if snapshot.rows:
                return SupportDecision(kind=SupportActionKind.SELECT_ROW, row=snapshot.rows[0])
            return SupportDecision(kind=SupportActionKind.FALLBACK_FIRST)

        no_more_friends = (
            self.policy.friends_only
            and bool(snapshot.rows)
            and not any(row.is_friend for row in snapshot.rows)
        )
        no_more_grand = (
            (self.policy.grand_servant or self.policy.min_grand_score > 0)
            and bool(snapshot.rows)
            and not any(row.is_grand for row in snapshot.rows)
        )
        if not snapshot.no_supports_found and not no_more_friends and not no_more_grand:
            matching_rows = [
                row for row in snapshot.rows if matches_support_policy(row, self.policy)
            ]
            if matching_rows:
                # Prefer earlier CE candidates in ordered priority, then friends, then score.
                best = min(
                    matching_rows,
                    key=lambda r: (
                        support_ce_priority_rank(r, self.policy),
                        not r.is_friend,
                        -r.servant_score,
                        r.row_index,
                    ),
                )
                return SupportDecision(kind=SupportActionKind.SELECT_ROW, row=best)
            if (
                snapshot.scrollbar in (ScrollbarState.TOP, ScrollbarState.MOVED)
                and self.swipes_in_current_pass < self.policy.swipes_per_update
            ):
                self.swipes_in_current_pass += 1
                return SupportDecision(kind=SupportActionKind.SCROLL_DOWN, reason="scroll_for_more")

        if (
            self.policy.also_check_all
            and not self.on_all_tab
            and self.policy.support_class not in (SupportClass.ALL, SupportClass.NONE)
        ):
            self.on_all_tab = True
            self.swipes_in_current_pass = 0
            return SupportDecision(
                kind=SupportActionKind.SWITCH_CLASS,
                target_class=SupportClass.ALL,
                reason="also_check_all",
            )
        if self.updates_performed < self.policy.max_updates:
            return SupportDecision(
                kind=SupportActionKind.REFRESH,
                wait_seconds=self.refresh_wait_seconds(now),
                reason=(
                    "early_refresh"
                    if snapshot.scrollbar in (ScrollbarState.BOTTOM, ScrollbarState.ABSENT)
                    else "refresh_list"
                ),
            )
        return SupportDecision(
            kind={
                SupportFallbackMode.MANUAL: SupportActionKind.WAIT_MANUAL,
                SupportFallbackMode.ABORT: SupportActionKind.ABORT,
            }[self.policy.fallback]
        )
