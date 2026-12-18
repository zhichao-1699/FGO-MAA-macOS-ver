"""Integration tests for M5.2 Web Console APIs (Master Equips, Roster, Bond Optimizer)."""

from pathlib import Path

from fastapi.testclient import TestClient

from fgo_maa.hooks import HookEvent, HookEventType
from fgo_maa.web.app import create_app


def _make_client(tmp_path: Path, **kwargs) -> TestClient:
    project_root = Path(__file__).resolve().parents[2]
    app = create_app(
        project_root=project_root,
        telemetry_db=tmp_path / "telemetry.db",
        presets_path=tmp_path / "presets.json",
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
