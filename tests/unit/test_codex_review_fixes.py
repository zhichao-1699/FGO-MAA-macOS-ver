"""Regression tests for verified defects discovered during Codex blind cross-review."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from fgo_maa.controllers.models import DiscoveredTarget, select_fgo_window
from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
from fgo_maa.domain.game_data import GameDataCatalog, SkillTargetKind
from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    OwnedBondCe,
    OwnedServantRecord,
    parse_chaldea_roster_json,
    parse_fgo_capture_response,
)
from fgo_maa.domain.support_policy import (
    SupportPolicy,
    SupportRowCandidate,
    SupportSelectionMode,
    matches_support_policy,
)
from fgo_maa.hooks.anomaly import AnomalyGuard, AnomalyGuardConfig, AnomalyKind
from fgo_maa.hooks.guards import (
    BondGuardConfig,
    BondGuardHook,
    StuckWatchdog,
    StuckWatchdogConfig,
)
from fgo_maa.web.roster_store import RosterStore


def test_non_grand_row_cannot_bypass_grand_ce_filters():
    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        grand_normal_ces=("wanted_ce",),
    )
    normal_row = SupportRowCandidate(
        row_index=0,
        click_point=(320, 220),
        row_box=(40, 140, 1180, 160),
        is_grand=False,
    )
    assert not matches_support_policy(normal_row, policy)


def test_unknown_skill_target_kind_preserves_slot_alignment(tmp_path: Path):
    svts_file = tmp_path / "servants.json"
    svts_file.write_text(
        json.dumps(
            [
                {
                    "sn": "100100",
                    "collection_no": 1,
                    "name": "TestSvt",
                    "servant_class": "Saber",
                    "rarity": 5,
                    "skill_names": ["S1", "S2", "S3"],
                    "skill_target_kinds": ["future_unknown_kind", "self_or_party", "single_ally"],
                }
            ]
        ),
        encoding="utf-8",
    )
    cat = GameDataCatalog.from_master_db_files(svts_file)
    svt = cat.get_by_sn("100100")
    assert svt is not None
    assert svt.skill_target_kinds == (
        SkillTargetKind.UNKNOWN,
        SkillTargetKind.SELF_OR_PARTY,
        SkillTargetKind.SINGLE_ALLY,
    )
    assert cat.skill_needs_target("TestSvt", 2) is False
    assert cat.skill_needs_target("TestSvt", 3) is True


def test_capture_deduplicates_updated_over_replaced_and_avoids_mixed_mlb_inflation():
    lunch_atlas_id = next(c.atlas_id for c in DEFAULT_BOND_CE_CATALOG if c.id == "lunchtime")
    payload = {
        "cache": {
            "replaced": {
                "userSvtCollection": [{"svtId": 704000, "friendshipRank": 9, "friendship": 900000}],
                "userSvt": [
                    {"id": 1001, "svtId": lunch_atlas_id, "limitCount": 4},  # MLB Lunchtime
                    {"id": 1002, "svtId": lunch_atlas_id, "limitCount": 0},  # Non-MLB Lunchtime
                ],
            },
            "updated": {
                "userSvt": [
                    {"id": 1001, "svtId": lunch_atlas_id, "limitCount": 4},  # Same physical copy
                ],
            },
        }
    }
    _, ces = parse_fgo_capture_response(payload)
    lunch = next(c for c in ces if c.ce_id == "lunchtime")
    assert lunch.owned and lunch.mlb and lunch.count == 1


def test_chaldea_large_friendship_is_points_not_bond_15():
    parsed = parse_chaldea_roster_json([{"sn": "704000", "name": "摩根", "friendship": 100000}])
    assert len(parsed) == 1
    assert parsed[0].bond_level == 0
    assert not parsed[0].bond_capped
    assert parsed[0].bond_points == 100000


def test_grand_upper_bound_never_prunes_better_free_slot_ce():
    # Counterexample: Portrait (+50 flat => +250 team gain, cost 5) vs Alien (+20% => +200 for 1
    # eligible servant, cost 12) with 1 free slot and budget 5. Putting Alien in the free slot and
    # Portrait in a paid slot yields 5450 (> 5338 naive greedy bound).
    servants = [
        OwnedServantRecord(
            sn=f"1000{i}",
            name=f"S{i}",
            servant_class="Saber",
            rarity=1,
            cost=0,
            owned=True,
            is_grand=(i == 0),
            traits=("恶",) if i == 0 else (),
        )
        for i in range(5)
    ]
    ces = [
        OwnedBondCe(ce_id="portrait", owned=True, mlb=True, count=1),
        OwnedBondCe(ce_id="alien_god", owned=True, mlb=True, count=1),
    ]
    req = BondOptimizerRequest(
        battle_mode="grand_single",
        allowed_classes=("Saber",),
        quest_base_bond=1000,
        max_cost=5,
        enable_frontline_bonus=False,
        support_bond_bonus_pct=0.0,
        support_bond_bonus_flat=0,
        top_k=3,
    )
    recs = optimize_bond_teams(servants, ces, req)
    assert recs and recs[0].total_bond_gain == 5450


def test_increment_servant_bond_syncs_capped_and_points(tmp_path: Path):
    store = RosterStore(tmp_path / "roster.db")
    try:
        store.upsert_servant(
            OwnedServantRecord(
                sn="704000",
                name="摩根",
                owned=True,
                bond_level=9,
                bond_limit=10,
                bond_capped=False,
                bond_points=900,
            )
        )
        store.set_master_metadata(
            {"704000": {"name": "摩根", "cost": 16, "bond_growth": [0] * 10 + [1640000]}}
        )
        updated = store.increment_servant_bond("704000", delta=1)
        assert updated is not None
        assert updated.bond_level == 10
        assert updated.bond_capped is True
        assert updated.bond_points == 1640000
    finally:
        store.close()


def test_replace_servants_atomic_rolls_back_on_error(tmp_path: Path):
    store = RosterStore(tmp_path / "roster.db")
    try:
        store.upsert_servant(OwnedServantRecord(sn="704000", name="摩根", owned=True))
        # Inject failure via a trigger on INSERT to simulate mid-overwrite failure
        store._db.execute(
            "CREATE TRIGGER fail_insert BEFORE INSERT ON owned_servants "
            "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END;"
        )
        with pytest.raises(sqlite3.IntegrityError):
            store.replace_servants_atomic(
                [OwnedServantRecord(sn="2800100", name="奥伯龙", owned=True)],
                clear_existing=True,
            )
        # Old record must survive rollback
        rows = store._db.execute("SELECT sn FROM owned_servants").fetchall()
        assert rows == [("704000",)]
    finally:
        store.close()


def test_select_fgo_window_rejects_unrelated_playcover_game():
    other = DiscoveredTarget(
        window_id=99,
        window_title="Arknights",
        bundle_id="io.playcover.arknights",
        playtools_address="127.0.0.1:1717",
    )
    assert select_fgo_window([other]) is None


def test_bond_guard_respects_stop_on_max_bond_false():
    tmpl = np.zeros((20, 20, 3), dtype=np.uint8)
    tmpl[:, :10] = (0, 255, 255)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    # Place matching max-bond template inside slot 1's search window
    frame[490:510, 180:200] = tmpl
    hook = BondGuardHook(
        BondGuardConfig(enabled=True, stop_on_max_bond=False, stop_on_bond_9=True),
        bond_max_template=tmpl,
    )
    assert hook.inspect_bond_frame(frame) == ()
    assert not hook.stop_requested


def test_anomaly_and_watchdog_still_stop_when_evidence_save_fails(tmp_path: Path, monkeypatch):
    def _boom(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr("fgo_maa.hooks.anomaly.cv2.imwrite", _boom)
    monkeypatch.setattr("fgo_maa.hooks.guards.cv2.imwrite", _boom)

    guard = AnomalyGuard(AnomalyGuardConfig(screenshot_dir=tmp_path / "anom"))
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    det = guard._trip(
        kind=AnomalyKind.BLANK_OR_CRASH,
        reason="black screen",
        frame_bgr=frame,
    )
    assert det.triggered and guard.triggered and det.screenshot_path == ""

    wd = StuckWatchdog(StuckWatchdogConfig(stuck_timeout_sec=1.0, stuck_dir=tmp_path / "stuck"))
    wd.check(frame, now=0.0)
    res = wd.check(frame, now=2.0)
    assert res.is_stuck and res.saved_path is None
