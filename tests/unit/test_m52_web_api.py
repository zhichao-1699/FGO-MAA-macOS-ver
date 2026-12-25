"""Integration tests for M5.2 Web Console APIs (Master Equips, Roster, Bond Optimizer)."""

from pathlib import Path

from fastapi.testclient import TestClient

from fgo_maa.hooks import HookEvent, HookEventType
from fgo_maa.web.app import create_app


def _make_client(tmp_path: Path, **kwargs) -> TestClient:
    project_root = Path(__file__).resolve().parents[2]
    app = create_app(
        project_root=project_root,
        user_data_dir=tmp_path,
        telemetry_db=tmp_path / "telemetry.db",
        presets_path=tmp_path / "presets.json",
        run_settings_path=tmp_path / "run_settings.json",
        roster_db=tmp_path / "roster.db",
        log_dir=tmp_path / "logs",
        static_dir=tmp_path / "no_static",
        probe_fn=lambda: {
            "connected": False,
            "window_title": "",
            "playtools_address": "",
            "error": "",
        },
        **kwargs,
    )
    return TestClient(app)


def test_master_equips_and_chaldea_plan_team_extraction(tmp_path: Path):
    chaldea_url = (
        "https://link.chaldea.center/laplace/share?data="
        "GH4sIAAAAAAACCu2Wy27bMBBF_2XWU2BIPSxx17gNGiCrxl0FRsBIjEWYekSiBBiG_r0gZctGkqYI2qSbwg"
        "-a1Hju-FzNwHsodXXRa5ODSIMAQTbNcZtyhMdedRbEHrQ7CYnihDhCU8hOgWAIqlLl7pvsChDA7iiJ4zuWR"
        "nl6TzAi1I3VddW5BKXeFHa3LKSuQNi2Vwi57uS9UV8HVVkQD9J0CqGpdWUv-oeHDkTVG4PQ6bI30qrPeg7y"
        "qt-lVT-aKWpEsEqWTqiSpTp-tdx1VmfLOle-hHl3lYMIA0IwalAGBCNXbHWplclvBtuBuN1DN1gXt6CQyIX"
        "qUttl3btaQ4Ruq425yl1oskjDiHAR8yAiTBKKIlofIq4HF8EI_XPtAasqn479qXv4Kzaf5ZjbXQ8gIgQzgG"
        "CcEKTdXtY9CO7LKZqzTaauXXUXrZLbGVKmXAbn0WOvG3Z0cSJjnsd7oRGh65umbu1q1ygQUNWVAoRMtvmNb"
        "VW1sYVyjt5GRPjktUbI6rKUVT5B9nBCYkFImIREYexXxqLDmkzni5jWI87EeUAUvY6cU8qiiJBT6qFzSoP4"
        "rdRP0CfFmTo_wKB_S_0cSULEXkeSEo8jwpSCaQnjP7gLJ72nQNIzHuycB3uBx9TjEw7Of89jijc--hc81gj"
        "3Mtv2zaFHfZL5bT0i5MqojbSu3UcEmR3Gz-0e7JTI4wB0XEHQAY_362xWNUbuVLuS7UbZ05Q77gmhlVVelw"
        "4IIdiiVV1Ru5npOIzOtpfU-KxGH6r2Tr9NWiuzLeDhwzwzfVI3LkB8Ygi6W32Zb4ZWW51Jc2oW2eaTw9yZ-"
        "-5Q2IcaflLj_y143nMf2wWvWUDvYQH9dQveXObaCS9bbVf-v5GXG38CLt58-PMJAAA%3D"
    )
    with _make_client(tmp_path) as client:
        mc_resp = client.get("/api/catalog/master-equips")
        assert mc_resp.status_code == 200
        equips = mc_resp.json()
        assert len(equips) >= 10
        assert any("战斗服" in e["name"] or "决战" in e["name"] for e in equips)

        imp = client.post(
            "/api/plans/import",
            json={"source_type": "auto", "content": chaldea_url},
        )
        assert imp.status_code == 200
        body = imp.json()
        assert body["detected_format"] == "chaldea_url"
        assert len(body["team_servants"]) >= 3
        assert body["summary"]["wave_count"] == 3


def test_roster_crud_chaldea_import_atlas_sync_and_bond_optimizer(tmp_path: Path):
    def mock_atlas(_url: str):
        return [
            {
                "id": 2300500,
                "type": "normal",
                "name": "Archetype: Earth",
                "rarity": 5,
                "cost": 16,
                "attribute": "star",
                "traits": [{"name": "good"}, {"name": "lawful"}, {"name": "king"}],
                "extraAssets": {
                    "faces": {"ascension": {"1": "https://static.atlasacademy.io/CN/Faces/2300500.png"}}
                },
            },
            {
                "id": 704000,
                "type": "normal",
                "name": "摩根",
                "rarity": 5,
                "cost": 16,
                "attribute": "earth",
                "traits": [{"name": "evil"}, {"name": "king"}],
                "extraAssets": {"faces": {"ascension": {"1": "https://example.com/morgan.png"}}},
            },
            {
                "id": 800100,
                "type": "heroine",
                "name": "玛修·基列莱特",
                "rarity": 4,
                "cost": 0,
                "attribute": "earth",
                "traits": [{"name": "good"}, {"name": "lawful"}],
                "extraAssets": {"faces": {"ascension": {"1": "https://example.com/mashu.png"}}},
            },
        ]

    with _make_client(tmp_path, atlas_fetcher=mock_atlas) as client:
        # 1. Sync Atlas metadata (mocked offline)
        sync_res = client.post("/api/catalog/sync-atlas")
        assert sync_res.status_code == 200
        assert sync_res.json()["synced_count"] == 3

        # 2. Import Chaldea box JSON
        imp_res = client.post(
            "/api/roster/import-chaldea",
            json={
                "data": {
                    "servants": {
                        "2300500": {
                            "obtain": True,
                            "lv": 120,
                            "np": 5,
                            "bond": 8,
                            "skills": [10, 10, 10],
                            "appendSkills": [10, 10, 0, 0, 10],
                            "fouAtk": 2000,
                            "fouHp": 2000,
                            "grand": True,
                        },
                        "704000": {
                            "obtain": True,
                            "lv": 100,
                            "np": 2,
                            "bond": 10,
                            "skills": [10, 10, 10],
                            "grand": True,
                        },
                        "800100": {"obtain": True, "lv": 80, "np": 5, "bond": 6},
                    }
                }
            },
        )
        assert imp_res.status_code == 200
        assert imp_res.json()["imported"] == 3

        # 3. Bond +1 endpoint
        up_res = client.post("/api/roster/bond-up/800100")
        assert up_res.status_code == 200
        assert up_res.json()["bond_level"] == 7

        # 4. Update single servant manually
        put_res = client.put(
            "/api/roster/servants/2300500",
            json={
                "sn": "2300500",
                "name": "Archetype: Earth",
                "servant_class": "MoonCancer",
                "rarity": 5,
                "cost": 16,
                "owned": True,
                "level": 120,
                "np_level": 5,
                "bond_level": 8,
                "is_grand": True,
            },
        )
        assert put_res.status_code == 200
        assert put_res.json()["is_grand"] is True

        # 5. Bond CEs list & update (enable real CN 'inspection_report' 秩序且善 +20% CE)
        ces_res = client.get("/api/roster/bond-ces")
        assert ces_res.status_code == 200
        ces = ces_res.json()
        assert len(ces) >= 15
        updated_ces = [
            {
                "ce_id": c["id"],
                "owned": c["owned"] or c["id"] == "inspection_report",
                "mlb": True,
                "count": 1,
            }
            for c in ces
        ]
        save_ces = client.put("/api/roster/bond-ces", json=updated_ces)
        assert save_ces.status_code == 200
        assert any(c["id"] == "inspection_report" and c["owned"] for c in save_ces.json())

        # Verify Morgan exact lookup returns real Atlas avatar & single_ally for S2
        morgan_res = client.get("/api/catalog/servants?sn=704000")
        assert morgan_res.status_code == 200
        morgan_item = morgan_res.json()[0]
        assert morgan_item["skill_target_kinds"][1] == "single_ally"
        assert morgan_item["avatar_url"].startswith("https://")
        assert len(morgan_item["skill_icons"]) == 3

        # Verify Command Codes catalog
        cc_res = client.get("/api/catalog/command-codes?limit=10")
        assert cc_res.status_code == 200
        assert len(cc_res.json()) == 10

        # 6. Optimize bond team (grand_pillar mode with 2 Grand servants)
        opt_res = client.post(
            "/api/optimizer/bond",
            json={
                "battle_mode": "grand_pillar",
                "max_cost": 113,
                "quest_base_bond": 1000,
                "required_servant_sns": ["704000"],
                "locked_ce_costs": {"704000": 12},
                "max_bond_level": 14,
                "only_owned": True,
                "top_k": 3,
            },
        )
        assert opt_res.status_code == 200
        recs = opt_res.json()["recommendations"]
        assert len(recs) >= 1
        top = recs[0]
        assert top["battle_mode"] == "grand_pillar"
        assert top["total_cost"] <= 113
        # Morgan (locked DPS, Black Grail cost 12) still gets a Reward Bond CE as Grand.
        morgan_slot = next(s for s in top["slots"] if s["sn"] == "704000")
        assert morgan_slot["is_grand"] is True
        assert morgan_slot["locked_ce_cost"] == 12
        assert len(morgan_slot["assigned_ce_ids"]) >= 1

        # 7. Coordinator bond_up_slots hook writes back to SQLite roster
        coord = client.app.state.coordinator
        coord._active_team_slots = tuple(
            [
                type("Slot", (), {"sn": "800100", "is_support": False})(),
                type("Slot", (), {"sn": "2300500", "is_support": True})(),
            ]
        )
        coord._on_event(
            HookEvent(
                event_type=HookEventType.RUN_COMPLETED,
                payload={"bond_up_slots": [1]},
            )
        )
        roster_after = client.get("/api/roster").json()["servants"]
        mashu = next(s for s in roster_after if s["sn"] == "800100")
        assert mashu["bond_level"] == 8


def test_preset_decoupling_multiform_olga_pagination_and_storage(tmp_path: Path):
    with _make_client(tmp_path) as client:
        # 1. Storage 3-layer isolation endpoint
        st = client.get("/api/system/storage")
        assert st.status_code == 200
        st_body = st.json()
        assert st_body["master_db_ready"] is True
        assert st_body["master_meta"]["servant_count"] >= 450

        # 2. Presets MUST NOT persist max_runs / refill / teapot / bond guards
        saved = client.post(
            "/api/presets",
            json={
                "name": "纯编队预设",
                "battle_mode": "grand_single",
                "grand_class": "Archer",
                "max_runs": 88,
                "teapot_mode": "on",
                "stop_on_max_bond": True,
            },
        )
        assert saved.status_code == 200
        saved_json = saved.json()
        assert saved_json["battle_mode"] == "grand_single"
        assert saved_json["max_runs"] == 1
        assert saved_json["teapot_mode"] == "ignore"
        assert saved_json["stop_on_max_bond"] is False
        raw_text = (tmp_path / "presets.json").read_text(encoding="utf-8")
        assert "max_runs" not in raw_text
        assert "teapot_mode" not in raw_text

        # 3. Independent RunSettings CRUD
        rs_put = client.put(
            "/api/run-settings",
            json={"max_runs": 25, "teapot_mode": "on", "stop_on_bond_9": True},
        )
        assert rs_put.status_code == 200
        rs_get = client.get("/api/run-settings").json()
        assert rs_get["max_runs"] == 25
        assert rs_get["teapot_mode"] == "on"
        assert rs_get["stop_on_bond_9"] is True

        # 4. U-Olga Marie (4000100) name-only distinct kit separation
        olga_res = client.get("/api/catalog/servants?sn=4000100")
        assert olga_res.status_code == 200
        olga = olga_res.json()[0]
        assert olga["has_distinct_kits"] is True
        assert olga["form_category"] == "distinct_kit_by_name"
        assert len(olga["forms"]) == 2
        assert all(f["distinguish_by"] == "name" for f in olga["forms"])
        exp1 = client.post(
            "/api/support/expand-names", json={"servant_names": ["U-奥尔加玛丽"]}
        ).json()["expanded"]
        assert "奥尔加玛丽·阿尼姆斯菲亚" not in exp1
        exp2 = client.post(
            "/api/support/expand-names", json={"servant_names": ["奥尔加玛丽·阿尼姆斯菲亚"]}
        ).json()["expanded"]
        assert exp2 == ["奥尔加玛丽·阿尼姆斯菲亚"]

        # 5. Paginated catalog filtering (class + rarity + owned_only + X-Total-Count)
        p1 = client.get("/api/catalog/servants?servant_class=Saber&rarity=5&limit=5&offset=0")
        assert p1.status_code == 200
        total_sabers = int(p1.headers["X-Total-Count"])
        assert total_sabers > 5
        assert len(p1.json()) == 5
        assert all(s["servant_class"] == "Saber" and s["rarity"] == 5 for s in p1.json())

        # 6. Master equips carry has_order_change flag accurately
        mcs = client.get("/api/catalog/master-equips").json()
        decisive = next(m for m in mcs if "决战" in m["name"])
        atlas = next(m for m in mcs if "阿特拉斯" in m["name"])
        assert decisive["has_order_change"] is True
        assert atlas["has_order_change"] is False

        # 7. Task dry-run endpoint for Tools tab
        lot = client.post(
            "/api/tasks/dry-run",
            json={"task_name": "lottery", "params": {"target_boxes": 20}},
        )
        assert lot.status_code == 200
        assert lot.json()["metrics"]["target_boxes"] == 20

        # 8. max_runs >= 1 enforcement & drain_remaining_ap round-trip + NP names on catalog
        bad_rs = client.put("/api/run-settings", json={"max_runs": 0})
        assert bad_rs.status_code == 422
        good_rs = client.put(
            "/api/run-settings",
            json={"max_runs": 5, "drain_remaining_ap": True},
        )
        assert good_rs.status_code == 200
        assert good_rs.json()["drain_remaining_ap"] is True
        assert "既已过去的人理之终" in olga["np_names"]
        melusine = client.get("/api/catalog/servants?sn=304800").json()[0]
        assert "尚未知晓的无垢湖光" in melusine["np_names"]
        assert "无人知晓的无垢搏动" in melusine["np_names"]


def test_drain_remaining_ap_and_nfkc_support_matching(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    from fgo_maa.agent.refill_actions import FgoM45RefillAction, RefillSession
    from fgo_maa.domain.refill_policy import RefillPolicy
    from fgo_maa.domain.support_policy import (
        SupportPolicy,
        SupportRowCandidate,
        SupportSelectionMode,
        matches_support_policy,
    )
    from fgo_maa.engine.runner import RunStats, _M1RepeatQuotaAction
    from fgo_maa.web.presets import RunSettingsStore

    # Legacy max_runs=0 on disk gracefully migrates to 1
    rs_file = tmp_path / "run_settings.json"
    rs_file.write_text('{"max_runs": 0}', encoding="utf-8")
    loaded = RunSettingsStore(rs_file).get()
    assert loaded.max_runs == 1
    assert loaded.drain_remaining_ap is False

    # NFKC matching: halfwidth U-奥尔加玛丽 matches fullwidth Ｕ－奥尔加玛丽
    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        servant_names=("U-奥尔加玛丽",),
        np_names=("既已过去的人理之终",),
    )
    row = SupportRowCandidate(
        row_index=0,
        click_point=(500, 300),
        row_box=(0, 200, 1280, 150),
        servant_name="Ｕ－奥尔加玛丽",
        np_name="既已过去的人理之终",
    )
    assert matches_support_policy(row, policy) is True

    # Drain mode continues past max_runs on Repeat Quest until AP refill or safety cap
    stats = RunStats(completed_runs=0, turns_played=3)
    repeat_act = _M1RepeatQuotaAction(
        stats,
        max_runs=1,
        drain_remaining_ap=True,
        max_drain_extra_runs=2,
        require_battle_turn_to_count=True,
    )
    ctx = MagicMock()
    ctx.tasker.controller.post_click.return_value.wait.return_value.succeeded = True
    argv = MagicMock(node_name="Result_RepeatQuest", box=(700, 540, 200, 60))
    # Run 1 finishes -> drain_remaining_ap keeps going
    assert repeat_act.run(ctx, argv).success is True
    assert stats.completed_runs == 1
    assert stats.stop_reason == ""
    ctx.override_next.assert_not_called()

    # In drain mode (completed_runs >= max_runs), FgoM45RefillAction stops instead of eating apples
    reasons: list[str] = []
    refill_act = FgoM45RefillAction(
        RefillSession(policy=RefillPolicy(enabled=True)),
        on_stop_reason=reasons.append,
        refill_allowed_checker=lambda: False,
    )
    refill_res = refill_act.run(ctx, MagicMock(node_name="Refill_DetectedStop"))
    assert refill_res.success is True
    assert reasons and "draining remaining AP" in reasons[0]
    ctx.override_next.assert_called_with("Refill_DetectedStop", ["OuterLoop_Stop"])


def test_codex_review_regressions(tmp_path: Path) -> None:
    import json

    from fgo_maa.web.presets import PresetStore
    from fgo_maa.web.schemas import TeamSlotConfig
    from fgo_maa.web.storage import build_master_database

    # 1. Legacy presets.json with max_runs=0 must still load cleanly
    presets_file = tmp_path / "presets.json"
    presets_file.write_text(
        json.dumps([{"id": "old1", "name": "旧预设", "max_runs": 0, "teapot_mode": "on"}]),
        encoding="utf-8",
    )
    loaded = PresetStore(presets_file).list()
    assert len(loaded) == 1
    assert loaded[0].name == "旧预设"
    assert loaded[0].max_runs == 1

    # 2. Grand dual-CE counts only Normal CE slot cost (Reward CE slot is 0 Cost -> <= 20)
    slot = TeamSlotConfig(
        slot=1,
        name="摩根",
        is_grand=True,
        ce_name="黑之圣杯",
        reward_ce_name="迦勒底午餐时光",
        ce_cost=12,
    )
    assert slot.ce_cost == 12

    # 3. build_master_database preserves existing master_equips & command_codes if raw files absent
    out_dir = tmp_path / "master"
    out_dir.mkdir()
    (out_dir / "master_equips.json").write_text('[{"sn":"1","name":"决战"}]', encoding="utf-8")
    (out_dir / "command_codes.json").write_text('[{"id":"1","name":"纹章"}]', encoding="utf-8")
    atlas_dir = tmp_path / "atlas"
    atlas_dir.mkdir()
    (atlas_dir / "nice_servant.json").write_text("[]", encoding="utf-8")
    meta = build_master_database(atlas_dir=atlas_dir, output_dir=out_dir)
    assert meta["master_equip_count"] == 1
    assert meta["command_code_count"] == 1
    assert json.loads((out_dir / "master_equips.json").read_text("utf-8"))[0]["name"] == "决战"

    # 4. Pagination order must be consistent across pages (no duplicates across offset=0 and 20)
    with _make_client(tmp_path) as client:
        page1 = client.get("/api/catalog/servants?sort=rarity&offset=0&limit=20").json()
        page2 = client.get("/api/catalog/servants?sort=rarity&offset=20&limit=20").json()
        sns1 = {s["sn"] for s in page1}
        sns2 = {s["sn"] for s in page2}
        assert len(sns1) == 20 and len(sns2) == 20
        assert sns1.isdisjoint(sns2)


def test_ce_templates_api_and_custom_creation(tmp_path: Path) -> None:
    import base64

    from fgo_maa.controllers.launcher import classify_boot_screen
    from fgo_maa.controllers.models import DiscoveredTarget, select_fgo_window
    from fgo_maa.vision.ocr import OcrBox

    # 1. Window discovery must NOT misidentify unrelated IDE/browser windows mentioning FGO
    non_fgo = [
        DiscoveredTarget(
            window_id=1,
            bundle_id="com.google.antigravity",
            window_title="FGO MAA WebUI 调试",
            playtools_address=None,
        ),
        DiscoveredTarget(
            window_id=2,
            bundle_id="com.google.Chrome",
            window_title="FGO-MAA Console",
            playtools_address=None,
        ),
    ]
    assert select_fgo_window(non_fgo) is None

    # 2. Boot classifier waits on loading/reconnecting screens instead of spam-tapping
    act, pt, cue = classify_boot_screen((OcrBox("重连中...", 930, 678, 120, 30),))
    assert act == "wait" and pt is None and cue == "重连中"

    # 3. Built-in offline CE templates list + custom upload detection + custom creation & deletion
    with _make_client(tmp_path) as client:
        tpls = client.get("/api/support/ce-templates").json()
        names = {t["name"] for t in tpls}
        assert "迦勒底午茶时光" in names
        assert "迦勒底午餐时光" in names
        assert "来自ＮＦＦ的爱" in names
        assert "黑之圣杯" in names
        # Cost-12 +2.5% Bond CEs must not be in default bond CE list
        bond_ces = client.get("/api/roster/bond-ces").json()
        assert all(c["id"] not in {"wolf_story", "blue_sky", "dream_wardrobe"} for c in bond_ces)

        # Serve built-in template PNG
        img_resp = client.get("/api/support/ce-templates/image/builtin/迦勒底午茶时光.png")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

        # Upload real 720p support fixture -> auto-detect CE boxes -> create custom CE template
        fixture_bytes = (
            Path(__file__).resolve().parents[1] / "fixtures" / "support" / "support_arcueid_01.png"
        ).read_bytes()
        b64 = "data:image/png;base64," + base64.b64encode(fixture_bytes).decode("ascii")
        det = client.post("/api/support/ce-templates/detect-upload", json={"image_base64": b64})
        assert det.status_code == 200
        det_body = det.json()
        assert len(det_body["detected_boxes"]) >= 2
        box = det_body["detected_boxes"][0]

        created = client.post(
            "/api/support/ce-templates/create",
            json={
                "name": "自定义测试礼装",
                "image_base64": det_body["image_base64"],
                "x": box["x"],
                "y": box["y"],
                "w": box["w"],
                "h": box["h"],
                "auto_inset": True,
            },
        )
        assert created.status_code == 200
        assert created.json()["source"] == "custom"
        assert (tmp_path / "support_templates" / "ces" / "自定义测试礼装.png").is_file()

        tpls_after = client.get("/api/support/ce-templates").json()
        assert any(t["name"] == "自定义测试礼装" and t["source"] == "custom" for t in tpls_after)

        deleted = client.delete("/api/support/ce-templates/自定义测试礼装")
        assert deleted.status_code == 200
        assert not (tmp_path / "support_templates" / "ces" / "自定义测试礼装.png").exists()

        # Launch status endpoint responds cleanly
        ls = client.get("/api/device/launch-status")
        assert ls.status_code == 200
        assert ls.json()["status"] == "idle"


def test_m55_defaults_sorting_extra_groups_ce_catalog_and_card_guard(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    import cv2
    import numpy as np

    from fgo_maa.agent.battle_actions import BattleSession, FgoM2PickCardsAction
    from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
    from fgo_maa.domain.game_data import (
        GRAND_EXTRA_1_CLASSES,
        GRAND_EXTRA_2_CLASSES,
        expand_grand_class_group,
    )
    from fgo_maa.domain.plan import AttackAction, BattlePlan, TurnPlan, WavePlan
    from fgo_maa.domain.roster import OwnedBondCe, OwnedServantRecord
    from fgo_maa.web.app import _crop_atlas_equip_face_720p

    # 1. Extra I / Extra II official 4+4 Grand Duel groupings
    assert expand_grand_class_group("Extra I") == GRAND_EXTRA_1_CLASSES
    assert expand_grand_class_group("Extra II") == GRAND_EXTRA_2_CLASSES
    assert set(GRAND_EXTRA_1_CLASSES) == {"Ruler", "Avenger", "MoonCancer", "Shielder"}
    assert set(GRAND_EXTRA_2_CLASSES) == {"AlterEgo", "Foreigner", "Pretender", "Beast"}

    # 2. Optimizer: Extra I/II restriction + Grand 0-Cost locked_reward_ce_ids
    ex_svts = [
        OwnedServantRecord(
            sn="1", name="贞德", servant_class="Ruler", rarity=5, cost=16, owned=True, is_grand=True
        ),
        OwnedServantRecord(
            sn="2", name="黑贞", servant_class="Avenger", rarity=5, cost=16, owned=True
        ),
        OwnedServantRecord(
            sn="3", name="奥伯龙", servant_class="Pretender", rarity=5, cost=16, owned=True
        ),
    ]
    ces = [OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1)]
    recs = optimize_bond_teams(
        ex_svts,
        ces,
        BondOptimizerRequest(
            battle_mode="grand_single",
            allowed_classes=("Extra I",),
            max_cost=32,  # exactly 16 + 16, leaving 0 cost for CEs!
            required_servant_sns=("1",),
            grand_servant_sns=("1",),
            locked_reward_ce_ids={"1": "lunchtime"},
        ),
    )
    assert len(recs) == 1
    rec = recs[0]
    assert {s.sn for s in rec.slots} == {"1", "2"}  # Pretender excluded from Extra I
    assert rec.total_cost == 32  # Grand reward CE is strictly 0 Cost!
    grand_slot = next(s for s in rec.slots if s.sn == "1")
    assert grand_slot.reward_ce_id == "lunchtime"

    # 3. API defaults, ID asc/desc sorting, Extra I/II filtering, and offline CE catalog search
    with _make_client(tmp_path) as client:
        rs = client.get("/api/run-settings").json()
        assert rs["refill"]["enabled"] is True
        assert rs["refill"]["preferred_apples"] == ["gold", "silver", "cobalt", "bronze"]
        assert rs["teapot_mode"] == "ignore"
        assert rs["storm_pod_mode"] == "ignore"
        assert rs["card_click_delay_sec"] == 0.45

        asc = client.get("/api/catalog/servants?sort=id_asc&limit=5").json()
        desc = client.get("/api/catalog/servants?sort=id_desc&limit=5").json()
        asc_nos = [s["collection_no"] for s in asc if s["collection_no"] > 0]
        desc_nos = [s["collection_no"] for s in desc if s["collection_no"] > 0]
        assert asc_nos == sorted(asc_nos)
        assert desc_nos == sorted(desc_nos, reverse=True)
        assert asc_nos[0] < desc_nos[0]

        ex1 = client.get("/api/catalog/servants?servant_class=Extra%20I&limit=50").json()
        assert len(ex1) > 0
        assert all(s["servant_class"] in GRAND_EXTRA_1_CLASSES for s in ex1)

        ex2 = client.get("/api/catalog/servants?servant_class=Extra%20II&limit=50").json()
        assert len(ex2) > 0
        assert all(s["servant_class"] in GRAND_EXTRA_2_CLASSES for s in ex2)

        ce_hits = client.get("/api/support/ce-catalog?q=黑杯").json()
        assert any(e["name"] == "黑之圣杯" for e in ce_hits)

    # 4. Atlas EquipFace 720p cropper produces expected 37x103 template shape
    dummy_face = np.full((68, 150, 3), 180, dtype=np.uint8)
    ok_enc, buf = cv2.imencode(".png", dummy_face)
    assert ok_enc
    cropped = _crop_atlas_equip_face_720p(buf.tobytes())
    assert cropped.shape[:2] == (37, 103)

    # 5. FgoM2PickCardsAction runs backup card guard even on pure normal attack (no NP) on stutter
    plan = BattlePlan(
        name="normal-atk",
        waves=(WavePlan(turns=(TurnPlan(actions=(AttackAction(nps=()),)),)),),
    )
    session = BattleSession.from_battle_dir(
        plan,
        action_delay_sec=0.0,
        card_click_delay_sec=0.0,
        jitter_px=3,
        jitter_sec=0.0,
    )
    action = FgoM2PickCardsAction(session)
    ctx = MagicMock()
    dummy_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    ctx.tasker.controller.post_screencap.return_value.wait.return_value.succeeded = True
    ctx.tasker.controller.cached_image = dummy_frame
    ctx.tasker.controller.post_click.return_value.wait.return_value.succeeded = True
    # Simulate 1 frame where card screen is still open after 3 taps, then exits on backup tap
    hit_rec = MagicMock(hit=True)
    miss_rec = MagicMock(hit=False)
    ctx.run_recognition.side_effect = [hit_rec, miss_rec]

    res = action.run(ctx, MagicMock())
    assert res.success is True
    # 3 initial face cards + 1 backup card tap due to stutter
    assert ctx.tasker.controller.post_click.call_count == 4


def test_m55_grand_ordered_ce_candidates_and_ascension_costume_bond_traits(tmp_path: Path) -> None:
    from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
    from fgo_maa.domain.roster import OwnedBondCe, OwnedServantRecord, ServantTraitVariant
    from fgo_maa.domain.support_policy import (
        SupportActionKind,
        SupportPolicy,
        SupportRowCandidate,
        SupportScreenSnapshot,
        SupportSelectionMode,
        SupportSelectionStateMachine,
        matches_support_policy,
    )

    # 1. Grand support dual-slot: BOTH slots must match their respective candidate lists,
    #    then rows are ranked by front-to-back candidate priority.
    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        grand_servant=True,
        grand_normal_ces=("黑之圣杯", "万华镜", "迦勒底午茶时光"),
        grand_reward_ces=("迦勒底午茶时光", "来自ＮＦＦ的爱", "迦勒底午餐时光"),
        mlb_only=True,
    )
    row_low_prio = SupportRowCandidate(
        row_index=0,
        click_point=(500, 260),
        row_box=(48, 180, 1145, 185),
        is_grand=True,
        is_friend=True,
        grand_normal_ce="万华镜",
        grand_normal_mlb=True,
        grand_reward_ce="迦勒底午餐时光",
        grand_reward_mlb=True,
    )
    row_high_prio = SupportRowCandidate(
        row_index=1,
        click_point=(500, 445),
        row_box=(48, 365, 1145, 185),
        is_grand=True,
        is_friend=False,
        grand_normal_ce="黑之圣杯",
        grand_normal_mlb=True,
        grand_reward_ce="迦勒底午茶时光",
        grand_reward_mlb=True,
    )
    row_single_match = SupportRowCandidate(
        row_index=2,
        click_point=(500, 630),
        row_box=(48, 550, 1145, 185),
        is_grand=True,
        is_friend=True,
        grand_normal_ce="黑之圣杯",
        grand_normal_mlb=True,
        grand_reward_ce="其他礼装",
        grand_reward_mlb=True,
    )
    assert matches_support_policy(row_low_prio, policy)
    assert matches_support_policy(row_high_prio, policy)
    # Single-slot hit MUST be rejected when both normal & reward candidate lists are set!
    assert not matches_support_policy(row_single_match, policy)

    sm = SupportSelectionStateMachine(policy)
    dec = sm.decide(
        SupportScreenSnapshot(rows=(row_low_prio, row_high_prio, row_single_match)),
        now=1.0,
    )
    assert dec.kind is SupportActionKind.SELECT_ROW
    assert dec.row is not None and dec.row.row_index == 1

    # When only normal candidates are set (reward list empty), reward slot is unconstrained
    normal_only_policy = policy.model_copy(update={"grand_reward_ces": ()})
    assert matches_support_policy(row_single_match, normal_only_policy)

    # 2. Ascension / costume conditional Bond CE traits in optimizer
    scathach = OwnedServantRecord(
        sn="301300",
        name="斯卡哈",
        servant_class="Lancer",
        rarity=5,
        cost=16,
        owned=True,
        traits=("善", "女性", "拥有灵衣之人", "星"),
        trait_variants=(
            ServantTraitVariant(form_label="常规灵基", traits=("善", "女性", "拥有灵衣之人", "星")),
            ServantTraitVariant(
                form_label="灵衣「穿刺兔女郎」",
                traits=("兽科从者", "善", "女性", "拥有灵衣之人", "星"),
            ),
        ),
    )
    plain_lancer = OwnedServantRecord(
        sn="300100",
        name="库·丘林",
        servant_class="Lancer",
        rarity=3,
        cost=7,
        owned=True,
        traits=("秩序", "中庸"),
    )
    nff_recs = optimize_bond_teams(
        [scathach, plain_lancer],
        [OwnedBondCe(ce_id="nff_love", owned=True, mlb=True, count=1)],
        BondOptimizerRequest(
            max_cost=40,
            quest_base_bond=1000,
            required_servant_sns=("301300",),
            support_bond_bonus_pct=0.0,
            enable_frontline_bonus=False,
            enable_bond15_bonus=False,
        ),
    )
    assert len(nff_recs) == 1
    sca_slot = next(s for s in nff_recs[0].slots if s.sn == "301300")
    assert sca_slot.ce_bonus_percent == 20.0
    assert sca_slot.recommended_form == "灵衣「穿刺兔女郎」"

    # Generic Lunchtime needs no specific costume -> recommended_form must remain empty
    generic_recs = optimize_bond_teams(
        [scathach],
        [OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1)],
        BondOptimizerRequest(
            max_cost=40,
            quest_base_bond=1000,
            support_bond_bonus_pct=0.0,
            enable_frontline_bonus=False,
            enable_bond15_bonus=False,
        ),
    )
    assert generic_recs[0].slots[0].recommended_form == ""

    # U-Olga Marie cannot mix 1-2破 (星/恶) with 3破 (人/善/活在当下的人类) in one battle
    olga = OwnedServantRecord(
        sn="4000100",
        name="Ｕ－奥尔加玛丽",
        servant_class="Beast",
        rarity=5,
        cost=16,
        owned=True,
        traits=("女性", "星", "秩序"),
        trait_variants=(
            ServantTraitVariant(form_label="第1-2灵基", traits=("女性", "星", "秩序", "恶")),
            ServantTraitVariant(
                form_label="第3灵基(奥尔加玛丽·阿尼姆斯菲亚)",
                traits=("女性", "人", "秩序", "善", "活在当下的人类"),
            ),
        ),
    )
    olga_recs = optimize_bond_teams(
        [olga],
        [
            OwnedBondCe(ce_id="inspection_report", owned=True, mlb=True, count=1),
            OwnedBondCe(ce_id="chaldea_morning", owned=True, mlb=True, count=1),
            OwnedBondCe(ce_id="alien_god", owned=True, mlb=True, count=1),
        ],
        BondOptimizerRequest(
            battle_mode="grand_single",
            max_cost=40,
            quest_base_bond=1000,
            required_servant_sns=("4000100",),
            grand_servant_sns=("4000100",),
            support_bond_bonus_pct=0.0,
            enable_frontline_bonus=False,
            enable_bond15_bonus=False,
        ),
    )
    olga_slot = olga_recs[0].slots[0]
    # 3破 gets inspection_report (+20%) + chaldea_morning (+20%) = +40%, beating 1-2破's +20%!
    assert olga_slot.ce_bonus_percent == 40.0
    assert olga_slot.recommended_form == "第3灵基(奥尔加玛丽·阿尼姆斯菲亚)"

    # 3. Verify live Master DB has U-Olga 3rd ascension override (no 星) & Scathach costume
    with _make_client(tmp_path) as client:
        roster = client.get("/api/roster").json()["servants"]
        olga_db = next(s for s in roster if s["sn"] == "4000100")
        v3 = next(v for v in olga_db["trait_variants"] if "第3灵基" in v["form_label"])
        assert "活在当下的人类" in v3["traits"] and "善" in v3["traits"]
        assert "星" not in v3["traits"]
        sca_db = next(s for s in roster if s["sn"] == "301300")
        assert any("穿刺兔女郎" in v["form_label"] for v in sca_db["trait_variants"])


def test_bond_ce_atk_priority_left_to_right_and_roster_import_clear(tmp_path: Path) -> None:
    from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
    from fgo_maa.domain.roster import OwnedBondCe, OwnedServantRecord

    # 1. Deterministic CE tie-break (Holmes 2000 ATK > Gran Cavallo 1000 > Teatime/Dinnertime 0)
    #    and canonical left-to-right placement across slots 1..6 (20% high-ATK -> 10% -> 5% -> flat)
    servants = [
        OwnedServantRecord(
            sn=f"r{i}",
            name=f"骑兵{i}",
            servant_class="Rider",
            rarity=3,
            cost=7,
            owned=True,
            bond_level=5,
            traits=("恶", "混沌"),
        )
        for i in range(1, 6)
    ]
    ces = [
        OwnedBondCe(ce_id="dinnertime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="teatime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="holmes", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="gran_cavallo", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="lunchtime", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="people_of_chaldea", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="alien_god", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="portrait", owned=True, mlb=True, count=1),
    ]
    # Budget 35 (servants) + 53 (4x12 + 1x5) = 88 -> picks 20% alien_god + 20% people_of_chaldea
    # + 10% lunchtime + 5% holmes (NOT dinnertime!) + portrait (+50 Cost 5)
    (rec,) = optimize_bond_teams(
        servants,
        ces,
        BondOptimizerRequest(
            battle_mode="normal",
            max_cost=88,
            quest_base_bond=2000,
            support_slot=3,
            support_bond_bonus_pct=0.0,
        ),
    )
    assigned_in_slot_order = [
        sl.assigned_ce_ids[0] if sl.assigned_ce_ids else "" for sl in rec.slots
    ]
    assert assigned_in_slot_order == [
        "alien_god",          # Slot 1: 20% + 2000 ATK
        "people_of_chaldea",  # Slot 2: 20% + 1000 ATK
        "lunchtime",          # Slot 4: 10% + 1000 ATK
        "holmes",             # Slot 5: 5% + 2000 ATK (strictly preferred over dinnertime/teatime)
        "portrait",           # Slot 6: low-cost +50 flat at tail
    ]

    # 2. Roster import merge vs overwrite & DELETE /api/roster/servants clear endpoint
    with _make_client(tmp_path) as client:
        # Initial merge import with 2 servants
        r1 = client.post(
            "/api/roster/import-chaldea",
            json={
                "mode": "merge",
                "data": {
                    "servants": {
                        "1": {"cur": {"favorite": True, "ascension": 4, "npLv": 3}, "bond": 10},
                        "2": {"cur": {"favorite": True, "ascension": 4, "npLv": 2}, "bond": 8},
                    }
                },
            },
        )
        assert r1.status_code == 200 and r1.json()["owned_count"] == 2

        # Merge import with servant #3 -> keeps #1, #2, and adds #3
        r2 = client.post(
            "/api/roster/import-chaldea",
            json={
                "mode": "merge",
                "data": {
                    "servants": {
                        "3": {"cur": {"favorite": True, "ascension": 4, "npLv": 1}, "bond": 5},
                    }
                },
            },
        )
        assert r2.status_code == 200
        assert client.get("/api/roster").json()["stats"]["owned"] == 3

        # Overwrite import with only servant #3 -> clears #1 & #2, only #3 remains owned
        r3 = client.post(
            "/api/roster/import-chaldea",
            json={
                "mode": "overwrite",
                "data": {
                    "servants": {
                        "3": {"cur": {"favorite": True, "ascension": 4, "npLv": 5}, "bond": 9},
                    }
                },
            },
        )
        assert r3.status_code == 200 and r3.json()["mode"] == "overwrite"
        assert r3.json()["cleared_previous"] >= 3
        assert client.get("/api/roster").json()["stats"]["owned"] == 1

        # Clear roster endpoint empties all personal records and resets bond CEs if requested
        r4 = client.delete("/api/roster/servants?reset_bond_ces=true")
        assert r4.status_code == 200 and r4.json()["cleared"] == 1
        assert client.get("/api/roster").json()["stats"]["owned"] == 0


def test_capture_import_api_and_catalog_bond_filter_sort(tmp_path: Path) -> None:
    import base64
    import json

    with _make_client(tmp_path) as client:
        # Pick 3 known SNs from the master catalog
        svts_all = client.get("/api/catalog/servants?limit=5").json()
        assert len(svts_all) >= 3
        sn1, sn2, sn3 = svts_all[0]["sn"], svts_all[1]["sn"], svts_all[2]["sn"]

        capture_payload = {
            "cache": {
                "replaced": {
                    "userSvtCollection": [
                        {
                            "svtId": sn1,
                            "status": 2,
                            "friendship": 1_200_000,
                            "friendshipRank": 9,
                            "friendshipExceedCount": 0,
                        },
                        {
                            "svtId": sn2,
                            "status": 2,
                            "friendship": 400_000,
                            "friendshipRank": 6,
                            "friendshipExceedCount": 0,
                        },
                        {
                            "svtId": sn3,
                            "status": 2,
                            "friendship": 8_500_000,
                            "friendshipRank": 15,
                            "friendshipExceedCount": 5,
                        },
                    ],
                    "userSvt": [
                        {
                            "id": "11",
                            "svtId": sn1,
                            "lv": "100",
                            "treasureDeviceLv1": "3",
                            "skillLv1": "10",
                            "skillLv2": "10",
                            "skillLv3": "10",
                            "adjustAtk": "200",
                            "adjustHp": "200",
                        },
                        {
                            "id": "22",
                            "svtId": sn2,
                            "lv": "80",
                            "treasureDeviceLv1": "1",
                            "skillLv1": "9",
                            "skillLv2": "9",
                            "skillLv3": "9",
                            "adjustAtk": "100",
                            "adjustHp": "100",
                        },
                        {
                            "id": "33",
                            "svtId": sn3,
                            "lv": "120",
                            "treasureDeviceLv1": "5",
                            "skillLv1": "10",
                            "skillLv2": "10",
                            "skillLv3": "10",
                            "adjustAtk": "200",
                            "adjustHp": "200",
                        },
                        {"id": "99", "svtId": "9401970", "limitCount": "4"},
                    ],
                    "userSvtGrand": [{"svtId": sn3, "grandSvt": 1}],
                }
            }
        }
        b64_bytes = base64.b64encode(json.dumps(capture_payload).encode("utf-8"))
        resp = client.post(
            "/api/roster/import-capture?mode=overwrite",
            content=b64_bytes,
            headers={"Content-Type": "text/plain"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["owned_count"] == 3
        assert body["grand_count"] == 1
        assert body["bond_points_count"] == 3
        assert body["bond_ces_imported"] >= 1

        # Verify bond_min/bond_max & bond_capped filtering + bond_desc/bond_asc sorting
        r_desc = client.get("/api/catalog/servants?owned_only=true&sort=bond_desc&limit=10").json()
        assert [x["sn"] for x in r_desc[:3]] == [sn3, sn1, sn2]

        r_asc = client.get("/api/catalog/servants?owned_only=true&sort=bond_asc&limit=10").json()
        assert [x["sn"] for x in r_asc[:3]] == [sn2, sn1, sn3]

        r_b9 = client.get("/api/catalog/servants?owned_only=true&bond_min=9&bond_max=9").json()
        assert [x["sn"] for x in r_b9] == [sn1]

        r_uncap = client.get("/api/catalog/servants?owned_only=true&bond_capped=false").json()
        assert {x["sn"] for x in r_uncap} == {sn1, sn2}
