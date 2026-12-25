"""Three-layer storage isolation: Framework / Shared Master DB / Personal User DB."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fgo_maa.domain.game_data import (
    KNOWN_MULTI_FORM_SERVANTS,
    GameDataCatalog,
    ServantFormProfile,
    classify_form_category,
)
from fgo_maa.domain.roster import default_servant_cost
from fgo_maa.web.roster_store import (
    parse_atlas_command_codes,
    parse_atlas_mystic_codes,
    parse_atlas_nice_servants,
)

CLASS_DISPLAY_MAP: dict[str, str] = {
    "saber": "Saber",
    "archer": "Archer",
    "lancer": "Lancer",
    "rider": "Rider",
    "caster": "Caster",
    "assassin": "Assassin",
    "berserker": "Berserker",
    "ruler": "Ruler",
    "avenger": "Avenger",
    "mooncancer": "MoonCancer",
    "alterego": "AlterEgo",
    "foreigner": "Foreigner",
    "pretender": "Pretender",
    "beast": "Beast",
    "unbeast": "Beast",
    "shielder": "Shielder",
}

NP_CARD_MAP: dict[str, str] = {
    "1": "arts",
    "2": "buster",
    "3": "quick",
    "arts": "arts",
    "buster": "buster",
    "quick": "quick",
}


@dataclass(frozen=True)
class StorageLayout:
    """Resolved paths for the 3 isolated layers."""

    framework_root: Path
    master_db_dir: Path
    master_ce_templates_dir: Path
    user_data_dir: Path
    user_ce_templates_dir: Path
    roster_db: Path
    presets_path: Path
    run_settings_path: Path
    telemetry_db: Path
    log_dir: Path


def resolve_app_bundle_parent(executable: Path | None = None) -> Path | None:
    """When running inside a macOS `*.app` bundle, return the folder containing the `.app`."""
    exe = (executable or Path(sys.executable)).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent.parent
    return None


def resolve_default_project_root() -> Path:
    """Return the read-only framework/assets root for both frozen apps and source checkouts."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    cwd = Path(".").resolve()
    if (cwd / "assets").is_dir():
        return cwd
    return Path(__file__).resolve().parents[3]


def _default_user_data_dir(root: Path) -> Path:
    """Resolve personal user_data dir: beside `.app`, beside `source/`, or under `root`."""
    if getattr(sys, "frozen", False):
        bundle_parent = resolve_app_bundle_parent()
        if bundle_parent is not None:
            return bundle_parent / "user_data"
        return Path(sys.executable).resolve().parent / "user_data"
    if root.name == "source" and (
        (root.parent / "user_data").is_dir() or (root.parent / "AGENTS.md").is_file()
    ):
        return root.parent / "user_data"
    return root / "user_data"


def resolve_storage_layout(
    project_root: Path,
    *,
    master_db_dir: Path | None = None,
    user_data_dir: Path | None = None,
    roster_db: Path | str | None = None,
    presets_path: Path | None = None,
    run_settings_path: Path | None = None,
    telemetry_db: Path | None = None,
    log_dir: Path | None = None,
) -> StorageLayout:
    root = project_root.resolve()
    env_master = os.environ.get("FGO_MAA_MASTER_DB_DIR")
    env_user = os.environ.get("FGO_MAA_USER_DATA_DIR")
    resolved_master = (
        master_db_dir
        if master_db_dir is not None
        else (Path(env_master) if env_master else root / "database" / "master")
    ).resolve()
    resolved_user = (
        user_data_dir
        if user_data_dir is not None
        else (Path(env_user) if env_user else _default_user_data_dir(root))
    ).resolve()

    resolved_roster = (
        Path(roster_db) if isinstance(roster_db, (Path, str)) and str(roster_db) != ":memory:"
        else (resolved_user / "roster.db")
    )
    resolved_presets = (
        presets_path if presets_path is not None else (resolved_user / "presets.json")
    )
    resolved_run_settings = (
        run_settings_path
        if run_settings_path is not None
        else (resolved_user / "run_settings.json")
    )
    resolved_telemetry = (
        telemetry_db if telemetry_db is not None else (resolved_user / "telemetry.db")
    )
    resolved_logs = log_dir if log_dir is not None else (resolved_user / "logs")

    return StorageLayout(
        framework_root=root,
        master_db_dir=resolved_master,
        master_ce_templates_dir=resolved_master / "ce_templates",
        user_data_dir=resolved_user,
        user_ce_templates_dir=resolved_user / "support_templates" / "ces",
        roster_db=resolved_roster,
        presets_path=resolved_presets,
        run_settings_path=resolved_run_settings,
        telemetry_db=resolved_telemetry,
        log_dir=resolved_logs,
    )


def _copy_sqlite_consistent(src: Path, dst: Path) -> None:
    """Create a WAL-consistent SQLite snapshot via backup API and publish atomically."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{dst.name}.", suffix=".tmp", dir=dst.parent, delete=False
        ) as handle:
            tmp_path = Path(handle.name)
        with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as src_conn:
            with sqlite3.connect(tmp_path) as dst_conn:
                src_conn.backup(dst_conn)
                dst_conn.commit()
        os.replace(tmp_path, dst)
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()


def migrate_legacy_user_data(layout: StorageLayout) -> list[str]:
    """Copy legacy `data/` personal files into `user_data/` once without deleting originals."""
    migrated: list[str] = []
    legacy_pairs = [
        (layout.framework_root / "data" / "roster.db", layout.roster_db),
        (layout.framework_root / "data" / "presets.json", layout.presets_path),
        (layout.framework_root / "debug" / "telemetry.db", layout.telemetry_db),
    ]
    for src, dst in legacy_pairs:
        if src.is_file() and not dst.exists() and str(dst) != ":memory:":
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.suffix == ".db":
                _copy_sqlite_consistent(src, dst)
            else:
                shutil.copy2(src, dst)
            migrated.append(f"{src.name} -> {dst}")
    return migrated


def extract_multi_form_profiles_from_atlas(
    raw_servants: Sequence[Mapping[str, Any]],
    *,
    curated: Sequence[ServantFormProfile] = KNOWN_MULTI_FORM_SERVANTS,
) -> list[ServantFormProfile]:
    """Automatically classify all multi-form servants from Atlas CN nice_servant.json.

    Three categories:
    1. Distinct kit distinguished by servant display name (same NP, different skills,
       e.g. U-Olga Marie 4000100).
    2. Distinct kit distinguished by Noble Phantasm name (e.g. Melusine 304800, Ptolemy 205000).
    3. Same kit across ascensions with different support display names (auto-merged).
    """
    curated_by_sn: dict[str, list[ServantFormProfile]] = {}
    for prof in curated:
        curated_by_sn.setdefault(prof.sn, []).append(prof)

    profiles: list[ServantFormProfile] = list(curated)
    seen_sns = set(curated_by_sn.keys())

    for svt in raw_servants:
        if svt.get("type") not in {"normal", "heroine"} or svt.get("id") is None:
            continue
        sn = str(svt["id"])
        if sn in seen_sns or sn == "800100":
            # Mash (800100) does not appear in regular friend support pools.
            continue
        base_name = str(svt.get("name", "")).strip()
        if not base_name:
            continue

        aa = svt.get("ascensionAdd") or {}
        asc_names: dict[str, str] = {}
        for field in ("overWriteServantName", "overWriteServantBattleName"):
            raw_map = (aa.get(field) or {}).get("ascension") or {}
            if isinstance(raw_map, Mapping):
                for asc_k, val in raw_map.items():
                    if isinstance(val, str) and val.strip() and val.strip() != base_name:
                        asc_names[str(asc_k)] = val.strip()

        # Detect non-rankup (strengthStatus == 0) distinct skill kits across ascensions
        skills_by_num: dict[int, set[str]] = {}
        for sk in svt.get("skills") or ():
            if sk.get("strengthStatus", 0) == 0 and sk.get("num") in (1, 2, 3):
                sk_name = str(sk.get("name", "")).strip()
                if sk_name:
                    skills_by_num.setdefault(int(sk["num"]), set()).add(sk_name)
        has_distinct_asc_skills = sum(1 for names in skills_by_num.values() if len(names) > 1) >= 2

        # Detect non-rankup distinct NP cards (e.g. Arts ST vs Buster AoE)
        nps_0 = [
            np
            for np in (svt.get("noblePhantasms") or ())
            if np.get("strengthStatus", 0) == 0
            and str(np.get("name", "")).strip() not in {"", "？？？", "???"}
        ]
        distinct_np_cards = {str(np.get("card", "")) for np in nps_0 if np.get("card")}
        distinct_np_names = {str(np.get("name", "")).strip() for np in nps_0 if np.get("name")}

        if has_distinct_asc_skills and len(distinct_np_cards) <= 1 and asc_names:
            # Same NP, different skill kits across ascensions -> MUST distinguish by servant name
            alt_names = tuple(dict.fromkeys(asc_names.values()))
            profiles.append(
                ServantFormProfile(
                    sn=sn,
                    form_label="初始/低破形态",
                    display_names=(base_name,),
                    np_names=(),
                    distinct_kit=True,
                    distinguish_by="name",
                    kit_summary="不同灵基不同技能模组（同宝具）· 仅能通过从者名区分",
                )
            )
            profiles.append(
                ServantFormProfile(
                    sn=sn,
                    form_label="高破形态",
                    display_names=alt_names,
                    np_names=(),
                    distinct_kit=True,
                    distinguish_by="name",
                    kit_summary="不同灵基不同技能模组（同宝具）· 仅能通过从者名区分",
                )
            )
            seen_sns.add(sn)
        elif len(distinct_np_cards) > 1 and len(distinct_np_names) > 1:
            all_names = tuple(dict.fromkeys([base_name, *asc_names.values()]))
            for np in nps_0:
                np_name = str(np.get("name", "")).strip()
                card_label = {"1": "蓝宝具", "2": "红宝具", "3": "绿宝具"}.get(
                    str(np.get("card", "")), "宝具"
                )
                profiles.append(
                    ServantFormProfile(
                        sn=sn,
                        form_label=f"{card_label}({np_name[:8]})",
                        display_names=all_names,
                        np_names=(np_name,),
                        distinct_kit=True,
                        distinguish_by="np",
                        kit_summary="不同灵基异宝具模组 · 通过宝具名区分",
                    )
                )
            seen_sns.add(sn)
        elif asc_names:
            all_names = tuple(dict.fromkeys([base_name, *asc_names.values()]))
            if len(all_names) > 1:
                profiles.append(
                    ServantFormProfile(
                        sn=sn,
                        form_label="全灵基",
                        display_names=all_names,
                        np_names=(),
                        distinct_kit=False,
                        distinguish_by="none",
                        kit_summary="同模组多灵基显示名（自动合并匹配）",
                    )
                )
                seen_sns.add(sn)

    return profiles


def build_master_database(
    *,
    atlas_dir: Path,
    output_dir: Path,
    bbc_servant_path: Path | None = None,
    bbc_master_path: Path | None = None,
) -> dict[str, Any]:
    """Compile compact, offline-ready, shareable Master DB under `database/master/`."""
    output_dir.mkdir(parents=True, exist_ok=True)

    svt_raw_path = atlas_dir / "nice_servant.json"
    raw_servants: list[dict[str, Any]] = []
    if svt_raw_path.is_file():
        raw_servants = json.loads(svt_raw_path.read_text(encoding="utf-8"))

    atlas_parsed = parse_atlas_nice_servants(raw_servants) if raw_servants else {}
    raw_by_sn = {
        str(item["id"]): item
        for item in raw_servants
        if item.get("id") is not None and item.get("type") in {"normal", "heroine"}
    }

    bbc_catalog = (
        GameDataCatalog.from_bbchannel_files(
            bbc_servant_path if bbc_servant_path and bbc_servant_path.is_file() else None,
            bbc_master_path if bbc_master_path and bbc_master_path.is_file() else None,
        )
        if (bbc_servant_path and bbc_servant_path.is_file())
        else GameDataCatalog()
    )
    bbc_by_sn = {s.sn: s for s in bbc_catalog.servants if s.sn}

    existing_aliases_by_sn: dict[str, list[str]] = {}
    existing_svts_out = output_dir / "servants.json"
    if existing_svts_out.is_file():
        try:
            loaded_svts = json.loads(existing_svts_out.read_text(encoding="utf-8"))
            if isinstance(loaded_svts, list):
                for item in loaded_svts:
                    if isinstance(item, Mapping) and item.get("sn") and item.get("aliases"):
                        existing_aliases_by_sn[str(item["sn"])] = [
                            str(a).strip() for a in item["aliases"] if str(a).strip()
                        ]
        except Exception:
            existing_aliases_by_sn = {}

    multi_form_profiles = extract_multi_form_profiles_from_atlas(raw_servants)
    forms_by_sn: dict[str, list[ServantFormProfile]] = {}
    for prof in multi_form_profiles:
        forms_by_sn.setdefault(prof.sn, []).append(prof)

    # Merge Atlas CN + BBC aliases into one authoritative, compact list
    all_sns = list(dict.fromkeys([*bbc_by_sn.keys(), *atlas_parsed.keys()]))
    servants_out: list[dict[str, Any]] = []
    for sn in all_sns:
        bbc_s = bbc_by_sn.get(sn)
        atlas_s = atlas_parsed.get(sn)
        raw_s = raw_by_sn.get(sn)

        name = (atlas_s["name"] if atlas_s and atlas_s.get("name") else "") or (
            bbc_s.name if bbc_s else sn
        )
        raw_cls = str(
            (raw_s or {}).get("className") or (bbc_s.servant_class if bbc_s else "")
        ).strip().lower()
        servant_class = CLASS_DISPLAY_MAP.get(
            raw_cls,
            bbc_s.servant_class if (bbc_s and bbc_s.servant_class) else raw_cls.title(),
        )
        rarity = (
            int(raw_s["rarity"])
            if raw_s and raw_s.get("rarity") is not None
            else (bbc_s.rarity if bbc_s else 5)
        )
        cost = (
            int(atlas_s["cost"])
            if atlas_s and atlas_s.get("cost") is not None
            else default_servant_cost(rarity, sn)
        )
        np_color: str | None = bbc_s.np_color.value if (bbc_s and bbc_s.np_color) else None
        if np_color is None and raw_s:
            nps = raw_s.get("noblePhantasms") or []
            if nps:
                np_color = NP_CARD_MAP.get(str(nps[-1].get("card", "")).lower())

        aliases_set: list[str] = list(bbc_s.aliases) if bbc_s else []
        aliases_set.extend(existing_aliases_by_sn.get(sn, ()))
        if bbc_s and bbc_s.name and bbc_s.name != name:
            aliases_set.insert(0, bbc_s.name)
        for prof in forms_by_sn.get(sn, ()):
            for dn in prof.display_names:
                if dn != name:
                    aliases_set.append(dn)
        aliases = list(dict.fromkeys(a.strip() for a in aliases_set if a and a.strip()))

        skill_names = (
            list(atlas_s["skill_names"])
            if atlas_s and atlas_s.get("skill_names")
            else (list(bbc_s.skill_names) if bbc_s else [])
        )
        skill_icons = list(atlas_s.get("skill_icons", [])) if atlas_s else []
        skill_target_kinds = (
            list(atlas_s["skill_target_kinds"])
            if atlas_s and atlas_s.get("skill_target_kinds")
            else ([k.value for k in bbc_s.skill_target_kinds] if bbc_s else [])
        )
        svt_forms = forms_by_sn.get(sn, [])

        np_names: list[str] = []
        if raw_s:
            for np_entry in raw_s.get("noblePhantasms") or ():
                np_nm = str(np_entry.get("name", "")).strip()
                if np_nm and np_nm not in {"？？？", "???"} and np_nm not in np_names:
                    np_names.append(np_nm)
        for prof in svt_forms:
            for np_nm in prof.np_names:
                if np_nm and np_nm not in np_names:
                    np_names.append(np_nm)

        collection_no = int(
            (raw_s or {}).get("collectionNo")
            or (atlas_s or {}).get("collection_no")
            or 0
        )
        servants_out.append(
            {
                "sn": sn,
                "collection_no": collection_no,
                "name": name,
                "servant_class": servant_class,
                "rarity": rarity,
                "cost": cost,
                "np_color": np_color,
                "np_names": np_names,
                "avatar_url": atlas_s.get("avatar_url", "") if atlas_s else "",
                "traits": list(atlas_s.get("traits", [])) if atlas_s else [],
                "trait_variants": list(atlas_s.get("trait_variants", [])) if atlas_s else [],
                "bond_growth": list(atlas_s.get("bond_growth", [])) if atlas_s else [],
                "aliases": aliases,
                "skill_names": skill_names,
                "skill_icons": skill_icons,
                "skill_target_kinds": skill_target_kinds,
                "form_category": classify_form_category(svt_forms),
            }
        )

    servants_out.sort(key=lambda x: (x["collection_no"] == 0, x["collection_no"], x["sn"]))

    # Master equips (preserve existing bundled offline master DB if source files are absent)
    mc_file = atlas_dir / "nice_mystic_code.json"
    existing_mc_out = output_dir / "master_equips.json"
    master_equips_out: list[dict[str, Any]] | None = None
    if mc_file.is_file():
        master_equips_out = parse_atlas_mystic_codes(
            json.loads(mc_file.read_text(encoding="utf-8"))
        )
    elif bbc_catalog.master_equips:
        master_equips_out = [
            {
                "sn": str(m.sn),
                "name": m.name,
                "icon_url": "",
                "skill_names": list(m.skill_names),
                "skill_icons": [],
                "skill_target_kinds": [k.value for k in m.skill_target_kinds],
            }
            for m in bbc_catalog.master_equips
        ]
    elif existing_mc_out.is_file():
        try:
            loaded_mcs = json.loads(existing_mc_out.read_text(encoding="utf-8"))
            if isinstance(loaded_mcs, list):
                master_equips_out = loaded_mcs
        except Exception:
            master_equips_out = None

    # Command codes (preserve existing bundled offline master DB if source file is absent)
    cc_file = atlas_dir / "nice_command_code.json"
    existing_cc_out = output_dir / "command_codes.json"
    command_codes_out: list[dict[str, Any]] | None = None
    if cc_file.is_file():
        command_codes_out = parse_atlas_command_codes(
            json.loads(cc_file.read_text(encoding="utf-8"))
        )
    elif existing_cc_out.is_file():
        try:
            loaded_ccs = json.loads(existing_cc_out.read_text(encoding="utf-8"))
            if isinstance(loaded_ccs, list):
                command_codes_out = loaded_ccs
        except Exception:
            command_codes_out = None

    # Compact Craft Essence catalog (for instant offline search + auto template fetch)
    eq_file = atlas_dir / "nice_equip.json"
    existing_eq_out = output_dir / "equips.json"
    equips_out: list[dict[str, Any]] | None = None
    if eq_file.is_file():
        try:
            raw_eqs = json.loads(eq_file.read_text(encoding="utf-8"))
            if isinstance(raw_eqs, list):
                equips_out = [
                    {
                        "id": int(e["id"]),
                        "collection_no": int(e.get("collectionNo") or 0),
                        "name": str(e.get("name", "")).strip(),
                        "rarity": int(e.get("rarity") or 0),
                        "cost": int(e.get("cost") or 0),
                        "type": str(e.get("type", "")),
                    }
                    for e in raw_eqs
                    if e.get("id") and str(e.get("name", "")).strip()
                ]
                equips_out.sort(
                    key=lambda e: (e["collection_no"] == 0, e["collection_no"], e["id"])
                )
        except Exception:
            equips_out = None
    elif existing_eq_out.is_file():
        try:
            loaded_eqs = json.loads(existing_eq_out.read_text(encoding="utf-8"))
            if isinstance(loaded_eqs, list):
                equips_out = loaded_eqs
        except Exception:
            equips_out = None

    multi_forms_out = [p.model_dump(mode="json") for p in multi_form_profiles]

    meta = {
        "schema_version": 1,
        "built_at": datetime.now(UTC).isoformat(),
        "source": "Atlas Academy CN + BBchannel aliases (offline bundle)",
        "servant_count": len(servants_out),
        "master_equip_count": len(master_equips_out or ()),
        "command_code_count": len(command_codes_out or ()),
        "equip_count": len(equips_out or ()),
        "multi_form_profile_count": len(multi_forms_out),
        "multi_form_summary": {
            "distinct_kit_by_name": sum(
                1 for s in servants_out if s["form_category"] == "distinct_kit_by_name"
            ),
            "distinct_kit_by_np": sum(
                1 for s in servants_out if s["form_category"] == "distinct_kit_by_np"
            ),
            "same_kit_multi_name": sum(
                1 for s in servants_out if s["form_category"] == "same_kit_multi_name"
            ),
        },
    }

    def _write_json_atomic(path: Path, payload: Any, *, indent: int | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(payload, ensure_ascii=False, indent=indent)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write(text)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp_name, path)
        except Exception:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    if servants_out or not (output_dir / "servants.json").is_file():
        _write_json_atomic(output_dir / "servants.json", servants_out)
    if master_equips_out is not None or not existing_mc_out.is_file():
        _write_json_atomic(existing_mc_out, master_equips_out or [])
    if command_codes_out is not None or not existing_cc_out.is_file():
        _write_json_atomic(existing_cc_out, command_codes_out or [])
    if equips_out is not None:
        _write_json_atomic(existing_eq_out, equips_out)
    _write_json_atomic(output_dir / "multi_form_servants.json", multi_forms_out, indent=2)
    _write_json_atomic(output_dir / "meta.json", meta, indent=2)
    return meta


def load_master_multi_form_profiles(master_db_dir: Path) -> tuple[ServantFormProfile, ...]:
    """Load auto-classified multi-form profiles from Master DB, falling back to curated seed."""
    mf_path = master_db_dir / "multi_form_servants.json"
    if mf_path.is_file():
        try:
            raw = json.loads(mf_path.read_text(encoding="utf-8"))
            if isinstance(raw, list) and raw:
                return tuple(ServantFormProfile.model_validate(item) for item in raw)
        except Exception:
            pass
    return KNOWN_MULTI_FORM_SERVANTS
