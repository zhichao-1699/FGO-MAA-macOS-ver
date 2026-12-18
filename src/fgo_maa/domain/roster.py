"""Offline roster models, bond CE definitions and Chaldea box import."""

from collections.abc import Mapping, Sequence
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fgo_maa.domain.game_data import GameDataCatalog


def default_servant_cost(rarity: int, sn: str = "") -> int:
    if sn in {"800100", "800101"}:
        return 0
    return {5: 16, 4: 12, 3: 7, 2: 4, 1: 3, 0: 4}.get(rarity, 12)


ATLAS_TRAIT_TO_CN: dict[str, str] = {
    "human": "人",
    "attributehuman": "人",
    "earth": "地",
    "attributeearth": "地",
    "sky": "天",
    "attributesky": "天",
    "star": "星",
    "attributestar": "星",
    "beast": "兽",
    "attributebeast": "兽",
    "divine": "神性",
    "king": "王",
    "dragon": "龙",
    "demonic": "魔性",
    "havinganimalscharacteristics": "兽科从者",
    "hascostume": "拥有灵衣之人",
    "livinghuman": "活在当下的人类",
    "mechanical": "机械",
    "genderfemale": "女性",
    "gendermale": "男性",
    "humanoid": "人型",
    "saberface": "阿尔托莉雅脸",
    "roundtableknight": "圆桌骑士",
    "argonaut": "阿尔戈号相关人员",
    "servant": "从者",
    "brynhildsbeloved": "所爱之人",
    "hominidaeservant": "人类",
    "roman": "罗马",
    "genji": "源氏",
    "childservant": "孩童从者",
    "summermodeservant": "泳装",
    "faerie": "妖精",
    "threattohumanity": "人类威胁",
    "existenceoutsidethedomain": "领域外生命",
    "fatestaynight": "FSN从者",
}
for _key, _value in {
    "lawful": "秩序",
    "chaotic": "混沌",
    "neutral": "中立",
    "good": "善",
    "evil": "恶",
    "balanced": "中庸",
    "madness": "狂",
    "summer": "夏",
}.items():
    ATLAS_TRAIT_TO_CN[_key] = ATLAS_TRAIT_TO_CN[f"alignment{_key}"] = _value


def normalize_atlas_traits(raw_traits: Sequence[Any], attribute: str = "") -> tuple[str, ...]:
    traits = set()
    for raw in (*raw_traits, attribute):
        name = raw.get("name", "") if isinstance(raw, Mapping) else raw
        if not isinstance(name, str):
            continue
        name = name.strip()
        translated = ATLAS_TRAIT_TO_CN.get(name.casefold())
        if translated:
            traits.add(translated)
        elif any("\u4e00" <= char <= "\u9fff" for char in name):
            traits.add(name)
    return tuple(sorted(traits))


SkillLevel = Annotated[int, Field(ge=1, le=10)]
AppendLevel = Annotated[int, Field(ge=0, le=10)]


class OwnedServantRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sn: str = Field(min_length=1)
    name: str
    servant_class: str = ""
    rarity: int = Field(default=5, ge=0, le=5)
    cost: int = Field(default=16, ge=0, le=20)
    owned: bool = False
    level: int = Field(default=1, ge=1, le=120)
    np_level: int = Field(default=1, ge=1, le=5)
    bond_level: int = Field(default=0, ge=0, le=15)
    skills: tuple[SkillLevel, SkillLevel, SkillLevel] = (1, 1, 1)
    appends: tuple[AppendLevel, AppendLevel, AppendLevel, AppendLevel, AppendLevel] = (0,) * 5
    fou_atk: int = Field(default=0, ge=0, le=2000)
    fou_hp: int = Field(default=0, ge=0, le=2000)
    is_grand: bool = False
    grand_class: str = ""
    traits: tuple[str, ...] = ()
    avatar_url: str = ""
    updated_at: str = ""

    @field_validator("sn")
    @classmethod
    def nonblank_sn(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("sn must not be blank")
        return value


SEVEN_KNIGHT_CLASSES: tuple[str, ...] = (
    "Saber",
    "Archer",
    "Lancer",
    "Rider",
    "Caster",
    "Assassin",
    "Berserker",
)


def _ce_icon(atlas_id: int) -> str:
    return f"https://static.atlasacademy.io/CN/Faces/f_{atlas_id}0.png"


class BondCeDefinition(BaseModel, frozen=True):
    id: str
    name: str
    cost: int = Field(ge=0, le=20)
    atlas_id: int = 0
    icon_url: str = ""
    bonus_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    bonus_flat: int = Field(default=0, ge=0, le=500)
    non_mlb_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    non_mlb_flat: int = Field(default=0, ge=0, le=500)
    required_traits: tuple[str, ...] = ()  # OR match (any trait matches)
    required_all_traits: tuple[str, ...] = ()  # AND match (all traits must match)
    required_classes: tuple[str, ...] = ()
    self_only: bool = False
    note: str = ""

    def effective_percent(self, mlb: bool) -> float:
        return self.bonus_percent if mlb else self.non_mlb_percent

    def effective_flat(self, mlb: bool) -> int:
        return self.bonus_flat if mlb else self.non_mlb_flat

    def applies_to(self, servant: OwnedServantRecord, *, is_bearer: bool) -> bool:
        allowed_cls = {c.casefold() for c in self.required_classes}
        return (
            (not self.self_only or is_bearer)
            and (not allowed_cls or servant.servant_class.casefold() in allowed_cls)
            and (not self.required_traits or any(t in servant.traits for t in self.required_traits))
            and (
                not self.required_all_traits
                or all(t in servant.traits for t in self.required_all_traits)
            )
        )


# Authentic CN FGO permanent Bond Bonus CEs (verified against Atlas Academy CN nice_equip.json).
DEFAULT_BOND_CE_CATALOG: tuple[BondCeDefinition, ...] = (
    # Universal % & Flat Bond CEs
    BondCeDefinition(
        id="lunchtime",
        name="迦勒底午餐时光",
        cost=12,
        atlas_id=9401970,
        icon_url=_ce_icon(9401970),
        bonus_percent=10,
        non_mlb_percent=2,
        note="全员牵绊 +10%（未满破 +2%）",
    ),
    BondCeDefinition(
        id="teatime",
        name="迦勒底午茶时光",
        cost=12,
        atlas_id=9403520,
        icon_url=_ce_icon(9403520),
        bonus_percent=5,
        non_mlb_percent=1,
        note="自出 +5%，助战位 +15%（未满破 +1%）",
    ),
    BondCeDefinition(
        id="holmes",
        name="名侦探芙尔摩斯",
        cost=12,
        atlas_id=9403990,
        icon_url=_ce_icon(9403990),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ QP +5%",
    ),
    BondCeDefinition(
        id="dinnertime",
        name="迦勒底晚餐时光",
        cost=12,
        atlas_id=9404180,
        icon_url=_ce_icon(9404180),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ 御主经验 +5%",
    ),
    BondCeDefinition(
        id="gran_cavallo",
        name="格兰·卡瓦洛",
        cost=12,
        atlas_id=9404360,
        icon_url=_ce_icon(9404360),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ 魔术礼装经验 +5%",
    ),
    BondCeDefinition(
        id="snowless_night",
        name="无雪之夜过后",
        cost=12,
        atlas_id=9405170,
        icon_url=_ce_icon(9405170),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ 友情点 +25",
    ),
    BondCeDefinition(
        id="portrait",
        name="英灵肖像",
        cost=5,
        atlas_id=9400970,
        icon_url=_ce_icon(9400970),
        bonus_flat=50,
        non_mlb_flat=50,
        note="★4 低 Cost 固定牵绊 +50",
    ),
    # Authentic CN +20% Trait / Class Bond CEs (non-MLB +4%)
    BondCeDefinition(
        id="nff_love",
        name="来自ＮＦＦ的爱",
        cost=12,
        atlas_id=9407480,
        icon_url=_ce_icon(9407480),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("兽科从者",),
        note="〔兽科从者〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="chaldea_morning",
        name="迦勒底之晨",
        cost=12,
        atlas_id=9407740,
        icon_url=_ce_icon(9407740),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("活在当下的人类",),
        note="〔活在当下的人类〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="inspection_report",
        name="检查报告",
        cost=12,
        atlas_id=9407850,
        icon_url=_ce_icon(9407850),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("秩序", "善"),
        note="〔秩序且善〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="manuscript_wings",
        name="手稿之翼",
        cost=12,
        atlas_id=9408060,
        icon_url=_ce_icon(9408060),
        bonus_percent=20,
        non_mlb_percent=4,
        required_classes=("Caster",),
        note="〔魔术师 Caster〕职阶牵绊 +20%",
    ),
    BondCeDefinition(
        id="secret_mission",
        name="秘密任务",
        cost=12,
        atlas_id=9408220,
        icon_url=_ce_icon(9408220),
        bonus_percent=20,
        non_mlb_percent=4,
        required_classes=("Rider",),
        note="〔骑兵 Rider〕职阶牵绊 +20%",
    ),
    BondCeDefinition(
        id="sincere_stitch",
        name="至诚的一针",
        cost=12,
        atlas_id=9408390,
        icon_url=_ce_icon(9408390),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("拥有灵衣之人",),
        note="〔拥有灵衣之人〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="happy_bride",
        name="献给幸福的新娘",
        cost=12,
        atlas_id=9408590,
        icon_url=_ce_icon(9408590),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("秩序", "女性"),
        note="〔秩序且女性〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="alien_god",
        name="异星之神",
        cost=12,
        atlas_id=9408800,
        icon_url=_ce_icon(9408800),
        bonus_percent=20,
        non_mlb_percent=4,
        required_traits=("星", "恶"),
        note="〔星之力〕或〔恶〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="people_of_chaldea",
        name="迦勒底之人",
        cost=12,
        atlas_id=9408990,
        icon_url=_ce_icon(9408990),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("混沌",),
        required_classes=SEVEN_KNIGHT_CLASSES,
        note="〔混沌且七骑士〕牵绊 +20%",
    ),
    # Secondary / Multi-effect Bond CEs
    BondCeDefinition(
        id="wolf_story",
        name="狼的故事",
        cost=12,
        atlas_id=9406010,
        icon_url=_ce_icon(9406010),
        bonus_percent=2.5,
        non_mlb_percent=0.5,
        note="牵绊 +2.5% ＆ QP +2.5% ＆ 友情 +25",
    ),
    BondCeDefinition(
        id="blue_sky",
        name="迎向碧空",
        cost=12,
        atlas_id=9406200,
        icon_url=_ce_icon(9406200),
        bonus_percent=2.5,
        non_mlb_percent=0.5,
        note="牵绊 +2.5% ＆ 御主经验 +2.5% ＆ 友情 +25",
    ),
    BondCeDefinition(
        id="dream_wardrobe",
        name="梦想衣橱",
        cost=12,
        atlas_id=9406740,
        icon_url=_ce_icon(9406740),
        bonus_percent=2.5,
        non_mlb_percent=0.5,
        note="牵绊 +2.5% ＆ 礼装经验 +2.5% ＆ 友情 +25",
    ),
    BondCeDefinition(
        id="heroic_apex",
        name="英灵极点",
        cost=9,
        atlas_id=9311310,
        icon_url=_ce_icon(9311310),
        bonus_percent=2,
        non_mlb_percent=2,
        note="★4 Cost 9 全队牵绊/御主/礼装/QP +2%",
    ),
)


class OwnedBondCe(BaseModel):
    ce_id: str
    owned: bool = True
    mlb: bool = True
    count: int = Field(default=1, ge=0, le=5)


def _alias(entry: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    return next((entry[key] for key in keys if entry.get(key) is not None), default)


def _clamp(value: Any, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def parse_chaldea_roster_json(
    data: Mapping[str, Any] | Sequence[Any],
    catalog: GameDataCatalog | None = None,
) -> list[OwnedServantRecord]:
    """Read a user box; malformed containers/entries fail without partial writes."""
    if isinstance(data, Mapping):
        for wrapper in ("users", "user", "data"):
            if wrapper in data:
                nested = data[wrapper]
                if wrapper == "users":
                    if not isinstance(nested, list):
                        raise ValueError("users must be a list")
                    return [
                        record
                        for user in nested
                        for record in parse_chaldea_roster_json(user, catalog)
                    ]
                return parse_chaldea_roster_json(nested, catalog)
        if "servants" not in data:
            raise ValueError("missing servants container")
        entries = data["servants"]
    else:
        entries = data
    if isinstance(entries, Mapping):
        pairs = entries.items()
    elif isinstance(entries, Sequence) and not isinstance(entries, (str, bytes)):
        pairs = ((None, entry) for entry in entries)
    else:
        raise ValueError("servants must be a mapping or list")
    result = []
    for key, entry in pairs:
        if not isinstance(entry, Mapping):
            raise ValueError("servant entry must be a mapping")
        sn = str(_alias(entry, "sn", "svtId", "svt_id", "id", default=key) or "")
        name = str(entry.get("name", ""))
        meta = (catalog.get_by_sn(sn) or catalog.find_servant(name)) if catalog else None
        if meta:
            sn, name, servant_class, rarity = meta.sn, meta.name, meta.servant_class, meta.rarity
        else:
            servant_class = str(_alias(entry, "servant_class", "class", default=""))
            rarity = _clamp(entry.get("rarity", 5), 0, 5)
        np = _alias(entry, "np_level", "np", "treasureDeviceLv", "npLv", default=1)
        owned = bool(_alias(entry, "owned", "obtain", "favorite", default=True))
        if entry.get("owned") is False or entry.get("obtain") is False:
            owned = False
        if int(np) == 0 and entry.get("obtain") is not True:
            owned = False

        def levels(
            keys: tuple[str, ...], count: int, low: int, source: Mapping[str, Any] = entry
        ) -> tuple[int, ...]:
            values = list(_alias(source, *keys, default=()))
            return tuple(_clamp(v, low, 10) for v in (values + [low] * count)[:count])

        result.append(
            OwnedServantRecord(
                sn=sn,
                name=name or sn,
                servant_class=servant_class,
                rarity=rarity,
                cost=(
                    default_servant_cost(rarity, sn)
                    if meta
                    else entry.get("cost", default_servant_cost(rarity, sn))
                ),
                owned=owned,
                level=_clamp(_alias(entry, "level", "lv", default=1), 1, 120),
                np_level=_clamp(np, 1, 5),
                bond_level=_clamp(
                    _alias(entry, "bond_level", "bond", "friendship", "bondLv", default=0), 0, 15
                ),
                skills=levels(("skills",), 3, 1),
                appends=levels(("appends", "appendSkills", "append_skills"), 5, 0),
                fou_atk=_clamp(_alias(entry, "fou_atk", "fouAtk", "atkFou", default=0), 0, 2000),
                fou_hp=_clamp(_alias(entry, "fou_hp", "fouHp", "hpFou", default=0), 0, 2000),
                is_grand=bool(_alias(entry, "is_grand", "grand", default=False)),
                grand_class=str(_alias(entry, "grand_class", "grandClass", default="")),
                traits=normalize_atlas_traits(entry.get("traits", ()), entry.get("attribute", "")),
                avatar_url=str(entry.get("avatar_url", "")),
            )
        )
    return result
