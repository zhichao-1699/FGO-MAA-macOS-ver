"""Immutable game metadata and deterministic, whitespace-insensitive lookup."""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from fgo_maa.domain.plan import CardType


class SkillTargetKind(StrEnum):
    SELF_OR_PARTY = "self_or_party"
    SINGLE_ALLY = "single_ally"
    ORDER_CHANGE = "order_change"
    SPECIAL = "special"
    UNKNOWN = "unknown"


# Official FGO Grand Duel (冠位研钻战) Extra class groupings:
# Extra I (EX1): Ruler, Avenger, MoonCancer, Shielder
# Extra II (EX2): AlterEgo, Foreigner, Pretender, Beast
GRAND_EXTRA_1_CLASSES: tuple[str, ...] = ("Ruler", "Avenger", "MoonCancer", "Shielder")
GRAND_EXTRA_2_CLASSES: tuple[str, ...] = ("AlterEgo", "Foreigner", "Pretender", "Beast")


def expand_grand_class_group(class_or_group: str) -> tuple[str, ...]:
    """Expand a Grand Duel class group label into canonical servant class names."""
    norm = "".join(class_or_group.strip().split()).casefold()
    if not norm or norm in {"all", "全部"}:
        return ()
    if norm in {"extra1", "extrai", "extra_1", "ex1", "extraⅠ", "extraⅰ"}:
        return GRAND_EXTRA_1_CLASSES
    if norm in {"extra2", "extraii", "extra_2", "ex2", "extraⅡ", "extraⅱ"}:
        return GRAND_EXTRA_2_CLASSES
    if norm == "extra":
        return (*GRAND_EXTRA_1_CLASSES, *GRAND_EXTRA_2_CLASSES)
    return (class_or_group.strip(),)


class ServantFormProfile(BaseModel, frozen=True):
    """Display-name and NP-name profile for a servant's combat form/kit."""

    sn: str
    form_label: str
    display_names: tuple[str, ...]
    np_names: tuple[str, ...] = ()
    distinct_kit: bool = False
    distinguish_by: Literal["none", "name", "np"] = "none"
    kit_summary: str = ""


# Curated CN FGO servants whose combat kit or support-screen display name varies across ascensions.
# Automatically augmented with Atlas CN local master database scanning at runtime.
KNOWN_MULTI_FORM_SERVANTS: tuple[ServantFormProfile, ...] = (
    ServantFormProfile(
        sn="2300500",
        form_label="全灵基",
        display_names=("Archetype: Earth", "爱尔奎特·布伦史塔德"),
        distinct_kit=False,
        distinguish_by="none",
        kit_summary="同模组多灵基名（自动合并匹配）",
    ),
    ServantFormProfile(
        sn="2300900",
        form_label="全灵基",
        display_names=("谜之代行者C.I.E.L", "教教我吧！希耶尔老师", "星之希耶尔"),
        distinct_kit=False,
        distinguish_by="none",
        kit_summary="同模组多灵基名（自动合并匹配）",
    ),
    ServantFormProfile(
        sn="4000100",
        form_label="1-2破(大总统·主攻型)",
        display_names=("U-奥尔加玛丽",),
        np_names=("既已过去的人理之终",),
        distinct_kit=True,
        distinguish_by="name",
        kit_summary="自充300%/锁卡/七骑特攻",
    ),
    ServantFormProfile(
        sn="4000100",
        form_label="3-4破(所长·辅助型)",
        display_names=("奥尔加玛丽·阿尼姆斯菲亚",),
        np_names=("既已过去的人理之终",),
        distinct_kit=True,
        distinguish_by="name",
        kit_summary="全队充能/攻暴/Extra特攻",
    ),
    ServantFormProfile(
        sn="2800900",
        form_label="全灵基",
        display_names=("Phantasmoon", "Space Phantasmoon", "S·Phantasmoon", "Santasmoon"),
        distinct_kit=False,
        distinguish_by="none",
        kit_summary="同模组多灵基名（自动合并匹配）",
    ),
    ServantFormProfile(
        sn="304800",
        form_label="1-2破(单体蓝)",
        display_names=("妖精骑士兰斯洛特", "梅柳齐娜"),
        np_names=("尚未知晓的无垢湖光",),
        distinct_kit=True,
        distinguish_by="np",
        kit_summary="异宝具模组（单体蓝）· 通过宝具名区分",
    ),
    ServantFormProfile(
        sn="304800",
        form_label="3-4破(光炮红)",
        display_names=("梅柳齐娜",),
        np_names=("无人知晓的无垢搏动",),
        distinct_kit=True,
        distinguish_by="np",
        kit_summary="异宝具模组（光炮红）· 通过宝具名区分",
    ),
    ServantFormProfile(
        sn="205000",
        form_label="1-2破(单体蓝)",
        display_names=("托勒密",),
        np_names=("王之书库",),
        distinct_kit=True,
        distinguish_by="np",
        kit_summary="异宝具模组（单体蓝）· 通过宝具名区分",
    ),
    ServantFormProfile(
        sn="205000",
        form_label="3破(光炮红)",
        display_names=("托勒密",),
        np_names=("月所未知，久远之光",),
        distinct_kit=True,
        distinguish_by="np",
        kit_summary="异宝具模组（光炮红）· 通过宝具名区分",
    ),
)


def classify_form_category(forms: Sequence[ServantFormProfile]) -> str:
    """Return UI/filter category for a servant's ascension form profiles."""
    if not forms:
        return "normal"
    if any(f.distinct_kit and f.distinguish_by == "name" for f in forms):
        return "distinct_kit_by_name"
    if any(f.distinct_kit for f in forms):
        return "distinct_kit_by_np"
    return "same_kit_multi_name"


def _alnum_norm(value: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", value).casefold() if ch.isalnum())


def expand_servant_display_names(
    names: Sequence[str],
    *,
    np_names: Sequence[str] = (),
    catalog: GameDataCatalog | None = None,
    profiles: Sequence[ServantFormProfile] = KNOWN_MULTI_FORM_SERVANTS,
) -> tuple[str, ...]:
    """Expand servant queries to all in-game display names sharing the target combat kit.

    - Same-kit ascension renames (e.g. 'Archetype: Earth' <-> '爱尔奎特·布伦史塔德')
      automatically expand to all display names of that servant.
    - Distinct-kit servants distinguished by NP name (e.g. Melusine, Ptolemy) expand
      only the forms matching `np_names` when supplied.
    - Distinct-kit servants distinguished ONLY by servant name (e.g. U-Olga Marie:
      1-2破 'U-奥尔加玛丽' vs 3-4破 '奥尔加玛丽·阿尼姆斯菲亚', same NP) never merge
      display names across different kits.
    - Nicknames/aliases resolvable via `catalog` (e.g. '公主') expand to display names.
    """
    norm_nps = tuple(_alnum_norm(n) for n in np_names if _alnum_norm(n))
    result: list[str] = []
    seen: set[str] = set()

    def _add(value: str) -> None:
        cleaned = value.strip()
        key = _alnum_norm(cleaned)
        if cleaned and key and key not in seen:
            seen.add(key)
            result.append(cleaned)

    for raw in names:
        q = raw.strip()
        q_norm = _alnum_norm(q)
        if not q_norm:
            continue

        direct_matches: list[ServantFormProfile] = [
            p for p in profiles if any(q_norm == _alnum_norm(dn) for dn in p.display_names)
        ]
        matched_profiles = list(direct_matches)
        resolved_servant = catalog.find_servant(q) if catalog is not None else None
        if not matched_profiles and resolved_servant is not None and resolved_servant.sn:
            matched_profiles = [p for p in profiles if p.sn == resolved_servant.sn]

        if matched_profiles:
            # If distinguished by servant name (same NP, different skills like U-Olga Marie),
            # never cross-expand into another kit's display names.
            if any(p.distinct_kit and p.distinguish_by == "name" for p in matched_profiles):
                if direct_matches:
                    matched_profiles = direct_matches
                else:
                    matched_profiles = matched_profiles[:1]
            elif any(p.distinct_kit for p in matched_profiles) and norm_nps:
                np_filtered = [
                    p
                    for p in matched_profiles
                    if any(
                        nq in _alnum_norm(p_np) or _alnum_norm(p_np) in nq
                        for nq in norm_nps
                        for p_np in p.np_names
                    )
                ]
                if np_filtered:
                    matched_profiles = np_filtered
            for prof in matched_profiles:
                for dn in prof.display_names:
                    _add(dn)
        else:
            _add(q)
            if resolved_servant is not None:
                _add(resolved_servant.name)
    return tuple(result)


class ServantMetadata(BaseModel, frozen=True):
    name: str
    servant_class: str
    rarity: int = Field(ge=0, le=5)
    sn: str = ""
    collection_no: int = 0
    np_color: CardType | None = None
    skill_names: tuple[str, ...] = ()
    skill_target_kinds: tuple[SkillTargetKind, ...] = ()
    aliases: tuple[str, ...] = ()


class MasterEquipMetadata(BaseModel, frozen=True):
    name: str
    sn: int | str = ""
    skill_names: tuple[str, ...] = ()
    skill_target_kinds: tuple[SkillTargetKind, ...] = ()


def _normalize(value: str) -> str:
    return "".join(value.split()).casefold()


def _skills(data: Mapping[str, Any]) -> dict[str, Any]:
    kinds = tuple(SkillTargetKind)
    return {
        "skill_names": data.get("skill_names", data.get("skill_name", ())),
        "skill_target_kinds": data["skill_target_kinds"]
        if "skill_target_kinds" in data
        else tuple(kinds[value] for value in data.get("skill_type", ())),
    }


class GameDataCatalog:
    def __init__(
        self,
        servants: Sequence[ServantMetadata] = (),
        master_equips: Sequence[MasterEquipMetadata] = (),
    ) -> None:
        self.servants = tuple(servants)
        self.master_equips = tuple(master_equips)

    @classmethod
    def from_bbchannel_dicts(
        cls,
        servant_data: Mapping[str, Any] | None = None,
        master_data: Mapping[str, Any] | None = None,
    ) -> GameDataCatalog:
        colors = {"B": CardType.BUSTER, "A": CardType.ARTS, "Q": CardType.QUICK}
        servants = [
            ServantMetadata(
                name=data.get("name", name),
                servant_class=data.get("servant_class", data.get("class", "")),
                rarity=data.get("rarity", data.get("star", 0)),
                sn=str(data.get("sn", data.get("SN", ""))),
                np_color=data.get("np_color", colors.get(data.get("NPcolor"))),
                aliases=data.get("aliases", data.get("other_name", ())),
                **_skills(data),
            )
            for name, data in (servant_data or {}).items()
        ]
        equips = [
            MasterEquipMetadata(
                name=data.get("name", name),
                sn=data.get("sn", data.get("SN", "")),
                **_skills(data),
            )
            for name, data in (master_data or {}).items()
        ]
        return cls(servants, equips)

    @classmethod
    def from_bbchannel_files(
        cls,
        servant_path: Path | None = None,
        master_path: Path | None = None,
    ) -> GameDataCatalog:
        def read(path: Path | None) -> Mapping[str, Any] | None:
            return json.loads(path.read_text(encoding="utf-8-sig")) if path is not None else None

        return cls.from_bbchannel_dicts(read(servant_path), read(master_path))

    @classmethod
    def from_master_db_files(
        cls,
        servants_path: Path | None = None,
        master_equips_path: Path | None = None,
    ) -> GameDataCatalog:
        """Load offline catalog directly from bundled `database/master/` JSON files."""
        servants: list[ServantMetadata] = []
        if servants_path is not None and servants_path.is_file():
            raw_svts = json.loads(servants_path.read_text(encoding="utf-8"))
            if isinstance(raw_svts, list):
                for entry in raw_svts:
                    if not isinstance(entry, Mapping):
                        continue
                    servants.append(
                        ServantMetadata(
                            sn=str(entry.get("sn", "")),
                            collection_no=int(entry.get("collection_no") or 0),
                            name=str(entry.get("name", "")),
                            servant_class=str(entry.get("servant_class", "")),
                            rarity=int(entry.get("rarity", 5)),
                            np_color=entry.get("np_color"),
                            skill_names=tuple(entry.get("skill_names") or ()),
                            skill_target_kinds=tuple(
                                SkillTargetKind(k)
                                if k in {m.value for m in SkillTargetKind}
                                else SkillTargetKind.UNKNOWN
                                for k in (entry.get("skill_target_kinds") or ())
                            ),
                            aliases=tuple(entry.get("aliases") or ()),
                        )
                    )
        equips: list[MasterEquipMetadata] = []
        if master_equips_path is not None and master_equips_path.is_file():
            raw_mcs = json.loads(master_equips_path.read_text(encoding="utf-8"))
            if isinstance(raw_mcs, list):
                for entry in raw_mcs:
                    if not isinstance(entry, Mapping):
                        continue
                    equips.append(
                        MasterEquipMetadata(
                            sn=str(entry.get("sn", "")),
                            name=str(entry.get("name", "")),
                            skill_names=tuple(entry.get("skill_names") or ()),
                            skill_target_kinds=tuple(
                                SkillTargetKind(k)
                                if k in {m.value for m in SkillTargetKind}
                                else SkillTargetKind.UNKNOWN
                                for k in (entry.get("skill_target_kinds") or ())
                            ),
                        )
                    )
        return cls(servants, equips)

    def get_by_sn(self, sn: str) -> ServantMetadata | None:
        """Look up an exact servant serial number without name/alias ambiguity."""
        return next((item for item in self.servants if item.sn == sn and sn), None)

    def get_by_collection_no(self, collection_no: int | str) -> ServantMetadata | None:
        """Look up a servant by exact FGO Spirit Origin collection number (图鉴编号)."""
        try:
            cno = int(str(collection_no).strip())
        except (ValueError, TypeError):
            return None
        if cno <= 0:
            return None
        return next((item for item in self.servants if item.collection_no == cno), None)

    def find_servant(self, query: str) -> ServantMetadata | None:
        query = _normalize(query)
        if not query:
            return None
        for predicate in (
            lambda item: query == _normalize(item.name),
            lambda item: query in tuple(map(_normalize, item.aliases)),
            lambda item: query == _normalize(item.sn),
            lambda item: any(query in _normalize(n) for n in (item.name, *item.aliases)),
        ):
            for item in self.servants:
                if predicate(item):
                    return item
        return None

    def search_servants(self, query: str, *, limit: int = 10) -> tuple[ServantMetadata, ...]:
        query = _normalize(query)
        if not query or limit <= 0:
            return ()

        def rank(item: ServantMetadata) -> int:
            name, *aliases = map(_normalize, (item.name, *item.aliases))
            if name == query:
                return 0
            if query in aliases:
                return 1
            if any(n.startswith(query) for n in (name, *aliases)):
                return 2
            if any(query in n for n in (name, *aliases)):
                return 3
            return 4

        return tuple(sorted((s for s in self.servants if rank(s) < 4), key=rank)[:limit])

    def find_master_equip(self, query: str) -> MasterEquipMetadata | None:
        query = _normalize(query)
        if not query:
            return None
        for predicate in (
            lambda item: query == _normalize(item.name),
            lambda item: query == _normalize(str(item.sn)),
            lambda item: query in _normalize(item.name),
        ):
            for item in self.master_equips:
                if predicate(item):
                    return item
        return None

    def skill_needs_target(self, servant_query: str, skill_index: int) -> bool | None:
        servant = self.find_servant(servant_query)
        if servant is None or not 1 <= skill_index <= min(3, len(servant.skill_target_kinds)):
            return None
        kind = servant.skill_target_kinds[skill_index - 1]
        if kind == SkillTargetKind.SINGLE_ALLY:
            return True
        if kind == SkillTargetKind.SELF_OR_PARTY:
            return False
        return None
