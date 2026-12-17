"""M4.6 offline regression coverage for imports, Laplace, OCR and stop guards."""

import base64
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlencode

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from fgo_maa.domain.game_data import GameDataCatalog, ServantMetadata, SkillTargetKind
from fgo_maa.domain.plan import PlanParseError, SkillTarget
from fgo_maa.domain.support_policy import (
    MlbFilterMode,
    SupportPolicy,
    SupportRowCandidate,
    matches_support_policy,
)
from fgo_maa.hooks.events import HookEvent, HookEventType
from fgo_maa.hooks.guards import (
    BOND_SLOT_CENTERS_X_720P,
    BondGuardConfig,
    BondGuardHook,
    detect_bond_9_slots,
)
from fgo_maa.importers import (
    decode_chaldea_share_url,
    import_chaldea_config,
    import_chaldea_share_url,
    is_chaldea_format,
    is_chaldea_share_url,
)
from fgo_maa.vision.ocr import AppleVisionOcrEngine, OcrBox
from fgo_maa.vision.support_scanner import (
    SupportScreenScanner,
    TemplateWithMask,
    detect_mlb_star,
)


@pytest.mark.parametrize(
    "module",
    [
        "fgo_maa.hooks.guards",
        "fgo_maa.hooks.builtin",
        "fgo_maa.agent.refill_actions",
    ],
)
def test_fresh_imports_and_public_exports(module):
    result = subprocess.run(
        [
            sys.executable,
            "-W",
            "error",
            "-c",
            f"import {module}; "
            "import fgo_maa.engine as e; import fgo_maa.hooks as h; "
            "assert all(getattr(e, n) is not None for n in e.__all__); "
            "assert all(getattr(h, n) is not None for n in h.__all__)",
        ],
        env={**os.environ, "PYTHONPATH": "src"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def share_url(raw, prefix="G"):
    encoded = base64.urlsafe_b64encode(gzip.compress(json.dumps(raw).encode())).decode().rstrip("=")
    return "https://link.chaldea.center/laplace/share?" + urlencode({"data": prefix + encoded})


@pytest.fixture
def laplace():
    return {
        "team": {
            "name": "Morgan / Arcueid / Oberon",
            "onFieldSvts": [
                {"svtId": 309},
                {"svtId": 351},
                {"svtId": 316},
            ],
        },
        "actions": [
            {"type": "skill", "svt": 0, "skill": 0, "options": {"playerTarget": 0}},
            {"type": "skill", "svt": 0, "skill": 1, "options": {"playerTarget": 1}},
            {"type": "attack", "attacks": [{"svt": 0, "isTD": True}]},
            {"type": "skill", "svt": 1, "skill": 1, "options": {"playerTarget": 0}},
            {"type": "attack", "attacks": [{"svt": 1, "isTD": True}]},
            {"type": "skill", "svt": 2, "skill": 2, "options": {"playerTarget": 0}},
            {"type": "masterSkill", "skill": 0, "options": {"playerTarget": 2}},
            {"type": "target", "target": 1},
            {"type": "orderChange", "starting": 2, "sub": 0},
            {
                "type": "attack",
                "attacks": [{"svt": 0, "isTD": False}] * 3
                + [{"svt": 0, "isTD": True}, {"svt": 1, "isTD": True}],
            },
        ],
    }


@pytest.fixture
def catalog():
    return GameDataCatalog(
        [
            ServantMetadata(name=name, sn=sn, servant_class="", rarity=5, skill_target_kinds=kinds)
            for name, sn, kinds in [
                ("Morgan", "309", (SkillTargetKind.SELF_OR_PARTY, SkillTargetKind.SINGLE_ALLY)),
                ("Arcueid", "351", (SkillTargetKind.SELF_OR_PARTY,) * 3),
                ("Oberon", "316", (SkillTargetKind.SINGLE_ALLY,) * 3),
            ]
        ]
    )


@pytest.mark.parametrize("prefix", ["G", ""])
def test_laplace_share_and_catalog(laplace, catalog, prefix):
    url = share_url(laplace, prefix)
    assert is_chaldea_share_url(url) and is_chaldea_format(laplace)
    assert decode_chaldea_share_url(url) == laplace
    assert catalog.get_by_sn("309").name == "Morgan"
    assert catalog.get_by_sn("Morgan") is None
    plan = import_chaldea_share_url(url, catalog=catalog)
    assert plan.name == laplace["team"]["name"]
    assert len(plan.waves) == 3
    first, second, third = [wave.turns[0].actions for wave in plan.waves]
    assert first[0].targets == ()
    assert first[1].targets == (SkillTarget.SERVANT_2,)
    assert first[-1].nps == (1,)
    assert second[0].targets == () and second[-1].nps == (2,)
    assert third[0].targets == (SkillTarget.SERVANT_1,)
    assert third[1].target == SkillTarget.SERVANT_3
    assert third[2].enemy == 2
    assert (third[3].starting, third[3].sub) == (3, 1)
    assert third[-1].nps == (1, 2) and third[-1].cards_before_np == 2
    unknown = import_chaldea_share_url(url)
    assert unknown.waves[0].turns[0].actions[0].targets == (SkillTarget.SERVANT_1,)


@pytest.mark.parametrize(
    "options,expected",
    [
        ({}, ()),
        ({"playerTarget": 3}, ()),
        ({"playerTarget": False}, ()),
        ({"playerTarget": 0, "explicitTarget": 2}, (SkillTarget.SERVANT_3,)),
        ({"explicitTarget": "servant_2"}, (SkillTarget.SERVANT_2,)),
    ],
)
def test_unknown_skill_targets(options, expected):
    plan = import_chaldea_config(
        {
            "actions": [
                {"type": "skill", "svt": 0, "skill": 0, "options": options},
            ],
            "team": {"onFieldSvts": [None]},
        }
    )
    assert plan.waves[0].turns[0].actions[0].targets == expected


def test_explicit_wave_metadata_and_quest_name(laplace):
    for action in laplace["actions"]:
        action["waveIndex"] = 0
    laplace["team"].pop("name")
    laplace["questId"] = 123
    plan = import_chaldea_config(laplace)
    assert plan.name == "chaldea-quest-123"
    assert len(plan.waves) == 1 and len(plan.waves[0].turns) == 3


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a URL",
        "https://example.com/",
        "https://example.com/?data=G%%%",
        "https://example.com/?data=GAAAA",
        "https://example.com/?data=G&data=G",
        share_url([]),
        share_url("text"),
    ],
)
def test_bad_share_urls(url):
    with pytest.raises(PlanParseError):
        decode_chaldea_share_url(url)


def candidate(**kwargs):
    return SupportRowCandidate(row_index=0, click_point=(1, 1), row_box=(0, 0, 10, 10), **kwargs)


@pytest.mark.parametrize(
    "mode,mlb,expected",
    [
        ("any", False, True),
        ("any", True, True),
        ("mlb_only", False, False),
        ("mlb_only", True, True),
        ("non_mlb_only", False, True),
        ("non_mlb_only", True, False),
    ],
)
def test_mlb_modes(mode, mlb, expected):
    assert matches_support_policy(candidate(is_mlb=mlb), SupportPolicy(mlb_mode=mode)) == expected


def test_mlb_sync_and_grand_dual_slots():
    assert SupportPolicy(mlb_only=True).mlb_mode == MlbFilterMode.MLB_ONLY
    assert SupportPolicy(mlb_mode="mlb_only").mlb_only
    with pytest.raises(ValidationError):
        SupportPolicy(mlb_only=True, mlb_mode="non_mlb_only")
    row = candidate(
        is_grand=True,
        grand_normal_ce="ce",
        grand_reward_ce="ce",
        grand_normal_mlb=False,
        grand_reward_mlb=True,
    )
    policy = SupportPolicy(craft_essences=("ce",), mlb_mode="non_mlb_only")
    assert not matches_support_policy(row, policy)
    assert matches_support_policy(row.model_copy(update={"grand_reward_ce": "other"}), policy)
    assert not matches_support_policy(
        row, policy.model_copy(update={"require_both_normal_and_reward_ce": True})
    )


def test_name_ascension_score_and_append_requirements():
    row = candidate(
        servant_name="Arcueid · Brunestud",
        matched_servant="ascension_2",
        class_score=62,
        append_levels=(10, 0, 6, 0, 0),
    )
    policy = SupportPolicy(
        servant_names=("arcueid-brunestud",),
        ascension_portraits=("ascension_2",),
        min_class_score=62,
        min_append_levels=(10, 0, 5, 0, 0),
    )
    assert matches_support_policy(row, policy)
    for changes in (
        {"servant_name": "Morgan"},
        {"matched_servant": "ascension_1"},
        {"class_score": 61},
        {"class_score": None},
        {"append_levels": None},
    ):
        assert not matches_support_policy(row.model_copy(update=changes), policy)
    assert matches_support_policy(
        candidate(servant_name="爱尔奎特·布伦史塔德"),
        SupportPolicy(servant_names=("爱尔奎特 布伦",)),
    )
    assert not matches_support_policy(row, SupportPolicy(servant_names=(" · ",)))


def test_scanner_ocr_once_for_multiple_rows():
    frame = np.zeros((720, 1280, 3), np.uint8)
    confirm = np.random.default_rng(6).integers(0, 256, (12, 20, 3), dtype=np.uint8)
    boxes = []
    for y, name, level, np_level in [(180, "爱尔奎特", 120, 5), (380, "摩根", 100, 2)]:
        frame[y : y + 12, 1080:1100] = confirm
        boxes.extend(
            [
                OcrBox(f"等级 {level}/120", 70, y, 100, 20),
                OcrBox("从者", 310, y + 60, 30, 20),
                OcrBox(name, 360, y + 70, 130, 20),
                OcrBox(f"空想具现化 Lv.{np_level}", 360, y + 110, 140, 20),
                OcrBox("分值 +62", 995, y + 120, 60, 20),
                *[
                    OcrBox(str(value), 820 + i * 48, y + 60, 15, 12)
                    for i, value in enumerate((10, 1, 9, 2, 10))
                ],
            ]
        )
    engine = Mock()
    engine.recognize.return_value = tuple(boxes)
    scanner = SupportScreenScanner(confirm_template=TemplateWithMask(confirm), ocr_engine=engine)
    default = scanner.scan(frame)
    engine.recognize.assert_not_called()
    assert default.rows[0].servant_name == "" and default.rows[0].append_levels is None
    rows = scanner.scan(frame, enable_ocr=True).rows
    engine.recognize.assert_called_once_with(frame)
    assert [(r.servant_name, r.servant_level, r.np_level, r.class_score) for r in rows] == [
        ("爱尔奎特", 120, 5, 62),
        ("摩根", 100, 2, 62),
    ]
    assert all(r.append_levels == (10, 1, 9, 2, 10) for r in rows)
    assert all(r.append_skills_maxed == (True, False, False, False, True) for r in rows)
    assert SupportScreenScanner().scan(frame, enable_ocr=True).rows == ()


def test_star_fallback_rejects_uniform_and_dark_patches():
    star = np.zeros((38, 40, 3), np.uint8)
    cv2.fillConvexPoly(star, np.array([[20, 8], [30, 19], [20, 30], [10, 19]]), (0, 200, 255))
    cv2.fillConvexPoly(star, np.array([[20, 14], [25, 19], [20, 24], [15, 19]]), (255, 255, 255))
    mismatch = np.random.default_rng(4).integers(0, 256, (12, 12, 3), dtype=np.uint8)
    detected, score = detect_mlb_star(star, mismatch)
    assert detected and score < 0.75
    assert detect_mlb_star(star, star)[0]
    for patch in (np.zeros_like(star), np.full_like(star, 255)):
        assert not detect_mlb_star(patch, mismatch)[0]


def bond_frame(*slots, fill=1.0, tenth=False):
    frame = np.zeros((720, 1280, 3), np.uint8)
    for slot in slots:
        cx = BOND_SLOT_CENTERS_X_720P[slot - 1]
        for dx in (-64, -32, 0, 32, 64):
            if dx == 64 and not tenth:
                continue
            end = cx + dx + 10 if dx != 32 else cx + dx - 9 + round(19 * fill)
            frame[460:479, cx + dx - 9 : end] = (0, 200, 255)
    return frame


def next_ocr(*values):
    engine = Mock()
    engine.recognize.return_value = tuple(
        OcrBox(f"NEXT {value:,}", BOND_SLOT_CENTERS_X_720P[slot - 1] - 80, 535, 160, 20)
        for slot, value in values
    )
    return engine


def test_bond9_visual_and_next_guard():
    assert detect_bond_9_slots(bond_frame()) == ()  # Bond 11+ has no second row.
    assert detect_bond_9_slots(bond_frame(1, fill=0.5)) == ()
    assert detect_bond_9_slots(bond_frame(1, tenth=True)) == ()
    almost = bond_frame(1, fill=0.95)
    assert detect_bond_9_slots(almost) == (1,)
    assert detect_bond_9_slots(almost, ocr_engine=next_ocr((1, 5000))) == ()
    frame = bond_frame(1, 3, 5)
    engine = next_ocr((1, 310074), (3, 5000))
    assert detect_bond_9_slots(frame, ocr_engine=engine) == (1, 5)
    engine.recognize.assert_called_once_with(frame)
    assert detect_bond_9_slots(frame, ocr_engine=next_ocr((1, 180000))) == (1, 3, 5)


def test_bond9_hook_ignore_disable_reset_and_combined_reason():
    frame = bond_frame(1, 2)
    template = np.random.default_rng(2).integers(0, 256, (10, 20, 3), dtype=np.uint8)
    frame[490:500, 630:650] = template
    hook = BondGuardHook(
        BondGuardConfig(stop_on_bond_9=True, ignore_slots=(2,)),
        bond_max_template=template,
        ocr_engine=next_ocr((1, 310074)),
    )
    assert hook.inspect_bond_frame(frame) == (1, 3)
    assert hook.stop_requested and hook.triggered_bond_9_slots == (1,)
    assert hook.triggered_slots == (3,)
    assert "Maximum bond" in hook.stop_reason and "Bond-9" in hook.stop_reason
    hook.on_event(HookEvent(event_type=HookEventType.SESSION_START))
    assert not hook.stop_requested and hook.triggered_bond_9_slots == ()
    assert BondGuardHook(BondGuardConfig()).inspect_bond_frame(bond_frame(1)) == ()
    disabled = BondGuardHook(BondGuardConfig(enabled=False, stop_on_bond_9=True))
    assert disabled.inspect_bond_frame(frame) == ()
    engine = next_ocr((1, 5000))
    assert (
        BondGuardHook.from_outer_dir(
            None, BondGuardConfig(stop_on_bond_9=True), ocr_engine=engine
        ).inspect_bond_frame(bond_frame(1))
        == ()
    )


def test_apple_vision_non_macos_and_compile_failure(monkeypatch, caplog):
    import fgo_maa.vision.ocr as ocr

    frame = np.zeros((20, 30, 3), np.uint8)
    monkeypatch.setattr(ocr.sys, "platform", "linux")
    assert AppleVisionOcrEngine().recognize(frame) == ()
    monkeypatch.setattr(ocr.sys, "platform", "darwin")
    monkeypatch.setattr(AppleVisionOcrEngine, "_compile", Mock(side_effect=OSError("no clang")))
    assert AppleVisionOcrEngine().recognize(frame) == ()
    assert "no clang" in caplog.text


def test_apple_vision_pixel_coordinates_and_runtime_failure(monkeypatch):
    import fgo_maa.vision.ocr as ocr

    monkeypatch.setattr(ocr.sys, "platform", "darwin")
    monkeypatch.setattr(AppleVisionOcrEngine, "_compile", lambda self: Path("helper"))
    output = [{"text": "摩根", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4, "confidence": 0.9}]
    run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(output)))
    monkeypatch.setattr(ocr.subprocess, "run", run)
    engine = AppleVisionOcrEngine()
    assert engine.recognize(np.zeros((100, 200, 3), np.uint8)) == (
        OcrBox("摩根", 20, 40, 60, 40, 0.9),
    )
    run.side_effect = subprocess.TimeoutExpired("helper", 30)
    assert engine.recognize(np.zeros((100, 200, 3), np.uint8)) == ()


@pytest.mark.parametrize(
    "action",
    [
        {"type": "skill", "svt": 3, "skill": 0},
        {"type": "skill", "svt": 0, "skill": 0, "options": []},
        {"type": "attack", "attacks": [None]},
        {"type": "unsupported"},
    ],
)
def test_malformed_laplace_actions(action):
    with pytest.raises(PlanParseError):
        import_chaldea_config({"actions": [action]})


def test_star_rejects_degenerate_template():
    for value in (0, 255):
        patch = np.full((38, 40, 3), value, np.uint8)
        assert not detect_mlb_star(patch, patch)[0]


def test_real_arcueid_rows_when_fixture_available():
    root = Path(__file__).resolve().parents[2]
    fixture = root / "tests/fixtures/support/support_arcueid_01.png"
    if not fixture.is_file():
        pytest.skip("Local support_arcueid_01.png fixture unavailable")
    scanner = SupportScreenScanner.from_support_dir(
        root / "assets/resource/server/cn/image/support"
    )
    rows = scanner.scan(cv2.imread(str(fixture))).rows
    assert len(rows) >= 2
    assert rows[0].is_mlb and rows[1].is_mlb


def test_architectural_import_boundaries():
    import ast

    root = Path(__file__).resolve().parents[2] / "src/fgo_maa"
    for package, forbidden in [("domain", {"maa", "cv2", "numpy"}), ("vision", {"maa"})]:
        for source in (root / package).rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text())):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                assert not any(name.split(".")[0] in forbidden for name in names), source
