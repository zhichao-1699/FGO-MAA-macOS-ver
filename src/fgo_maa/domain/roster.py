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
    "earth": "地",
    "sky": "天",
    "star": "星",
    "beast": "兽",
    "divine": "神性",
    "king": "王",
    "dragon": "龙",
    "demonic": "魔性",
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


class BondCeDefinition(BaseModel, frozen=True):
    id: str
    name: str
    cost: int = Field(ge=0, le=20)
    bonus_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    bonus_flat: int = Field(default=0, ge=0, le=500)
    non_mlb_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    non_mlb_flat: int = Field(default=0, ge=0, le=500)
    required_traits: tuple[str, ...] = ()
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
        )


DEFAULT_BOND_CE_CATALOG: tuple[BondCeDefinition, ...] = (
    BondCeDefinition(
        id="lunchtime", name="迦勒底午餐时光", cost=12, bonus_percent=10, non_mlb_percent=2
    ),
    BondCeDefinition(
        id="teatime",
        name="迦勒底下午茶时光",
        cost=12,
        bonus_percent=5,
        non_mlb_percent=1,
        note="自出+5%，助战位+15%",
    ),
    BondCeDefinition(
        id="holmes", name="名侦探福尔摩斯", cost=12, bonus_percent=5, non_mlb_percent=1
    ),
    BondCeDefinition(
        id="dinnertime", name="迦勒底晚餐时光", cost=12, bonus_percent=5, non_mlb_percent=1
    ),
    BondCeDefinition(id="portrait", name="英灵肖像", cost=9, bonus_flat=50, non_mlb_flat=50),
    BondCeDefinition(
        id="event_bond_5_4star",
        name="4★ 活动羁绊+5% 礼装",
        cost=9,
        bonus_percent=5,
        non_mlb_percent=1,
    ),
    *(
        BondCeDefinition(
            id=f"trait_{key}",
            name=f"{trait}羁绊+20%",
            cost=12,
            bonus_percent=20,
            non_mlb_percent=5,
            required_traits=(trait,),
        )
        for key, trait in (
            ("good", "善"),
            ("evil", "恶"),
            ("neutral", "中立"),
            ("lawful", "秩序"),
            ("chaotic", "混沌"),
            ("man", "人"),
            ("earth", "地"),
            ("sky", "天"),
            ("star", "星"),
            ("divine", "神性"),
            ("king", "王"),
            ("dragon", "龙"),
            ("demonic", "魔性"),
            ("living_human", "活在当下的人类"),
            ("mechanical", "机械"),
        )
    ),
    BondCeDefinition(
        id="self_bond_20",
        name="个人专属羁绊+20%",
        cost=12,
        bonus_percent=20,
        non_mlb_percent=5,
        self_only=True,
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
