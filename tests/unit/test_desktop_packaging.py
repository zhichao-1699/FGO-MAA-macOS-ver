"""Tests for standalone macOS packaging, portable layout, and browser-coupled shutdown."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from fgo_maa.domain.game_data import GameDataCatalog, ServantMetadata
from fgo_maa.domain.roster import OwnedServantRecord
from fgo_maa.vision.ocr import AppleVisionOcrEngine, _resolve_bundled_ocr_binary
from fgo_maa.web.app import create_app
from fgo_maa.web.roster_store import RosterStore
from fgo_maa.web.storage import resolve_app_bundle_parent, resolve_storage_layout


def test_resolve_app_bundle_parent():
    fake_exe = Path("/Users/tester/Games/FGO-MAA/FGO-MAA.app/Contents/MacOS/FGO-MAA")
    assert resolve_app_bundle_parent(fake_exe) == Path("/Users/tester/Games/FGO-MAA").resolve()


def test_resolve_storage_layout_shares_sibling_user_data_for_source_dir(tmp_path: Path):
    subproject = tmp_path / "202612-fgo-maa"
    source_dir = subproject / "source"
    user_data_dir = subproject / "user_data"
    source_dir.mkdir(parents=True)
    user_data_dir.mkdir(parents=True)

    layout = resolve_storage_layout(source_dir)
    assert layout.master_db_dir == (source_dir / "database" / "master").resolve()
    assert layout.user_data_dir == user_data_dir.resolve()
    assert layout.roster_db == (user_data_dir / "roster.db").resolve()


def test_resolve_storage_layout_keeps_isolated_tmp_path(tmp_path: Path):
    layout = resolve_storage_layout(tmp_path)
    assert layout.user_data_dir == (tmp_path / "user_data").resolve()


def test_roster_store_master_metadata_stays_in_memory_not_personal_db(tmp_path: Path):
    db_path = tmp_path / "roster.db"
    store = RosterStore(db_path)
    try:
        catalog = GameDataCatalog(
            servants=(
                ServantMetadata(
                    sn="704000",
                    collection_no=309,
                    name="摩根",
                    servant_class="Berserker",
                    rarity=5,
                ),
            )
        )
        store.upsert_servant(
            OwnedServantRecord(
                sn="704000",
                name="摩根",
                owned=True,
                bond_level=10,
                bond_points=1640000,
                bond_limit=11,
            )
        )
        store.set_master_metadata(
            {
                "704000": {
                    "name": "摩根",
                    "cost": 16,
                    "traits": ["王", "圆桌骑士"],
                    "trait_variants": [],
                    "bond_growth": [0, 1000, 2000, 3000],
                    "avatar_url": "https://example.invalid/morgan.png",
                }
            }
        )
        # Personal SQLite atlas_meta table remains empty!
        raw_db_count = store._db.execute("SELECT COUNT(*) FROM atlas_meta").fetchone()[0]
        assert raw_db_count == 0
        assert store.atlas_meta_count() == 1
        assert store.atlas_bond_growth_count() == 1

        servants = store.list_servants(catalog=catalog)
        assert len(servants) == 1
        assert servants[0].bond_growth == (0, 1000, 2000, 3000)
        assert servants[0].traits == ("王", "圆桌骑士")
    finally:
        store.close()


def test_bundled_ocr_binary_resolution(tmp_path: Path, monkeypatch):
    fake_bin = tmp_path / "fgo-maa-vision-ocr"
    fake_bin.write_text("#!/bin/sh\necho '[]'\n", encoding="utf-8")
    fake_bin.chmod(0o755)
    monkeypatch.setenv("FGO_MAA_VISION_OCR_BIN", str(fake_bin))

    assert _resolve_bundled_ocr_binary() == fake_bin
    engine = AppleVisionOcrEngine()
    assert engine._compile() == fake_bin


def test_auto_shutdown_triggers_after_last_ws_disconnect(tmp_path: Path):
    shutdown_called = threading.Event()
    app = create_app(
        project_root=tmp_path,
        roster_db=":memory:",
        auto_shutdown_grace_sec=0.5,
        auto_shutdown_startup_timeout_sec=10.0,
        on_auto_shutdown=shutdown_called.set,
    )
    with TestClient(app) as client:
        with client.websocket_connect("/ws/events") as ws:
            init_msg = ws.receive_json()
            assert init_msg["type"] == "init"
            assert not shutdown_called.is_set()
        # After closing the browser WS, shutdown triggers cleanly past the grace window
        assert shutdown_called.wait(timeout=3.0)


def test_auto_shutdown_cancels_on_quick_page_reload(tmp_path: Path):
    shutdown_called = threading.Event()
    app = create_app(
        project_root=tmp_path,
        roster_db=":memory:",
        auto_shutdown_grace_sec=0.9,
        auto_shutdown_startup_timeout_sec=10.0,
        on_auto_shutdown=shutdown_called.set,
    )
    with TestClient(app) as client:
        with client.websocket_connect("/ws/events") as ws1:
            ws1.receive_json()
        # Simulate quick Cmd+R reload before grace window expires
        time.sleep(0.15)
        with client.websocket_connect("/ws/events") as ws2:
            ws2.receive_json()
            time.sleep(1.0)
            assert not shutdown_called.is_set()


def test_atlas_sync_persists_to_master_cache_and_reloads_catalog(tmp_path: Path):
    """Frozen-style Atlas sync persists new CN servants to user_data/master_cache and reloads."""
    import json

    from fgo_maa.web.storage import resolve_active_master_db_dir

    bundled_master = tmp_path / "bundled_master"
    bundled_master.mkdir()
    (bundled_master / "servants.json").write_text(
        json.dumps(
            [
                {
                    "sn": "100100",
                    "collection_no": 2,
                    "name": "阿尔托莉雅·潘德拉贡",
                    "servant_class": "Saber",
                    "rarity": 5,
                    "cost": 16,
                    "aliases": ["棉被王"],
                    "skill_names": ["魔力放出", "直感", "领导力"],
                    "skill_icons": ["https://example.invalid/s1.png"],
                    "skill_target_kinds": ["self_or_party", "self_or_party", "self_or_party"],
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (bundled_master / "meta.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "built_at": "2026-12-25T12:00:00+00:00",
                "servant_count": 1,
            }
        ),
        encoding="utf-8",
    )
    user_data = tmp_path / "user_data"

    def fake_atlas(_url: str):
        return [
            {
                "id": 106500,
                "collectionNo": 461,
                "type": "normal",
                "name": "领主洛格雷斯",
                "className": "saber",
                "rarity": 5,
                "cost": 16,
                "attribute": "star",
                "traits": [{"name": "king"}],
                "bondGrowth": [0, 1000, 2000, 3000],
                "extraAssets": {"faces": {"ascension": {"1": "https://example.invalid/106500.png"}}},
            }
        ]

    capture_payload = {
        "cache": {
            "replaced": {
                "userSvtCollection": [
                    {
                        "svtId": 106500,
                        "status": 2,
                        "friendshipRank": 5,
                        "friendship": 25000,
                        "friendshipExceedCount": 0,
                    }
                ],
                "userSvt": [
                    {
                        "id": 1,
                        "svtId": 106500,
                        "lv": 90,
                        "treasureDeviceLv1": 2,
                        "skillLv1": 10,
                        "skillLv2": 10,
                        "skillLv3": 10,
                        "adjustAtk": 100,
                        "adjustHp": 100,
                    }
                ],
            }
        }
    }

    app1 = create_app(
        project_root=tmp_path,
        master_db_dir=bundled_master,
        user_data_dir=user_data,
        atlas_fetcher=fake_atlas,
    )
    with TestClient(app1) as client:
        # Before Atlas sync: capture import skips unknown servant 106500 and reports it explicitly
        pre_imp = client.post("/api/roster/import-capture", json=capture_payload)
        assert pre_imp.status_code == 200
        assert pre_imp.json()["owned_count"] == 0
        assert pre_imp.json()["skipped_unknown_count"] == 1
        assert pre_imp.json()["skipped_unknown_sns"] == ["106500"]

        # Sync Atlas -> persists to user_data/master_cache and immediately reloads catalog
        sync_res = client.post("/api/catalog/sync-atlas")
        assert sync_res.status_code == 200
        assert sync_res.json()["total_servants"] == 2
        assert (user_data / "master_cache" / "servants.json").is_file()

        # New servant is immediately searchable in catalog AND existing bundled servant kept alias
        cat_new = client.get("/api/catalog/servants?sn=106500").json()
        assert len(cat_new) == 1
        assert cat_new[0]["name"] == "领主洛格雷斯"
        cat_old = client.get("/api/catalog/servants?q=棉被王").json()
        assert any(s["sn"] == "100100" for s in cat_old)

        # Capture import now imports 106500 cleanly!
        post_imp = client.post("/api/roster/import-capture", json=capture_payload)
        assert post_imp.status_code == 200
        assert post_imp.json()["owned_count"] == 1
        assert post_imp.json()["skipped_unknown_count"] == 0

        roster = client.get("/api/roster").json()
        svt_106500 = next(s for s in roster["servants"] if s["sn"] == "106500")
        assert svt_106500["owned"] is True
        assert svt_106500["name"] == "领主洛格雷斯"
        assert svt_106500["bond_level"] == 5

    # Simulate app restart: new app instance loads persisted user_data/master_cache automatically
    app2 = create_app(
        project_root=tmp_path,
        master_db_dir=bundled_master,
        user_data_dir=user_data,
    )
    with TestClient(app2) as client2:
        roster2 = client2.get("/api/roster").json()
        assert any(s["sn"] == "106500" and s["owned"] for s in roster2["servants"])

    # Simulate upgrading bundled app with an even newer master DB -> bundled wins over older cache
    (bundled_master / "meta.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "built_at": "2099-01-01T00:00:00+00:00",
                "servant_count": 999,
            }
        ),
        encoding="utf-8",
    )
    layout = resolve_storage_layout(tmp_path, master_db_dir=bundled_master, user_data_dir=user_data)
    assert resolve_active_master_db_dir(layout) == bundled_master.resolve()


def test_build_app_codesign_identity_resolution():
    import importlib.util

    script_path = Path(__file__).resolve().parents[2] / "scripts" / "build_app.py"
    spec = importlib.util.spec_from_file_location("build_app", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # 1. Defaults to ad-hoc '-' when neither CLI flag nor env var is set
    ident, note = mod.resolve_codesign_identity(env_identity="")
    assert ident == "-" and "ad-hoc" in note

    # 2. Explicit CLI argument overrides env var
    ident2, _ = mod.resolve_codesign_identity(requested="-", env_identity="My Local Cert")
    assert ident2 == "-"

    ident3, note3 = mod.resolve_codesign_identity(
        requested="My Local Cert",
        env_identity="",
    )
    assert ident3 == "My Local Cert" and "My Local Cert" in note3

    # 3. Env var is used when CLI arg is omitted
    ident4, _ = mod.resolve_codesign_identity(env_identity="Env Sign Cert")
    assert ident4 == "Env Sign Cert"


def test_import_auto_endpoint_and_front_back_swap_equivalence(tmp_path: Path):
    import base64
    import json

    from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
    from fgo_maa.domain.roster import OwnedBondCe, OwnedServantRecord

    # 1. Unified /api/roster/import-auto auto-detects both FGO capture (Base64) and Chaldea JSON
    bundled_master = tmp_path / "master"
    bundled_master.mkdir()
    (bundled_master / "servants.json").write_text(
        json.dumps(
            [
                {
                    "sn": "100100",
                    "collection_no": 2,
                    "name": "阿尔托莉雅·潘德拉贡",
                    "servant_class": "Saber",
                    "rarity": 5,
                    "cost": 16,
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    app = create_app(
        project_root=tmp_path,
        master_db_dir=bundled_master,
        user_data_dir=tmp_path / "user_data",
    )
    with TestClient(app) as client:
        capture_json = {
            "cache": {
                "replaced": {
                    "userSvtCollection": [
                        {
                            "svtId": 100100,
                            "status": 2,
                            "friendshipRank": 7,
                            "friendship": 750000,
                            "friendshipExceedCount": 0,
                        }
                    ],
                    "userSvt": [{"id": 1, "svtId": 100100, "lv": 90, "treasureDeviceLv1": 2}],
                }
            }
        }
        b64_payload = base64.b64encode(json.dumps(capture_json).encode("utf-8")).decode("ascii")
        res_cap = client.post(
            "/api/roster/import-auto?mode=overwrite",
            content=b64_payload,
            headers={"Content-Type": "text/plain"},
        )
        assert res_cap.status_code == 200
        body_cap = res_cap.json()
        assert body_cap["detected_format"] == "fgo_capture"
        assert body_cap["owned_count"] == 1
        assert body_cap["bond_points_count"] == 1

        chaldea_json = {
            "servants": {
                "100100": {"obtain": True, "lv": 100, "np": 3, "bond": 9, "skills": [10, 10, 10]}
            }
        }
        res_ch = client.post(
            "/api/roster/import-auto?mode=merge",
            content=json.dumps(chaldea_json),
            headers={"Content-Type": "text/plain"},
        )
        assert res_ch.status_code == 200
        body_ch = res_ch.json()
        assert body_ch["detected_format"] == "chaldea"
        assert body_ch["owned_count"] == 1

    # 2. Frontline <-> Backline swap equivalence when bonus% matches vs differs
    equal_team = [
        OwnedServantRecord(sn=f"s{i}", name=f"从者{i}", owned=True, cost=3, rarity=1, bond_level=5)
        for i in range(1, 6)
    ]
    rec_eq = optimize_bond_teams(
        equal_team,
        [OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1)],
        BondOptimizerRequest(quest_base_bond=1000, support_slot=3, enable_frontline_bonus=True),
    )[0]
    assert len(rec_eq.equivalent_front_back_swaps) == 1
    grp = rec_eq.equivalent_front_back_swaps[0]
    assert grp.front_slots == (1, 2)
    assert grp.back_slots == (4, 5, 6)

    # When frontline servants have a +20% trait CE that backline lacks, swapping changes total bond!
    mixed_team = [
        OwnedServantRecord(
            sn="f1", name="前1", owned=True, cost=3, rarity=1, bond_level=5, traits=("秩序", "善")
        ),
        OwnedServantRecord(
            sn="f2", name="前2", owned=True, cost=3, rarity=1, bond_level=5, traits=("秩序", "善")
        ),
        OwnedServantRecord(sn="b1", name="后1", owned=True, cost=3, rarity=1, bond_level=5),
        OwnedServantRecord(sn="b2", name="后2", owned=True, cost=3, rarity=1, bond_level=5),
        OwnedServantRecord(sn="b3", name="后3", owned=True, cost=3, rarity=1, bond_level=5),
    ]
    rec_diff = optimize_bond_teams(
        mixed_team,
        [OwnedBondCe(ce_id="inspection_report", owned=True, mlb=True, count=1)],
        BondOptimizerRequest(quest_base_bond=1000, support_slot=3, enable_frontline_bonus=True),
    )[0]
    assert rec_diff.equivalent_front_back_swaps == ()

    # 3. Equivalent servant guard: replacing a 5★ (Cost 16) with a 4★ (Cost 12) that unlocks
    #    a strictly higher-bond CE loadout must NOT be listed as an equivalent substitute!
    svts_cost_guard = [
        OwnedServantRecord(sn="a1", name="五星A", owned=True, cost=16, rarity=5, bond_level=5),
        OwnedServantRecord(sn="a2", name="五星B", owned=True, cost=16, rarity=5, bond_level=5),
        OwnedServantRecord(sn="a3", name="五星C", owned=True, cost=16, rarity=5, bond_level=5),
        OwnedServantRecord(sn="a4", name="五星D", owned=True, cost=16, rarity=5, bond_level=5),
        OwnedServantRecord(sn="a5", name="五星E", owned=True, cost=16, rarity=5, bond_level=5),
        # Lower-cost 4★ candidate: frees 4 Cost so the team can equip an extra 12C CE!
        OwnedServantRecord(sn="b4", name="四星替补", owned=True, cost=12, rarity=4, bond_level=5),
    ]
    ces_cost_guard = [
        OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="holmes", owned=True, mlb=True, count=1),
    ]
    # Max cost = 100: five 5★ = 80 Cost -> only room for 1×12C CE (total 92 <= 100, 104 > 100).
    # With four 5★ + one 4★ = 76 Cost -> fits BOTH 12C CEs (76 + 24 = 100 <= 100)!
    # So Rank #1 uses b4 + both CEs, and Rank #2 (all five 5★ + 1 CE) must NOT list b4 as equiv!
    recs_guard = optimize_bond_teams(
        svts_cost_guard,
        ces_cost_guard,
        BondOptimizerRequest(
            quest_base_bond=1000,
            max_cost=100,
            support_slot=6,
            top_k=5,
        ),
    )
    five_star_rec = next(
        (r for r in recs_guard if all(sl.servant_cost == 16 for sl in r.slots)),
        None,
    )
    if five_star_rec is not None:
        all_equiv_sns = {
            cand.sn for sl in five_star_rec.slots for cand in sl.equivalent_servants
        }
        assert "b4" not in all_equiv_sns

    # Exact 116/117 + Portrait 5C regression (5★ slot freed 4 Cost -> fits 5C Portrait for +250):
    svts_portrait = [
        OwnedServantRecord(
            sn="s1", name="主手五星", owned=True, cost=16, rarity=5, bond_level=1,
            traits=("秩序", "善", "女性"),
        ),
        OwnedServantRecord(
            sn="s2", name="四星A", owned=True, cost=12, rarity=4, bond_level=5,
            traits=("秩序", "善", "女性"),
        ),
        OwnedServantRecord(
            sn="s3", name="四星B", owned=True, cost=12, rarity=4, bond_level=6,
            traits=("秩序", "善", "女性"),
        ),
        OwnedServantRecord(
            sn="s4", name="四星C", owned=True, cost=12, rarity=4, bond_level=6,
            traits=("秩序", "善", "女性"),
        ),
        OwnedServantRecord(
            sn="s5", name="四星D", owned=True, cost=12, rarity=4, bond_level=7,
            traits=("秩序", "善", "女性"),
        ),
        OwnedServantRecord(
            sn="s6", name="五星替补", owned=True, cost=16, rarity=5, bond_level=7,
            traits=("秩序", "善", "女性"),
        ),
    ]
    ces_portrait = [
        OwnedBondCe(ce_id="happy_bride", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="inspection_report", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="holmes", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="portrait", owned=True, mlb=True, count=1),
    ]
    recs_p = optimize_bond_teams(
        svts_portrait,
        ces_portrait,
        BondOptimizerRequest(
            quest_base_bond=5436,
            max_cost=117,
            support_slot=3,
            slot_assignments={1: "s1"},
            support_ce_auto=True,
            enable_frontline_bonus=True,
            top_k=5,
        ),
    )
    assert len(recs_p) >= 2
    assert recs_p[0].total_cost == 117
    rec_with_s6 = next((r for r in recs_p if any(sl.sn == "s6" for sl in r.slots)), None)
    assert rec_with_s6 is not None
    s6_slot = next(sl for sl in rec_with_s6.slots if sl.sn == "s6")
    # Every 4★ (Cost 12) frees 4 Cost and equips Portrait 5C (+250 total bond), so none may appear!
    assert all(cand.servant_cost >= 16 for cand in s6_slot.equivalent_servants)


def test_configurable_user_data_first_launch_and_hot_migration(tmp_path: Path):
    """First-launch storage setup, live non-destructive hot migration, and safe adoption."""
    import json

    bundled_master = tmp_path / "bundled_master"
    bundled_master.mkdir()
    (bundled_master / "servants.json").write_text(
        json.dumps(
            [
                {
                    "sn": "100100",
                    "collection_no": 2,
                    "name": "阿尔托莉雅·潘德拉贡",
                    "servant_class": "Saber",
                    "rarity": 5,
                    "cost": 16,
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    cfg_path = tmp_path / "app_support" / "storage.json"

    app1 = create_app(
        project_root=tmp_path,
        master_db_dir=bundled_master,
        storage_config_path=cfg_path,
    )
    with TestClient(app1) as client:
        # 1. Before configuration: needs_storage_setup is True
        info0 = client.get("/api/system/storage").json()
        assert info0["needs_storage_setup"] is True
        assert info0["storage_configured"] is False

        # Populate personal data in default user_data dir
        put_svt = client.put(
            "/api/roster/servants/100100",
            json={
                "sn": "100100",
                "name": "阿尔托莉雅·潘德拉贡",
                "owned": True,
                "level": 90,
                "bond_level": 8,
            },
        )
        assert put_svt.status_code == 200
        save_cfg = client.put(
            "/api/run-settings",
            json={"max_runs": 12, "playtools_port": 1718},
        )
        assert save_cfg.status_code == 200

        # Confirm default location first (clears first-launch flag)
        confirm_def = client.post("/api/system/storage/migrate", json={"mode": "default"})
        assert confirm_def.status_code == 200
        assert confirm_def.json()["storage"]["needs_storage_setup"] is False
        assert cfg_path.is_file()

        # 2. Reject forbidden targets (.app interior and subdirectory of current user_data)
        bad_app = client.post(
            "/api/system/storage/migrate",
            json={"mode": "custom", "target_dir": str(tmp_path / "FGO-MAA.app" / "Contents")},
        )
        assert bad_app.status_code == 400

        bad_sub = client.post(
            "/api/system/storage/migrate",
            json={"mode": "custom", "target_dir": str(tmp_path / "user_data" / "nested")},
        )
        assert bad_sub.status_code == 400

        # 3. Live hot-migration to custom folder (non-destructive, WAL-safe, immediate rebind)
        custom_parent = tmp_path / "my_custom_home"
        mig = client.post(
            "/api/system/storage/migrate",
            json={"mode": "custom", "target_dir": str(custom_parent)},
        )
        assert mig.status_code == 200
        mig_body = mig.json()
        expected_target = (custom_parent / "user_data").resolve()
        assert mig_body["migrated"] is True
        assert mig_body["copied_files"] >= 2
        assert Path(mig_body["target_dir"]) == expected_target
        assert Path(mig_body["storage"]["user_data_dir"]) == expected_target

        # Old dir is preserved intact as backup
        assert (tmp_path / "user_data" / "roster.db").is_file()
        assert (expected_target / "roster.db").is_file()
        assert (expected_target / "run_settings.json").is_file()

        # Live endpoints serve migrated data immediately without restart
        roster_after = client.get("/api/roster").json()
        svt_after = next(s for s in roster_after["servants"] if s["sn"] == "100100")
        assert svt_after["owned"] is True
        assert svt_after["bond_level"] == 8
        rs_after = client.get("/api/run-settings").json()
        assert rs_after["max_runs"] == 12
        assert rs_after["playtools_port"] == 1718

        # Mutate in new location -> old backup remains untouched at bond 8
        client.post("/api/roster/bond-up/100100?delta=1")

    # 4. Restarting app automatically reads persisted storage.json pointing to custom dir
    app2 = create_app(
        project_root=tmp_path,
        master_db_dir=bundled_master,
        storage_config_path=cfg_path,
    )
    with TestClient(app2) as client2:
        info2 = client2.get("/api/system/storage").json()
        assert info2["needs_storage_setup"] is False
        assert Path(info2["user_data_dir"]) == (tmp_path / "my_custom_home" / "user_data").resolve()
        svt2 = next(s for s in client2.get("/api/roster").json()["servants"] if s["sn"] == "100100")
        assert svt2["bond_level"] == 9

    # 5. Fresh install pointing to an existing populated folder adopts it without overwriting!
    fresh_root = tmp_path / "fresh_install"
    fresh_root.mkdir()
    fresh_cfg = tmp_path / "app_support" / "fresh_storage.json"
    app3 = create_app(
        project_root=fresh_root,
        master_db_dir=bundled_master,
        storage_config_path=fresh_cfg,
    )
    with TestClient(app3) as client3:
        adopt = client3.post(
            "/api/system/storage/migrate",
            json={
                "mode": "custom",
                "target_dir": str(tmp_path / "my_custom_home" / "user_data"),
            },
        )
        assert adopt.status_code == 200
        assert adopt.json()["adopted_existing"] is True
        assert adopt.json()["copied_files"] == 0
        svt3 = next(s for s in client3.get("/api/roster").json()["servants"] if s["sn"] == "100100")
        assert svt3["owned"] is True
        assert svt3["bond_level"] == 9

