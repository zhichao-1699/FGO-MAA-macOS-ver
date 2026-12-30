"""Thread-safe local roster persistence and explicitly requested Atlas CN sync."""

import json
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from fgo_maa.domain.game_data import GameDataCatalog
from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    OwnedBondCe,
    OwnedServantRecord,
    ServantTraitVariant,
    default_servant_cost,
    normalize_atlas_traits,
)

ATLAS_CN_NICE_SERVANT_URL = "https://api.atlasacademy.io/export/CN/nice_servant.json"

# Exact CN costume display names for servants whose costumes change Bond CE traits/attributes.
KNOWN_COSTUME_NAMES: dict[str, str] = {
    "102830": "斩首兔女郎",
    "102840": "斩首兔女郎",
    "102850": "斩首兔女郎",
    "301330": "穿刺兔女郎",
    "702830": "疯狂的兔子",
    "800190": "圣骑士",
    "800200": "圣骑士",
    "1000730": "炼狱",
    "1000930": "特拉特拉乌基的守卫",
    "1000940": "黑暗Protea",
    "2301130": "隐藏身份的太阳镜",
}

BOND_RELEVANT_TRAITS: frozenset[str] = frozenset(
    {
        t
        for ce in DEFAULT_BOND_CE_CATALOG
        for t in (*ce.required_traits, *ce.required_all_traits)
    }
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


class RosterStore:
    def __init__(self, db_path: Path | str):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._master_metadata: dict[str, dict[str, Any]] = {}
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
                    avatar_url TEXT NOT NULL, updated_at TEXT NOT NULL,
                    trait_variants_json TEXT NOT NULL DEFAULT '[]',
                    bond_growth_json TEXT NOT NULL DEFAULT '[]');
            """)
            cols = {
                row[1] for row in self._db.execute("PRAGMA table_info(atlas_meta)").fetchall()
            }
            if "trait_variants_json" not in cols:
                self._db.execute(
                    "ALTER TABLE atlas_meta ADD COLUMN "
                    "trait_variants_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "bond_growth_json" not in cols:
                self._db.execute(
                    "ALTER TABLE atlas_meta ADD COLUMN "
                    "bond_growth_json TEXT NOT NULL DEFAULT '[]'"
                )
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
                    s.sn: dict(
                        sn=s.sn,
                        collection_no=s.collection_no,
                        name=s.name,
                        rarity=s.rarity,
                        servant_class=s.servant_class,
                    )
                    for s in catalog.servants
                    if s.sn
                }
                if catalog
                else {}
            )
            for sn, payload in self._db.execute("SELECT sn, payload FROM owned_servants"):
                saved_item = json.loads(payload)
                # Preserve catalog collection_no when stored row lacks one
                if not saved_item.get("collection_no") and sn in records:
                    saved_item.pop("collection_no", None)
                records.setdefault(sn, {}).update(saved_item)
            for data in records.values():
                data.setdefault("cost", default_servant_cost(data.get("rarity", 5), data["sn"]))
            by_name = {
                data["name"]: sn for sn, data in records.items() if data.get("name")
            }
            for sn, meta in self._master_metadata.items():
                name = str(meta.get("name") or "")
                target_sn = sn if sn in records else by_name.get(name, sn)
                if catalog and catalog.servants and target_sn not in records:
                    continue
                data = records.setdefault(target_sn, dict(sn=target_sn, name=name or target_sn))
                data.update(
                    cost=int(meta.get("cost") or default_servant_cost(meta.get("rarity", 5), sn)),
                    traits=list(meta.get("traits") or ()),
                    trait_variants=list(meta.get("trait_variants") or ()),
                    bond_growth=list(meta.get("bond_growth") or ()),
                    avatar_url=str(meta.get("avatar_url") or ""),
                )
                if not data.get("name"):
                    data["name"] = name or target_sn
            for sn, name, cost, traits, avatar, variants_json, bond_growth_json in self._db.execute(
                "SELECT sn, name, cost, traits_json, avatar_url, trait_variants_json, "
                "bond_growth_json FROM atlas_meta"
            ):
                target_sn = sn if sn in records else by_name.get(name, sn)
                if catalog and catalog.servants and target_sn not in records:
                    continue
                data = records.setdefault(target_sn, dict(sn=target_sn, name=name or target_sn))
                data.update(
                    cost=cost,
                    traits=json.loads(traits),
                    trait_variants=json.loads(variants_json or "[]"),
                    bond_growth=json.loads(bond_growth_json or "[]"),
                    avatar_url=avatar,
                )
                if not data.get("name"):
                    data["name"] = name or target_sn
            return sorted(
                (OwnedServantRecord.model_validate(data) for data in records.values()),
                key=lambda s: (s.collection_no == 0, s.collection_no, s.sn),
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

    def replace_servants_atomic(
        self,
        records: Sequence[OwnedServantRecord],
        *,
        clear_existing: bool = False,
        catalog: GameDataCatalog | None = None,
        bond_ces: Sequence[OwnedBondCe] | None = None,
    ) -> tuple[int, int, int]:
        """Atomically import servants (+ optional bond CEs) in a single SQLite transaction.

        Returns `(cleared_count, purged_legacy_count, upserted_count)`. Any exception rolls
        back the entire transaction so an overwrite import can never leave an empty roster.
        """
        stamp = _now()
        rows = [
            (s.sn, s.model_copy(update={"updated_at": stamp}).model_dump_json(), stamp)
            for s in records
        ]
        ce_rows = (
            [(item.ce_id, int(item.owned), int(item.mlb), item.count) for item in bond_ces]
            if bond_ces
            else None
        )
        valid_sns = (
            {s.sn for s in catalog.servants if s.sn}
            if (catalog and catalog.servants)
            else set()
        )
        should_purge_legacy = bool(valid_sns) and not any(
            sn.isdigit() and int(sn) < 1000 for sn in valid_sns
        )
        with self._lock, self._db:
            cleared = 0
            if clear_existing:
                cleared = self._db.execute("SELECT COUNT(*) FROM owned_servants").fetchone()[0]
                self._db.execute("DELETE FROM owned_servants")
            purged = 0
            if should_purge_legacy:
                ghost_sns = [
                    row[0]
                    for row in self._db.execute("SELECT sn FROM owned_servants").fetchall()
                    if row[0].isdigit() and int(row[0]) < 1000 and row[0] not in valid_sns
                ]
                if ghost_sns:
                    self._db.executemany(
                        "DELETE FROM owned_servants WHERE sn = ?", [(sn,) for sn in ghost_sns]
                    )
                    purged = len(ghost_sns)
            self._db.executemany("INSERT OR REPLACE INTO owned_servants VALUES (?, ?, ?)", rows)
            if ce_rows:
                self._db.executemany(
                    "INSERT OR REPLACE INTO owned_bond_ces VALUES (?, ?, ?, ?)", ce_rows
                )
        return cleared, purged, len(rows)

    def purge_legacy_collection_no_rows(self, catalog: GameDataCatalog | None) -> int:
        """Delete ghost rows keyed by bare collection_no ('1'..'999') instead of real sn."""
        if not catalog or not catalog.servants:
            return 0
        valid_sns = {s.sn for s in catalog.servants if s.sn}
        # Only purge if catalog uses real multi-digit FGO SNs (not mock test SNs like '1', '2').
        if any(sn.isdigit() and int(sn) < 1000 for sn in valid_sns):
            return 0
        with self._lock, self._db:
            ghost_sns = [
                row[0]
                for row in self._db.execute("SELECT sn FROM owned_servants").fetchall()
                if row[0].isdigit() and int(row[0]) < 1000 and row[0] not in valid_sns
            ]
            if ghost_sns:
                self._db.executemany(
                    "DELETE FROM owned_servants WHERE sn = ?",
                    [(sn,) for sn in ghost_sns],
                )
            return len(ghost_sns)

    def clear_servants(self) -> int:
        """Delete all personal owned_servants rows (preserves master atlas_meta)."""
        with self._lock, self._db:
            cur = self._db.execute("DELETE FROM owned_servants")
            return int(cur.rowcount or 0)

    def reset_bond_ces(self) -> list[OwnedBondCe]:
        """Reset personal Bond CE ownership back to defaults."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM owned_bond_ces")
            self._db.executemany(
                "INSERT OR REPLACE INTO owned_bond_ces VALUES (?, ?, 1, 1)",
                [
                    (ce.id, int(ce.id in {"lunchtime", "teatime", "portrait"}))
                    for ce in DEFAULT_BOND_CE_CATALOG
                ],
            )
            return self.list_bond_ces()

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
            new_level = min(15, record.bond_level + delta)
            new_limit = (
                max(record.bond_limit, new_level, 10)
                if new_level > record.bond_limit
                else record.bond_limit
            )
            new_capped = (new_level >= 10 and new_level >= new_limit) or (
                record.bond_capped and delta == 0
            )
            if delta > 0:
                if record.bond_growth and new_level < len(record.bond_growth):
                    new_points = int(record.bond_growth[new_level])
                else:
                    new_points = 0
            else:
                new_points = record.bond_points
            return self.upsert_servant(
                record.model_copy(
                    update={
                        "bond_level": new_level,
                        "bond_limit": new_limit,
                        "bond_capped": new_capped,
                        "bond_points": new_points,
                        "owned": record.owned if exists else True,
                    }
                )
            )

    def sync_servant_bond_reading(
        self,
        sn: str,
        *,
        lit_gem_count: int,
        last_gem_full: bool,
        next_exp: int | None = None,
        is_max: bool = False,
        catalog: GameDataCatalog | None = None,
    ) -> OwnedServantRecord | None:
        """Reconcile a live Result_Bond reading into the roster (overwriting stale levels too)."""
        with self._lock:
            exists = self._db.execute("SELECT 1 FROM owned_servants WHERE sn = ?", (sn,)).fetchone()
            if not exists and not (catalog and catalog.get_by_sn(sn)):
                return None
            record = self.get_servant(sn, catalog)
            if record is None:
                return None

            growth = record.bond_growth

            def _step_span(lv: int) -> int | None:
                if not growth or lv < 0 or lv >= len(growth):
                    return None
                floor_pts = int(growth[lv - 1]) if lv > 0 else 0
                return max(1, int(growth[lv]) - floor_pts)

            if is_max:
                k = max(0, min(15, int(lit_gem_count)))
                target_lv = k if k >= 10 else max(record.bond_level, 10)
                target_lv = max(10, min(15, target_lv))
                new_limit = max(record.bond_limit, target_lv, 10)
                new_points = (
                    int(growth[target_lv - 1])
                    if growth and target_lv - 1 < len(growth)
                    else record.bond_points
                )
                return self.upsert_servant(
                    record.model_copy(
                        update={
                            "owned": True,
                            "bond_level": target_lv,
                            "bond_limit": new_limit,
                            "bond_capped": True,
                            "bond_points": new_points,
                        }
                    )
                )

            if next_exp is None or next_exp < 0:
                return None

            k = max(0, min(15, int(lit_gem_count)))
            if k == 0:
                cand_levels = [0]
            elif k >= 15:
                cand_levels = [14]
            else:
                cand_levels = [k - 1, k]

            resolved_lv: int | None = None
            new_points: int | None = None
            if growth:
                valid: list[tuple[int, int]] = []
                for lv in cand_levels:
                    span = _step_span(lv)
                    if span is not None and 0 <= next_exp <= span:
                        valid.append((lv, span))
                if len(valid) == 2:
                    # Both k-1 and k can contain `next_exp`; disambiguate using gem k+1 visibility.
                    lv_low, _ = valid[0]
                    lv_high, span_high = valid[1]
                    fill_if_high = 1.0 - (next_exp / span_high)
                    resolved_lv = (
                        lv_high if (last_gem_full and fill_if_high <= 0.12) else lv_low
                    )
                elif len(valid) == 1:
                    resolved_lv = valid[0][0]
                else:
                    # Guard against OCR glitch (e.g. extra digit making next_exp > span):
                    # do not overwrite with contradictory points.
                    return None
                new_points = max(0, int(growth[resolved_lv]) - int(next_exp))
            else:
                resolved_lv = k if last_gem_full else max(0, k - 1)
                resolved_lv = min(14, resolved_lv)
                new_points = record.bond_points

            min_unlocked = min(15, resolved_lv + 1) if resolved_lv >= 10 else 10
            new_limit = max(record.bond_limit, min_unlocked, 10)
            return self.upsert_servant(
                record.model_copy(
                    update={
                        "owned": True,
                        "bond_level": resolved_lv,
                        "bond_limit": new_limit,
                        "bond_capped": False,
                        "bond_points": new_points,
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
                [
                    (i.ce_id, int(i.owned), int(i.mlb), max(1, i.count) if i.owned else i.count)
                    for i in items
                ],
            )
            return self.list_bond_ces()

    def upsert_atlas_metadata(self, items: Mapping[str, Mapping[str, Any]]) -> int:
        stamp = _now()
        rows = []
        for sn, item in items.items():
            # Validate before opening a transaction so malformed imports cannot partially persist.
            raw_variants = item.get("trait_variants") or ()
            parsed_variants = tuple(
                ServantTraitVariant.model_validate(v)
                for v in raw_variants
                if isinstance(v, Mapping) and v.get("form_label")
            )
            raw_growth = item.get("bond_growth") or ()
            parsed_growth = tuple(int(x) for x in raw_growth if isinstance(x, int) and x >= 0)
            data = OwnedServantRecord(
                sn=str(sn),
                name=str(item.get("name", "")),
                cost=item.get("cost", default_servant_cost(int(item.get("rarity", 5)), str(sn))),
                traits=normalize_atlas_traits(item.get("traits", ())),
                trait_variants=parsed_variants,
                bond_growth=parsed_growth,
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
                    json.dumps(
                        [v.model_dump(mode="json") for v in data.trait_variants],
                        ensure_ascii=False,
                    ),
                    json.dumps(list(data.bond_growth)),
                )
            )
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO atlas_meta VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows
            )
        return len(rows)

    def set_master_metadata(self, items: Mapping[str, Mapping[str, Any]]) -> int:
        """Bind read-only public master metadata in memory without writing it to personal DB."""
        with self._lock:
            self._master_metadata = {
                str(sn): dict(info) for sn, info in items.items() if str(sn)
            }
            return len(self._master_metadata)

    def atlas_meta_count(self) -> int:
        with self._lock:
            db_count = self._db.execute("SELECT COUNT(*) FROM atlas_meta").fetchone()[0]
            return max(len(self._master_metadata), db_count)

    def atlas_variant_count(self) -> int:
        with self._lock:
            mem_count = sum(1 for v in self._master_metadata.values() if v.get("trait_variants"))
            db_count = self._db.execute(
                "SELECT COUNT(*) FROM atlas_meta WHERE trait_variants_json != '[]'"
            ).fetchone()[0]
            return max(mem_count, db_count)

    def atlas_bond_growth_count(self) -> int:
        with self._lock:
            mem_count = sum(1 for v in self._master_metadata.values() if v.get("bond_growth"))
            db_count = self._db.execute(
                "SELECT COUNT(*) FROM atlas_meta WHERE bond_growth_json != '[]'"
            ).fetchone()[0]
            return max(mem_count, db_count)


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


def _format_stage_group_label(
    stages: list[int], stage_names: dict[int, str], base_name: str
) -> str:
    """Format compact Chinese ascension stage label for stages in {1, 2, 3}."""
    s_set = sorted(set(stages))
    if s_set == [1, 2, 3]:
        return "常规灵基"
    if s_set == [1, 2]:
        base_lbl = "第1-2灵基"
    elif s_set == [2, 3]:
        base_lbl = "第2-3灵基"
    elif s_set == [1, 3]:
        base_lbl = "第1/3灵基"
    else:
        base_lbl = f"第{'/'.join(str(x) for x in s_set)}灵基"
    distinct_names = list(
        dict.fromkeys(
            stage_names[x]
            for x in s_set
            if x in stage_names and stage_names[x] and stage_names[x] != base_name
        )
    )
    if len(distinct_names) == 1:
        return f"{base_lbl}({distinct_names[0]})"
    return base_lbl


def _extract_traits_and_variants(
    item: Mapping[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    """Extract permanent traits (with unconditional traitAdd) and ascension/costume variants."""
    base_name = str(item.get("name", "")).strip()
    base_attr = str(item.get("attribute", ""))
    base_traits = set(normalize_atlas_traits(item.get("traits", ()), base_attr))

    # Include permanent unconditional traitAdd (e.g., 23 servants granted 兽科从者 in later updates)
    perm_added: set[str] = set()
    for entry in item.get("traitAdd") or ():
        if not isinstance(entry, Mapping):
            continue
        limit_cnt = entry.get("limitCount", -1)
        cond_type = str(entry.get("condType") or "none").lower()
        if limit_cnt == -1 and cond_type in {"", "none"}:
            perm_added.update(normalize_atlas_traits(entry.get("trait", ())))
    base_traits.update(perm_added)

    aa = item.get("ascensionAdd") or {}
    ind = aa.get("individuality") or {}
    asc_ind: Mapping[str, Any] = ind.get("ascension") or {}
    cos_ind: Mapping[str, Any] = ind.get("costume") or {}
    attr_aa = aa.get("attribute") or {}
    asc_attr: Mapping[str, Any] = attr_aa.get("ascension") or {}
    cos_attr: Mapping[str, Any] = attr_aa.get("costume") or {}
    ow_names: Mapping[str, Any] = (aa.get("overWriteServantName") or {}).get("ascension") or {}

    # Map FGO combat stages: Stage 1 = key '0', Stage 2 = key '1'/'2', Stage 3 = key '3'/'4'
    stage_to_raw_key = {1: "0", 2: "1", 3: "3"}
    stage_traits: dict[int, tuple[str, ...]] = {}
    stage_names: dict[int, str] = {}
    for stage, raw_k in stage_to_raw_key.items():
        alt_k = "2" if stage == 2 else ("4" if stage == 3 else raw_k)
        raw_t = asc_ind.get(raw_k) or asc_ind.get(alt_k)
        st_attr = str(asc_attr.get(raw_k) or asc_attr.get(alt_k) or base_attr)
        if raw_t:
            tset = set(normalize_atlas_traits(raw_t, st_attr)) | perm_added
            if st_attr != base_attr:
                old_attr_cn = set(normalize_atlas_traits((), base_attr))
                new_attr_cn = set(normalize_atlas_traits((), st_attr))
                tset = (tset - old_attr_cn) | new_attr_cn
        else:
            tset = set(base_traits)
            if st_attr != base_attr:
                old_attr_cn = set(normalize_atlas_traits((), base_attr))
                new_attr_cn = set(normalize_atlas_traits((), st_attr))
                tset = (tset - old_attr_cn) | new_attr_cn
        stage_traits[stage] = tuple(sorted(tset))
        ow_nm = str(ow_names.get(raw_k) or ow_names.get(alt_k) or "").strip()
        if ow_nm:
            stage_names[stage] = ow_nm

    # Group stages by their bond-relevant trait signature
    by_bond_sig: dict[tuple[str, ...], list[int]] = {}
    full_for_sig: dict[tuple[str, ...], tuple[str, ...]] = {}
    for stage in (1, 2, 3):
        t_full = stage_traits[stage]
        sig = tuple(sorted(t for t in t_full if t in BOND_RELEVANT_TRAITS))
        by_bond_sig.setdefault(sig, []).append(stage)
        full_for_sig.setdefault(sig, t_full)

    # Check costumes for distinct bond-relevant trait signatures
    costume_groups: dict[tuple[str, ...], list[str]] = {}
    costume_full: dict[tuple[str, ...], tuple[str, ...]] = {}
    profile_costumes: Mapping[str, Any] = (item.get("profile") or {}).get("costume") or {}
    all_cos_keys = list(dict.fromkeys([*cos_ind.keys(), *cos_attr.keys()]))
    for ck in all_cos_keys:
        raw_t = cos_ind.get(ck)
        c_attr = str(cos_attr.get(ck) or base_attr)
        if raw_t:
            tset = set(normalize_atlas_traits(raw_t, c_attr)) | perm_added
            if c_attr != base_attr:
                old_attr_cn = set(normalize_atlas_traits((), base_attr))
                new_attr_cn = set(normalize_atlas_traits((), c_attr))
                tset = (tset - old_attr_cn) | new_attr_cn
        elif c_attr != base_attr:
            old_attr_cn = set(normalize_atlas_traits((), base_attr))
            new_attr_cn = set(normalize_atlas_traits((), c_attr))
            tset = (set(base_traits) - old_attr_cn) | new_attr_cn
        else:
            continue
        t_full = tuple(sorted(tset))
        sig = tuple(sorted(t for t in t_full if t in BOND_RELEVANT_TRAITS))
        if sig in by_bond_sig:
            continue
        cm = profile_costumes.get(str(ck)) or {}
        cname = (
            str(cm.get("shortName") or cm.get("name") or "").strip()
            or KNOWN_COSTUME_NAMES.get(str(ck), f"灵衣#{ck}")
        )
        lbl = f"灵衣「{cname}」"
        costume_groups.setdefault(sig, [])
        if lbl not in costume_groups[sig]:
            costume_groups[sig].append(lbl)
        costume_full.setdefault(sig, t_full)

    # Combine ascension variants + distinct costume variants
    total_distinct = len(by_bond_sig) + len(costume_groups)
    variants_out: list[dict[str, Any]] = []
    if total_distinct >= 2:
        for sig, stages in by_bond_sig.items():
            variants_out.append(
                {
                    "form_label": _format_stage_group_label(stages, stage_names, base_name),
                    "traits": list(full_for_sig[sig]),
                }
            )
        for sig, clabels in costume_groups.items():
            variants_out.append(
                {
                    "form_label": "/".join(clabels),
                    "traits": list(costume_full[sig]),
                }
            )

    return sorted(base_traits), variants_out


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
        traits, trait_variants = _extract_traits_and_variants(item)
        result[sn] = {
            "collection_no": int(item.get("collectionNo") or 0),
            "name": str(item.get("name", "")),
            "cost": int(item.get("cost", default_servant_cost(int(item.get("rarity", 5)), sn))),
            "traits": traits,
            "trait_variants": trait_variants,
            "bond_growth": [
                int(x) for x in (item.get("bondGrowth") or ()) if isinstance(x, int) and x >= 0
            ],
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


def fetch_atlas_cn_servants(
    *,
    url: str = ATLAS_CN_NICE_SERVANT_URL,
    fetcher: Callable[[str], Any] | None = None,
    timeout_sec: float = 30.0,
) -> Any:
    if fetcher is not None:
        return fetcher(url)
    req = Request(url, headers={"User-Agent": "fgo-maa/1.0"})
    with urlopen(req, timeout=timeout_sec) as response:
        return json.load(response)


def sync_atlas_cn_metadata(
    store: RosterStore,
    *,
    cache_path: Path | None = None,
    url: str = ATLAS_CN_NICE_SERVANT_URL,
    fetcher: Callable[[str], Any] | None = None,
    timeout_sec: float = 30.0,
    persist_to_personal_db: bool = True,
) -> dict[str, Any]:
    raw = fetch_atlas_cn_servants(url=url, fetcher=fetcher, timeout_sec=timeout_sec)
    parsed = parse_atlas_nice_servants(raw)
    if persist_to_personal_db:
        count = store.upsert_atlas_metadata(parsed)
    else:
        count = store.set_master_metadata(parsed)
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return {"synced_count": count, "source": url}
