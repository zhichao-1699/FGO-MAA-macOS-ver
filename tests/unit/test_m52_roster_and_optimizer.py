"""Offline contract, exactness and performance tests for M5.2-01."""

import ast
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations, product
from pathlib import Path
from random import Random
from time import perf_counter

import pytest
from pydantic import ValidationError

from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
from fgo_maa.domain.game_data import GameDataCatalog, ServantMetadata
from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    BondCeDefinition,
    OwnedBondCe,
    OwnedServantRecord,
    default_servant_cost,
    normalize_atlas_traits,
    parse_chaldea_roster_json,
)
from fgo_maa.web.roster_store import (
    RosterStore,
    parse_atlas_nice_servants,
    sync_atlas_cn_metadata,
)


def record(sn="1", **kwargs):
    data = dict(sn=sn, name=f"Servant {sn}", owned=True, cost=3, rarity=1, servant_class="saber")
    data.update(kwargs)
    return OwnedServantRecord.model_validate(data)


def request(**kwargs):
    return BondOptimizerRequest(support_bond_bonus_pct=0, **kwargs)


@pytest.fixture
def catalog():
    return GameDataCatalog(
        [
            ServantMetadata(sn="1", name="甲", servant_class="saber", rarity=5),
            ServantMetadata(sn="2", name="乙", servant_class="caster", rarity=4),
        ]
    )


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("unit tests must not access the network")

    monkeypatch.setattr("fgo_maa.web.roster_store.urlopen", blocked)


@pytest.mark.parametrize(
    ("rarity", "cost"), [(5, 16), (4, 12), (3, 7), (2, 4), (1, 3), (0, 4), (8, 12)]
)
def test_default_cost(rarity, cost):
    assert default_servant_cost(rarity) == cost
    assert default_servant_cost(rarity, "800100") == 0
    assert default_servant_cost(rarity, "800101") == 0


def test_traits_and_ce_catalog():
    assert normalize_atlas_traits(
        [
            {"name": "alignmentLawful"},
            "GOOD",
            "善",
            "livingHuman",
            "unknown",
            42,
        ],
        "SKY",
    ) == tuple(sorted(("秩序", "善", "活在当下的人类", "天")))
    assert len(DEFAULT_BOND_CE_CATALOG) >= 20
    assert len({ce.id for ce in DEFAULT_BOND_CE_CATALOG}) == len(DEFAULT_BOND_CE_CATALOG)
    ce = BondCeDefinition(
        id="test",
        name="test",
        cost=0,
        required_traits=("善", "恶"),
        required_classes=("saber",),
        self_only=True,
        bonus_percent=20,
        non_mlb_percent=5,
        bonus_flat=50,
        non_mlb_flat=10,
    )
    s = record(traits=("善",))
    assert ce.applies_to(s, is_bearer=True)
    assert not ce.applies_to(s, is_bearer=False)
    assert not ce.applies_to(record(servant_class="caster", traits=("善",)), is_bearer=True)
    assert ce.effective_percent(True) == 20
    assert ce.effective_percent(False) == 5
    assert ce.effective_flat(True) == 50
    assert ce.effective_flat(False) == 10


@pytest.mark.parametrize(
    "changes",
    [
        dict(sn=" "),
        dict(bond_level=16),
        dict(level=0),
        dict(skills=(0, 1, 1)),
        dict(skills=(1, 1)),
        dict(appends=(0, 0, 0, 0, 11)),
        dict(fou_atk=2001),
    ],
)
def test_record_validation(changes):
    with pytest.raises(ValidationError):
        record(**changes)


@pytest.mark.parametrize(
    "wrapper",
    [
        lambda s: {"servants": s},
        lambda s: {"users": [{"servants": s}]},
        lambda s: {"user": {"servants": s}},
        lambda s: {"data": {"servants": s}},
    ],
)
def test_chaldea_wrappers(wrapper, catalog):
    result = parse_chaldea_roster_json(
        wrapper(
            {
                "1": {
                    "lv": 150,
                    "np": 7,
                    "bond": 20,
                    "appendSkills": [12, -1],
                    "skills": [0, 20, 3],
                    "fouAtk": 3000,
                    "fouHp": -1,
                    "grand": True,
                }
            }
        ),
        catalog,
    )
    (s,) = result
    assert (s.sn, s.name, s.servant_class, s.cost, s.rarity) == ("1", "甲", "saber", 16, 5)
    assert (s.level, s.np_level, s.bond_level) == (120, 5, 15)
    assert s.appends == (10, 0, 0, 0, 0)
    assert s.skills == (1, 10, 3)
    assert (s.fou_atk, s.fou_hp, s.is_grand) == (2000, 0, True)


def test_chaldea_list_ownership_and_aliases(catalog):
    items = [
        {"svtId": 1, "np": 0},
        {"svt_id": 2, "np": 0, "obtain": True},
        {"id": 3, "owned": False},
        {"sn": "4", "obtain": False, "owned": True},
        {"sn": "5", "favorite": False},
        {"name": "甲", "treasureDeviceLv": 4},
    ]
    parsed = parse_chaldea_roster_json(items, catalog)
    assert [s.owned for s in parsed] == [False, True, False, False, False, True]
    assert parsed[-1].sn == "1" and parsed[-1].np_level == 4
    assert parse_chaldea_roster_json({"servants": items}, catalog) == parsed
    assert parse_chaldea_roster_json([]) == []


@pytest.mark.parametrize(
    "data", [None, "abc", 1, {}, {"servants": 1}, [1], {"users": {}}, [{"name": "missing id"}]]
)
def test_invalid_chaldea(data):
    with pytest.raises(ValueError):
        parse_chaldea_roster_json(data)


@pytest.mark.parametrize("memory", [True, False])
def test_store_roundtrip(tmp_path, catalog, memory):
    path = ":memory:" if memory else tmp_path / "nested" / "roster.db"
    store = RosterStore(path)
    try:
        assert [s.sn for s in store.list_servants(catalog)] == ["1", "2"]
        assert store.get_servant("1", catalog).cost == 16
        assert store.get_servant("missing", catalog) is None
        assert store.upsert_servant(record(bond_level=14)).updated_at.endswith("+00:00")
        assert store.bulk_upsert_servants([record("3", rarity=3), record("4")]) == 2
        assert {s.sn for s in store.list_servants(catalog)} == {"1", "2", "3", "4"}
        assert store.increment_servant_bond("1", delta=5).bond_level == 15
        assert store.increment_servant_bond("missing", catalog=catalog) is None
        created = store.increment_servant_bond("2", catalog=catalog)
        assert created.owned and created.bond_level == 1
        with pytest.raises(ValueError):
            store.increment_servant_bond("2", delta=-1)
        defaults = {i.ce_id: i for i in store.list_bond_ces()}
        assert {i.ce_id for i in defaults.values() if i.owned} == {
            "lunchtime",
            "teatime",
            "portrait",
        }
        change = OwnedBondCe(ce_id="lunchtime", owned=False, mlb=False, count=3)
        saved = {i.ce_id: i for i in store.save_bond_ces([change])}
        assert saved["lunchtime"] == change
        assert saved["portrait"] == defaults["portrait"]
    finally:
        store.close()
    if not memory:
        reopened = RosterStore(path)
        try:
            assert reopened.get_servant("1").bond_level == 15
            assert not next(i for i in reopened.list_bond_ces() if i.ce_id == "lunchtime").owned
        finally:
            reopened.close()


def test_atlas_sync_merge_and_cache(tmp_path, catalog):
    raw = [
        {
            "id": 1,
            "name": "Atlas甲",
            "cost": 12,
            "attribute": "earth",
            "traits": [{"name": "alignmentGood"}, {"name": "divine"}],
            "extraAssets": {"faces": {"ascension": {"2": "second", "1": "first"}}},
        },
        {"id": 800100, "rarity": 4, "extraAssets": {"faces": {"ascension": {"2": "face"}}}},
        {"name": "no id"},
    ]
    path = tmp_path / "roster.db"
    store = RosterStore(path)
    cache = tmp_path / "cache" / "atlas.json"
    calls = []

    def fetch(url):
        calls.append(url)
        return raw

    try:
        store.upsert_servant(record(level=100, bond_level=12))
        assert sync_atlas_cn_metadata(store, cache_path=cache, url="offline", fetcher=fetch) == {
            "synced_count": 2,
            "source": "offline",
        }
        assert calls == ["offline"]
        assert json.loads(cache.read_text()) == raw
        assert store.atlas_meta_count() == 2
        s = store.get_servant("1", catalog)
        assert (s.cost, s.avatar_url, s.level, s.bond_level) == (12, "first", 100, 12)
        assert set(s.traits) == {"地", "善", "神性"}
        assert store.increment_servant_bond("800100") is None
    finally:
        store.close()
    store = RosterStore(path)
    try:
        assert store.get_servant("1", catalog).cost == 12
        assert store.get_servant("800100").cost == 0
    finally:
        store.close()
    assert parse_atlas_nice_servants(raw)["800100"]["avatar_url"] == "face"


def test_atomic_bond_increments():
    store = RosterStore(":memory:")
    try:
        store.upsert_servant(record())
        with ThreadPoolExecutor(max_workers=6) as executor:
            list(executor.map(lambda _: store.increment_servant_bond("1"), range(12)))
        assert store.get_servant("1").bond_level == 12
    finally:
        store.close()


def test_normal_locked_and_max_bond():
    servants = [
        record("dps", bond_level=15),
        record("locked", bond_level=10),
        record("a", bond_level=8),
        record("b", bond_level=9),
    ]
    (result,) = optimize_bond_teams(
        servants,
        [OwnedBondCe(ce_id="lunchtime")],
        request(
            required_servant_sns=("dps", "locked"),
            locked_ce_costs={"dps": 12},
            max_bond_level=8,
            max_cost=33,
        ),
    )
    assert {s.sn for s in result.slots} == {"dps", "locked", "a"}
    dps = next(s for s in result.slots if s.sn == "dps")
    assert dps.is_locked and dps.bond_gain == 0 and not dps.assigned_ce_ids
    assert result.total_cost == 33
    assert result.total_bond_gain == sum(s.bond_gain for s in result.slots)


def test_trait_synergy_and_support_filter():
    servants = [record(str(i), traits=("善", "秩序")) for i in range(5)]
    ces = [OwnedBondCe(ce_id="lunchtime"), OwnedBondCe(ce_id="inspection_report")]
    result = optimize_bond_teams(servants, ces, request(max_cost=27))[0]
    assert [ce for s in result.slots for ce in s.assigned_ce_ids] == ["inspection_report"]
    assert all(s.bonus_percent == 20 and s.matched_traits == ("善", "秩序") for s in result.slots)
    filtered = optimize_bond_teams(
        [record("1", traits=("善",)), record("2")],
        [],
        BondOptimizerRequest(support_required_traits=("善",)),
    )[0]
    assert [s.bonus_percent for s in filtered.slots] == [15, 0]


@pytest.mark.parametrize(("base", "expected"), [(200, "portrait"), (1500, "lunchtime")])
def test_flat_vs_percent(base, expected):
    result = optimize_bond_teams(
        [record()],
        [OwnedBondCe(ce_id="portrait"), OwnedBondCe(ce_id="lunchtime")],
        request(quest_base_bond=base),
    )[0]
    assert result.slots[0].assigned_ce_ids == (expected,)


def test_grand_modes_and_locked_reward_slot():
    servants = [
        record("1", is_grand=True),
        record("2", is_grand=True),
        record("3", servant_class="caster"),
    ]
    ces = [OwnedBondCe(ce_id="lunchtime", count=5)]
    single = optimize_bond_teams(
        servants,
        ces,
        request(
            battle_mode="grand_single",
            allowed_classes=("saber",),
            required_servant_sns=("1",),
            locked_ce_costs={"1": 12},
        ),
    )
    # Both eligible servants are Grand: a size-two team is infeasible in single mode.
    assert single == []
    servants[1] = record("2")
    single = optimize_bond_teams(
        servants,
        ces,
        request(
            battle_mode="grand_single",
            allowed_classes=("saber",),
            required_servant_sns=("1",),
            locked_ce_costs={"1": 12},
        ),
    )[0]
    assert len(single.slots) == 2 and sum(s.is_grand for s in single.slots) == 1
    assert single.slots[0].locked_ce_cost == 12
    assert single.slots[0].assigned_ce_ids == ("lunchtime",)
    servants = [record(str(i), is_grand=i < 2) for i in range(6)]
    many = optimize_bond_teams(
        servants,
        ces + [OwnedBondCe(ce_id="portrait", count=2)],
        request(battle_mode="grand_pillar", max_cost=200),
    )[0]
    # Use the same inventory for the strict mode comparison.
    one = optimize_bond_teams(
        servants,
        ces + [OwnedBondCe(ce_id="portrait", count=2)],
        request(battle_mode="grand_single", max_cost=200),
    )[0]
    assert sum(s.is_grand for s in one.slots) == 1
    assert sum(s.is_grand for s in many.slots) == 2
    assert many.total_bond_gain > one.total_bond_gain
    assert sum(len(s.assigned_ce_ids) for s in many.slots) == 7
    normal = optimize_bond_teams([record(is_grand=True)], ces, request())[0]
    assert not normal.slots[0].is_grand and len(normal.slots[0].assigned_ce_ids) == 1


def test_infeasible_and_request_validation():
    assert optimize_bond_teams([record()], [], request(max_cost=2)) == []
    assert optimize_bond_teams([], [], request()) == []
    assert optimize_bond_teams([record()], [], request(required_servant_sns=("missing",))) == []
    assert (
        optimize_bond_teams([record()], [], request(locked_ce_costs={"1": 12}, max_cost=10)) == []
    )
    assert request(required_servant_sns=("1",) * 7).required_servant_sns == ("1",)
    with pytest.raises(ValueError):
        request(required_servant_sns=tuple(map(str, range(6))))
    with pytest.raises(ValueError):
        request(locked_ce_costs={"1": -1})
    assert optimize_bond_teams([record(owned=False)], [], request()) == []
    assert optimize_bond_teams([record(owned=False)], [], request(only_owned=False))
    assert optimize_bond_teams([record()], [], request(excluded_servant_sns=("1",))) == []


def test_mlb_count_and_max_bond_bearer():
    ces = [
        OwnedBondCe(ce_id="lunchtime", mlb=False, count=2),
        OwnedBondCe(ce_id="trait_good", owned=False),
        OwnedBondCe(ce_id="portrait", count=0),
    ]
    result = optimize_bond_teams(
        [record("1", bond_level=15), record("2")], ces, request(required_servant_sns=("1",))
    )[0]
    assert [s.bonus_percent for s in result.slots] == [4, 4]
    assert result.slots[0].bond_gain == 0
    assert result.slots[0].assigned_ce_ids == ("lunchtime",)


def brute_force(servants, ces, req):
    """Independent exhaustive oracle including every bearer and Python rounding."""
    best = None
    for team in combinations(servants, min(5, len(servants))):
        for bearers in product(range(-1, len(team)), repeat=len(ces)):
            if any(bearers.count(i) > 1 for i in range(len(team))):
                continue
            cost = sum(s.cost for s in team) + sum(
                ce.cost for ce, b in zip(ces, bearers, strict=True) if b >= 0
            )
            if cost > req.max_cost:
                continue
            gain = 0
            for i, s in enumerate(team):
                pct = sum(
                    ce.bonus_percent
                    for ce, b in zip(ces, bearers, strict=True)
                    if b >= 0 and ce.applies_to(s, is_bearer=b == i)
                )
                flat = sum(
                    ce.bonus_flat
                    for ce, b in zip(ces, bearers, strict=True)
                    if b >= 0 and ce.applies_to(s, is_bearer=b == i)
                )
                if s.bond_level < 15:
                    gain += round(req.quest_base_bond * (1 + pct / 100) + flat)
            key = (-gain, cost, sum(s.bond_level for s in team))
            if best is None or key < best:
                best = key
    return best


@pytest.mark.parametrize("seed", range(12))
def test_exact_against_small_exhaustive_oracle(seed):
    rng = Random(seed)
    servants = [
        record(
            str(i),
            cost=rng.choice([0, 3, 7]),
            traits=(rng.choice(["善", "恶"]),),
            servant_class=rng.choice(["saber", "caster"]),
            bond_level=rng.randrange(9),
        )
        for i in range(6)
    ]
    ces = [
        BondCeDefinition(
            id=str(i),
            name=str(i),
            cost=rng.choice([0, 4, 9]),
            bonus_percent=rng.choice([2.5, 5, 10, 20]),
            bonus_flat=rng.choice([0, 5]),
            self_only=i == 0,
            required_traits=("善",) if i == 1 else (),
            required_classes=("saber",) if i == 2 else (),
        )
        for i in range(3)
    ]
    req = request(max_cost=35, quest_base_bond=rng.choice([815, 123, 200]), top_k=5)
    results = optimize_bond_teams(
        servants, [OwnedBondCe(ce_id=ce.id) for ce in ces], req, ce_catalog=ces
    )
    expected = brute_force(servants, ces, req)
    if expected is None:
        assert results == []
    else:
        best = results[0]
        assert (
            -best.total_bond_gain,
            best.total_cost,
            sum(s.bond_level for s in best.slots),
        ) == expected
        assert [r.rank for r in results] == list(range(1, len(results) + 1))
        assert len({frozenset(s.sn for s in r.slots) for r in results}) == len(results)


def test_large_roster_performance():
    servants = [
        record(
            str(i),
            cost=[3, 7, 12, 16][i % 4],
            rarity=[1, 3, 4, 5][i % 4],
            bond_level=i % 15,
            traits=[("善", "秩序"), ("恶", "混沌"), ("人", "王"), ("地", "神性")][i // 4 % 4],
        )
        for i in range(400)
    ]
    ces = [OwnedBondCe(ce_id=ce.id) for ce in DEFAULT_BOND_CE_CATALOG[:20]]
    start = perf_counter()
    results = optimize_bond_teams(servants, ces, request())
    elapsed = perf_counter() - start
    assert results and all(len(r.slots) == 5 and r.total_cost <= 113 for r in results)
    assert elapsed < 0.5, f"optimizer took {elapsed:.3f}s"


def test_domain_purity():
    root = Path(__file__).resolve().parents[2] / "src" / "fgo_maa" / "domain"
    forbidden = {"maa", "cv2", "numpy", "sqlite3", "fastapi", "urllib", "httpx"}
    for name in ("roster.py", "bond_optimizer.py"):
        tree = ast.parse((root / name).read_text())
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        assert not imports.intersection(forbidden)


def test_self_only_ce_placement_and_grand_override():
    ces = [
        BondCeDefinition(id="self", name="self", cost=0, bonus_percent=20, self_only=True),
        BondCeDefinition(id="team", name="team", cost=0, bonus_percent=10),
    ]
    servants = [record("locked", bond_level=15), record("alive", traits=("善",))]
    result = optimize_bond_teams(
        servants,
        [OwnedBondCe(ce_id=ce.id) for ce in ces],
        request(
            battle_mode="grand_pillar",
            grand_servant_sns=("alive",),
            required_servant_sns=("locked",),
            locked_ce_costs={"locked": 12},
        ),
        ce_catalog=ces,
    )[0]
    locked, alive = result.slots
    assert not locked.assigned_ce_ids and locked.bond_gain == 0
    assert alive.is_grand and set(alive.assigned_ce_ids) == {"self", "team"}
    assert alive.bonus_percent == 30
    assert alive.bond_gain == round(815 * 1.3)


def test_class_specific_ce_keeps_candidates_distinct():
    servants = [record(str(i), servant_class="saber" if i < 5 else "caster") for i in range(10)]
    ce = BondCeDefinition(
        id="class", name="class", cost=0, bonus_percent=20, required_classes=("caster",)
    )
    results = optimize_bond_teams(
        servants, [OwnedBondCe(ce_id="class")], request(), ce_catalog=[ce]
    )
    assert all(s.servant_class == "caster" for s in results[0].slots)
    assert len(results) == 5
    assert results[0].total_bond_gain == 5 * round(815 * 1.2)
    assert all(r.total_bond_gain == sum(s.bond_gain for s in r.slots) for r in results)
