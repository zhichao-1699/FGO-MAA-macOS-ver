"""Metadata parsing and lookup relevance, with optional full BBchannel data."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from fgo_maa.domain.game_data import (
    GameDataCatalog,
    MasterEquipMetadata,
    ServantMetadata,
    SkillTargetKind,
)
from fgo_maa.domain.plan import CardType


@pytest.fixture
def catalog():
    return GameDataCatalog.from_bbchannel_dicts(
        {
            "玛修·基列莱特": {
                "class": "Shielder",
                "star": 4,
                "SN": "800100",
                "NPcolor": "A",
                "skill_name": ["防御", "无敌", "嘲讽"],
                "skill_type": [0, 1, 0],
                "other_name": ["学妹"],
            },
            "King Protea": {
                "class": "AlterEgo",
                "star": 5,
                "SN": "230",
                "NPcolor": "B",
                "skill_type": [2, 3, 0],
                "other_name": ["帝王花"],
            },
            "Quick": {"class": "Assassin", "star": 1, "NPcolor": "Q"},
            "Unknown": {"class": "Beast", "star": 0, "NPcolor": "?"},
        },
        {"战斗服": {"SN": 0, "skill_name": ["强化", "眩晕", "换人"], "skill_type": [0, 0, 2]}},
    )


def test_bbchannel_parsing_and_aliases(catalog):
    mash = catalog.find_servant(" 学 妹 ")
    assert mash.name == "玛修·基列莱特" and mash.np_color == CardType.ARTS
    assert mash.servant_class == "Shielder" and mash.rarity == 4
    assert mash.skill_names == ("防御", "无敌", "嘲讽")
    assert mash.skill_target_kinds == (
        SkillTargetKind.SELF_OR_PARTY,
        SkillTargetKind.SINGLE_ALLY,
        SkillTargetKind.SELF_OR_PARTY,
    )
    assert catalog.find_servant("800100") == mash
    king = catalog.find_servant("帝王花")
    assert king.np_color == CardType.BUSTER
    assert king.skill_target_kinds[:2] == (SkillTargetKind.ORDER_CHANGE, SkillTargetKind.SPECIAL)
    assert catalog.find_servant(" king\tPROTEA ") == king
    assert catalog.find_servant("quick").np_color == CardType.QUICK
    assert catalog.find_servant("unknown").np_color is None
    equip = catalog.find_master_equip("战 斗 服")
    assert equip.sn == 0 and equip.skill_target_kinds[2] == SkillTargetKind.ORDER_CHANGE
    assert catalog.find_master_equip("0") == equip
    assert catalog.find_master_equip("斗") == equip
    assert catalog.find_master_equip(" ") is None
    assert catalog.find_master_equip("missing") is None


@pytest.mark.parametrize(
    "query,index,expected",
    [
        ("学妹", 1, False),
        ("学妹", 2, True),
        ("帝王花", 1, None),
        ("帝王花", 2, None),
        ("学妹", 0, None),
        ("学妹", 4, None),
        ("missing", 1, None),
        ("Quick", 1, None),
    ],
)
def test_skill_needs_target(catalog, query, index, expected):
    assert catalog.skill_needs_target(query, index) is expected


def test_relevance_and_stable_ties():
    def servant(name, aliases=(), sn=""):
        return ServantMetadata(name=name, servant_class="Saber", rarity=5, aliases=aliases, sn=sn)

    items = [
        servant("xAbcx"),
        servant("Abc One"),
        servant("Alias", ("ABC",)),
        servant("Abc"),
        servant("Abc Two"),
        servant("Serial", sn="abc"),
    ]
    catalog = GameDataCatalog(items)
    assert catalog.find_servant("ABC") == items[3]
    assert catalog.search_servants("abc") == (items[3], items[2], items[1], items[4], items[0])
    assert catalog.search_servants("abc", limit=2) == (items[3], items[2])
    assert GameDataCatalog([items[0], items[2], items[5]]).find_servant("abc") == items[2]
    assert GameDataCatalog([items[0], items[5]]).find_servant("abc") == items[5]
    assert GameDataCatalog([items[0]]).find_servant("abc") == items[0]
    for query in ("", " \t", "unmatched"):
        assert catalog.find_servant(query) is None
        assert catalog.search_servants(query) == ()
    assert catalog.search_servants("abc", limit=0) == ()
    assert catalog.search_servants("abc", limit=-1) == ()


def test_json_files_and_standard_fields(tmp_path, catalog):
    servants = {s.name: s.model_dump(mode="json") for s in catalog.servants}
    equips = {s.name: s.model_dump(mode="json") for s in catalog.master_equips}
    servant_path, master_path = tmp_path / "servants.json", tmp_path / "master.json"
    servant_path.write_text(json.dumps(servants), encoding="utf-8-sig")
    master_path.write_text(json.dumps(equips), encoding="utf-8")
    loaded = GameDataCatalog.from_bbchannel_files(servant_path, master_path)
    assert loaded.servants == catalog.servants and loaded.master_equips == catalog.master_equips
    assert GameDataCatalog.from_bbchannel_files().servants == ()
    assert GameDataCatalog.from_bbchannel_files(master_path=master_path).master_equips
    assert GameDataCatalog.from_bbchannel_dicts().find_servant("anything") is None


def test_real_bbchannel():
    root = Path(__file__).resolve().parents[2] / "refs/BBC/BBchannel"
    servant_path, master_path = root / "servant_info_CH.json", root / "master_info.json"
    if not servant_path.exists() or not master_path.exists():
        pytest.skip("BBchannel reference files unavailable")
    catalog = GameDataCatalog.from_bbchannel_files(servant_path, master_path)
    assert len(catalog.servants) > 300 and len(catalog.master_equips) > 10
    for query in ("摩根", "光之高扬斯卡娅", "学妹", "帝王花"):
        assert catalog.find_servant(query) is not None
    assert catalog.find_master_equip("魔术礼装·迦勒底战斗服") is not None


def test_immutable_metadata(catalog):
    with pytest.raises(ValidationError):
        catalog.servants[0].name = "changed"
    with pytest.raises(ValidationError):
        MasterEquipMetadata(name="test").sn = 1
    with pytest.raises(ValidationError):
        ServantMetadata(name="test", servant_class="Saber", rarity=6)
