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
