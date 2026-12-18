"""Unit and fixture tests for Grand Battle support/party UI and multi-form servant filters."""

from __future__ import annotations

from pathlib import Path

import cv2
import pytest

from fgo_maa.cli import _build_support_policy_override, build_parser
from fgo_maa.domain.game_data import GameDataCatalog, expand_servant_display_names
from fgo_maa.domain.support_policy import (
    GrandBondCeEffect,
    SupportPolicy,
    SupportRowCandidate,
    matches_support_policy,
)
from fgo_maa.hooks.teapot import TeapotCoords720p, TeapotHook, detect_item_toggle
from fgo_maa.vision.ocr import OcrBox
from fgo_maa.vision.support_scanner import SupportScreenScanner, _row_ocr_fields

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_row(**kwargs) -> SupportRowCandidate:
    return SupportRowCandidate(
        row_index=0,
        click_point=(510, 290),
        row_box=(48, 195, 1145, 185),
        **kwargs,
    )


def test_expand_same_kit_ascension_names_and_catalog_alias() -> None:
    assert expand_servant_display_names(("Archetype: Earth",)) == (
        "Archetype: Earth",
        "爱尔奎特·布伦史塔德",
    )
    assert expand_servant_display_names(("爱尔奎特·布伦史塔德",)) == (
        "Archetype: Earth",
        "爱尔奎特·布伦史塔德",
    )
    assert expand_servant_display_names(("谜之代行者C.I.E.L",)) == (
        "谜之代行者C.I.E.L",
        "教教我吧！希耶尔老师",
        "星之希耶尔",
    )

    cat = GameDataCatalog.from_bbchannel_dicts(
        {
            "ArchetypeEarth": {
                "SN": "2300500",
                "class": "MoonCancer",
                "star": 5,
                "other_name": ["公主", "地球姬"],
            }
        }
    )
    assert expand_servant_display_names(("公主",), catalog=cat) == (
        "Archetype: Earth",
        "爱尔奎特·布伦史塔德",
    )


def test_melusine_and_ptolemy_multi_kit_servant_plus_np_name_filter() -> None:
    # Melusine: Asc 1 ('妖精骑士兰斯洛特') & Asc 2 ('梅柳齐娜') share ST Arts kit
    # ('尚未知晓的无垢湖光'); Asc 3-4 ('梅柳齐娜') has AoE Buster kit ('无人知晓的无垢搏动').
    st_names = expand_servant_display_names(
        ("妖精骑士兰斯洛特",),
        np_names=("尚未知晓的无垢湖光",),
    )
    assert st_names == ("妖精骑士兰斯洛特", "梅柳齐娜")

    st_policy = SupportPolicy(servant_names=st_names, np_names=("尚未知晓的无垢湖光",))
    asc1 = _make_row(servant_name="妖精骑士兰斯洛特", np_name="尚未知晓的无垢湖光")
    asc2 = _make_row(servant_name="梅柳齐娜", np_name="尚未知晓的无垢湖光")
    asc3 = _make_row(servant_name="梅柳齐娜", np_name="无人知晓的无垢搏动")
    assert matches_support_policy(asc1, st_policy) is True
    assert matches_support_policy(asc2, st_policy) is True
    assert matches_support_policy(asc3, st_policy) is False

    aoe_names = expand_servant_display_names(
        ("梅柳齐娜",),
        np_names=("无人知晓的无垢搏动",),
    )
    assert aoe_names == ("梅柳齐娜",)
    aoe_policy = SupportPolicy(servant_names=aoe_names, np_names=("无人知晓的无垢搏动",))
    assert matches_support_policy(asc1, aoe_policy) is False
    assert matches_support_policy(asc2, aoe_policy) is False
    assert matches_support_policy(asc3, aoe_policy) is True

    # Ptolemy: same name across all ascensions, distinguished cleanly by NP name,
    # including 1-char Chinese OCR typo tolerance ('未' vs '末').
    ptolemy_aoe = SupportPolicy(servant_names=("托勒密",), np_names=("月所未知，久远之光",))
    assert matches_support_policy(
        _make_row(servant_name="托勒密", np_name="月所未知，久远之光"), ptolemy_aoe
    )
    assert matches_support_policy(
        _make_row(servant_name="托勒密", np_name="区 月所末知，久远之光"), ptolemy_aoe
    )
    assert not matches_support_policy(
        _make_row(servant_name="托勒密", np_name="王之书库"), ptolemy_aoe
    )


def test_grand_mlb_without_ce_templates_and_no_more_grand_early_refresh() -> None:
    from fgo_maa.domain.support_policy import (
        MlbFilterMode,
        ScrollbarState,
        SupportActionKind,
        SupportScreenSnapshot,
        SupportSelectionMode,
        SupportSelectionStateMachine,
    )

    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        servant_names=("伊什塔尔",),
        np_names=("山脉震撼明星之薪",),
        grand_servant=True,
        grand_bond_ce_effect=GrandBondCeEffect.NP_50,
        min_grand_score=16,
        mlb_mode=MlbFilterMode.MLB_ONLY,
    )
    # Grand rows record MLB in grand_normal_mlb/grand_reward_mlb (is_mlb stays False).
    grand_hit = _make_row(
        is_grand=True,
        servant_name="伊什塔尔",
        np_name="山脉震撼明星之新",
        grand_score=16,
        grand_bond_ce_effect=GrandBondCeEffect.NP_50,
        is_mlb=False,
        grand_normal_mlb=True,
        grand_reward_mlb=True,
    )
    assert matches_support_policy(grand_hit, policy) is True
    assert (
        matches_support_policy(
            grand_hit.model_copy(update={"grand_normal_mlb": False, "grand_reward_mlb": False}),
            policy,
        )
        is False
    )

    # Once scrolled past Grand rows into non-Grand rows, trigger immediate refresh.
    sm = SupportSelectionStateMachine(policy)
    non_grand_snap = SupportScreenSnapshot(
        rows=(_make_row(is_grand=False, servant_name="杜尔伽"),),
        scrollbar=ScrollbarState.MOVED,
    )
    dec = sm.decide(non_grand_snap, now=0.0)
    assert dec.kind is SupportActionKind.REFRESH
    assert sm.swipes_in_current_pass == 0

    # Grand row OCR with min_text_x=385 ignores empty Bond CE placeholder '牵绊礼装' at x=260.
    fields = _row_ocr_fields(
        (
            OcrBox("牵绊礼装", 260, 290, 80, 24),
            OcrBox("幼体／提亚马特", 476, 294, 162, 28),
        ),
        anchor_y=212,
        min_text_x=385,
    )
    assert fields["servant_name"] == "幼体／提亚马特"


def test_grand_ocr_dual_score_and_np_name_extraction() -> None:
    anchor_y = 212
    boxes = (
        OcrBox("级120/120", 73, 203, 133, 31),
        OcrBox("从者", 398, 298, 40, 24),
        OcrBox("幼体／提亚马特", 476, 294, 162, 28),
        OcrBox("銀具因I", 398, 328, 86, 28),
        OcrBox("虚缈的夏日啊，必归闪耀青春 等级5", 478, 330, 332, 31),
        OcrBox("+62/+16", 1016, 342, 60, 22),
    )
    fields = _row_ocr_fields(boxes, anchor_y)
    assert fields["servant_level"] == 120
    assert fields["servant_name"] == "幼体／提亚马特"
    assert fields["np_name"] == "虚缈的夏日啊，必归闪耀青春"
    assert fields["np_level"] == 5
    assert fields["class_score"] == 62
    assert fields["grand_score"] == 16

    # Policy filtering on both class_score and grand_score
    cand = _make_row(
        is_grand=True,
        servant_name=fields["servant_name"],
        np_name=fields["np_name"],
        servant_level=fields["servant_level"],
        np_level=fields["np_level"],
        class_score=fields["class_score"],
        grand_score=fields["grand_score"],
        grand_bond_ce_effect=GrandBondCeEffect.NP_50,
    )
    policy = SupportPolicy(
        servant_names=("提亚马特",),
        np_names=("虚缈的夏日啊",),
        min_class_score=62,
        min_grand_score=16,
        grand_servant=True,
        grand_bond_ce_effect=GrandBondCeEffect.NP_50,
    )
    assert matches_support_policy(cand, policy) is True
    assert matches_support_policy(cand.model_copy(update={"grand_score": 15}), policy) is False
    assert matches_support_policy(cand.model_copy(update={"grand_score": None}), policy) is False


def test_cli_grand_and_multiform_flags() -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--project-root",
            str(PROJECT_ROOT),
            "--support-name",
            "Archetype: Earth",
            "--support-np-name",
            "空想具现化",
            "--support-grand-bond-ce",
            "np_50",
            "--support-min-grand-score",
            "16",
            "--support-require-both-grand-ce",
        ]
    )
    policy = _build_support_policy_override(args, None)
    assert policy is not None
    assert policy.servant_names == ("Archetype: Earth", "爱尔奎特·布伦史塔德")
    assert policy.np_names == ("空想具现化",)
    assert policy.grand_servant is True
    assert policy.grand_bond_ce_effect is GrandBondCeEffect.NP_50
    assert policy.min_grand_score == 16
    assert policy.require_both_normal_and_reward_ce is True

    exact_args = parser.parse_args(
        [
            "run",
            "--project-root",
            str(PROJECT_ROOT),
            "--support-name",
            "Archetype: Earth",
            "--exact-support-name",
        ]
    )
    exact_policy = _build_support_policy_override(exact_args, None)
    assert exact_policy is not None
    assert exact_policy.servant_names == ("Archetype: Earth",)


@pytest.mark.skipif(
    not (PROJECT_ROOT / "tests/fixtures/grand_support/grand_support_02.png").exists(),
    reason="Local Grand Battle 720p fixtures not present",
)
def test_live_grand_support_and_party_fixtures_template_detection() -> None:
    scanner = SupportScreenScanner.from_support_dir(
        PROJECT_ROOT / "assets/resource/server/cn/image/support"
    )
    gs1 = cv2.imread(str(PROJECT_ROOT / "tests/fixtures/grand_support/grand_support_01.png"))
    gs2 = cv2.imread(str(PROJECT_ROOT / "tests/fixtures/grand_support/grand_support_02.png"))
    snap1 = scanner.scan(gs1, enable_ocr=False)
    snap2 = scanner.scan(gs2, enable_ocr=False)

    assert len(snap1.rows) >= 2
    assert snap1.rows[0].is_grand is True
    assert snap1.rows[0].grand_bond_ce_effect is GrandBondCeEffect.NP_50
    assert snap1.rows[0].grand_normal_mlb is True and snap1.rows[0].grand_reward_mlb is True
    assert snap1.rows[1].is_grand is True
    assert snap1.rows[1].grand_bond_ce_effect is GrandBondCeEffect.NP_50

    assert len(snap2.rows) >= 2
    assert snap2.rows[0].is_grand is True
    assert snap2.rows[0].grand_bond_ce_effect is GrandBondCeEffect.NP_50
    assert snap2.rows[1].is_grand is True
    assert snap2.rows[1].grand_bond_ce_effect is GrandBondCeEffect.DEFAULT

    # Normal support with Grand servant (blue border only) must NOT trigger Grand Battle 3-CE mode
    norm_grand = PROJECT_ROOT / "tests/fixtures/support/support_grand_01.png"
    if norm_grand.exists():
        snap_norm = scanner.scan(cv2.imread(str(norm_grand)), enable_ocr=False)
        assert all(not r.is_grand for r in snap_norm.rows)

    # Grand Party item carousel & popup dialog match identically to normal Party
    gp_dlg = PROJECT_ROOT / "tests/fixtures/grand_party/grand_party_item_dialog_01.png"
    if gp_dlg.exists():
        hook = TeapotHook.from_outer_dir(PROJECT_ROOT / "assets/resource/server/cn/image/outer")
        dlg_img = cv2.imread(str(gp_dlg))
        sp = detect_item_toggle(
            dlg_img,
            search_roi=TeapotCoords720p.PARTY_DIALOG_TOGGLES_ROI,
            icon_template=hook.storm_pod_icon_template,
            on_template=hook.on_template,
            off_template=hook.off_template,
        )
        tp = detect_item_toggle(
            dlg_img,
            search_roi=TeapotCoords720p.PARTY_DIALOG_TOGGLES_ROI,
            icon_template=hook.teapot_icon_template,
            on_template=hook.on_template,
            off_template=hook.off_template,
        )
        assert sp.found and sp.is_on is False
        assert tp.found and tp.is_on is False
