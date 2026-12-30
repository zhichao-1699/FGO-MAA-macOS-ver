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


class ServantTraitVariant(BaseModel, frozen=True):
    """Ascension or costume form whose combat traits differ for Bond CE bonuses."""

    form_label: str
    traits: tuple[str, ...] = ()


class OwnedServantRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sn: str = Field(min_length=1)
    collection_no: int = Field(default=0, ge=0)
    name: str
    servant_class: str = ""
    rarity: int = Field(default=5, ge=0, le=5)
    cost: int = Field(default=16, ge=0, le=20)
    owned: bool = False
    level: int = Field(default=1, ge=1, le=120)
    np_level: int = Field(default=1, ge=1, le=5)
    bond_level: int = Field(default=0, ge=0, le=15)
    bond_capped: bool = False
    bond_points: int = Field(default=0, ge=0)
    bond_limit: int = Field(default=10, ge=10, le=15)
    bond_growth: tuple[int, ...] = ()
    skills: tuple[SkillLevel, SkillLevel, SkillLevel] = (1, 1, 1)
    appends: tuple[AppendLevel, AppendLevel, AppendLevel, AppendLevel, AppendLevel] = (0,) * 5
    fou_atk: int = Field(default=0, ge=0, le=2000)
    fou_hp: int = Field(default=0, ge=0, le=2000)
    is_grand: bool = False
    grand_class: str = ""
    traits: tuple[str, ...] = ()
    trait_variants: tuple[ServantTraitVariant, ...] = ()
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
    atk_max: int = Field(default=0, ge=0, le=5000)
    atlas_id: int = 0
    alt_atlas_ids: tuple[int, ...] = ()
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
        atk_max=1000,
        atlas_id=9401970,
        icon_url=_ce_icon(9401970),
        bonus_percent=10,
        non_mlb_percent=2,
        note="全员牵绊 +10%（未满破 +2%）",
    ),
    BondCeDefinition(
        id="holmes",
        name="名侦探芙尔摩斯",
        cost=12,
        atk_max=2000,
        atlas_id=9403990,
        icon_url=_ce_icon(9403990),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ QP +5%（纯ATK 2000）",
    ),
    BondCeDefinition(
        id="gran_cavallo",
        name="格兰·卡瓦洛",
        cost=12,
        atk_max=1000,
        atlas_id=9404360,
        icon_url=_ce_icon(9404360),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ 魔术礼装经验 +5%",
    ),
    BondCeDefinition(
        id="teatime",
        name="迦勒底午茶时光",
        cost=12,
        atk_max=0,
        atlas_id=9403520,
        icon_url=_ce_icon(9403520),
        bonus_percent=5,
        non_mlb_percent=1,
        note="自出 +5%，助战位 +15%（未满破 +1%）",
    ),
    BondCeDefinition(
        id="dinnertime",
        name="迦勒底晚餐时光",
        cost=12,
        atk_max=0,
        atlas_id=9404180,
        icon_url=_ce_icon(9404180),
        bonus_percent=5,
        non_mlb_percent=1,
        note="牵绊 +5% ＆ 御主经验 +5%",
    ),
    BondCeDefinition(
        id="snowless_night",
        name="无雪之夜过后",
        cost=12,
        atk_max=0,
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
        atk_max=500,
        atlas_id=9400970,
        alt_atlas_ids=(
            9400980,
            9400990,
            9401000,
            9401010,
            9401020,
            9401030,
            9401040,
            9401050,
            9401060,
        ),
        icon_url=_ce_icon(9400970),
        bonus_flat=50,
        non_mlb_flat=50,
        note="★4 低 Cost 固定牵绊 +50",
    ),
    # Authentic CN +20% Trait / Class Bond CEs (non-MLB +4%), ordered by max ATK desc
    BondCeDefinition(
        id="alien_god",
        name="异星之神",
        cost=12,
        atk_max=2000,
        atlas_id=9408800,
        icon_url=_ce_icon(9408800),
        bonus_percent=20,
        non_mlb_percent=4,
        required_traits=("星", "恶"),
        note="〔星之力〕或〔恶〕牵绊 +20%（纯ATK 2000）",
    ),
    BondCeDefinition(
        id="secret_mission",
        name="秘密任务",
        cost=12,
        atk_max=2000,
        atlas_id=9408220,
        icon_url=_ce_icon(9408220),
        bonus_percent=20,
        non_mlb_percent=4,
        required_classes=("Rider",),
        note="〔骑兵 Rider〕职阶牵绊 +20%（纯ATK 2000）",
    ),
    BondCeDefinition(
        id="nff_love",
        name="来自ＮＦＦ的爱",
        cost=12,
        atk_max=2000,
        atlas_id=9407480,
        icon_url=_ce_icon(9407480),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("兽科从者",),
        note="〔兽科从者〕牵绊 +20%（纯ATK 2000）",
    ),
    BondCeDefinition(
        id="people_of_chaldea",
        name="迦勒底之人",
        cost=12,
        atk_max=1000,
        atlas_id=9408990,
        icon_url=_ce_icon(9408990),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("混沌",),
        required_classes=SEVEN_KNIGHT_CLASSES,
        note="〔混沌且七骑士〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="sincere_stitch",
        name="至诚的一针",
        cost=12,
        atk_max=1000,
        atlas_id=9408390,
        icon_url=_ce_icon(9408390),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("拥有灵衣之人",),
        note="〔拥有灵衣之人〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="chaldea_morning",
        name="迦勒底之晨",
        cost=12,
        atk_max=1000,
        atlas_id=9407740,
        icon_url=_ce_icon(9407740),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("活在当下的人类",),
        note="〔活在当下的人类〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="manuscript_wings",
        name="手稿之翼",
        cost=12,
        atk_max=1000,
        atlas_id=9408060,
        icon_url=_ce_icon(9408060),
        bonus_percent=20,
        non_mlb_percent=4,
        required_classes=("Caster",),
        note="〔魔术师 Caster〕职阶牵绊 +20%",
    ),
    BondCeDefinition(
        id="happy_bride",
        name="献给幸福的新娘",
        cost=12,
        atk_max=1000,
        atlas_id=9408590,
        icon_url=_ce_icon(9408590),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("秩序", "女性"),
        note="〔秩序且女性〕牵绊 +20%",
    ),
    BondCeDefinition(
        id="inspection_report",
        name="检查报告",
        cost=12,
        atk_max=0,
        atlas_id=9407850,
        icon_url=_ce_icon(9407850),
        bonus_percent=20,
        non_mlb_percent=4,
        required_all_traits=("秩序", "善"),
        note="〔秩序且善〕牵绊 +20%",
    ),
    # Low-cost Bond CEs (Cost 12 +2.5% CEs omitted as impractical)
    BondCeDefinition(
        id="heroic_apex",
        name="英灵极点",
        cost=9,
        atk_max=500,
        atlas_id=9311310,
        alt_atlas_ids=tuple(range(9311320, 9311520, 10)),
        icon_url=_ce_icon(9311310),
        bonus_percent=2,
        non_mlb_percent=2,
        note="★4 Cost 9 全队牵绊/御主/礼装/QP +2%",
    ),
)

BOND_CE_CATALOG_ORDER: dict[str, int] = {
    ce.id: idx for idx, ce in enumerate(DEFAULT_BOND_CE_CATALOG)
}


def bond_ce_priority_key(ce: BondCeDefinition, effective_pct: float | None = None) -> tuple:
    """Canonical CE priority: higher bonus% -> higher ATK -> higher Cost -> catalog order."""
    pct = ce.bonus_percent if effective_pct is None else effective_pct
    return (
        -pct,
        -ce.atk_max,
        -ce.cost,
        -ce.bonus_flat,
        BOND_CE_CATALOG_ORDER.get(ce.id, 999),
        ce.id,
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


def _chaldea_level_from_grail(rarity: int, ascension: int, grail: int) -> int:
    """Compute FGO servant level from rarity, ascension (0..4), and grail count."""
    base_by_rarity = {5: 50, 4: 40, 3: 30, 2: 25, 1: 20, 0: 25}
    nat_max_by_rarity = {5: 90, 4: 80, 3: 70, 2: 65, 1: 60, 0: 65}
    asc = _clamp(ascension, 0, 4)
    g = max(0, int(grail))
    if g <= 0:
        if asc == 0:
            return 1
        return min(nat_max_by_rarity.get(rarity, 80), base_by_rarity.get(rarity, 40) + asc * 10)
    if rarity == 5:
        return _clamp(90 + 2 * g, 1, 120)
    if rarity == 4:
        return _clamp(80 + 5 * g if g <= 2 else 90 + 2 * (g - 2), 1, 120)
    if rarity == 3:
        return _clamp(70 + 5 * g if g <= 4 else 90 + 2 * (g - 4), 1, 120)
    if rarity in (2, 0):
        return _clamp(65 + 5 * g if g <= 5 else 90 + 2 * (g - 5), 1, 120)
    # 1-star: 1st grail jumps 60 -> 70, then +5 up to 90, then +2 up to 120
    if g == 1:
        return 70
    return _clamp(70 + 5 * (g - 1) if g <= 5 else 90 + 2 * (g - 5), 1, 120)


def _select_chaldea_users(data: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Extract target user object(s) from Chaldea userdata container."""
    if "users" in data:
        nested = data["users"]
        if not isinstance(nested, list):
            raise ValueError("users must be a list")
        cur_idx = data.get("curUserKey")
        if isinstance(cur_idx, int) and 0 <= cur_idx < len(nested):
            return [nested[cur_idx]]
        return list(nested)
    return [data]


def parse_chaldea_bond_ces_json(
    data: Mapping[str, Any],
    equip_collection_no_by_atlas_id: Mapping[int, int],
) -> list[OwnedBondCe]:
    """Extract owned Bond CEs from Chaldea v4 `users[i].craftEssences` (keyed by CE cno)."""
    if not isinstance(data, Mapping):
        return []
    users = _select_chaldea_users(data)
    ce_map: Mapping[str, Any] | None = None
    for user in users:
        if isinstance(user, Mapping) and isinstance(user.get("craftEssences"), Mapping):
            ce_map = user["craftEssences"]
            break
        if isinstance(user, Mapping) and isinstance(user.get("user"), Mapping):
            sub = user["user"]
            if isinstance(sub.get("craftEssences"), Mapping):
                ce_map = sub["craftEssences"]
                break
    if not ce_map:
        return []
    out: list[OwnedBondCe] = []
    for ce in DEFAULT_BOND_CE_CATALOG:
        candidate_ids = (ce.atlas_id, *ce.alt_atlas_ids)
        cnos = [
            cno
            for aid in candidate_ids
            if aid and (cno := equip_collection_no_by_atlas_id.get(aid))
        ]
        if not cnos:
            continue
        matched_raws = [
            raw
            for cno in cnos
            if isinstance((raw := ce_map.get(str(cno))), Mapping)
            and int(raw.get("status", 0)) >= 2
        ]
        if matched_raws:
            flat_same = ce.bonus_percent == 0 and ce.bonus_flat == ce.non_mlb_flat
            mlb = flat_same or any(int(r.get("limitCount", 0)) >= 4 for r in matched_raws)
            out.append(OwnedBondCe(ce_id=ce.id, owned=True, mlb=mlb, count=1))
        else:
            out.append(OwnedBondCe(ce_id=ce.id, owned=False, mlb=False, count=0))
    return out


def parse_chaldea_roster_json(
    data: Mapping[str, Any] | Sequence[Any],
    catalog: GameDataCatalog | None = None,
) -> list[OwnedServantRecord]:
    """Read a user box (supports Chaldea v4 `cur` + collection_no keys and flat formats)."""
    if isinstance(data, Mapping):
        if "users" in data:
            users = _select_chaldea_users(data)
            return [
                record
                for user in users
                for record in parse_chaldea_roster_json(user, catalog)
            ]
        for wrapper in ("user", "data"):
            if wrapper in data:
                return parse_chaldea_roster_json(data[wrapper], catalog)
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
        cur: Mapping[str, Any] = entry["cur"] if isinstance(entry.get("cur"), Mapping) else {}
        is_chaldea_v4 = bool(cur)

        def val(
            *keys: str,
            default: Any = None,
            _e: Mapping[str, Any] = entry,
            _c: Mapping[str, Any] = cur,
        ) -> Any:
            found = _alias(_e, *keys, default=None)
            if found is not None:
                return found
            if _c:
                found_cur = _alias(_c, *keys, default=None)
                if found_cur is not None:
                    return found_cur
            return default

        raw_id = str(_alias(entry, "sn", "svtId", "svt_id", "id", default=key) or "")
        name = str(entry.get("name", ""))
        meta = None
        if catalog:
            meta = (
                catalog.get_by_sn(raw_id)
                or catalog.get_by_collection_no(raw_id)
                or catalog.find_servant(name)
            )
        if meta:
            sn, name, servant_class, rarity = meta.sn, meta.name, meta.servant_class, meta.rarity
            collection_no = meta.collection_no
        else:
            sn = raw_id
            collection_no = int(raw_id) if raw_id.isdigit() else 0
            servant_class = str(_alias(entry, "servant_class", "class", default=""))
            rarity = _clamp(entry.get("rarity", 5), 0, 5)

        np = val("np_level", "np", "treasureDeviceLv", "npLv", default=1)
        owned = bool(val("owned", "obtain", "favorite", default=True))
        if entry.get("owned") is False or entry.get("obtain") is False:
            owned = False
        if (
            cur.get("favorite") is False
            and entry.get("owned") is not True
            and entry.get("obtain") is not True
        ):
            owned = False
        if int(np) == 0 and entry.get("obtain") is not True:
            owned = False

        # Skip unowned JP-only future placeholders not present in the local CN catalog.
        if catalog and catalog.servants and meta is None and is_chaldea_v4 and not owned:
            continue

        def levels(
            keys: tuple[str, ...],
            count: int,
            low: int,
            _e: Mapping[str, Any] = entry,
            _c: Mapping[str, Any] = cur,
        ) -> tuple[int, ...]:
            raw_vals = _alias(_e, *keys, default=None)
            if raw_vals is None and _c:
                raw_vals = _alias(_c, *keys, default=None)
            values = list(raw_vals or ())
            return tuple(_clamp(v, low, 10) for v in (values + [low] * count)[:count])

        explicit_lv = val("level", "lv", default=None)
        if explicit_lv is not None:
            level = _clamp(explicit_lv, 1, 120)
        elif is_chaldea_v4 and owned:
            level = _chaldea_level_from_grail(
                rarity,
                int(cur.get("ascension", 0) or 0),
                int(cur.get("grail", 0) or 0),
            )
        else:
            level = 1

        if is_chaldea_v4 and ("fouAtk3" in cur or "fouHp3" in cur):
            fou_atk = _clamp(
                int(cur.get("fouAtk3", 0) or 0) * 50 + int(cur.get("fouAtk", 0) or 0) * 20,
                0,
                2000,
            )
            fou_hp = _clamp(
                int(cur.get("fouHp3", 0) or 0) * 50 + int(cur.get("fouHp", 0) or 0) * 20,
                0,
                2000,
            )
        else:
            fou_atk = _clamp(val("fou_atk", "fouAtk", "atkFou", default=0), 0, 2000)
            fou_hp = _clamp(val("fou_hp", "fouHp", "hpFou", default=0), 0, 2000)

        explicit_bond_lv = val("bond_level", "bond", "bondLv", default=None)
        raw_friendship = val("friendship", default=None)
        if explicit_bond_lv is not None:
            bond_level = _clamp(explicit_bond_lv, 0, 15)
        elif raw_friendship is not None and 0 <= int(raw_friendship or 0) <= 15:
            # Legacy flat format used small `friendship` (0..15) as bond level.
            bond_level = _clamp(raw_friendship, 0, 15)
        else:
            bond_level = 0
        explicit_capped = val("bond_capped", default=None)
        bond_limit = val("bondLimit", "bond_limit", default=None)
        if explicit_capped is not None:
            bond_capped = bool(explicit_capped)
        elif bond_limit is not None:
            bond_capped = bool(bond_level >= 10 and bond_level >= int(bond_limit))
        else:
            bond_capped = bond_level >= 15
        resolved_bond_limit = _clamp(
            int(bond_limit) if bond_limit is not None else max(10, bond_level),
            10,
            15,
        )
        explicit_bond_pts = val("bond_points", default=None)
        if explicit_bond_pts is not None:
            bond_points = max(0, int(explicit_bond_pts or 0))
        elif raw_friendship is not None and int(raw_friendship or 0) > 15:
            bond_points = max(0, int(raw_friendship))
        else:
            bond_points = 0

        is_grand = bool(val("is_grand", "grand", "grandSvt", default=False))
        grand_class = str(val("grand_class", "grandClass", default=""))
        if is_grand and not grand_class and servant_class:
            grand_class = servant_class

        result.append(
            OwnedServantRecord(
                sn=sn,
                collection_no=collection_no,
                name=name or sn,
                servant_class=servant_class,
                rarity=rarity,
                cost=(
                    default_servant_cost(rarity, sn)
                    if meta
                    else entry.get("cost", default_servant_cost(rarity, sn))
                ),
                owned=owned,
                level=level,
                np_level=_clamp(np, 1, 5),
                bond_level=bond_level,
                bond_capped=bond_capped,
                bond_points=bond_points,
                bond_limit=resolved_bond_limit,
                skills=levels(("skills",), 3, 1),
                appends=levels(("appends", "appendSkills", "append_skills"), 5, 0),
                fou_atk=fou_atk,
                fou_hp=fou_hp,
                is_grand=is_grand,
                grand_class=grand_class,
                traits=normalize_atlas_traits(entry.get("traits", ()), entry.get("attribute", "")),
                avatar_url=str(entry.get("avatar_url", "")),
            )
        )
    return result


def compute_bond_to_next(
    bond_level: int,
    bond_points: int,
    bond_growth: Sequence[int],
) -> int | None:
    """Return exact bond points needed to reach next bond level, or None if points unknown."""
    if bond_level >= 15:
        return 0
    if not bond_growth or bond_level < 0 or bond_level >= len(bond_growth):
        return None
    if bond_level > 0 and bond_points <= 0:
        return None
    return max(0, int(bond_growth[bond_level]) - int(bond_points))


def decode_fgo_capture_payload(raw: str | bytes | Mapping[str, Any]) -> Mapping[str, Any]:
    """Decode an FGO toplogin capture response (plain JSON, Base64, URL-encoded, or HTTP dump)."""
    import base64
    import json
    import re

    if isinstance(raw, Mapping):
        return raw

    raw_bytes = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)
    stripped = raw_bytes.strip()
    if not stripped:
        raise ValueError("抓包内容为空")

    # Strip optional HTTP response headers if user exported full HTTP stream
    if stripped.startswith(b"HTTP/"):
        for sep in (b"\r\n\r\n", b"\n\n"):
            if sep in stripped:
                stripped = stripped.split(sep, 1)[1].strip()
                break

    # Direct JSON payload
    if stripped.startswith(b"{"):
        try:
            parsed = json.loads(stripped.decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"无法解析 JSON 抓包内容：{exc}") from exc
        if not isinstance(parsed, Mapping):
            raise ValueError("抓包 JSON 根节点必须为对象")
        return parsed

    # Base64 (possibly URL-encoded and/or missing trailing '=' padding)
    candidate = stripped
    if b"%" in candidate:
        candidate = re.sub(
            rb"%([0-9A-Fa-f]{2})",
            lambda m: bytes([int(m.group(1), 16)]),
            candidate,
        )
    candidate = b"".join(candidate.split())
    pad = (-len(candidate)) % 4
    if pad:
        candidate += b"=" * pad
    try:
        decoded = base64.b64decode(candidate)
        parsed = json.loads(decoded.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"无法解码 FGO 抓包响应（支持原始 Base64 或已解码 JSON）：{exc}") from exc
    if not isinstance(parsed, Mapping):
        raise ValueError("解码后的抓包根节点必须为对象")
    return parsed


def parse_fgo_capture_response(
    raw: str | bytes | Mapping[str, Any],
    catalog: GameDataCatalog | None = None,
) -> tuple[list[OwnedServantRecord], list[OwnedBondCe]]:
    """Parse FGO toplogin capture into owned servants (with exact bond points) and Bond CEs."""
    payload = decode_fgo_capture_payload(raw)
    cache = payload.get("cache")
    replaced = cache.get("replaced") if isinstance(cache, Mapping) else None
    updated = cache.get("updated") if isinstance(cache, Mapping) else None
    if not isinstance(replaced, Mapping) and not isinstance(updated, Mapping):
        # Allow passing cache.replaced directly
        if "userSvtCollection" in payload or "userSvt" in payload:
            replaced = payload
            updated = {}
        else:
            raise ValueError(
                "未在抓包内容中找到 cache.replaced / userSvtCollection，"
                "请确认是 FGO 登录响应（toplogin）"
            )
    replaced = replaced if isinstance(replaced, Mapping) else {}
    updated = updated if isinstance(updated, Mapping) else {}

    def _rows(key: str, *, pk_field: str | None = None) -> list[Mapping[str, Any]]:
        out: list[Mapping[str, Any]] = []
        by_pk: dict[str, Mapping[str, Any]] = {}
        pk_order: list[str] = []
        for src in (replaced, updated):
            val = src.get(key)
            if not isinstance(val, list):
                continue
            for x in val:
                if not isinstance(x, Mapping):
                    continue
                if pk_field is not None:
                    pk_raw = x.get(pk_field)
                    pk = str(pk_raw).strip() if pk_raw is not None else ""
                    if pk:
                        if pk not in by_pk:
                            pk_order.append(pk)
                        by_pk[pk] = x
                        continue
                out.append(x)
        if pk_field is not None:
            return [*(by_pk[k] for k in pk_order), *out]
        return out

    collection_by_sn: dict[str, Mapping[str, Any]] = {}
    for row in _rows("userSvtCollection"):
        sid = str(row.get("svtId") or "").strip()
        if sid:
            collection_by_sn[sid] = row

    # Map append skill levels by userSvtId and unlocked slots by svtId
    append_lvs_by_user_svt_id: dict[str, dict[int, int]] = {}
    for row in _rows("userSvtAppendPassiveSkillLv"):
        uid = str(row.get("userSvtId") or "").strip()
        nums = row.get("appendPassiveSkillNums") or ()
        lvs = row.get("appendPassiveSkillLvs") or ()
        if not uid or not isinstance(nums, list) or not isinstance(lvs, list):
            continue
        slot_map = append_lvs_by_user_svt_id.setdefault(uid, {})
        for num, lv in zip(nums, lvs, strict=False):
            idx = int(num) - 100
            if 0 <= idx < 5:
                slot_map[idx] = _clamp(lv, 0, 10)

    unlocked_appends_by_sn: dict[str, set[int]] = {}
    for row in _rows("userSvtAppendPassiveSkill"):
        sid = str(row.get("svtId") or "").strip()
        nums = row.get("unlockNums") or ()
        if not sid or not isinstance(nums, list):
            continue
        s = unlocked_appends_by_sn.setdefault(sid, set())
        for num in nums:
            idx = int(num) - 100
            if 0 <= idx < 5:
                s.add(idx)

    # Grand servants (from userSvtGrand in replaced/updated)
    grand_sns: set[str] = set()
    for row in _rows("userSvtGrand"):
        sid = str(row.get("svtId") or "").strip()
        if sid and int(row.get("grandSvt", 1) or 0) != 0:
            grand_sns.add(sid)

    # Combine active box (userSvt) + second archive (userSvtStorage), deduplicating
    # updated over replaced by physical entity id so the same copy is never double-counted.
    all_user_svts = [
        *_rows("userSvt", pk_field="id"),
        *_rows("userSvtStorage", pk_field="id"),
    ]
    ce_id_by_atlas: dict[int, BondCeDefinition] = {}
    for ce in DEFAULT_BOND_CE_CATALOG:
        for aid in (ce.atlas_id, *ce.alt_atlas_ids):
            if aid:
                ce_id_by_atlas[aid] = ce

    best_svt_copy: dict[str, tuple[tuple[int, int, int, int], Mapping[str, Any]]] = {}
    ce_copies_by_id: dict[str, list[Mapping[str, Any]]] = {}
    for row in all_user_svts:
        sid = str(row.get("svtId") or "").strip()
        if not sid:
            continue
        if sid.isdigit() and int(sid) in ce_id_by_atlas:
            ce_def = ce_id_by_atlas[int(sid)]
            ce_copies_by_id.setdefault(ce_def.id, []).append(row)
            continue
        # Only track real servants (known in catalog or non-CE IDs in userSvtCollection)
        if catalog and catalog.servants and catalog.get_by_sn(sid) is None:
            continue
        if not (catalog and catalog.servants) and sid.isdigit() and int(sid) >= 9000000:
            continue
        lv = _clamp(int(row.get("lv") or 1), 1, 120)
        np_lv = _clamp(int(row.get("treasureDeviceLv1") or 1), 1, 5)
        sk_sum = sum(
            _clamp(int(row.get(f"skillLv{k}") or 1), 1, 10) for k in (1, 2, 3)
        )
        fou_sum = int(row.get("adjustAtk") or 0) + int(row.get("adjustHp") or 0)
        score = (lv, np_lv, sk_sum, fou_sum)
        prev = best_svt_copy.get(sid)
        if prev is None or score > prev[0]:
            best_svt_copy[sid] = (score, row)

    # Build OwnedServantRecord list for all matched servants
    candidate_sns = list(dict.fromkeys([*collection_by_sn.keys(), *best_svt_copy.keys()]))
    servants_out: list[OwnedServantRecord] = []
    for sid in candidate_sns:
        meta = catalog.get_by_sn(sid) if (catalog and catalog.servants) else None
        if catalog and catalog.servants and meta is None:
            continue
        if meta is None and sid.isdigit() and int(sid) >= 9000000:
            continue
        coll = collection_by_sn.get(sid)
        copy_pair = best_svt_copy.get(sid)
        copy_row = copy_pair[1] if copy_pair else None

        coll_status = int(coll.get("status") or 0) if coll else 0
        owned = (coll_status == 2) or (copy_row is not None)
        if not owned:
            continue

        name = meta.name if meta else sid
        servant_class = meta.servant_class if meta else ""
        rarity = meta.rarity if meta else 5
        collection_no = meta.collection_no if meta else 0

        if copy_row is not None:
            level = _clamp(int(copy_row.get("lv") or 1), 1, 120)
            np_level = _clamp(int(copy_row.get("treasureDeviceLv1") or 1), 1, 5)
            skills: tuple[int, int, int] = (
                _clamp(int(copy_row.get("skillLv1") or 1), 1, 10),
                _clamp(int(copy_row.get("skillLv2") or 1), 1, 10),
                _clamp(int(copy_row.get("skillLv3") or 1), 1, 10),
            )
            fou_atk = _clamp(int(copy_row.get("adjustAtk") or 0) * 10, 0, 2000)
            fou_hp = _clamp(int(copy_row.get("adjustHp") or 0) * 10, 0, 2000)
            uid = str(copy_row.get("id") or "")
            lv_map = append_lvs_by_user_svt_id.get(uid, {})
            unlocked = unlocked_appends_by_sn.get(sid, set())
            appends_list = [
                lv_map.get(idx, 1 if idx in unlocked else 0) for idx in range(5)
            ]
        else:
            level = _clamp(int(coll.get("maxLv") or 1), 1, 120) if coll else 1
            np_level = _clamp(int(coll.get("treasureDeviceLv1") or 1), 1, 5) if coll else 1
            skills = (
                _clamp(int((coll or {}).get("skillLv1") or 1), 1, 10),
                _clamp(int((coll or {}).get("skillLv2") or 1), 1, 10),
                _clamp(int((coll or {}).get("skillLv3") or 1), 1, 10),
            )
            fou_atk = 0
            fou_hp = 0
            unlocked = unlocked_appends_by_sn.get(sid, set())
            appends_list = [1 if idx in unlocked else 0 for idx in range(5)]

        bond_level = _clamp(int((coll or {}).get("friendshipRank") or 0), 0, 15)
        exceed = int((coll or {}).get("friendshipExceedCount") or 0)
        bond_limit = _clamp(10 + exceed, 10, 15)
        bond_points = max(0, int((coll or {}).get("friendship") or 0))
        bond_capped = bool(bond_level >= 15 or (bond_level >= 10 and bond_level >= bond_limit))
        is_grand = sid in grand_sns

        servants_out.append(
            OwnedServantRecord(
                sn=sid,
                collection_no=collection_no,
                name=name,
                servant_class=servant_class,
                rarity=rarity,
                cost=default_servant_cost(rarity, sid),
                owned=True,
                level=level,
                np_level=np_level,
                bond_level=bond_level,
                bond_capped=bond_capped,
                bond_points=bond_points,
                bond_limit=bond_limit,
                skills=skills,
                appends=(
                    appends_list[0],
                    appends_list[1],
                    appends_list[2],
                    appends_list[3],
                    appends_list[4],
                ),
                fou_atk=fou_atk,
                fou_hp=fou_hp,
                is_grand=is_grand,
                grand_class=servant_class if is_grand else "",
            )
        )

    # Build OwnedBondCe list if userSvt / userSvtStorage was present
    ces_out: list[OwnedBondCe] = []
    if all_user_svts:
        for ce in DEFAULT_BOND_CE_CATALOG:
            copies = ce_copies_by_id.get(ce.id, [])
            if copies:
                same_eff = (
                    ce.bonus_percent == ce.non_mlb_percent
                    and ce.bonus_flat == ce.non_mlb_flat
                )
                mlb_copies = [c for c in copies if int(c.get("limitCount") or 0) >= 4]
                mlb = same_eff or bool(mlb_copies)
                # When mixing MLB and non-MLB copies with different effects, count only MLB
                # copies so the optimizer never fabricates extra full-bonus MLB copies.
                effective_count = (
                    len(copies) if (same_eff or not mlb_copies) else len(mlb_copies)
                )
                ces_out.append(
                    OwnedBondCe(
                        ce_id=ce.id,
                        owned=True,
                        mlb=mlb,
                        count=_clamp(effective_count, 1, 5),
                    )
                )
            else:
                ces_out.append(OwnedBondCe(ce_id=ce.id, owned=False, mlb=False, count=0))

    return servants_out, ces_out


def find_unknown_capture_servant_ids(
    raw: str | bytes | Mapping[str, Any],
    catalog: GameDataCatalog | None = None,
) -> list[str]:
    """Return owned servant IDs (< 9000000) in capture payload that are missing from `catalog`."""
    if not (catalog and catalog.servants):
        return []
    payload = decode_fgo_capture_payload(raw)
    cache = payload.get("cache")
    replaced = cache.get("replaced") if isinstance(cache, Mapping) else None
    updated = cache.get("updated") if isinstance(cache, Mapping) else None
    if not isinstance(replaced, Mapping) and not isinstance(updated, Mapping):
        if "userSvtCollection" in payload or "userSvt" in payload:
            replaced = payload
            updated = {}
        else:
            return []
    replaced = replaced if isinstance(replaced, Mapping) else {}
    updated = updated if isinstance(updated, Mapping) else {}

    unknown: list[str] = []
    seen: set[str] = set()
    for src in (replaced, updated):
        rows = src.get("userSvtCollection")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            if int(row.get("status") or 0) != 2:
                continue
            sid = str(row.get("svtId") or "").strip()
            if not sid or sid in seen or not sid.isdigit():
                continue
            # Playable servants have IDs below 9,000,000 (9,3xx,xxx / 9,4xx,xxx are CEs/EXP/Fous).
            if int(sid) >= 9000000:
                continue
            if catalog.get_by_sn(sid) is None:
                seen.add(sid)
                unknown.append(sid)
    return unknown
