"""Exact offline bond team optimizer with verified FGO 2-step bond formula & auto Support CEs.

Verified in-game FGO Bond Point formula per own servant i:
  - If servant i is bond-capped (bond 15, bond_capped flag, or capped bond level):
      bond_gain = 0
      (Note: bond 15 own servants still grant +25% party bonus via '梦火的引导'!)
  - Otherwise:
      Step 1 (8th Anniversary position multiplier — independent floor):
        pos_pct    = (+20% if servant i is in frontline slots 1-3)
                   + (+4%  if support is in frontline slots 1-3)
        stage_base = floor(base_bond * (1 + pos_pct / 100))

      Step 2 (All upFriendship passive buffs — summed together):
        bonus_pct  = sum of applicable Bond CE % (own + support normal/reward CEs)
                   + (+25% * count of own bond-15 servants in party)
                   + (+20% if Part-2 main quest Mash switch is on and Mash 800100 is in party)
        bond_gain  = floor(stage_base * (1 + bonus_pct / 100)) + flat_bonus
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from enum import StrEnum
from itertools import combinations, product
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fgo_maa.domain.game_data import expand_grand_class_group
from fgo_maa.domain.roster import (
    BOND_CE_CATALOG_ORDER,
    DEFAULT_BOND_CE_CATALOG,
    BondCeDefinition,
    OwnedBondCe,
    OwnedServantRecord,
    bond_ce_priority_key,
)

MASH_SN = "800100"
MASH_PALADIN_COST = 16


class BondBattleMode(StrEnum):
    NORMAL = "normal"
    GRAND_SINGLE = "grand_single"
    GRAND_PILLAR = "grand_pillar"


class BondOptimizerRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    battle_mode: BondBattleMode = BondBattleMode.NORMAL
    max_cost: int = Field(default=117, ge=0, le=200)
    quest_base_bond: int = Field(default=4748, ge=1, le=50000)
    allowed_classes: tuple[str, ...] = ()
    required_servant_sns: tuple[str, ...] = ()
    # Optional explicit 6-slot placement {party_slot (1..6): sn} for locked servants.
    slot_assignments: dict[Annotated[int, Field(ge=1, le=6)], str] = Field(default_factory=dict)
    # Which party slot (1..6) is occupied by the Friend Support (Cost 0).
    support_slot: int = Field(default=6, ge=1, le=6)
    # Manual Combat CE cost lock (e.g. Black Grail cost 12) for a servant SN.
    locked_ce_costs: dict[str, Annotated[int, Field(ge=0, le=20)]] = Field(default_factory=dict)
    # Optional display name for locked Combat CE.
    locked_ce_names: dict[str, str] = Field(default_factory=dict)
    # Manual specific Bond CE lock {sn: ce_id} on Normal CE slot (consumes 1 normal slot + cost).
    locked_ce_ids: dict[str, str] = Field(default_factory=dict)
    # Manual specific Bond CE lock {sn: ce_id} on Grand 0-Cost Reward CE slot.
    locked_reward_ce_ids: dict[str, str] = Field(default_factory=dict)
    excluded_servant_sns: tuple[str, ...] = ()
    # Candidate exclusion by exact bond levels (e.g. (9, 10, 11, 12, 13, 14, 15)).
    excluded_bond_levels: tuple[int, ...] = ()
    # Exclude non-15 servants whose roster `bond_capped` is True (reached current Dreamfire cap).
    exclude_capped_servants: bool = False
    # Legacy ceiling filter (default 15 = no ceiling; prefer excluded_bond_levels).
    max_bond_level: int = Field(default=15, ge=0, le=15)
    # Bond levels / specific SNs treated as already maxed (bond gain = 0). Bond 15 is always capped.
    capped_bond_levels: tuple[int, ...] = ()
    capped_servant_sns: tuple[str, ...] = ()
    # Preview override: treat these <15 bond SNs as uncapped even if roster bond_capped=True.
    uncapped_servant_sns: tuple[str, ...] = ()
    only_owned: bool = True
    # Support CE 1 (Normal / Standard Bond CE): auto-optimize OR explicit ID OR legacy raw stats.
    support_ce_auto: bool = False
    support_ce_id: str = ""
    support_bond_bonus_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    support_bond_bonus_flat: int = Field(default=0, ge=0, le=500)
    support_required_traits: tuple[str, ...] = ()
    # Support CE 2 (Grand Battle Reward Bond CE): auto-optimize OR explicit ID OR legacy raw stats.
    support_second_ce_auto: bool = False
    support_second_ce_id: str = ""
    support_second_ce_bonus_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    support_second_ce_bonus_flat: int = Field(default=0, ge=0, le=500)
    support_second_ce_required_traits: tuple[str, ...] = ()
    grand_servant_sns: tuple[str, ...] = ()
    # Real FGO party bond rules
    enable_frontline_bonus: bool = True
    enable_bond15_bonus: bool = True
    part2_main_quest_mash: bool = False
    mash_paladin_cost: bool = True
    prefer_lower_bond: bool = True
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("required_servant_sns")
    @classmethod
    def required_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        value = tuple(dict.fromkeys(value))
        if len(value) > 5:
            raise ValueError("at most five required servants are allowed")
        return value


class EquivalentServantOption(BaseModel, frozen=True):
    sn: str
    name: str
    servant_class: str
    rarity: int
    servant_cost: int = 0
    bond_level: int = 0
    is_grand: bool = False
    recommended_form: str = ""


class EquivalentCeOption(BaseModel, frozen=True):
    ce_id: str
    name: str
    cost: int = 0
    atk_max: int = 0


class EquivalentCeSwap(BaseModel, frozen=True):
    target_ce_ids: tuple[str, ...]
    target_ce_names: tuple[str, ...]
    alternative_ces: tuple[EquivalentCeOption, ...]


class EquivalentSupportPair(BaseModel, frozen=True):
    support_ce_id: str = ""
    support_ce_name: str = ""
    support_second_ce_id: str = ""
    support_second_ce_name: str = ""


class FrontBackSwapGroup(BaseModel, frozen=True):
    """Frontline and backline servants whose slots can be swapped with identical total bond."""

    front_slots: tuple[int, ...]
    front_names: tuple[str, ...]
    back_slots: tuple[int, ...]
    back_names: tuple[str, ...]


class BondTeamSlotResult(BaseModel, frozen=True):
    slot: int = Field(ge=1, le=5)
    party_slot: int = Field(default=1, ge=1, le=6)
    is_frontline: bool = False
    sn: str
    name: str
    servant_class: str
    rarity: int
    servant_cost: int
    bond_level: int
    is_capped: bool = False
    is_locked: bool
    is_grand: bool
    locked_ce_cost: int = 0
    locked_ce_id: str = ""
    locked_ce_name: str = ""
    assigned_ce_ids: tuple[str, ...] = ()
    assigned_ce_names: tuple[str, ...] = ()
    reward_ce_id: str = ""
    reward_ce_name: str = ""
    ce_cost: int = 0
    # Step-2 additive upFriendship % (own/support CEs + Bond15 +25% + Part-2 Mash +20%)
    ce_bonus_percent: float = 0.0
    # Step-1 independent position multiplier % (frontline +20% + support frontline +4%)
    party_bonus_percent: float = 0.0
    bonus_percent: float = 0.0
    bonus_flat: int = 0
    bond_gain: int = 0
    matched_traits: tuple[str, ...] = ()
    recommended_form: str = ""
    equivalent_servants: tuple[EquivalentServantOption, ...] = ()


class BondTeamRecommendation(BaseModel, frozen=True):
    rank: int
    battle_mode: BondBattleMode
    support_slot: int = 6
    support_ce_id: str = ""
    support_ce_name: str = ""
    support_second_ce_id: str = ""
    support_second_ce_name: str = ""
    total_cost: int
    max_cost: int
    total_bond_gain: int
    avg_bonus_percent: float
    total_bonus_flat: int
    slots: tuple[BondTeamSlotResult, ...]
    notes: tuple[str, ...] = ()
    equivalent_support_pairs: tuple[EquivalentSupportPair, ...] = ()
    equivalent_ce_swaps: tuple[EquivalentCeSwap, ...] = ()
    equivalent_front_back_swaps: tuple[FrontBackSwapGroup, ...] = ()
    merged_variant_count: int = 1


# A physical CE copy: definition and its actual MLB/support-dependent bonuses.
type _Ce = tuple[BondCeDefinition, float, int]


def _stage_base(base: int, pos_pct: float) -> int:
    return math.floor(base * (1.0 + pos_pct / 100.0) + 1e-9)


def _floor_bond(base: int, up_pct: float, pos_pct: float, flat: int) -> int:
    stage = _stage_base(base, pos_pct)
    return math.floor(stage * (1.0 + up_pct / 100.0) + 1e-9) + flat


def _is_servant_capped(s: OwnedServantRecord, request: BondOptimizerRequest) -> bool:
    if s.bond_level >= 15:
        return True
    if s.sn in request.uncapped_servant_sns:
        return False
    return (
        s.bond_capped
        or s.sn in request.capped_servant_sns
        or s.bond_level in request.capped_bond_levels
    )


def _effective_servant_cost(s: OwnedServantRecord, request: BondOptimizerRequest) -> int:
    if s.sn == MASH_SN and request.part2_main_quest_mash and request.mash_paladin_cost:
        return MASH_PALADIN_COST
    return s.cost


def _support_ce_stats(ce: BondCeDefinition) -> tuple[float, int]:
    """Return Friend Support MLB (percent, flat) for a Bond CE (Teatime gives +15% on Support)."""
    if ce.id == "teatime":
        return 15.0, 0
    return ce.bonus_percent, ce.bonus_flat


def _legacy_support_ce(
    ce_id: str, pct: float, flat: int, required_traits: Sequence[str]
) -> _Ce | None:
    if pct <= 0 and flat <= 0:
        return None
    name = "助战羁绊礼装"
    if not required_traits:
        if pct == 15.0 and flat == 0:
            name = "迦勒底午茶时光"
        elif pct == 10.0 and flat == 0:
            name = "迦勒底午餐时光"
        elif pct == 0.0 and flat == 50:
            name = "英灵肖像"
    ce = BondCeDefinition(
        id=ce_id,
        name=name,
        cost=0,
        bonus_percent=pct,
        bonus_flat=flat,
        required_traits=tuple(required_traits),
    )
    return (ce, pct, flat)


def _resolve_slot_layout(
    team: Sequence[OwnedServantRecord],
    up_pcts: Sequence[float],
    capped: Sequence[bool],
    fixed_party_slot: Sequence[int | None],
    support_slot: int,
    *,
    optimize_frontline: bool = True,
) -> list[int]:
    """Assign actual 1..6 party slots (excluding support_slot) maximizing frontline value."""
    used = {support_slot} | {p for p in fixed_party_slot if p is not None}
    open_front = [p for p in (1, 2, 3) if p not in used]
    open_back = [p for p in (4, 5, 6) if p not in used]
    open_indices = [i for i, p in enumerate(fixed_party_slot) if p is None]
    if optimize_frontline:
        open_indices.sort(key=lambda i: (capped[i], -up_pcts[i], i))
    result = [p if p is not None else 0 for p in fixed_party_slot]
    open_slots = open_front + open_back
    for idx, party_slot in zip(open_indices, open_slots, strict=False):
        result[idx] = party_slot
    return result


def _pick_support_ces_for_stages(
    team: Sequence[OwnedServantRecord],
    stage_bases: Sequence[int],
    alive_indices: Sequence[int],
    support_catalog: Sequence[_Ce],
    *,
    slot1_auto: bool,
    slot1_fixed: _Ce | None,
    has_slot2: bool,
    slot2_auto: bool,
    slot2_fixed: _Ce | None,
) -> tuple[_Ce | None, _Ce | None]:
    """Pick exact optimal Friend Support CE(s) for a fixed frontline stage-base vector."""
    if not slot1_auto and not (has_slot2 and slot2_auto):
        return slot1_fixed, (slot2_fixed if has_slot2 else None)

    def _gain(item: _Ce) -> float:
        ce, pct, flat = item
        return sum(
            stage_bases[i] * (pct / 100.0) + flat
            for i in alive_indices
            if ce.applies_to(team[i], is_bearer=True)
        )

    ranked = sorted(
        ((_gain(item), item) for item in support_catalog),
        key=lambda x: (
            -round(x[0], 6),
            bond_ce_priority_key(x[1][0], x[1][1]),
        ),
    )

    chosen1 = slot1_fixed
    chosen2 = slot2_fixed if has_slot2 else None

    if slot1_auto and has_slot2 and slot2_auto:
        picks = [item for g, item in ranked if g > 0][:2]
        chosen1 = picks[0] if len(picks) >= 1 else None
        chosen2 = picks[1] if len(picks) >= 2 else None
    elif slot1_auto:
        blocked = chosen2[0].id if chosen2 is not None else ""
        chosen1 = next((item for g, item in ranked if g > 0 and item[0].id != blocked), None)
    elif has_slot2 and slot2_auto:
        blocked = chosen1[0].id if chosen1 is not None else ""
        chosen2 = next((item for g, item in ranked if g > 0 and item[0].id != blocked), None)

    return chosen1, chosen2


def _assign_ces_fast_dp(
    team: Sequence[OwnedServantRecord],
    pool: Sequence[_Ce],
    normal_caps: list[int],
    free_caps: list[int],
    budget: int,
    request: BondOptimizerRequest,
    fixed_party_slot: Sequence[int | None],
    locked_ce_pct: list[float],
    locked_flat: list[int],
    capped: Sequence[bool],
    shared_up_pct: float,
    support_catalog: Sequence[_Ce],
    *,
    slot1_auto: bool,
    slot1_fixed: _Ce | None,
    has_slot2: bool,
    slot2_auto: bool,
    slot2_fixed: _Ce | None,
) -> tuple[
    int,
    int,
    tuple[tuple[int, int, bool], ...],
    list[float],
    list[int],
    list[int],
    _Ce | None,
    _Ce | None,
]:
    """Exact O(frontlines * items * states) DP solver for non-self-only Bond CE pools.

    For each valid frontline assignment (at most C(5,2)=10), every CE's gain is strictly linear
    and additive over alive servants, so greedy top-1/top-2 Support CEs and 0/1 Knapsack DP over
    own CEs with (free_slots, paid_slots, cost <= budget) are 100% mathematically optimal!
    """
    size = len(team)
    base = request.quest_base_bond
    alive = [not c for c in capped]
    alive_indices = [i for i in range(size) if alive[i]]

    sup_front_pct = 4.0 if (request.enable_frontline_bonus and request.support_slot <= 3) else 0.0
    front_pct = 20.0 if request.enable_frontline_bonus else 0.0
    f_stage = _stage_base(base, front_pct + sup_front_pct)
    b_stage = _stage_base(base, sup_front_pct)

    used_fixed = {request.support_slot} | {p for p in fixed_party_slot if p is not None}
    open_front_slots = [p for p in (1, 2, 3) if p not in used_fixed]
    open_back_slots = [p for p in (4, 5, 6) if p not in used_fixed]
    fixed_front_idx = [i for i, p in enumerate(fixed_party_slot) if p is not None and p <= 3]
    open_indices = [i for i, p in enumerate(fixed_party_slot) if p is None]
    alive_open = [i for i in open_indices if alive[i]]

    if not request.enable_frontline_bonus or not open_front_slots or not alive_open:
        front_combos: list[tuple[int, ...]] = [()]
    else:
        k_front = min(len(open_front_slots), len(alive_open))
        raw_combos = list(combinations(alive_open, k_front))
        # Deduplicate symmetric frontline subsets (servants with identical CE applicability & base).
        seen_f_sigs: set[tuple] = set()
        front_combos = []
        pool_sig = [
            tuple(
                idx
                for idx, (ce, _, _) in enumerate(pool)
                if ce.applies_to(team[i], is_bearer=True)
            )
            for i in range(size)
        ]
        sup_sig = [
            tuple(
                idx
                for idx, (ce, _, _) in enumerate(support_catalog)
                if ce.applies_to(team[i], is_bearer=True)
            )
            if (slot1_auto or slot2_auto)
            else (
                slot1_fixed is not None and slot1_fixed[0].applies_to(team[i], is_bearer=True),
                slot2_fixed is not None and slot2_fixed[0].applies_to(team[i], is_bearer=True),
            )
            for i in range(size)
        ]
        for f_open in raw_combos:
            sig = tuple(
                sorted(
                    (pool_sig[i], sup_sig[i], locked_ce_pct[i], locked_flat[i])
                    for i in f_open
                )
            )
            if sig not in seen_f_sigs:
                seen_f_sigs.add(sig)
                front_combos.append(f_open)

    total_free = sum(free_caps)
    total_paid = sum(normal_caps)

    # Precompute which team indices each own pool CE applies to (independent of frontline)
    pool_targets: list[tuple[int, ...]] = [
        tuple(i for i in alive_indices if ce.applies_to(team[i], is_bearer=True))
        for ce, _, _ in pool
    ]

    best_result = None
    for f_open in front_combos:
        f_set = set(fixed_front_idx) | set(f_open)
        stage_bases = [
            0 if not alive[i] else (f_stage if i in f_set else b_stage) for i in range(size)
        ]

        sup1, sup2 = _pick_support_ces_for_stages(
            team,
            stage_bases,
            alive_indices,
            support_catalog,
            slot1_auto=slot1_auto,
            slot1_fixed=slot1_fixed,
            has_slot2=has_slot2,
            slot2_auto=slot2_auto,
            slot2_fixed=slot2_fixed,
        )

        # Build exact 0/1 Knapsack items for own CEs with positive gain,
        # pre-ordered by canonical priority (20% high-ATK -> 10% -> 5% Holmes -> low-cost)
        items: list[tuple[int, float, int, int, int]] = []
        for idx, (ce, percent, fixed) in enumerate(pool):
            targets = pool_targets[idx]
            if not targets:
                continue
            if not total_free and ce.cost > budget:
                continue
            gain_f = sum(stage_bases[i] * (percent / 100.0) + fixed for i in targets)
            if gain_f > 0:
                cat_ord = BOND_CE_CATALOG_ORDER.get(ce.id, 999)
                items.append((idx, gain_f, ce.cost, ce.atk_max, cat_ord))

        # Exact DP state: (free_used, paid_used, cost_used) -> (gain, atk_sum, -ord_sum, chosen)
        type _DpVal = tuple[float, int, int, tuple[tuple[int, bool], ...]]
        dp: dict[tuple[int, int, int], _DpVal] = {(0, 0, 0): (0.0, 0, 0, ())}

        def _dp_better(a: _DpVal, b: _DpVal) -> bool:
            if a[0] > b[0] + 1e-6:
                return True
            if abs(a[0] - b[0]) <= 1e-6:
                if a[1] != b[1]:
                    return a[1] > b[1]
                return a[2] > b[2]
            return False

        for idx, g_val, c_cost, c_atk, c_ord in items:
            nxt = dict(dp)
            for (uf, up, uc), (vg, vatk, vord, chosen) in dp.items():
                if uf < total_free:
                    key = (uf + 1, up, uc)
                    cand_v: _DpVal = (
                        vg + g_val,
                        vatk + c_atk,
                        vord - c_ord,
                        chosen + ((idx, True),),
                    )
                    prev = nxt.get(key)
                    if prev is None or _dp_better(cand_v, prev):
                        nxt[key] = cand_v
                if up < total_paid and uc + c_cost <= budget:
                    key = (uf, up + 1, uc + c_cost)
                    cand_v = (vg + g_val, vatk + c_atk, vord - c_ord, chosen + ((idx, False),))
                    prev = nxt.get(key)
                    if prev is None or _dp_better(cand_v, prev):
                        nxt[key] = cand_v
            # Prune cost-dominated states within each (uf, up) bucket
            by_u: dict[tuple[int, int], list[tuple[int, _DpVal]]] = defaultdict(list)
            for (uf, up, uc), val in nxt.items():
                by_u[(uf, up)].append((uc, val))
            pruned: dict[tuple[int, int, int], _DpVal] = {}
            for (uf, up), entries in by_u.items():
                entries.sort(key=lambda x: x[0])
                best_val: _DpVal | None = None
                for uc, val in entries:
                    if best_val is None or _dp_better(val, best_val):
                        pruned[(uf, up, uc)] = val
                        best_val = val
            dp = pruned

        best_state = max(
            dp.items(),
            key=lambda kv: (round(kv[1][0], 6), -kv[0][2], kv[1][1], kv[1][2]),
        )
        ce_cost = best_state[0][2]
        chosen_own = best_state[1][3]
        chosen_atk_sum = best_state[1][1]
        chosen_ord_sum = best_state[1][2]

        # Reconstruct exact per-servant up_pct, flat, and exact floored total
        up_pcts = [locked_ce_pct[i] + shared_up_pct for i in range(size)]
        flats = list(locked_flat)
        for sup in (sup1, sup2):
            if sup is None:
                continue
            s_ce, s_pct, s_flat = sup
            for i in range(size):
                if s_ce.applies_to(team[i], is_bearer=True):
                    up_pcts[i] += s_pct
                    flats[i] += s_flat
        for pool_idx, _is_free in chosen_own:
            c_def, c_pct, c_flat = pool[pool_idx]
            for i in range(size):
                if c_def.applies_to(team[i], is_bearer=True):
                    up_pcts[i] += c_pct
                    flats[i] += c_flat

        exact_total = 0
        for i in alive_indices:
            exact_total += math.floor(stage_bases[i] * (1.0 + up_pcts[i] / 100.0) + 1e-9) + flats[i]

        # Build concrete party_slots matching f_set
        party_slots = [p if p is not None else 0 for p in fixed_party_slot]
        rem_open = [i for i in open_indices if i not in f_set]
        # Place f_open into open_front_slots, and remaining open into remaining front/back slots
        front_fill = list(f_open)
        back_fill = rem_open
        if len(front_fill) < len(open_front_slots):
            extra_needed = len(open_front_slots) - len(front_fill)
            front_fill.extend(back_fill[:extra_needed])
            back_fill = back_fill[extra_needed:]
        for idx, p_slot in zip(front_fill, open_front_slots, strict=False):
            party_slots[idx] = p_slot
        for idx, p_slot in zip(back_fill, open_back_slots, strict=False):
            party_slots[idx] = p_slot

        cand_key = (exact_total, -ce_cost, chosen_atk_sum, chosen_ord_sum)
        if best_result is None or cand_key > best_result[0]:
            # Canonical left-to-right placement across party slots (1 -> 6):
            # Highest bonus% & highest ATK CEs (e.g. 20% 异星之神/秘密任务) go to earliest slots,
            # followed by 10% 午餐, 5% 芙尔摩斯, and low-cost Portrait at the tail.
            reward_indices = sorted(
                (pool_idx for pool_idx, is_free in chosen_own if is_free),
                key=lambda j: bond_ce_priority_key(pool[j][0], pool[j][1]),
            )
            paid_indices = sorted(
                (pool_idx for pool_idx, is_free in chosen_own if not is_free),
                key=lambda j: bond_ce_priority_key(pool[j][0], pool[j][1]),
            )
            ordered_bearers = sorted(range(size), key=lambda i: party_slots[i])
            rem_free = list(free_caps)
            rem_paid = list(normal_caps)
            assignment: list[tuple[int, int, bool]] = []
            for pool_idx in reward_indices:
                bearer = next(i for i in ordered_bearers if rem_free[i] > 0)
                rem_free[bearer] -= 1
                assignment.append((pool_idx, bearer, True))
            for pool_idx in paid_indices:
                bearer = next(i for i in ordered_bearers if rem_paid[i] > 0)
                rem_paid[bearer] -= 1
                assignment.append((pool_idx, bearer, False))
            best_result = (
                cand_key,
                (
                    exact_total,
                    ce_cost,
                    tuple(assignment),
                    up_pcts,
                    flats,
                    party_slots,
                    sup1,
                    sup2,
                ),
            )

    assert best_result is not None
    return best_result[1]


def _assign_ces_general_bnb(
    team: Sequence[OwnedServantRecord],
    pool: Sequence[_Ce],
    normal_caps: list[int],
    free_caps: list[int],
    budget: int,
    request: BondOptimizerRequest,
    fixed_party_slot: Sequence[int | None],
    locked_ce_pct: list[float],
    locked_flat: list[int],
    capped: Sequence[bool],
    shared_up_pct: float,
    support_catalog: Sequence[_Ce],
    *,
    slot1_auto: bool,
    slot1_fixed: _Ce | None,
    has_slot2: bool,
    slot2_auto: bool,
    slot2_fixed: _Ce | None,
) -> tuple[
    int,
    int,
    tuple[tuple[int, int, bool], ...],
    list[float],
    list[int],
    list[int],
    _Ce | None,
    _Ce | None,
]:
    """Exact branch-and-bound fallback supporting `self_only=True` custom Bond CEs."""
    size = len(team)
    base = request.quest_base_bond
    alive = [not c for c in capped]
    alive_indices = [i for i in range(size) if alive[i]]
    sup_front_pct = 4.0 if (request.enable_frontline_bonus and request.support_slot <= 3) else 0.0
    front_pct = 20.0 if request.enable_frontline_bonus else 0.0
    f_stage = _stage_base(base, front_pct + sup_front_pct)
    b_stage = _stage_base(base, sup_front_pct)

    # Pick support CEs using approximate frontline (exact when fixed or no self_only interaction)
    used_fixed = {request.support_slot} | {p for p in fixed_party_slot if p is not None}
    open_front_count = sum(1 for p in (1, 2, 3) if p not in used_fixed)
    approx_stages = [
        0
        if not alive[i]
        else (
            f_stage
            if (
                (fixed_party_slot[i] is not None and fixed_party_slot[i] <= 3)
                or (fixed_party_slot[i] is None and open_front_count > 0)
            )
            else b_stage
        )
        for i in range(size)
    ]
    sup1, sup2 = _pick_support_ces_for_stages(
        team,
        approx_stages,
        alive_indices,
        support_catalog,
        slot1_auto=slot1_auto,
        slot1_fixed=slot1_fixed,
        has_slot2=has_slot2,
        slot2_auto=slot2_auto,
        slot2_fixed=slot2_fixed,
    )

    pct = [locked_ce_pct[i] + shared_up_pct for i in range(size)]
    flat = list(locked_flat)
    for sup in (sup1, sup2):
        if sup is None:
            continue
        s_ce, s_pct, s_flat = sup
        for i in range(size):
            if s_ce.applies_to(team[i], is_bearer=True):
                pct[i] += s_pct
                flat[i] += s_flat

    has_free_slots = any(free_caps)
    has_fixed_slots = any(p is not None for p in fixed_party_slot)

    def build_layout() -> list[int]:
        return _resolve_slot_layout(
            team,
            pct,
            capped,
            fixed_party_slot,
            request.support_slot,
            optimize_frontline=request.enable_frontline_bonus,
        )

    def fast_score() -> tuple[int, float]:
        if not front_pct:
            total_i = 0
            total_f = 0.0
            for i in alive_indices:
                v = b_stage * (1.0 + pct[i] / 100.0)
                total_i += int(v + 1e-9) + flat[i]
                total_f += v + flat[i]
            return total_i, total_f
        if not has_fixed_slots:
            alive_pcts = sorted((pct[i] for i in alive_indices), reverse=True)
            total_i = 0
            total_f = 0.0
            for rank_i, up_p in enumerate(alive_pcts):
                st = f_stage if rank_i < open_front_count else b_stage
                v = st * (1.0 + up_p / 100.0)
                total_i += int(v + 1e-9)
                total_f += v
            for i in alive_indices:
                total_i += flat[i]
                total_f += flat[i]
            return total_i, total_f
        layout = build_layout()
        total_i = 0
        total_f = 0.0
        for i in alive_indices:
            st = f_stage if layout[i] <= 3 else b_stage
            v = st * (1.0 + pct[i] / 100.0)
            total_i += int(v + 1e-9) + flat[i]
            total_f += v + flat[i]
        return total_i, total_f

    options = []
    for index, (ce, percent, fixed) in enumerate(pool):
        if not has_free_slots and ce.cost > budget:
            continue
        targets = tuple(i for i, s in enumerate(team) if ce.applies_to(s, is_bearer=True))
        if not targets:
            continue
        if ce.self_only:
            gain = max(
                (approx_stages[i] * (percent / 100.0) + fixed for i in targets if alive[i]),
                default=0.0,
            )
        else:
            gain = sum(approx_stages[i] * (percent / 100.0) + fixed for i in targets if alive[i])
        if gain > 0:
            options.append((index, targets, gain))

    if has_free_slots:
        options.sort(key=lambda x: (-pool[x[0]][0].cost, not pool[x[0]][0].self_only, -x[2], x[0]))
    else:
        options.sort(key=lambda x: (not pool[x[0]][0].self_only, -x[2], pool[x[0]][0].cost, x[0]))

    init_score, _ = fast_score()
    best = (init_score, 0, (), pct.copy(), flat.copy(), build_layout(), sup1, sup2)
    chosen: list[tuple[int, int, bool]] = []
    suffix = [sorted(options[i:], key=lambda x: -x[2]) for i in range(len(options) + 1)]
    suffix_ratio = [
        sorted(
            options[i:],
            key=lambda x: -(x[2] / pool[x[0]][0].cost) if pool[x[0]][0].cost else float("-inf"),
        )
        for i in range(len(options) + 1)
    ]

    def search(pos: int, cost: int, free_rem: int, paid_rem: int) -> None:
        nonlocal best
        current, unrounded = fast_score()
        if current > best[0] or (current == best[0] and cost < best[1]):
            best = (
                current,
                cost,
                tuple(chosen),
                pct.copy(),
                flat.copy(),
                build_layout(),
                sup1,
                sup2,
            )
        total_rem = free_rem + paid_rem
        if pos == len(options) or not total_rem:
            return
        ranked = suffix[pos]
        bound = sum(x[2] for x in ranked[:total_rem])
        # Provably valid relaxation: any assignment of <= free_rem items to 0-cost slots
        # saves at most the sum of the `free_rem` highest costs among remaining candidates.
        top_free_cost = (
            sum(sorted((pool[x[0]][0].cost for x in ranked), reverse=True)[:free_rem])
            if free_rem > 0
            else 0
        )
        money = float((budget - cost) + top_free_cost)
        fractional = 0.0
        for index, _, gain in suffix_ratio[pos]:
            price = pool[index][0].cost
            if not price:
                fractional += gain
            elif money > 0:
                fraction = min(1.0, money / price)
                fractional += fraction * gain
                money -= fraction * price
        upper = int(unrounded + min(bound, fractional) + size + 1e-8)
        if upper < best[0] or (upper == best[0] and cost >= best[1]):
            return

        index, targets, _ = options[pos]
        ce, percent, fixed = pool[index]
        placements: list[tuple[int, bool]] = []
        if ce.self_only:
            seen: set[tuple] = set()
            for bearer in targets:
                use_free = free_caps[bearer] > 0
                if not use_free and (normal_caps[bearer] <= 0 or cost + ce.cost > budget):
                    continue
                sig = (
                    use_free,
                    normal_caps[bearer],
                    free_caps[bearer],
                    pct[bearer],
                    flat[bearer],
                    alive[bearer],
                    fixed_party_slot[bearer],
                    team[bearer].traits,
                    team[bearer].servant_class,
                )
                if sig in seen:
                    continue
                seen.add(sig)
                placements.append((bearer, use_free))
        else:
            free_bearer = next((i for i, n in enumerate(free_caps) if n > 0), -1)
            if free_bearer >= 0:
                placements.append((free_bearer, True))
            elif cost + ce.cost <= budget:
                paid_bearer = next((i for i, n in enumerate(normal_caps) if n > 0), -1)
                if paid_bearer >= 0:
                    placements.append((paid_bearer, False))

        for bearer, use_free in placements:
            effect = (bearer,) if ce.self_only else targets
            if use_free:
                free_caps[bearer] -= 1
            else:
                normal_caps[bearer] -= 1
            chosen.append((index, bearer, use_free))
            previous = [(pct[i], flat[i]) for i in effect]
            for i in effect:
                pct[i] += percent
                flat[i] += fixed
            search(
                pos + 1,
                cost if use_free else cost + ce.cost,
                free_rem - (1 if use_free else 0),
                paid_rem - (0 if use_free else 1),
            )
            for i, (old_pct, old_flat) in zip(effect, previous, strict=True):
                pct[i], flat[i] = old_pct, old_flat
            chosen.pop()
            if use_free:
                free_caps[bearer] += 1
            else:
                normal_caps[bearer] += 1

        end = pos + 1
        cur_sig = (ce.id, percent, fixed)
        while end < len(options):
            nxt_ce, nxt_pct, nxt_flat = pool[options[end][0]]
            if (nxt_ce.id, nxt_pct, nxt_flat) != cur_sig:
                break
            end += 1
        search(end, cost, free_rem, paid_rem)

    search(0, 0, sum(free_caps), sum(normal_caps))
    return best


def optimize_bond_teams(
    servants: Sequence[OwnedServantRecord],
    owned_ces: Sequence[OwnedBondCe],
    request: BondOptimizerRequest,
    *,
    ce_catalog: Sequence[BondCeDefinition] = DEFAULT_BOND_CE_CATALOG,
) -> list[BondTeamRecommendation]:
    catalog = {ce.id: ce for ce in ce_catalog}
    owned_ce_map = {item.ce_id: item for item in owned_ces}

    # Resolve manually locked Bond CEs (normal slot & Grand 0-cost reward slot)
    locked_bond_ces: dict[str, _Ce] = {}
    locked_reward_ces: dict[str, _Ce] = {}
    consumed_counts: dict[str, int] = defaultdict(int)

    def _claim_locked_ce(sn: str, ce_id: str, target_map: dict[str, _Ce]) -> None:
        if not ce_id:
            return
        if ce_id not in catalog:
            raise ValueError(f"Unknown bond CE id: {ce_id}")
        ce_def = catalog[ce_id]
        owned_item = owned_ce_map.get(ce_id)
        available = owned_item.count if (owned_item and owned_item.owned) else 0
        if consumed_counts[ce_id] + 1 > available:
            raise ValueError(f"Locked bond CE '{ce_def.name}' exceeds owned count ({available})")
        is_mlb = owned_item.mlb if owned_item else False
        target_map[sn] = (
            ce_def,
            ce_def.effective_percent(is_mlb),
            ce_def.effective_flat(is_mlb),
        )
        consumed_counts[ce_id] += 1

    for sn, ce_id in request.locked_ce_ids.items():
        _claim_locked_ce(sn, ce_id, locked_bond_ces)
    if request.battle_mode != BondBattleMode.NORMAL:
        for sn, ce_id in request.locked_reward_ce_ids.items():
            _claim_locked_ce(sn, ce_id, locked_reward_ces)

    pool: list[_Ce] = []
    for item in owned_ces:
        if item.owned and item.ce_id in catalog:
            remaining_count = max(0, item.count - consumed_counts.get(item.ce_id, 0))
            if remaining_count <= 0:
                continue
            ce = catalog[item.ce_id]
            pool.extend(
                [(ce, ce.effective_percent(item.mlb), ce.effective_flat(item.mlb))]
                * remaining_count
            )
    pool.sort(key=lambda item: bond_ce_priority_key(item[0], item[1]))

    # Resolve Support CE catalog & manual/auto configuration
    support_catalog: list[_Ce] = [
        (ce, *_support_ce_stats(ce)) for ce in ce_catalog if not ce.self_only
    ]
    has_slot2 = request.battle_mode != BondBattleMode.NORMAL
    slot1_auto = request.support_ce_auto
    slot2_auto = has_slot2 and request.support_second_ce_auto

    slot1_fixed: _Ce | None = None
    if not slot1_auto:
        if request.support_ce_id and request.support_ce_id in catalog:
            c1 = catalog[request.support_ce_id]
            slot1_fixed = (c1, *_support_ce_stats(c1))
        else:
            slot1_fixed = _legacy_support_ce(
                "__support_1__",
                request.support_bond_bonus_pct,
                request.support_bond_bonus_flat,
                request.support_required_traits,
            )

    slot2_fixed: _Ce | None = None
    if has_slot2 and not slot2_auto:
        if request.support_second_ce_id and request.support_second_ce_id in catalog:
            c2 = catalog[request.support_second_ce_id]
            slot2_fixed = (c2, *_support_ce_stats(c2))
        else:
            slot2_fixed = _legacy_support_ce(
                "__support_2__",
                request.support_second_ce_bonus_pct,
                request.support_second_ce_bonus_flat,
                request.support_second_ce_required_traits,
            )

    # Normalize explicit slot_assignments (ignore any assigned to support_slot)
    slot_for_sn: dict[str, int] = {}
    for p_slot, sn in sorted(request.slot_assignments.items()):
        if not sn or p_slot == request.support_slot:
            continue
        if sn not in slot_for_sn:
            slot_for_sn[sn] = p_slot

    required = tuple(
        dict.fromkeys(
            (
                *slot_for_sn.keys(),
                *request.required_servant_sns,
                *request.locked_ce_costs.keys(),
                *locked_bond_ces.keys(),
                *locked_reward_ces.keys(),
            )
        )
    )
    if len(required) > 5:
        raise ValueError("at most five locked servants are allowed")
    records = {s.sn: s for s in servants}

    expanded_allowed: set[str] = set()
    for raw_cls in request.allowed_classes:
        for exp in expand_grand_class_group(raw_cls):
            expanded_allowed.add(exp.casefold())
    allowed_classes_lower = expanded_allowed

    def eligible_common(s: OwnedServantRecord) -> bool:
        return (
            (s.owned or not request.only_owned)
            and s.sn not in request.excluded_servant_sns
            and (not allowed_classes_lower or s.servant_class.casefold() in allowed_classes_lower)
        )

    def eligible_candidate(s: OwnedServantRecord) -> bool:
        if not eligible_common(s):
            return False
        if s.bond_level > request.max_bond_level:
            return False
        if s.bond_level in request.excluded_bond_levels:
            return False
        if request.exclude_capped_servants and s.bond_capped and s.bond_level < 15:
            return False
        return True

    if any(sn not in records or not eligible_common(records[sn]) for sn in required):
        return []
    locked = [records[sn] for sn in required]

    def grand(s: OwnedServantRecord) -> bool:
        return request.battle_mode != BondBattleMode.NORMAL and (
            s.is_grand or s.sn in request.grand_servant_sns
        )

    single = request.battle_mode == BondBattleMode.GRAND_SINGLE
    locked_grands = sum(grand(s) for s in locked)

    def locked_ce_cost_for(sn: str) -> int:
        if sn in locked_bond_ces:
            return locked_bond_ces[sn][0].cost
        return request.locked_ce_costs.get(sn, 0)

    def has_locked_ce(sn: str) -> bool:
        return sn in locked_bond_ces or sn in request.locked_ce_costs

    locked_cost = sum(
        _effective_servant_cost(s, request) + locked_ce_cost_for(s.sn) for s in locked
    )
    if locked_cost > request.max_cost or (single and locked_grands > 1):
        return []

    candidates = [s for s in records.values() if s.sn not in required and eligible_candidate(s)]
    needed = min(5 - len(locked), len(candidates))
    if not locked and not needed:
        return []

    for sn in locked_reward_ces:
        if sn in records and not grand(records[sn]):
            raise ValueError(
                f"Locked Grand reward CE requires servant {records[sn].name} to be marked as Grand"
            )

    # Identify all conditional CEs across own pool, locked CEs, and active support CEs
    active_support_ces: list[_Ce] = []
    if slot1_auto or slot2_auto:
        active_support_ces.extend(support_catalog)
    else:
        if slot1_fixed is not None:
            active_support_ces.append(slot1_fixed)
        if slot2_fixed is not None:
            active_support_ces.append(slot2_fixed)

    all_active_ces = (
        *pool,
        *locked_bond_ces.values(),
        *locked_reward_ces.values(),
        *active_support_ces,
    )
    cond_ce_by_id: dict[str, BondCeDefinition] = {}
    relevant_traits: set[str] = set()
    for ce, _, _ in all_active_ces:
        if ce.required_traits or ce.required_all_traits or ce.required_classes:
            cond_ce_by_id.setdefault(ce.id, ce)
            relevant_traits.update(ce.required_traits)
            relevant_traits.update(ce.required_all_traits)
    cond_ces = tuple(cond_ce_by_id.values())

    # Expand servants with ascension/costume-specific Bond CE traits into mutually-exclusive forms
    form_label_map: dict[tuple[str, tuple[str, ...]], str] = {}
    common_traits_by_sn: dict[str, set[str]] = {}

    def _expand_servant_forms(s: OwnedServantRecord) -> list[OwnedServantRecord]:
        if not s.trait_variants:
            return [s]
        seen_rel: dict[tuple[str, ...], tuple[str, tuple[str, ...]]] = {}
        all_variant_sets: list[set[str]] = []
        for var in s.trait_variants:
            v_traits = tuple(sorted(set(var.traits)))
            all_variant_sets.append(set(v_traits))
            rel_sig = tuple(sorted(relevant_traits.intersection(v_traits)))
            if rel_sig not in seen_rel:
                seen_rel[rel_sig] = (var.form_label, v_traits)
        if len(seen_rel) <= 1:
            return [s]
        common_traits_by_sn[s.sn] = set.intersection(*all_variant_sets)
        expanded: list[OwnedServantRecord] = []
        for form_lbl, v_traits in seen_rel.values():
            form_label_map[(s.sn, v_traits)] = form_lbl
            expanded.append(s.model_copy(update={"traits": v_traits}))
        return expanded

    locked_form_options = [_expand_servant_forms(s) for s in locked]
    locked_combos: list[list[OwnedServantRecord]] = (
        [list(combo) for combo in product(*locked_form_options)] if locked_form_options else [[]]
    )

    def _ce_mask(s: OwnedServantRecord) -> int:
        if _is_servant_capped(s, request):
            return 0
        mask = 0
        for bit, ce in enumerate(cond_ces):
            if ce.applies_to(s, is_bearer=True):
                mask |= 1 << bit
        return mask

    # Group candidates by exact compressed CE-match bitmask (collapsing capped servants!)
    grouped: list[list[OwnedServantRecord]] = []
    group_masks: list[int] = []
    if needed > 0:
        expanded_candidates: list[OwnedServantRecord] = []
        for s in candidates:
            expanded_candidates.extend(_expand_servant_forms(s))
        groups: dict[tuple, list[OwnedServantRecord]] = defaultdict(list)
        for s in expanded_candidates:
            mask = _ce_mask(s)
            key = (
                _effective_servant_cost(s, request),
                grand(s),
                mask,
                _is_servant_capped(s, request),
                s.bond_level == 15 if request.enable_bond15_bonus else False,
                s.sn == MASH_SN if request.part2_main_quest_mash else False,
            )
            groups[key].append(s)
        max_group_members = needed + request.top_k - 1
        raw_grouped: list[tuple[int, list[OwnedServantRecord]]] = []
        for key, group in groups.items():
            group.sort(
                key=lambda s: (s.bond_level if request.prefer_lower_bond else 0, -s.rarity, s.sn)
            )
            trimmed = group[:max_group_members]
            if trimmed:
                raw_grouped.append((key[2], trimmed))
        raw_grouped.sort(
            key=lambda item: (_effective_servant_cost(item[1][0], request), item[1][0].sn)
        )
        grouped = [item[1] for item in raw_grouped]
        group_masks = [item[0] for item in raw_grouped]

    has_self_only = any(ce.self_only for ce, _, _ in pool)
    sup_front_pct = 4.0 if (request.enable_frontline_bonus and request.support_slot <= 3) else 0.0
    frontline_pct = 20.0 if request.enable_frontline_bonus else 0.0

    def _shared_up_pct(team: Sequence[OwnedServantRecord]) -> float:
        p = 0.0
        if request.enable_bond15_bonus:
            p += 25.0 * sum(1 for s in team if s.bond_level == 15)
        if request.part2_main_quest_mash and any(s.sn == MASH_SN for s in team):
            p += 20.0
        return p

    def _locked_ce_base(team: Sequence[OwnedServantRecord]) -> tuple[list[float], list[int]]:
        pcts = [0.0] * len(team)
        flats = [0] * len(team)
        for bearer_idx, bearer in enumerate(team):
            for lock_map in (locked_bond_ces, locked_reward_ces):
                if bearer.sn in lock_map:
                    ce_def, ce_pct, ce_flat = lock_map[bearer.sn]
                    for i, s in enumerate(team):
                        if ce_def.applies_to(s, is_bearer=(i == bearer_idx)):
                            pcts[i] += ce_pct
                            flats[i] += ce_flat
        return pcts, flats

    winners: list[
        tuple[tuple, tuple[OwnedServantRecord, ...], tuple, int, float, tuple, tuple, int]
    ] = []

    f_stage_ub = _stage_base(request.quest_base_bond, frontline_pct + sup_front_pct)
    b_stage_ub = _stage_base(request.quest_base_bond, sup_front_pct)
    max_front_ub = 3 - (1 if request.support_slot <= 3 else 0)

    def _optimistic_upper_bound(
        team: Sequence[OwnedServantRecord],
        budget: int,
        free_slots: int,
        paid_slots: int,
        locked_pcts: Sequence[float],
        locked_flats: Sequence[int],
        capped: Sequence[bool],
        shared_up: float,
    ) -> int:
        alive_idx = [i for i in range(len(team)) if not capped[i]]
        if not alive_idx:
            return 0
        # Top max_front_ub alive servants get f_stage_ub; others get b_stage_ub
        sorted_locked = sorted((locked_pcts[i] for i in alive_idx), reverse=True)
        cur_sum = sum(
            (f_stage_ub if r < max_front_ub else b_stage_ub)
            * (1.0 + (p + shared_up) / 100.0)
            for r, p in enumerate(sorted_locked)
        ) + sum(locked_flats[i] for i in alive_idx)

        def _ce_ub(ce_item: _Ce) -> float:
            ce, pct, flat = ce_item
            matched = sum(1 for i in alive_idx if ce.applies_to(team[i], is_bearer=True))
            if not matched:
                return 0.0
            if ce.self_only:
                return (f_stage_ub if max_front_ub > 0 else b_stage_ub) * (pct / 100.0) + flat
            f_cnt = min(matched, max_front_ub)
            b_cnt = matched - f_cnt
            return (f_cnt * f_stage_ub + b_cnt * b_stage_ub) * (pct / 100.0) + flat * matched

        sup_ub = 0.0
        if slot1_auto or slot2_auto:
            sup_gains = sorted((_ce_ub(it) for it in support_catalog), reverse=True)
            need_sup = (1 if slot1_auto else 0) + (1 if slot2_auto else 0)
            sup_ub += sum(sup_gains[:need_sup])
        if not slot1_auto and slot1_fixed is not None:
            sup_ub += _ce_ub(slot1_fixed)
        if has_slot2 and not slot2_auto and slot2_fixed is not None:
            sup_ub += _ce_ub(slot2_fixed)

        own_gains = []
        for item in pool:
            if not free_slots and item[0].cost > budget:
                continue
            g = _ce_ub(item)
            if g > 0:
                own_gains.append((g, item[0].cost))
        own_gains.sort(key=lambda x: -x[0])
        slot_bound = sum(g for g, _ in own_gains[: free_slots + paid_slots])
        # Provably valid relaxation: placing <= free_slots items in 0-cost Grand reward slots
        # saves at most the sum of the `free_slots` largest CE costs in the candidate pool.
        top_free_cost = (
            sum(sorted((price for _, price in own_gains), reverse=True)[:free_slots])
            if free_slots > 0
            else 0
        )
        rem_budget = float(budget + top_free_cost)
        cost_bound = 0.0
        for g, price in sorted(
            own_gains,
            key=lambda x: x[0] / x[1] if x[1] else float("inf"),
            reverse=True,
        ):
            if not price:
                cost_bound += g
            elif rem_budget > 0:
                frac = min(1.0, rem_budget / price)
                cost_bound += g * frac
                rem_budget -= price * frac
        return int(cur_sum + sup_ub + min(slot_bound, cost_bound) + len(team) + 1e-8)

    def score_concrete_team(
        team: list[OwnedServantRecord],
        cost: int,
        group_choices: list[tuple[list[OwnedServantRecord], int]] | None = None,
        active_locked: list[OwnedServantRecord] | None = None,
    ) -> None:
        normal_caps = [int(not has_locked_ce(s.sn)) for s in team]
        free_caps = [int(grand(s) and s.sn not in locked_reward_ces) for s in team]
        capped = [_is_servant_capped(s, request) for s in team]
        shared_up = _shared_up_pct(team)
        locked_pcts, locked_flats = _locked_ce_base(team)
        if len(winners) == request.top_k:
            upper = _optimistic_upper_bound(
                team,
                request.max_cost - cost,
                sum(free_caps),
                sum(normal_caps),
                locked_pcts,
                locked_flats,
                capped,
                shared_up,
            )
            if upper < -winners[-1][0][0]:
                return
        fixed_slots = [slot_for_sn.get(s.sn) for s in team]

        if has_self_only:
            solution = _assign_ces_general_bnb(
                team,
                pool,
                normal_caps,
                free_caps,
                request.max_cost - cost,
                request,
                fixed_slots,
                locked_pcts,
                locked_flats,
                capped,
                shared_up,
                support_catalog,
                slot1_auto=slot1_auto,
                slot1_fixed=slot1_fixed,
                has_slot2=has_slot2,
                slot2_auto=slot2_auto,
                slot2_fixed=slot2_fixed,
            )
        else:
            solution = _assign_ces_fast_dp(
                team,
                pool,
                normal_caps,
                free_caps,
                request.max_cost - cost,
                request,
                fixed_slots,
                locked_pcts,
                locked_flats,
                capped,
                shared_up,
                support_catalog,
                slot1_auto=slot1_auto,
                slot1_fixed=slot1_fixed,
                has_slot2=has_slot2,
                slot2_auto=slot2_auto,
                slot2_fixed=slot2_fixed,
            )

        gain, ce_cost, assignment, _, _, _, sup1, sup2 = solution
        if len(winners) == request.top_k and (-gain, cost + ce_cost) > winners[-1][0][:2]:
            return

        actual = tuple(team)
        sn_set = {s.sn for s in actual}
        if len(sn_set) < len(actual):
            return

        own_ce_ids = tuple(
            sorted(
                [
                    *(pool[j][0].id for j, _, _ in assignment),
                    *(locked_bond_ces[s.sn][0].id for s in actual if s.sn in locked_bond_ces),
                    *(locked_reward_ces[s.sn][0].id for s in actual if s.sn in locked_reward_ces),
                ]
            )
        )
        sup_ce_ids = tuple(sorted(x[0].id for x in (sup1, sup2) if x is not None))
        ce_merge_sig = (gain, own_ce_ids, sup_ce_ids)
        team_sig = tuple(sorted(sn_set))
        key = (
            -gain,
            cost + ce_cost,
            sum(s.bond_level for s in actual),
            tuple(s.sn for s in actual),
        )

        # Merge teams sharing identical (total_bond_gain + CE loadout) OR identical servant set
        existing_idx = next(
            (
                idx
                for idx, w in enumerate(winners)
                if w[5] == ce_merge_sig or w[6] == team_sig
            ),
            -1,
        )
        if existing_idx >= 0:
            prev = winners[existing_idx]
            new_merged_cnt = prev[7] + (1 if prev[5] == ce_merge_sig else 0)
            if key < prev[0]:
                winners[existing_idx] = (
                    key,
                    actual,
                    solution,
                    cost + ce_cost,
                    shared_up,
                    ce_merge_sig,
                    team_sig,
                    new_merged_cnt,
                )
                winners.sort(key=lambda x: x[0])
            elif prev[5] == ce_merge_sig:
                winners[existing_idx] = (*prev[:7], new_merged_cnt)
            return

        if len(winners) < request.top_k or key < winners[-1][0]:
            winners.append(
                (
                    key,
                    actual,
                    solution,
                    cost + ce_cost,
                    shared_up,
                    ce_merge_sig,
                    team_sig,
                    1,
                )
            )
            winners.sort(key=lambda x: x[0])
            del winners[request.top_k :]

    def evaluate_selected_groups(
        active_locked: list[OwnedServantRecord],
        selected: list[tuple[list[OwnedServantRecord], int]],
        cost: int,
    ) -> None:
        rep_extra: list[OwnedServantRecord] = []
        used_sns = {s.sn for s in active_locked}
        for group, count in selected:
            picked = 0
            for s in group:
                if s.sn not in used_sns:
                    used_sns.add(s.sn)
                    rep_extra.append(s)
                    picked += 1
                    if picked == count:
                        break
            if picked < count:
                return
        score_concrete_team(active_locked + rep_extra, cost, selected, active_locked)

    def exhaustive_search(
        active_locked: list[OwnedServantRecord],
        start: int,
        left: int,
        cost: int,
        grands: int,
        selected: list[tuple[list[OwnedServantRecord], int]],
    ) -> None:
        if not left:
            evaluate_selected_groups(active_locked, selected, cost)
            return
        if sum(len(g) for g in grouped[start:]) < left:
            return
        for index in range(start, len(grouped)):
            group = grouped[index]
            unit_cost = _effective_servant_cost(group[0], request)
            if cost + unit_cost * left > request.max_cost:
                break
            active = int(grand(group[0]))
            limit = min(left, len(group), 1 - grands if single and active else left)
            for count in range(limit, 0, -1):
                selected.append((group, count))
                exhaustive_search(
                    active_locked,
                    index + 1,
                    left - count,
                    cost + unit_cost * count,
                    grands + active * count,
                    selected,
                )
                selected.pop()

    def synergy_guided_search(active_locked: list[OwnedServantRecord]) -> None:
        """Fast exact-DP CE-synergy search for large rosters (>22 compressed groups)."""
        # Build all conditional CE subsets of size 0..min(5, len(cond_ces)) (<= 382 subsets)
        n_cond = len(cond_ces)
        max_sub = min(5, n_cond)
        subsets: list[int] = [0]
        for r in range(1, max_sub + 1):
            for comb in combinations(range(n_cond), r):
                sm = 0
                for b in comb:
                    sm |= 1 << b
                subsets.append(sm)

        # Collect top special utility groups (Mash, Bond-15 Grands, cheapest Bond-15)
        special_groups: list[tuple[int, int, int, int, int]] = []
        for gi, g in enumerate(grouped):
            s0 = g[0]
            is_mash = int(request.part2_main_quest_mash and s0.sn == MASH_SN)
            is_b15 = int(request.enable_bond15_bonus and s0.bond_level == 15)
            if is_mash or is_b15:
                special_groups.append(
                    (
                        -is_mash,
                        -is_b15,
                        -int(grand(s0)),
                        _effective_servant_cost(s0, request),
                        gi,
                    )
                )
        special_groups.sort()
        top_special_gis = [x[4] for x in special_groups[:4]]

        # Precompute per-group metadata
        g_meta = [
            (
                gi,
                _effective_servant_cost(g[0], request),
                grand(g[0]),
                _is_servant_capped(g[0], request),
                group_masks[gi],
            )
            for gi, g in enumerate(grouped)
        ]

        seen_group_multisets: set[tuple[tuple[int, int], ...]] = set()
        locked_sn_set = {s.sn for s in active_locked}

        def _try_pick_plan(
            sm: int,
            seed_gis: list[int],
            n_low_cost: int,
            prefer_grand: bool,
            low_cost_cap: int,
        ) -> None:
            chosen_counts: dict[int, int] = defaultdict(int)
            used_sns = set(locked_sn_set)
            cur_cost = locked_cost
            cur_grands = locked_grands
            cur_picked = 0

            def _add_from_group(gi: int) -> bool:
                nonlocal cur_cost, cur_grands, cur_picked
                g = grouped[gi]
                if chosen_counts[gi] >= len(g):
                    return False
                u_cost = _effective_servant_cost(g[0], request)
                is_gr = int(grand(g[0]))
                if single and is_gr and cur_grands >= 1:
                    return False
                if cur_cost + u_cost > request.max_cost:
                    return False
                # Ensure a fresh SN exists in group
                next_svt = next((s for s in g if s.sn not in used_sns), None)
                if next_svt is None:
                    return False
                used_sns.add(next_svt.sn)
                chosen_counts[gi] += 1
                cur_cost += u_cost
                cur_grands += is_gr
                cur_picked += 1
                return True

            for gi in seed_gis:
                if cur_picked >= needed:
                    break
                _add_from_group(gi)

            # Rank uncapped groups by conditional hits on `sm`, grand bonus, and cost
            uncapped_ranked = [
                (
                    -((mask & sm).bit_count()),
                    -(int(is_gr) if prefer_grand else 0),
                    u_cost,
                    -(mask.bit_count()),
                    gi,
                )
                for gi, u_cost, is_gr, is_cap, mask in g_meta
                if not is_cap
            ]
            uncapped_ranked.sort()

            if n_low_cost > 0:
                low_ranked = [
                    x
                    for x in uncapped_ranked
                    if _effective_servant_cost(grouped[x[4]][0], request) <= low_cost_cap
                ]
                added_low = 0
                for _, _, _, _, gi in low_ranked:
                    while added_low < n_low_cost and cur_picked < needed:
                        if not _add_from_group(gi):
                            break
                        added_low += 1
                    if added_low >= n_low_cost or cur_picked >= needed:
                        break

            for _, _, _, _, gi in uncapped_ranked:
                while cur_picked < needed:
                    if not _add_from_group(gi):
                        break
                if cur_picked >= needed:
                    break

            # Fallback to any remaining cheapest groups if uncapped couldn't fill cost budget
            if cur_picked < needed:
                for gi, _, _, _, _ in g_meta:
                    while cur_picked < needed:
                        if not _add_from_group(gi):
                            break
                    if cur_picked >= needed:
                        break

            if cur_picked != needed:
                return
            sig = tuple(sorted(chosen_counts.items()))
            if sig in seen_group_multisets:
                return
            seen_group_multisets.add(sig)
            selected = [(grouped[gi], cnt) for gi, cnt in sig]
            evaluate_selected_groups(active_locked, selected, cur_cost)

        spec_seeds: list[list[int]] = [[]]
        for gi in top_special_gis[:2]:
            spec_seeds.append([gi])
        if len(top_special_gis) >= 2 and needed >= 2:
            spec_seeds.append(top_special_gis[:2])

        grand_prefs = (
            (False, True) if request.battle_mode != BondBattleMode.NORMAL else (False,)
        )
        for sm in subsets:
            for seed in spec_seeds:
                for prefer_grand in grand_prefs:
                    _try_pick_plan(sm, seed, 0, prefer_grand, 7)
                    _try_pick_plan(sm, seed, 1, prefer_grand, 7)
                    _try_pick_plan(sm, seed, 2, prefer_grand, 7)
                    _try_pick_plan(sm, seed, 1, prefer_grand, 12)
                    _try_pick_plan(sm, seed, 2, prefer_grand, 12)

    for active_locked in locked_combos:
        if needed == 0:
            score_concrete_team(active_locked, locked_cost)
        elif len(grouped) <= 22 or needed <= 2:
            exhaustive_search(active_locked, 0, needed, locked_cost, locked_grands, [])
        else:
            synergy_guided_search(active_locked)

    # Helper to evaluate exact total bond gain for fixed slot layout & CE bindings
    def _eval_exact_bond_total(
        cand_team: Sequence[OwnedServantRecord],
        cand_party_slots: Sequence[int],
        cand_sup1: _Ce | None,
        cand_sup2: _Ce | None,
        cand_ce_bindings: Sequence[tuple[_Ce, int]],
    ) -> int:
        cand_shared = _shared_up_pct(cand_team)
        total_val = 0
        for idx_s, sv in enumerate(cand_team):
            if _is_servant_capped(sv, request):
                continue
            pos_p = sup_front_pct + (frontline_pct if cand_party_slots[idx_s] <= 3 else 0.0)
            up_p = cand_shared
            fl = 0
            for sup in (cand_sup1, cand_sup2):
                if sup is not None and sup[0].applies_to(sv, is_bearer=True):
                    up_p += sup[1]
                    fl += sup[2]
            for ce_item, bearer_i in cand_ce_bindings:
                if ce_item[0].applies_to(sv, is_bearer=(bearer_i == idx_s)):
                    up_p += ce_item[1]
                    fl += ce_item[2]
            total_val += _floor_bond(request.quest_base_bond, up_p, pos_p, fl)
        return total_val

    # Pre-expand full candidate pool once for post-search equivalent discovery
    expanded_cand_forms_by_sn: dict[str, list[OwnedServantRecord]] = {
        s.sn: _expand_servant_forms(s) for s in candidates
    }
    ordered_candidates = sorted(
        candidates,
        key=lambda s: (
            -s.rarity,
            s.bond_level if request.prefer_lower_bond else 0,
            s.collection_no == 0,
            s.collection_no,
            s.sn,
        ),
    )

    results = []
    for rank, (_, team, solution, total_cost, _shared_up, _ce_sig, _t_sig, merged_cnt) in enumerate(
        winners, 1
    ):
        gain, _, assignment, up_percents, flats, party_slots, sup1, sup2 = solution
        slots = []
        bond15_count = sum(1 for s in team if s.bond_level == 15)
        has_mash = any(s.sn == MASH_SN for s in team)

        # Concrete CE bindings [(ce_item, bearer_idx)] for exact equivalence probing
        base_bindings: list[tuple[_Ce, int]] = [(pool[j], bearer) for j, bearer, _ in assignment]
        for bearer_idx, bearer in enumerate(team):
            for lock_map in (locked_bond_ces, locked_reward_ces):
                if bearer.sn in lock_map:
                    base_bindings.append((lock_map[bearer.sn], bearer_idx))

        # 1. Per-slot equivalent servant substitutes (same gain & same CE loadout,
        #    and strictly NOT unlocking a higher optimal bond gain via better CEs)
        team_svt_cost_only = sum(_effective_servant_cost(member, request) for member in team)
        team_fixed_slots = [slot_for_sn.get(member.sn) for member in team]
        equiv_servants_by_idx: dict[int, tuple[EquivalentServantOption, ...]] = {}
        for i, s in enumerate(team):
            if s.sn in required:
                equiv_servants_by_idx[i] = ()
                continue
            other_sns = {team[k].sn for k in range(len(team)) if k != i}
            other_grands = sum(1 for k in range(len(team)) if k != i and grand(team[k]))
            slot_has_reward_ce = any(bearer == i and is_rew for _, bearer, is_rew in assignment)
            slot_eff_cost = _effective_servant_cost(s, request)
            slot_is_grand = grand(s)
            slot_ce_mask = _ce_mask(s)
            found_equiv: list[EquivalentServantOption] = []
            for cand in ordered_candidates:
                if cand.sn == s.sn or cand.sn in other_sns:
                    continue
                cand_cost = _effective_servant_cost(cand, request)
                if total_cost - slot_eff_cost + cand_cost > request.max_cost:
                    continue
                cand_is_grand = grand(cand)
                if slot_has_reward_ce and not cand_is_grand:
                    continue
                if single and cand_is_grand and other_grands >= 1:
                    continue
                # Check default/variant forms; prefer form without special label if it matches
                matched_form_label: str | None = None
                for cand_form in expanded_cand_forms_by_sn.get(cand.sn, [cand]):
                    cand_team = list(team)
                    cand_team[i] = cand_form
                    if (
                        _eval_exact_bond_total(cand_team, party_slots, sup1, sup2, base_bindings)
                        != gain
                    ):
                        continue
                    # Guard: if lower cost, grand reward slot, extra traits, Bond-15, or Mash
                    # lets this candidate achieve a STRICTLY HIGHER total bond with better CEs,
                    # it is NOT a mere equivalent substitute for this loadout.
                    could_beat_with_better_ces = (
                        cand_cost < slot_eff_cost
                        or (cand_is_grand and not slot_is_grand)
                        or (_ce_mask(cand_form) != slot_ce_mask)
                        or (
                            request.enable_bond15_bonus
                            and (cand_form.bond_level == 15) != (s.bond_level == 15)
                        )
                        or (
                            request.part2_main_quest_mash
                            and (cand_form.sn == MASH_SN) != (s.sn == MASH_SN)
                        )
                    )
                    if could_beat_with_better_ces:
                        cand_svt_cost = team_svt_cost_only - slot_eff_cost + cand_cost
                        cand_locked_ce_cost = sum(
                            locked_ce_cost_for(m.sn) for m in cand_team
                        )
                        cand_budget = request.max_cost - (cand_svt_cost + cand_locked_ce_cost)
                        if cand_budget >= 0:
                            c_normal_caps = [int(not has_locked_ce(m.sn)) for m in cand_team]
                            c_free_caps = [
                                int(grand(m) and m.sn not in locked_reward_ces)
                                for m in cand_team
                            ]
                            c_capped = [_is_servant_capped(m, request) for m in cand_team]
                            c_shared = _shared_up_pct(cand_team)
                            c_locked_pcts, c_locked_flats = _locked_ce_base(cand_team)
                            if has_self_only:
                                opt_sol = _assign_ces_general_bnb(
                                    cand_team,
                                    pool,
                                    c_normal_caps,
                                    c_free_caps,
                                    cand_budget,
                                    request,
                                    team_fixed_slots,
                                    c_locked_pcts,
                                    c_locked_flats,
                                    c_capped,
                                    c_shared,
                                    support_catalog,
                                    slot1_auto=slot1_auto,
                                    slot1_fixed=slot1_fixed,
                                    has_slot2=has_slot2,
                                    slot2_auto=slot2_auto,
                                    slot2_fixed=slot2_fixed,
                                )
                            else:
                                opt_sol = _assign_ces_fast_dp(
                                    cand_team,
                                    pool,
                                    c_normal_caps,
                                    c_free_caps,
                                    cand_budget,
                                    request,
                                    team_fixed_slots,
                                    c_locked_pcts,
                                    c_locked_flats,
                                    c_capped,
                                    c_shared,
                                    support_catalog,
                                    slot1_auto=slot1_auto,
                                    slot1_fixed=slot1_fixed,
                                    has_slot2=has_slot2,
                                    slot2_auto=slot2_auto,
                                    slot2_fixed=slot2_fixed,
                                )
                            if opt_sol[0] > gain:
                                continue

                    # Determine whether special form label is actually required
                    c_traits: set[str] = set()
                    for sup in (sup1, sup2):
                        if sup is not None and sup[0].applies_to(cand_form, is_bearer=True):
                            c_traits.update(
                                set(sup[0].required_traits).intersection(cand_form.traits)
                            )
                            c_traits.update(
                                set(sup[0].required_all_traits).intersection(cand_form.traits)
                            )
                    for ce_item, bearer_i in base_bindings:
                        if ce_item[0].applies_to(cand_form, is_bearer=(bearer_i == i)):
                            c_traits.update(
                                set(ce_item[0].required_traits).intersection(cand_form.traits)
                            )
                            c_traits.update(
                                set(ce_item[0].required_all_traits).intersection(
                                    cand_form.traits
                                )
                            )
                    lbl = ""
                    if cand.sn in common_traits_by_sn and (
                        c_traits - common_traits_by_sn[cand.sn]
                    ):
                        lbl = form_label_map.get((cand.sn, cand_form.traits), "")
                    if matched_form_label is None or (lbl == "" and matched_form_label != ""):
                        matched_form_label = lbl
                        if lbl == "":
                            break
                if matched_form_label is not None:
                    found_equiv.append(
                        EquivalentServantOption(
                            sn=cand.sn,
                            name=cand.name,
                            servant_class=cand.servant_class,
                            rarity=cand.rarity,
                            servant_cost=cand_cost,
                            bond_level=cand.bond_level,
                            is_grand=cand_is_grand,
                            recommended_form=matched_form_label,
                        )
                    )
                    if len(found_equiv) >= 15:
                        break
            equiv_servants_by_idx[i] = tuple(found_equiv)

        # 2. Equivalent Support CE / Support Pair alternatives (same team & same gain)
        primary_sup_ids = frozenset(x[0].id for x in (sup1, sup2) if x is not None)
        primary_sup_names = frozenset(x[0].name for x in (sup1, sup2) if x is not None)
        equiv_sup_pairs: list[EquivalentSupportPair] = []
        seen_sup_sets: set[frozenset[str]] = {primary_sup_ids}
        seen_sup_name_sets: set[frozenset[str]] = {primary_sup_names}
        candidate_sup_pairs: list[tuple[_Ce | None, _Ce | None]] = []
        if slot1_auto and has_slot2 and slot2_auto:
            for c1, c2 in combinations(support_catalog, 2):
                candidate_sup_pairs.append((c1, c2))
        elif slot1_auto:
            fixed_other = slot2_fixed if has_slot2 else None
            for c1 in support_catalog:
                if fixed_other is None or c1[0].id != fixed_other[0].id:
                    candidate_sup_pairs.append((c1, fixed_other))
        elif has_slot2 and slot2_auto:
            for c2 in support_catalog:
                if slot1_fixed is None or c2[0].id != slot1_fixed[0].id:
                    candidate_sup_pairs.append((slot1_fixed, c2))
        elif sup1 is not None or sup2 is not None:
            # Even when manually chosen, surface single-slot equivalent Support CEs for convenience
            if sup1 is not None:
                for c1 in support_catalog:
                    if sup2 is None or c1[0].id != sup2[0].id:
                        candidate_sup_pairs.append((c1, sup2))
            if has_slot2 and sup2 is not None:
                for c2 in support_catalog:
                    if sup1 is None or c2[0].id != sup1[0].id:
                        candidate_sup_pairs.append((sup1, c2))

        for c1, c2 in candidate_sup_pairs:
            pair_set = frozenset(x[0].id for x in (c1, c2) if x is not None)
            name_set = frozenset(x[0].name for x in (c1, c2) if x is not None)
            if not pair_set or pair_set in seen_sup_sets or name_set in seen_sup_name_sets:
                continue
            if _eval_exact_bond_total(team, party_slots, c1, c2, base_bindings) == gain:
                seen_sup_sets.add(pair_set)
                seen_sup_name_sets.add(name_set)
                equiv_sup_pairs.append(
                    EquivalentSupportPair(
                        support_ce_id=(
                            c1[0].id if c1 is not None and not c1[0].id.startswith("__") else ""
                        ),
                        support_ce_name=c1[0].name if c1 is not None else "",
                        support_second_ce_id=(
                            c2[0].id if c2 is not None and not c2[0].id.startswith("__") else ""
                        ),
                        support_second_ce_name=c2[0].name if c2 is not None else "",
                    )
                )

        # 3. Equivalent Own Bond CE Swaps (unused owned CEs achieving exact same gain within Cost)
        used_own_ids = {ce_item[0].id for ce_item, _ in base_bindings}
        unused_by_id: dict[str, _Ce] = {}
        for ce_item in pool:
            cid = ce_item[0].id
            if cid not in used_own_ids and cid not in unused_by_id:
                unused_by_id[cid] = ce_item
        unused_ces = sorted(
            unused_by_id.values(), key=lambda x: bond_ce_priority_key(x[0], x[1])
        )
        # Group equipped CEs sharing the exact same set of equivalent unused CEs
        swaps_by_alt_sig: dict[
            tuple[str, ...], tuple[list[tuple[str, str]], list[EquivalentCeOption]]
        ] = {}
        checked_used_ce_ids: set[str] = set()
        for bind_idx, (j, bearer, is_rew) in enumerate(assignment):
            cur_item = pool[j]
            cur_ce = cur_item[0]
            if cur_ce.id in checked_used_ce_ids:
                continue
            checked_used_ce_ids.add(cur_ce.id)
            alts: list[EquivalentCeOption] = []
            for alt_item in unused_ces:
                alt_ce = alt_item[0]
                if not is_rew and total_cost - cur_ce.cost + alt_ce.cost > request.max_cost:
                    continue
                trial_bindings = list(base_bindings)
                trial_bindings[bind_idx] = (alt_item, bearer)
                if _eval_exact_bond_total(team, party_slots, sup1, sup2, trial_bindings) == gain:
                    alts.append(
                        EquivalentCeOption(
                            ce_id=alt_ce.id,
                            name=alt_ce.name,
                            cost=alt_ce.cost,
                            atk_max=alt_ce.atk_max,
                        )
                    )
            if alts:
                alt_sig = tuple(a.ce_id for a in alts)
                if alt_sig not in swaps_by_alt_sig:
                    swaps_by_alt_sig[alt_sig] = ([(cur_ce.id, cur_ce.name)], alts)
                else:
                    swaps_by_alt_sig[alt_sig][0].append((cur_ce.id, cur_ce.name))

        equiv_ce_swaps = tuple(
            EquivalentCeSwap(
                target_ce_ids=tuple(cid for cid, _ in targets),
                target_ce_names=tuple(cname for _, cname in targets),
                alternative_ces=tuple(alts),
            )
            for targets, alts in swaps_by_alt_sig.values()
        )

        # 4. Frontline <-> Backline position swaps that yield the exact same total bond gain
        front_indices = sorted(
            (idx for idx in range(len(team)) if party_slots[idx] <= 3),
            key=lambda idx: party_slots[idx],
        )
        back_indices = sorted(
            (idx for idx in range(len(team)) if party_slots[idx] >= 4),
            key=lambda idx: party_slots[idx],
        )
        fb_by_back_sig: dict[tuple[int, ...], list[int]] = {}
        for fi in front_indices:
            swappable_backs: list[int] = []
            for bi in back_indices:
                trial_slots = list(party_slots)
                trial_slots[fi], trial_slots[bi] = trial_slots[bi], trial_slots[fi]
                if (
                    _eval_exact_bond_total(team, trial_slots, sup1, sup2, base_bindings)
                    == gain
                ):
                    swappable_backs.append(bi)
            if swappable_backs:
                fb_by_back_sig.setdefault(tuple(swappable_backs), []).append(fi)
        equiv_front_back_swaps = tuple(
            FrontBackSwapGroup(
                front_slots=tuple(party_slots[fi] for fi in f_list),
                front_names=tuple(team[fi].name for fi in f_list),
                back_slots=tuple(party_slots[bi] for bi in b_sig),
                back_names=tuple(team[bi].name for bi in b_sig),
            )
            for b_sig, f_list in fb_by_back_sig.items()
        )

        indexed_order = sorted(range(len(team)), key=lambda i: party_slots[i])
        for display_idx, i in enumerate(indexed_order, start=1):
            s = team[i]
            p_slot = party_slots[i]
            is_front = p_slot <= 3
            is_cap = _is_servant_capped(s, request)
            pos_pct = sup_front_pct + (frontline_pct if is_front else 0.0)
            up_pct = up_percents[i]
            combined_pct = round(
                ((1.0 + pos_pct / 100.0) * (1.0 + up_pct / 100.0) - 1.0) * 100.0, 2
            )

            paid_equipped = [
                pool[j][0] for j, bearer, is_rew in assignment if bearer == i and not is_rew
            ]
            reward_equipped = [
                pool[j][0] for j, bearer, is_rew in assignment if bearer == i and is_rew
            ]
            if s.sn in locked_reward_ces:
                reward_equipped = [locked_reward_ces[s.sn][0], *reward_equipped]
            equipped = [*paid_equipped, *reward_equipped]
            l_ce_id = ""
            l_ce_name = request.locked_ce_names.get(s.sn, "")
            l_ce_cost = request.locked_ce_costs.get(s.sn, 0)
            if s.sn in locked_bond_ces:
                l_ce_def = locked_bond_ces[s.sn][0]
                l_ce_id = l_ce_def.id
                l_ce_name = l_ce_def.name
                l_ce_cost = l_ce_def.cost

            traits: set[str] = set()
            for sup in (sup1, sup2):
                if sup is not None and sup[0].applies_to(s, is_bearer=True):
                    traits.update(set(sup[0].required_traits).intersection(s.traits))
                    traits.update(set(sup[0].required_all_traits).intersection(s.traits))
            for bearer_idx, bearer in enumerate(team):
                for lock_map in (locked_bond_ces, locked_reward_ces):
                    if bearer.sn in lock_map:
                        l_def = lock_map[bearer.sn][0]
                        if l_def.applies_to(s, is_bearer=(bearer_idx == i)):
                            traits.update(set(l_def.required_traits).intersection(s.traits))
                            traits.update(set(l_def.required_all_traits).intersection(s.traits))
            for j, bearer, _ in assignment:
                ce = pool[j][0]
                if ce.applies_to(s, is_bearer=bearer == i):
                    traits.update(set(ce.required_traits).intersection(s.traits))
                    traits.update(set(ce.required_all_traits).intersection(s.traits))

            rec_form = ""
            if s.sn in common_traits_by_sn and (traits - common_traits_by_sn[s.sn]):
                rec_form = form_label_map.get((s.sn, s.traits), "")

            slots.append(
                BondTeamSlotResult(
                    slot=display_idx,
                    party_slot=p_slot,
                    is_frontline=is_front,
                    sn=s.sn,
                    name=s.name,
                    servant_class=s.servant_class,
                    rarity=s.rarity,
                    servant_cost=_effective_servant_cost(s, request),
                    bond_level=s.bond_level,
                    is_capped=is_cap,
                    is_locked=s.sn in required,
                    is_grand=grand(s),
                    locked_ce_cost=l_ce_cost,
                    locked_ce_id=l_ce_id,
                    locked_ce_name=l_ce_name,
                    assigned_ce_ids=tuple(ce.id for ce in equipped),
                    assigned_ce_names=tuple(ce.name for ce in equipped),
                    reward_ce_id=reward_equipped[0].id if reward_equipped else "",
                    reward_ce_name=reward_equipped[0].name if reward_equipped else "",
                    ce_cost=sum(ce.cost for ce in paid_equipped),
                    ce_bonus_percent=round(up_pct, 2),
                    party_bonus_percent=round(pos_pct, 2),
                    bonus_percent=combined_pct,
                    bonus_flat=flats[i],
                    matched_traits=tuple(sorted(traits)),
                    recommended_form=rec_form,
                    bond_gain=(
                        0
                        if is_cap
                        else _floor_bond(request.quest_base_bond, up_pct, pos_pct, flats[i])
                    ),
                    equivalent_servants=equiv_servants_by_idx.get(i, ()),
                )
            )

        notes: list[str] = []
        if request.enable_frontline_bonus:
            notes.append("先发前排 +20%")
            if request.support_slot <= 3:
                notes.append("助战在前排：全体自出 +4%")
            else:
                notes.append("助战在后排：前排 3 自出吃满 +20%")
        if request.enable_bond15_bonus and bond15_count > 0:
            notes.append(f"满15绊「梦火的引导」×{bond15_count}（全队 +{25 * bond15_count}%）")
        if request.part2_main_quest_mash and has_mash:
            mash_tag = f"圣骑士Cost {MASH_PALADIN_COST}" if request.mash_paladin_cost else "Cost 0"
            notes.append(f"第二部主线玛修「星见之旅路」全队 +20%（{mash_tag}）")
        if sup1 is not None or sup2 is not None:
            sup_names = [x[0].name for x in (sup1, sup2) if x is not None]
            tag = "助战自动最优礼装" if (slot1_auto or slot2_auto) else "助战礼装"
            notes.append(f"{tag}：{' + '.join(sup_names)}")

        results.append(
            BondTeamRecommendation(
                rank=rank,
                battle_mode=request.battle_mode,
                support_slot=request.support_slot,
                support_ce_id=(
                    sup1[0].id if sup1 is not None and not sup1[0].id.startswith("__") else ""
                ),
                support_ce_name=sup1[0].name if sup1 is not None else "",
                support_second_ce_id=(
                    sup2[0].id if sup2 is not None and not sup2[0].id.startswith("__") else ""
                ),
                support_second_ce_name=sup2[0].name if sup2 is not None else "",
                total_cost=total_cost,
                max_cost=request.max_cost,
                total_bond_gain=gain,
                avg_bonus_percent=round(sum(sl.bonus_percent for sl in slots) / len(slots), 2),
                total_bonus_flat=sum(flats),
                slots=tuple(slots),
                notes=tuple(notes),
                equivalent_support_pairs=tuple(equiv_sup_pairs),
                equivalent_ce_swaps=equiv_ce_swaps,
                equivalent_front_back_swaps=equiv_front_back_swaps,
                merged_variant_count=merged_cnt,
            )
        )
    return results
