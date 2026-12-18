"""Thread-safe local roster persistence and explicitly requested Atlas CN sync."""

import json
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from fgo_maa.domain.game_data import GameDataCatalog
from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    OwnedBondCe,
    OwnedServantRecord,
    default_servant_cost,
    normalize_atlas_traits,
)

ATLAS_CN_NICE_SERVANT_URL = "https://api.atlasacademy.io/export/CN/nice_servant.json"


def _now() -> str:
    return datetime.now(UTC).isoformat()


class RosterStore:
    def __init__(self, db_path: Path | str):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        with self._lock, self._db:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS owned_servants (
                    sn TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS owned_bond_ces (
                    ce_id TEXT PRIMARY KEY, owned INTEGER NOT NULL,
                    mlb INTEGER NOT NULL, count INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS atlas_meta (
                    sn TEXT PRIMARY KEY, name TEXT, cost INTEGER, traits_json TEXT NOT NULL,
                    avatar_url TEXT NOT NULL, updated_at TEXT NOT NULL);
            """)
            self._db.executemany(
                "INSERT OR IGNORE INTO owned_bond_ces VALUES (?, ?, 1, 1)",
                [
                    (ce.id, int(ce.id in {"lunchtime", "teatime", "portrait"}))
                    for ce in DEFAULT_BOND_CE_CATALOG
                ],
            )

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def list_servants(self, catalog: GameDataCatalog | None = None) -> list[OwnedServantRecord]:
        with self._lock:
            records = (
                {
                    s.sn: dict(sn=s.sn, name=s.name, rarity=s.rarity, servant_class=s.servant_class)
                    for s in catalog.servants
                    if s.sn
                }
                if catalog
                else {}
            )
            for sn, payload in self._db.execute("SELECT sn, payload FROM owned_servants"):
                records.setdefault(sn, {}).update(json.loads(payload))
            for data in records.values():
                data.setdefault("cost", default_servant_cost(data.get("rarity", 5), data["sn"]))
            by_name = {
                data["name"]: sn for sn, data in records.items() if data.get("name")
            }
            for sn, name, cost, traits, avatar in self._db.execute(
                "SELECT sn, name, cost, traits_json, avatar_url FROM atlas_meta"
            ):
                target_sn = sn if sn in records else by_name.get(name, sn)
                if catalog and catalog.servants and target_sn not in records:
                    continue
                data = records.setdefault(target_sn, dict(sn=target_sn, name=name or target_sn))
                data.update(cost=cost, traits=json.loads(traits), avatar_url=avatar)
                if not data.get("name"):
                    data["name"] = name or target_sn
            return sorted(
                (OwnedServantRecord.model_validate(data) for data in records.values()),
                key=lambda s: (-s.rarity, s.sn),
            )

    def get_servant(
        self,
        sn: str,
        catalog: GameDataCatalog | None = None,
    ) -> OwnedServantRecord | None:
        return next((s for s in self.list_servants(catalog) if s.sn == sn), None)

    def upsert_servant(self, record: OwnedServantRecord) -> OwnedServantRecord:
        stamped = record.model_copy(update={"updated_at": _now()})
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO owned_servants VALUES (?, ?, ?)",
                (stamped.sn, stamped.model_dump_json(), stamped.updated_at),
            )
        return stamped

    def bulk_upsert_servants(self, records: Sequence[OwnedServantRecord]) -> int:
        stamp = _now()
        rows = [
            (s.sn, s.model_copy(update={"updated_at": stamp}).model_dump_json(), stamp)
            for s in records
        ]
        with self._lock, self._db:
            self._db.executemany("INSERT OR REPLACE INTO owned_servants VALUES (?, ?, ?)", rows)
        return len(rows)

    def increment_servant_bond(
        self,
        sn: str,
        *,
        delta: int = 1,
        catalog: GameDataCatalog | None = None,
    ) -> OwnedServantRecord | None:
        if not isinstance(delta, int) or delta < 0:
            raise ValueError("bond increment must be a nonnegative integer")
        with self._lock:
            # Atlas-only entries are metadata, not evidence of an owned servant.
            exists = self._db.execute("SELECT 1 FROM owned_servants WHERE sn = ?", (sn,)).fetchone()
            if not exists and not (catalog and catalog.get_by_sn(sn)):
                return None
            record = self.get_servant(sn, catalog)
            if record is None:
                return None
            return self.upsert_servant(
                record.model_copy(
                    update={
                        "bond_level": min(15, record.bond_level + delta),
                        "owned": record.owned if exists else True,
                    }
                )
            )

    def list_bond_ces(self) -> list[OwnedBondCe]:
        with self._lock:
            saved = {
                row[0]: OwnedBondCe(
                    ce_id=row[0], owned=bool(row[1]), mlb=bool(row[2]), count=row[3]
                )
                for row in self._db.execute("SELECT ce_id, owned, mlb, count FROM owned_bond_ces")
            }
            return [saved[ce.id] for ce in DEFAULT_BOND_CE_CATALOG]

    def save_bond_ces(self, items: Sequence[OwnedBondCe]) -> list[OwnedBondCe]:
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO owned_bond_ces VALUES (?, ?, ?, ?)",
                [(i.ce_id, int(i.owned), int(i.mlb), i.count) for i in items],
            )
            return self.list_bond_ces()

    def upsert_atlas_metadata(self, items: Mapping[str, Mapping[str, Any]]) -> int:
        stamp = _now()
        rows = []
        for sn, item in items.items():
            # Validate before opening a transaction so malformed imports cannot partially persist.
            data = OwnedServantRecord(
                sn=str(sn),
                name=str(item.get("name", "")),
                cost=item.get("cost", default_servant_cost(int(item.get("rarity", 5)), str(sn))),
                traits=normalize_atlas_traits(item.get("traits", ())),
                avatar_url=str(item.get("avatar_url", "")),
            )
            rows.append(
                (
                    data.sn,
                    data.name,
                    data.cost,
                    json.dumps(data.traits, ensure_ascii=False),
                    data.avatar_url,
                    stamp,
                )
            )
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO atlas_meta VALUES (?, ?, ?, ?, ?, ?)", rows
            )
        return len(rows)

    def atlas_meta_count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM atlas_meta").fetchone()[0]


def _extract_skill_info(
    skills_raw: Sequence[Mapping[str, Any]],
) -> tuple[list[str], list[str], list[str]]:
    """Pick the highest-priority (latest rank-up) entry for each active skill slot 1..3."""
    by_num: dict[int, Mapping[str, Any]] = {}
    for sk in skills_raw:
        num = sk.get("num")
        if num in (1, 2, 3):
            prev = by_num.get(num)
            if prev is None or int(sk.get("priority", 0)) >= int(prev.get("priority", 0)):
                by_num[num] = sk
    names: list[str] = []
    icons: list[str] = []
    kinds: list[str] = []
    for num in (1, 2, 3):
        sk = by_num.get(num)
        if not sk:
            names.append(f"技能 {num}")
            icons.append("")
            kinds.append("self_or_party")
            continue
        names.append(str(sk.get("name", f"技能 {num}")))
        icons.append(str(sk.get("icon", "")))
        target_types = {
            str(fn.get("funcTargetType", ""))
            for fn in (sk.get("functions") or ())
            if isinstance(fn, Mapping)
        }
        if "ptselectOneSub" in target_types:
            kinds.append("order_change")
        elif "ptOne" in target_types or "ptOneOther" in target_types:
            kinds.append("single_ally")
        else:
            kinds.append("self_or_party")
    return names, icons, kinds


def parse_atlas_nice_servants(raw_list: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    result = {}
    for item in raw_list:
        if item.get("id") is None:
            continue
        svt_type = item.get("type")
        if isinstance(svt_type, str) and svt_type not in {"normal", "heroine"}:
            continue
        sn = str(item["id"])
        faces = item.get("extraAssets", {}).get("faces", {}).get("ascension", {})
        skill_names, skill_icons, skill_kinds = _extract_skill_info(item.get("skills") or ())
        result[sn] = {
            "name": str(item.get("name", "")),
            "cost": int(item.get("cost", default_servant_cost(int(item.get("rarity", 5)), sn))),
            "traits": list(
                normalize_atlas_traits(item.get("traits", ()), str(item.get("attribute", "")))
            ),
            "avatar_url": str(faces.get("1") or next(iter(faces.values()), "")),
            "skill_names": skill_names,
            "skill_icons": skill_icons,
            "skill_target_kinds": skill_kinds,
        }
    return result


def parse_atlas_mystic_codes(raw_list: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for mc in raw_list:
        if mc.get("id") is None:
            continue
        skills = mc.get("skills") or ()
        skill_names: list[str] = []
        skill_icons: list[str] = []
        skill_kinds: list[str] = []
        for sk in skills[:3]:
            skill_names.append(str(sk.get("name", "")))
            skill_icons.append(str(sk.get("icon", "")))
            ttypes = {
                str(fn.get("funcTargetType", ""))
                for fn in (sk.get("functions") or ())
                if isinstance(fn, Mapping)
            }
            if "ptselectOneSub" in ttypes:
                skill_kinds.append("order_change")
            elif "ptOne" in ttypes or "ptOneOther" in ttypes:
                skill_kinds.append("single_ally")
            else:
                skill_kinds.append("self_or_party")
        faces = mc.get("extraAssets", {}).get("item", {})
        icon_url = str(faces.get("male") or faces.get("female") or "")
        items.append(
            {
                "sn": str(mc["id"]),
                "name": str(mc.get("name", "")),
                "icon_url": icon_url,
                "skill_names": skill_names,
                "skill_icons": skill_icons,
                "skill_target_kinds": skill_kinds,
            }
        )
    return items


def parse_atlas_command_codes(raw_list: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for cc in raw_list:
        if cc.get("id") is None:
            continue
        faces = cc.get("extraAssets", {}).get("faces", {}).get("cc", {})
        icon_url = str(faces.get(str(cc["id"])) or next(iter(faces.values()), ""))
        items.append(
            {
                "id": str(cc["id"]),
                "name": str(cc.get("name", "")),
                "rarity": int(cc.get("rarity", 3)),
                "icon_url": icon_url,
            }
        )
    return items


def sync_atlas_cn_metadata(
    store: RosterStore,
    *,
    cache_path: Path | None = None,
    url: str = ATLAS_CN_NICE_SERVANT_URL,
    fetcher: Callable[[str], Any] | None = None,
    timeout_sec: float = 30.0,
) -> dict[str, Any]:
    if fetcher is not None:
        raw = fetcher(url)
    else:
        with urlopen(url, timeout=timeout_sec) as response:
            raw = json.load(response)
    parsed = parse_atlas_nice_servants(raw)
    count = store.upsert_atlas_metadata(parsed)
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return {"synced_count": count, "source": url}
