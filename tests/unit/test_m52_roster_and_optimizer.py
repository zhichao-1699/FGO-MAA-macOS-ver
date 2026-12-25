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
    defaults = dict(
        quest_base_bond=815,
        support_bond_bonus_pct=0,
        enable_frontline_bonus=False,
        enable_bond15_bonus=False,
    )
    defaults.update(kwargs)
    return BondOptimizerRequest(**defaults)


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
    assert len(DEFAULT_BOND_CE_CATALOG) >= 17
    assert all(
        not (ce.cost == 12 and ce.bonus_percent <= 2.5 and ce.bonus_flat == 0)
        for ce in DEFAULT_BOND_CE_CATALOG
    )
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


def test_chaldea_v4_nested_cur_collection_no_and_bond_ces():
    from fgo_maa.domain.game_data import GameDataCatalog, ServantMetadata
    from fgo_maa.domain.roster import parse_chaldea_bond_ces_json

    cat = GameDataCatalog(
        servants=(
            ServantMetadata(
                sn="800100",
                collection_no=1,
                name="玛修·基列莱特",
                servant_class="Shielder",
                rarity=4,
            ),
            ServantMetadata(
                sn="100100",
                collection_no=2,
                name="阿尔托莉雅·潘德拉贡",
                servant_class="Saber",
                rarity=5,
            ),
            ServantMetadata(
                sn="200200",
                collection_no=12,
                name="吉尔伽美什",
                servant_class="Archer",
                rarity=5,
            ),
            ServantMetadata(
                sn="500100",
                collection_no=67,
                name="未持有测试",
                servant_class="Caster",
                rarity=5,
            ),
        )
    )
    payload = {
        "version": 4,
        "curUserKey": 0,
        "users": [
            {
                "name": "Gudako",
                "servants": {
                    "1": {
                        "cur": {
                            "favorite": True,
                            "ascension": 4,
                            "skills": [10, 10, 10],
                            "appendSkills": [10, 10, 10, 10, 10],
                            "grail": 2,
                            "fouAtk3": 20,
                            "fouHp3": 20,
                            "fouAtk": 0,
                            "fouHp": 0,
                            "bondLimit": 15,
                            "npLv": 3,
                        },
                        "bond": 15,
                        "grandSvt": False,
                    },
                    "2": {
                        "cur": {
                            "favorite": True,
                            "ascension": 4,
                            "skills": [10, 10, 10],
                            "appendSkills": [0, 10, 0, 10, 10],
                            "grail": 5,
                            "fouAtk3": 20,
                            "fouHp3": 20,
                            "fouAtk": 50,
                            "fouHp": 50,
                            "bondLimit": 11,
                            "npLv": 3,
                        },
                        "bond": 11,
                        "grandSvt": False,
                    },
                    "12": {
                        "cur": {
                            "favorite": True,
                            "ascension": 4,
                            "skills": [10, 10, 10],
                            "appendSkills": [0, 10, 0, 10, 10],
                            "grail": 5,
                            "fouAtk3": 20,
                            "fouHp3": 20,
                            "fouAtk": 50,
                            "fouHp": 50,
                            "bondLimit": 11,
                            "npLv": 3,
                        },
                        "bond": 10,
                        "grandSvt": True,
                    },
                    "67": {
                        "cur": {
                            "favorite": False,
                            "ascension": 0,
                            "skills": [1, 1, 1],
                            "appendSkills": [0, 0, 0, 0, 0],
                            "grail": 0,
                            "fouAtk3": 20,
                            "fouHp3": 20,
                            "bondLimit": 10,
                            "npLv": 1,
                        },
                        "bond": 0,
                        "grandSvt": False,
                    },
                    # Future JP-only unowned placeholder not in CN catalog -> skipped cleanly
                    "480": {
                        "cur": {"favorite": False, "ascension": 0, "npLv": 1, "bondLimit": 10},
                        "bond": 0,
                        "grandSvt": False,
                    },
                },
                "craftEssences": {
                    "330": {"status": 2, "lv": 15, "limitCount": 4},
                    "910": {"status": 2, "lv": 15, "limitCount": 1},
                },
            }
        ],
    }

    parsed = parse_chaldea_roster_json(payload, cat)
    assert [s.sn for s in parsed] == ["800100", "100100", "200200", "500100"]
    by_sn = {s.sn: s for s in parsed}

    mash = by_sn["800100"]
    assert mash.owned is True and mash.level == 90 and mash.cost == 0
    assert mash.bond_level == 15 and mash.bond_capped is True
    assert mash.fou_atk == 1000 and mash.skills == (10, 10, 10)

    artoria = by_sn["100100"]
    assert artoria.owned is True and artoria.level == 100 and artoria.np_level == 3
    assert artoria.bond_level == 11 and artoria.bond_capped is True
    assert artoria.fou_atk == 2000 and artoria.appends == (0, 10, 0, 10, 10)

    gil = by_sn["200200"]
    assert gil.is_grand is True and gil.grand_class == "Archer"
    assert gil.bond_level == 10 and gil.bond_capped is False  # bondLimit=11 unlocked!

    unowned = by_sn["500100"]
    assert unowned.owned is False

    ces = parse_chaldea_bond_ces_json(payload, {9401970: 330, 9403520: 910, 9400970: 99})
    ce_map = {c.ce_id: c for c in ces}
    assert ce_map["lunchtime"].owned is True and ce_map["lunchtime"].mlb is True
    assert ce_map["teatime"].owned is True and ce_map["teatime"].mlb is False
    assert ce_map["portrait"].owned is False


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
        BondOptimizerRequest(
            support_required_traits=("善",),
            enable_frontline_bonus=False,
            enable_bond15_bonus=False,
        ),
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
    """Independent exhaustive oracle including every bearer and FGO floor truncation."""
    import math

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
                    gain += math.floor(req.quest_base_bond * (1 + pct / 100) + 1e-9) + flat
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
    assert results and all(len(r.slots) == 5 and r.total_cost <= 117 for r in results)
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
    assert alive.bond_gain == int(815 * 1.3)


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
    assert results[0].total_bond_gain == 5 * int(815 * 1.2)
    assert all(r.total_bond_gain == sum(s.bond_gain for s in r.slots) for r in results)


def test_real_fgo_bond_rules_frontline_bond15_mash_and_capped():
    """Verify real FGO 2-multiplier rules: frontline +20%, support frontline +4%,
    Bond 15 +25% stacking (0 self gain), capped bond 10/11 = 0,
    Part 2 Mash +20% & Paladin Cost 16, and manually locked specific Bond CE."""
    servants = [
        record("b15", bond_level=15, cost=16),
        record("cap10", bond_level=10, cost=12, bond_capped=True),
        record("800100", name="玛修·基列莱特", servant_class="Shielder", cost=0, bond_level=8),
        record("s1", bond_level=5, cost=7, traits=("秩序", "善")),
        record("s2", bond_level=6, cost=7, traits=("秩序", "善")),
    ]
    ces = [OwnedBondCe(ce_id="lunchtime"), OwnedBondCe(ce_id="inspection_report")]

    # Case 1: Support in frontline (slot 2), Mash Part-2 Paladin (Cost 16),
    # b15 in backline slot 5, cap10 in backline slot 6, s1 locked with lunchtime.
    req = BondOptimizerRequest(
        quest_base_bond=1000,
        max_cost=120,
        support_slot=2,
        slot_assignments={1: "s1", 3: "s2", 4: "800100", 5: "b15", 6: "cap10"},
        locked_ce_ids={"s1": "lunchtime"},
        support_bond_bonus_pct=15.0,
        enable_frontline_bonus=True,
        enable_bond15_bonus=True,
        part2_main_quest_mash=True,
        mash_paladin_cost=True,
    )
    (rec,) = optimize_bond_teams(servants, ces, req)
    by_sn = {s.sn: s for s in rec.slots}
    # Capped servants (Bond 15 & bond_capped Bond 10) MUST earn 0 bond.
    assert by_sn["b15"].bond_gain == 0 and by_sn["b15"].is_capped is True
    assert by_sn["cap10"].bond_gain == 0 and by_sn["cap10"].is_capped is True
    # Mash Paladin cost must be 16 (not 0).
    assert by_sn["800100"].servant_cost == 16
    # Verified FGO 2-step formula:
    #   Step 1 (position multiplier): frontline +20% + support frontline +4% = +24% (backline +4%)
    #   Step 2 (upFriendship additive bucket): CEs + Bond 15 (+25%) + Part 2 Mash (+20%)
    # For s1/s2 (frontline): stage = floor(1000 * 1.24) = 1240;
    #   up_pct = 15%(sup) + 10%(lunch) + 20%(inspect) + 25%(b15) + 20%(Mash) = 90%.
    assert by_sn["s1"].party_bonus_percent == 24.0
    assert by_sn["s1"].ce_bonus_percent == 90.0
    assert by_sn["s1"].bond_gain == int(1240 * 1.90)
    assert by_sn["s1"].locked_ce_id == "lunchtime"
    # For Mash (backline): stage = floor(1000 * 1.04) = 1040;
    #   up_pct = 15% (support) + 10% (lunchtime) + 25% (b15) + 20% (Mash) = 70%.
    assert by_sn["800100"].party_bonus_percent == 4.0
    assert by_sn["800100"].ce_bonus_percent == 70.0
    assert by_sn["800100"].bond_gain == int(1040 * 1.70)
    assert rec.total_bond_gain == sum(s.bond_gain for s in rec.slots)

    # Case 2: Candidate exclusions by exact bond level (e.g. exclude 9 and 10..15).
    pool_svts = [
        record("a8", bond_level=8),
        record("a9", bond_level=9),
        record("a10", bond_level=10),
        record("a11", bond_level=11),
    ]
    rec2 = optimize_bond_teams(
        pool_svts,
        [],
        BondOptimizerRequest(
            quest_base_bond=1000,
            excluded_bond_levels=(9, 10, 11, 12, 13, 14, 15),
        ),
    )[0]
    assert [s.sn for s in rec2.slots] == ["a8"]

    # Case 3: Performance with real FGO rules enabled on 400 servants (<0.5s).
    big = [
        record(
            str(i),
            cost=[3, 7, 12, 16][i % 4],
            rarity=[1, 3, 4, 5][i % 4],
            bond_level=i % 15,
            traits=[("善", "秩序"), ("恶", "混沌"), ("人", "王"), ("地", "神性")][i // 4 % 4],
        )
        for i in range(400)
    ]
    all_ces = [OwnedBondCe(ce_id=ce.id) for ce in DEFAULT_BOND_CE_CATALOG[:20]]
    t0 = perf_counter()
    big_res = optimize_bond_teams(big, all_ces, BondOptimizerRequest(quest_base_bond=4748))
    dt = perf_counter() - t0
    assert big_res and len(big_res[0].slots) == 5
    assert dt < 0.5, f"real-FGO optimizer took {dt:.3f}s"


def test_bond_optimizer_locked_ce_inventory_and_top_k_expansion() -> None:
    servants = [record(f"s{i}", cost=3, rarity=1, bond_level=0) for i in range(1, 10)]
    # 1. Locking an unowned or over-quota Bond CE must fail loudly instead of fabricating yield
    with pytest.raises(ValueError, match="exceeds owned count"):
        optimize_bond_teams(
            servants[:2],
            [OwnedBondCe(ce_id="lunchtime", owned=False, count=0)],
            BondOptimizerRequest(locked_ce_ids={"s1": "lunchtime"}),
        )
    with pytest.raises(ValueError, match="exceeds owned count"):
        optimize_bond_teams(
            servants[:2],
            [OwnedBondCe(ce_id="lunchtime", owned=True, count=1)],
            BondOptimizerRequest(locked_ce_ids={"s1": "lunchtime", "s2": "lunchtime"}),
        )
    with pytest.raises(ValueError, match="Unknown bond CE"):
        optimize_bond_teams(
            servants[:2],
            [],
            BondOptimizerRequest(locked_ce_ids={"s1": "nonexistent_ce"}),
        )

    # 2. Locking 4 slots with 5 equivalent candidates now consolidates into 1 entry
    #    and surfaces all 4 equivalent substitutes in Slot 5's equivalent_servants!
    recs = optimize_bond_teams(
        servants,
        [],
        BondOptimizerRequest(
            required_servant_sns=("s1", "s2", "s3", "s4"),
            top_k=5,
        ),
    )
    assert len(recs) == 1
    fifth_slot = next(sl for sl in recs[0].slots if not sl.is_locked)
    equiv_sns = {eq.sn for eq in fifth_slot.equivalent_servants}
    assert equiv_sns == {"s5", "s6", "s7", "s8", "s9"} - {fifth_slot.sn}

    # 3. Grand Reward Bonus CE slot MUST have 0 Cost (only Normal CE slot consumes party Cost)
    grand_svt = record("g1", cost=16, rarity=5, bond_level=5, is_grand=True)
    ces = [
        OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="portrait", owned=True, mlb=True, count=1),
    ]
    # 3a: Grand servant with locked Black Grail (Cost 12) + Lunchtime (Cost 12) in Reward slot ->
    # total cost = 16 (servant) + 12 (Black Grail) + 0 (Reward Lunchtime) = 28 (fits max_cost=28!)
    (rec_locked,) = optimize_bond_teams(
        [grand_svt],
        ces,
        BondOptimizerRequest(
            battle_mode="grand_single",
            max_cost=28,
            required_servant_sns=("g1",),
            locked_ce_costs={"g1": 12},
            locked_ce_names={"g1": "黑之圣杯"},
        ),
    )
    assert rec_locked.total_cost == 28
    assert rec_locked.slots[0].locked_ce_cost == 12
    assert rec_locked.slots[0].ce_cost == 0
    assert rec_locked.slots[0].reward_ce_id == "lunchtime"

    # 3b: Grand servant with NO locked CE gets Lunchtime (Cost 12) in 0-cost Reward slot
    # and Portrait (Cost 5) in paid Normal slot -> total cost = 16 + 5 = 21 (fits max_cost=21!)
    (rec_dual,) = optimize_bond_teams(
        [grand_svt],
        ces,
        BondOptimizerRequest(
            battle_mode="grand_single",
            max_cost=21,
            required_servant_sns=("g1",),
        ),
    )
    assert rec_dual.total_cost == 21
    assert rec_dual.slots[0].ce_cost == 5
    assert rec_dual.slots[0].reward_ce_id == "lunchtime"
    assert set(rec_dual.slots[0].assigned_ce_ids) == {"lunchtime", "portrait"}


def test_auto_support_ce_and_all_five_locked_exact_two_step_formula() -> None:
    """Verify exact 2-step FGO math (57,098 benchmark), all-5-locked no-crash,
    auto Support CE selection (1 in normal, 2 distinct in Grand), and all 10 Portrait IDs."""
    from fgo_maa.domain.roster import parse_chaldea_bond_ces_json

    # 1. Any of the 10 Heroic Spirit Portrait IDs (e.g. Artoria Portrait 9400980 -> cno 100) syncs!
    ces_parsed = parse_chaldea_bond_ces_json(
        {"users": [{"craftEssences": {"100": {"status": 2, "lv": 1, "limitCount": 0}}}]},
        {9400970: 99, 9400980: 100},
    )
    assert next(c for c in ces_parsed if c.ce_id == "portrait").owned is True

    # 2. Exact 2-step FGO benchmark: base=5436, support in slot 3 (Teatime +15% & Lunchtime +10%),
    #    Enkidu (Grand, front) + Eresh (front) + Cu Alter (back) + Euryale (back) + Mash (Grand B15)
    servants = [
        record(
            "300800",
            name="恩奇都",
            servant_class="Lancer",
            cost=16,
            bond_level=10,
            is_grand=True,
            traits=("拥有灵衣之人",),
        ),
        record(
            "303200",
            name="埃列什基伽勒",
            servant_class="Lancer",
            cost=16,
            bond_level=8,
            traits=("拥有灵衣之人", "恶", "混沌"),
        ),
        record(
            "702000",
            name="库·丘林〔Alter〕",
            servant_class="Berserker",
            cost=16,
            bond_level=8,
            traits=("拥有灵衣之人", "恶", "混沌"),
        ),
        record(
            "201200",
            name="尤瑞艾莉",
            servant_class="Archer",
            cost=7,
            bond_level=6,
            traits=("拥有灵衣之人", "混沌"),
        ),
        record(
            "800100",
            name="玛修·基列莱特",
            servant_class="Shielder",
            cost=0,
            bond_level=15,
            bond_capped=True,
            is_grand=True,
        ),
    ]
    ces = [
        OwnedBondCe(ce_id=cid, owned=True, mlb=True, count=1)
        for cid in (
            "lunchtime",
            "teatime",
            "portrait",
            "sincere_stitch",
            "alien_god",
            "people_of_chaldea",
        )
    ]

    # Fixed support: Teatime +15% & Lunchtime +10% (all 5 locked -> needed == 0 must not crash!)
    (rec_fixed,) = optimize_bond_teams(
        servants,
        ces,
        BondOptimizerRequest(
            battle_mode="grand_pillar",
            max_cost=117,
            quest_base_bond=5436,
            support_slot=3,
            slot_assignments={1: "300800", 2: "303200", 4: "702000", 5: "201200", 6: "800100"},
            support_ce_id="teatime",
            support_second_ce_id="lunchtime",
            enable_frontline_bonus=True,
            enable_bond15_bonus=True,
            part2_main_quest_mash=True,
            mash_paladin_cost=False,
        ),
    )
    assert rec_fixed.total_bond_gain == 57098
    assert rec_fixed.support_ce_id == "teatime"
    assert rec_fixed.support_second_ce_id == "lunchtime"

    # Auto support: picks TWO +20% CEs matching all/most alive servants (beats Teatime + Lunchtime!)
    (rec_auto,) = optimize_bond_teams(
        servants,
        ces,
        BondOptimizerRequest(
            battle_mode="grand_pillar",
            max_cost=117,
            quest_base_bond=5436,
            support_slot=3,
            slot_assignments={1: "300800", 2: "303200", 4: "702000", 5: "201200", 6: "800100"},
            support_ce_auto=True,
            support_second_ce_auto=True,
            enable_frontline_bonus=True,
            enable_bond15_bonus=True,
            part2_main_quest_mash=True,
            mash_paladin_cost=False,
        ),
    )
    assert rec_auto.total_bond_gain > rec_fixed.total_bond_gain
    assert rec_auto.support_ce_id and rec_auto.support_second_ce_id
    assert rec_auto.support_ce_id != rec_auto.support_second_ce_id
    assert rec_auto.support_ce_id == "sincere_stitch"  # matches all 4 alive (+20% each!)

    # 3. Preview override: unchecking "已满绊" overrides roster bond_capped=True
    capped_svt = record("cap11", bond_level=11, bond_capped=True, cost=16)
    (rec_capped,) = optimize_bond_teams(
        [capped_svt],
        [],
        BondOptimizerRequest(
            quest_base_bond=1000,
            required_servant_sns=("cap11",),
            support_bond_bonus_pct=0.0,
            enable_frontline_bonus=False,
        ),
    )
    assert rec_capped.slots[0].is_capped is True and rec_capped.slots[0].bond_gain == 0

    (rec_uncapped,) = optimize_bond_teams(
        [capped_svt],
        [],
        BondOptimizerRequest(
            quest_base_bond=1000,
            required_servant_sns=("cap11",),
            capped_bond_levels=(10, 11, 12, 13, 14, 15),
            uncapped_servant_sns=("cap11",),
            support_bond_bonus_pct=0.0,
            enable_frontline_bonus=False,
        ),
    )
    assert rec_uncapped.slots[0].is_capped is False and rec_uncapped.slots[0].bond_gain == 1000


def test_capture_parser_and_bond_to_next() -> None:
    import base64
    import json

    from fgo_maa.domain.roster import compute_bond_to_next, parse_fgo_capture_response

    payload = {
        "cache": {
            "replaced": {
                "userSvtCollection": [
                    {
                        "svtId": "301300",
                        "status": 2,
                        "friendship": 1349224,
                        "friendshipRank": 9,
                        "friendshipExceedCount": 0,
                    },
                    {
                        "svtId": "704700",
                        "status": 2,
                        "friendship": 8460000,
                        "friendshipRank": 15,
                        "friendshipExceedCount": 5,
                    },
                    {
                        "svtId": "100100",
                        "status": 1,
                        "friendship": 0,
                        "friendshipRank": 0,
                        "friendshipExceedCount": 0,
                    },
                ],
                "userSvt": [
                    {
                        "id": "1001",
                        "svtId": "301300",
                        "lv": "90",
                        "treasureDeviceLv1": "2",
                        "skillLv1": "10",
                        "skillLv2": "9",
                        "skillLv3": "10",
                        "adjustAtk": "100",
                        "adjustHp": "100",
                    },
                    {
                        "id": "2001",
                        "svtId": "704700",
                        "lv": "120",
                        "treasureDeviceLv1": "5",
                        "skillLv1": "10",
                        "skillLv2": "10",
                        "skillLv3": "10",
                        "adjustAtk": "200",
                        "adjustHp": "200",
                    },
                    {"id": "9001", "svtId": "9401970", "limitCount": "4"},
                    {"id": "9002", "svtId": "9311450", "limitCount": "0"},
                ],
                "userSvtStorage": [
                    {
                        "id": "1002",
                        "svtId": "301300",
                        "lv": "1",
                        "treasureDeviceLv1": "1",
                        "skillLv1": "1",
                        "skillLv2": "1",
                        "skillLv3": "1",
                        "adjustAtk": "0",
                        "adjustHp": "0",
                    }
                ],
                "userSvtAppendPassiveSkill": [
                    {"svtId": "704700", "unlockNums": [101, 103, 104]},
                    {"svtId": "301300", "unlockNums": [101]},
                ],
                "userSvtAppendPassiveSkillLv": [
                    {
                        "userSvtId": "2001",
                        "appendPassiveSkillNums": [101, 103, 104],
                        "appendPassiveSkillLvs": [10, 10, 8],
                    }
                ],
                "userSvtGrand": [{"svtId": "704700", "grandSvt": 1}],
            }
        }
    }
    b64_raw = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    url_b64 = b64_raw.replace("=", "%3D")
    svts, ces = parse_fgo_capture_response(url_b64)
    by_sn = {s.sn: s for s in svts}
    assert set(by_sn.keys()) == {"301300", "704700"}
    sca = by_sn["301300"]
    assert sca.level == 90 and sca.np_level == 2 and sca.skills == (10, 9, 10)
    assert sca.appends == (0, 1, 0, 0, 0)
    assert sca.fou_atk == 1000 and sca.fou_hp == 1000
    assert sca.bond_level == 9 and sca.bond_limit == 10 and not sca.bond_capped
    assert sca.bond_points == 1349224
    growth_sca = [0] * 9 + [1705000, 2795000, 4025000, 5385000, 6885000, 8525000]
    assert compute_bond_to_next(sca.bond_level, sca.bond_points, growth_sca) == 355776

    hd = by_sn["704700"]
    assert hd.level == 120 and hd.np_level == 5 and hd.is_grand
    assert hd.appends == (0, 10, 0, 10, 8)
    assert hd.bond_level == 15 and hd.bond_limit == 15 and hd.bond_capped
    assert compute_bond_to_next(hd.bond_level, hd.bond_points, growth_sca) == 0

    ce_map = {c.ce_id: c for c in ces}
    assert ce_map["lunchtime"].owned and ce_map["lunchtime"].mlb
    assert ce_map["heroic_apex"].owned and ce_map["heroic_apex"].mlb


def test_bond_optimizer_equivalence_merge_shared_multi_slot_and_ce_swaps() -> None:
    servants = [
        record(
            f"eq{i}",
            name=f"等价{i}",
            servant_class="Rider",
            rarity=3,
            cost=7,
            bond_level=5,
            traits=("混沌", "恶", "拥有灵衣之人"),
        )
        for i in range(1, 8)
    ]
    ces = [
        OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="holmes", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="gran_cavallo", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="dinnertime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="snowless_night", owned=True, mlb=True, count=1),
    ]
    recs = optimize_bond_teams(
        servants,
        ces,
        BondOptimizerRequest(
            battle_mode="normal",
            max_cost=59,
            quest_base_bond=2000,
            support_slot=3,
            support_ce_auto=True,
            top_k=5,
        ),
    )
    assert len(recs) == 1
    rec = recs[0]
    primary_sns = {sl.sn for sl in rec.slots}
    remaining_sns = {s.sn for s in servants} - primary_sns
    assert len(remaining_sns) == 2
    for sl in rec.slots:
        assert {eq.sn for eq in sl.equivalent_servants} == remaining_sns
    assert rec.equivalent_ce_swaps
    alt_ids = {a.ce_id for sw in rec.equivalent_ce_swaps for a in sw.alternative_ces}
    assert {"gran_cavallo", "dinnertime", "snowless_night"}.issubset(alt_ids)
    assert len(rec.equivalent_support_pairs) == 3

