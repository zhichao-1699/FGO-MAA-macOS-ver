"""Exact offline team search with equivalence compression and bounded CE assignment."""

from collections import defaultdict
from collections.abc import Sequence
from enum import StrEnum
from itertools import combinations, product
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    BondCeDefinition,
    OwnedBondCe,
    OwnedServantRecord,
)


class BondBattleMode(StrEnum):
    NORMAL = "normal"
    GRAND_SINGLE = "grand_single"
    GRAND_PILLAR = "grand_pillar"


class BondOptimizerRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    battle_mode: BondBattleMode = BondBattleMode.NORMAL
    max_cost: int = Field(default=113, ge=0, le=200)
    quest_base_bond: int = Field(default=815, ge=1, le=50000)
    allowed_classes: tuple[str, ...] = ()
    required_servant_sns: tuple[str, ...] = ()
    locked_ce_costs: dict[str, Annotated[int, Field(ge=0, le=20)]] = Field(default_factory=dict)
    excluded_servant_sns: tuple[str, ...] = ()
    max_bond_level: int = Field(default=14, ge=0, le=15)
    only_owned: bool = True
    support_bond_bonus_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    support_bond_bonus_flat: int = Field(default=0, ge=0, le=500)
    support_required_traits: tuple[str, ...] = ()
    grand_servant_sns: tuple[str, ...] = ()
    prefer_lower_bond: bool = True
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("required_servant_sns")
    @classmethod
    def required_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        value = tuple(dict.fromkeys(value))
        if len(value) > 5:
            raise ValueError("at most five required servants are allowed")
        return value


class BondTeamSlotResult(BaseModel, frozen=True):
    slot: int = Field(ge=1, le=5)
    sn: str
    name: str
    servant_class: str
    rarity: int
    servant_cost: int
    bond_level: int
    is_locked: bool
    is_grand: bool
    locked_ce_cost: int = 0
    assigned_ce_ids: tuple[str, ...] = ()
    assigned_ce_names: tuple[str, ...] = ()
    ce_cost: int = 0
    bonus_percent: float = 0.0
    bonus_flat: int = 0
    bond_gain: int = 0
    matched_traits: tuple[str, ...] = ()


class BondTeamRecommendation(BaseModel, frozen=True):
    rank: int
    battle_mode: BondBattleMode
    total_cost: int
    max_cost: int
    total_bond_gain: int
    avg_bonus_percent: float
    total_bonus_flat: int
    slots: tuple[BondTeamSlotResult, ...]
    notes: tuple[str, ...] = ()


# A physical CE copy: definition and its actual MLB-dependent bonuses.
type _Ce = tuple[BondCeDefinition, float, int]


def _assign_ces(
    team: Sequence[OwnedServantRecord],
    pool: Sequence[_Ce],
    capacities: list[int],
    budget: int,
    request: BondOptimizerRequest,
) -> tuple[int, int, tuple[tuple[int, int], ...], list[float], list[int]]:
    """Branch-and-bound over physical copies, preserving per-recipient rounding.

    Self-only CEs are placed first. Team-wide CEs can subsequently occupy any
    remaining slot, so their bearer permutations need not be searched.
    """
    size = len(team)
    base = request.quest_base_bond
    alive = [s.bond_level < 15 for s in team]
    pct = [
        request.support_bond_bonus_pct
        if not request.support_required_traits
        or set(request.support_required_traits).intersection(s.traits)
        else 0.0
        for s in team
    ]
    flat = [
        request.support_bond_bonus_flat
        if not request.support_required_traits
        or set(request.support_required_traits).intersection(s.traits)
        else 0
        for s in team
    ]

    def score() -> int:
        return sum(round(base * (1 + pct[i] / 100) + flat[i]) for i in range(size) if alive[i])

    options = []
    for index, (ce, percent, fixed) in enumerate(pool):
        targets = tuple(i for i, s in enumerate(team) if ce.applies_to(s, is_bearer=True))
        gain = sum(base * percent / 100 + fixed for i in targets if alive[i])
        if ce.self_only:
            gain = max((base * percent / 100 + fixed for i in targets if alive[i]), default=0)
        if gain > 0 and ce.cost <= budget:
            options.append((index, targets, gain))
    options.sort(key=lambda x: (not pool[x[0]][0].self_only, -x[2], pool[x[0]][0].cost, x[0]))
    best = (score(), 0, (), pct.copy(), flat.copy())
    chosen: list[tuple[int, int]] = []
    # Pre-sorted suffix bounds avoid repeatedly sorting at every search node.
    suffix = [sorted(options[i:], key=lambda x: -x[2]) for i in range(len(options) + 1)]

    def search(pos: int, cost: int, remaining: int) -> None:
        nonlocal best
        current = score()
        if current > best[0] or (current == best[0] and cost < best[1]):
            best = (current, cost, tuple(chosen), pct.copy(), flat.copy())
        if pos == len(options) or not remaining:
            return
        unrounded = sum(base * (1 + pct[i] / 100) + flat[i] for i in range(size) if alive[i])
        bound = sum(x[2] for x in suffix[pos][:remaining])
        # Fractional cost relaxation is another safe upper bound.
        money = budget - cost
        fractional = 0.0
        for index, _, gain in sorted(
            suffix[pos],
            key=lambda x: -(x[2] / pool[x[0]][0].cost) if pool[x[0]][0].cost else float("-inf"),
        ):
            price = pool[index][0].cost
            if not price:
                fractional += gain
            else:
                fraction = min(1, money / price)
                fractional += fraction * gain
                money -= fraction * price
        upper = int(unrounded + min(bound, fractional) + sum(alive) * 0.5 + 1e-8)
        if upper < best[0] or (upper == best[0] and cost >= best[1]):
            return
        index, targets, _ = options[pos]
        ce, percent, fixed = pool[index]
        if cost + ce.cost <= budget:
            bearers = (
                targets if ce.self_only else (next((i for i, n in enumerate(capacities) if n), -1),)
            )
            seen = set()
            for bearer in bearers:
                if bearer < 0 or not capacities[bearer]:
                    continue
                effect = (bearer,) if ce.self_only else targets
                signature = (
                    capacities[bearer],
                    pct[bearer],
                    flat[bearer],
                    alive[bearer],
                    team[bearer].traits,
                    team[bearer].servant_class,
                )
                if ce.self_only and signature in seen:
                    continue
                seen.add(signature)
                capacities[bearer] -= 1
                chosen.append((index, bearer))
                previous = [(pct[i], flat[i]) for i in effect]
                for i in effect:
                    pct[i] += percent
                    flat[i] += fixed
                search(pos + 1, cost + ce.cost, remaining - 1)
                for i, (old_pct, old_flat) in zip(effect, previous, strict=True):
                    pct[i], flat[i] = old_pct, old_flat
                chosen.pop()
                capacities[bearer] += 1
        # Skip equivalent copies together; taking N identical copies has one path.
        end = pos + 1
        while end < len(options) and pool[options[end][0]] == pool[index]:
            end += 1
        search(end, cost, remaining)

    search(0, 0, sum(capacities))
    return best


def optimize_bond_teams(
    servants: Sequence[OwnedServantRecord],
    owned_ces: Sequence[OwnedBondCe],
    request: BondOptimizerRequest,
    *,
    ce_catalog: Sequence[BondCeDefinition] = DEFAULT_BOND_CE_CATALOG,
) -> list[BondTeamRecommendation]:
    catalog = {ce.id: ce for ce in ce_catalog}
    pool: list[_Ce] = []
    for item in owned_ces:
        if item.owned and item.ce_id in catalog:
            ce = catalog[item.ce_id]
            pool.extend(
                [(ce, ce.effective_percent(item.mlb), ce.effective_flat(item.mlb))] * item.count
            )
    required = tuple(dict.fromkeys((*request.required_servant_sns, *request.locked_ce_costs)))
    if len(required) > 5:
        raise ValueError("at most five locked servants are allowed")
    records = {s.sn: s for s in servants}

    allowed_classes_lower = {c.casefold() for c in request.allowed_classes}

    def eligible(s: OwnedServantRecord) -> bool:
        return (
            (s.owned or not request.only_owned)
            and s.sn not in request.excluded_servant_sns
            and (not allowed_classes_lower or s.servant_class.casefold() in allowed_classes_lower)
        )

    if any(sn not in records or not eligible(records[sn]) for sn in required):
        return []
    locked = [records[sn] for sn in required]

    def grand(s: OwnedServantRecord) -> bool:
        return request.battle_mode != BondBattleMode.NORMAL and (
            s.is_grand or s.sn in request.grand_servant_sns
        )

    single = request.battle_mode == BondBattleMode.GRAND_SINGLE
    locked_grands = sum(grand(s) for s in locked)
    locked_cost = sum(s.cost + request.locked_ce_costs.get(s.sn, 0) for s in locked)
    if locked_cost > request.max_cost or (single and locked_grands > 1):
        return []
    candidates = [
        s
        for s in records.values()
        if s.sn not in required and eligible(s) and s.bond_level <= request.max_bond_level
    ]
    needed = min(5 - len(locked), len(candidates))
    if not locked and not needed:
        return []
    relevant = set(request.support_required_traits)
    for ce, _, _ in pool:
        relevant.update(ce.required_traits)
        relevant.update(ce.required_all_traits)
    class_sensitive = any(ce.required_classes for ce, _, _ in pool)
    groups: dict[tuple, list[OwnedServantRecord]] = defaultdict(list)
    for s in candidates:
        key = (
            s.cost,
            grand(s),
            tuple(sorted(relevant.intersection(s.traits))),
            s.bond_level >= 15,
            s.servant_class if class_sensitive else "",
        )
        groups[key].append(s)
    grouped = []
    for group in groups.values():
        group.sort(
            key=lambda s: (s.bond_level if request.prefer_lower_bond else 0, -s.rarity, s.sn)
        )
        grouped.append(group[:needed])
    grouped.sort(key=lambda g: (g[0].cost, g[0].sn))
    # Each structural team is solved once; concrete equivalent teams reuse its assignment.
    winners: list[tuple[tuple, tuple[OwnedServantRecord, ...], tuple, int]] = []

    # Precompute individual relaxed contributions for cheap team-level pruning.
    base_gains = {}
    ce_gains = {}
    for s in locked + [group[0] for group in grouped]:
        supported = not request.support_required_traits or any(
            t in s.traits for t in request.support_required_traits
        )
        base_gains[s.sn] = (
            (
                request.quest_base_bond * (1 + request.support_bond_bonus_pct / 100 * supported)
                + request.support_bond_bonus_flat * supported
            )
            if s.bond_level < 15
            else 0.0
        )
        ce_gains[s.sn] = tuple(
            request.quest_base_bond * percent / 100 + flat
            if s.bond_level < 15 and ce.applies_to(s, is_bearer=True)
            else 0.0
            for ce, percent, flat in pool
        )

    def optimistic_gain(representatives: list[OwnedServantRecord], budget: int, slots: int) -> int:
        gains = []
        for j, (ce, _, _) in enumerate(pool):
            values = [ce_gains[s.sn][j] for s in representatives]
            gain = max(values) if ce.self_only else sum(values)
            if gain and ce.cost <= budget:
                gains.append((gain, ce.cost))
        slot_bound = sum(sorted((g for g, _ in gains), reverse=True)[:slots])
        cost_bound = 0.0
        for gain, price in sorted(
            gains, key=lambda x: x[0] / x[1] if x[1] else float("inf"), reverse=True
        ):
            if not price:
                cost_bound += gain
            else:
                fraction = min(1, budget / price)
                cost_bound += gain * fraction
                budget -= price * fraction
        return int(
            sum(base_gains[s.sn] for s in representatives)
            + min(slot_bound, cost_bound)
            + 0.5 * sum(s.bond_level < 15 for s in representatives)
            + 1e-8
        )

    def evaluate(selected: list[tuple[list[OwnedServantRecord], int]], cost: int) -> None:
        team = locked + [s for group, count in selected for s in group[:count]]
        capacities = [int(s.sn not in request.locked_ce_costs) + int(grand(s)) for s in team]
        if len(winners) == request.top_k:
            representatives = locked + [group[0] for group, count in selected for _ in range(count)]
            upper = optimistic_gain(representatives, request.max_cost - cost, sum(capacities))
            if upper < -winners[-1][0][0]:
                return
        solution = _assign_ces(team, pool, capacities, request.max_cost - cost, request)
        gain, ce_cost, *_ = solution
        if len(winners) == request.top_k and (-gain, cost + ce_cost) > winners[-1][0][:2]:
            return
        choices = [tuple(combinations(group, count)) for group, count in selected]
        for variant in product(*choices):
            actual = tuple(locked) + tuple(s for part in variant for s in part)
            key = (
                -gain,
                cost + ce_cost,
                sum(s.bond_level for s in actual),
                tuple(s.sn for s in actual),
            )
            if len(winners) < request.top_k or key < winners[-1][0]:
                winners.append((key, actual, solution, cost + ce_cost))
                winners.sort(key=lambda x: x[0])
                del winners[request.top_k :]

    def search(
        start: int,
        left: int,
        cost: int,
        grands: int,
        selected: list[tuple[list[OwnedServantRecord], int]],
    ) -> None:
        if not left:
            evaluate(selected, cost)
            return
        if sum(len(g) for g in grouped[start:]) < left:
            return
        for index in range(start, len(grouped)):
            group = grouped[index]
            unit_cost = group[0].cost
            if cost + unit_cost * left > request.max_cost:
                break  # Subsequent groups are no cheaper.
            active = int(grand(group[0]))
            limit = min(left, len(group), 1 - grands if single and active else left)
            for count in range(limit, 0, -1):
                selected.append((group, count))
                search(
                    index + 1,
                    left - count,
                    cost + unit_cost * count,
                    grands + active * count,
                    selected,
                )
                selected.pop()

    search(0, needed, locked_cost, locked_grands, [])
    results = []
    for rank, (_, team, solution, total_cost) in enumerate(winners, 1):
        gain, _, assignment, percents, flats = solution
        slots = []
        for i, s in enumerate(team):
            equipped = [pool[j][0] for j, bearer in assignment if bearer == i]
            traits = set(request.support_required_traits).intersection(s.traits)
            for j, bearer in assignment:
                ce = pool[j][0]
                if ce.applies_to(s, is_bearer=bearer == i):
                    traits.update(set(ce.required_traits).intersection(s.traits))
                    traits.update(set(ce.required_all_traits).intersection(s.traits))
            slots.append(
                BondTeamSlotResult(
                    slot=i + 1,
                    sn=s.sn,
                    name=s.name,
                    servant_class=s.servant_class,
                    rarity=s.rarity,
                    servant_cost=s.cost,
                    bond_level=s.bond_level,
                    is_locked=s.sn in required,
                    is_grand=grand(s),
                    locked_ce_cost=request.locked_ce_costs.get(s.sn, 0),
                    assigned_ce_ids=tuple(ce.id for ce in equipped),
                    assigned_ce_names=tuple(ce.name for ce in equipped),
                    ce_cost=sum(ce.cost for ce in equipped),
                    bonus_percent=percents[i],
                    bonus_flat=flats[i],
                    matched_traits=tuple(sorted(traits)),
                    bond_gain=(
                        round(request.quest_base_bond * (1 + percents[i] / 100) + flats[i])
                        if s.bond_level < 15
                        else 0
                    ),
                )
            )
        results.append(
            BondTeamRecommendation(
                rank=rank,
                battle_mode=request.battle_mode,
                total_cost=total_cost,
                max_cost=request.max_cost,
                total_bond_gain=gain,
                avg_bonus_percent=sum(percents) / len(team),
                total_bonus_flat=sum(flats),
                slots=tuple(slots),
            )
        )
    return results
