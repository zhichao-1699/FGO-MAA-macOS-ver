"""Immutable game metadata and deterministic, whitespace-insensitive lookup."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from fgo_maa.domain.plan import CardType


class SkillTargetKind(StrEnum):
    SELF_OR_PARTY = "self_or_party"
    SINGLE_ALLY = "single_ally"
    ORDER_CHANGE = "order_change"
    SPECIAL = "special"


class ServantFormProfile(BaseModel, frozen=True):
    """Display-name and NP-name profile for a servant's combat form/kit."""

    sn: str
    form_label: str
    display_names: tuple[str, ...]
    np_names: tuple[str, ...] = ()
    distinct_kit: bool = False


# Seeded CN FGO servants whose support-screen display name varies across ascensions
# or whose combat kit changes by ascension (distinguished by Noble Phantasm name).
# Extensible from external Atlas Academy / Chaldea databases in future milestones.
KNOWN_MULTI_FORM_SERVANTS: tuple[ServantFormProfile, ...] = (
    ServantFormProfile(
        sn="2300500",
        form_label="全灵基",
        display_names=("Archetype: Earth", "爱尔奎特·布伦史塔德"),
        distinct_kit=False,
    ),
    ServantFormProfile(
        sn="2300900",
        form_label="全灵基",
        display_names=("谜之代行者C.I.E.L", "教教我吧！希耶尔老师", "星之希耶尔"),
        distinct_kit=False,
    ),
    ServantFormProfile(
        sn="4000100",
        form_label="全灵基",
        display_names=("U-奥尔加玛丽", "奥尔加玛丽·阿尼姆斯菲亚"),
        distinct_kit=False,
    ),
    ServantFormProfile(
        sn="2800900",
        form_label="全灵基",
        display_names=("Phantasmoon", "Space Phantasmoon"),
        distinct_kit=False,
    ),
    ServantFormProfile(
        sn="304800",
        form_label="1-2破(单体蓝)",
        display_names=("妖精骑士兰斯洛特", "梅柳齐娜"),
        np_names=("尚未知晓的无垢湖光",),
        distinct_kit=True,
    ),
    ServantFormProfile(
        sn="304800",
        form_label="3-4破(光炮红)",
        display_names=("梅柳齐娜",),
        np_names=("无人知晓的无垢搏动",),
        distinct_kit=True,
    ),
    ServantFormProfile(
        sn="205000",
        form_label="1-2破(单体蓝)",
        display_names=("托勒密",),
        np_names=("王之书库",),
        distinct_kit=True,
    ),
    ServantFormProfile(
        sn="205000",
        form_label="3破(光炮红)",
        display_names=("托勒密",),
        np_names=("月所未知，久远之光",),
        distinct_kit=True,
    ),
)


def _alnum_norm(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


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
    - Distinct-kit servants (e.g. Melusine: 1st '妖精骑士兰斯洛特' + 2nd '梅柳齐娜'
      share ST Arts NP '尚未知晓的无垢湖光', while 3rd/4th '梅柳齐娜' uses AoE Buster
      '无人知晓的无垢搏动') expand only the forms matching `np_names` when supplied.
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

        matched_profiles: list[ServantFormProfile] = [
            p for p in profiles if any(q_norm == _alnum_norm(dn) for dn in p.display_names)
        ]
        resolved_servant = catalog.find_servant(q) if catalog is not None else None
        if not matched_profiles and resolved_servant is not None and resolved_servant.sn:
            matched_profiles = [p for p in profiles if p.sn == resolved_servant.sn]

        if matched_profiles:
            if any(p.distinct_kit for p in matched_profiles) and norm_nps:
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

    def get_by_sn(self, sn: str) -> ServantMetadata | None:
        """Look up an exact servant serial number without name/alias ambiguity."""
        return next((item for item in self.servants if item.sn == sn and sn), None)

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
