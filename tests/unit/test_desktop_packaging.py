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
