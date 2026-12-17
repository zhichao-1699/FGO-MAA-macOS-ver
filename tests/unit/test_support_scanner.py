"""Synthetic image and real fixture coverage for support scanning."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from fgo_maa.domain import ScrollbarState
from fgo_maa.vision.support_scanner import (
    SupportScreenScanner,
    TemplateWithMask,
    crop_friend_lock,
    detect_scrollbar_state,
    find_row_anchors,
    load_template_with_mask,
    match_template_score,
)


def texture(seed, h=12, w=20):
    return np.random.default_rng(seed).integers(0, 256, (h, w, 3), dtype=np.uint8)


def paste(frame, image, x, y):
    frame[y : y + image.shape[0], x : x + image.shape[1]] = image


def test_crop_friend_lock():
    original = texture(1)
    cropped = crop_friend_lock(original)
    np.testing.assert_array_equal(cropped, original[:, 8:])
    assert not np.shares_memory(cropped, original)
    for width, crop in [(16, 8), (20, 0), (5, 50)]:
        image = texture(1, w=width)
        result = crop_friend_lock(image, crop)
        np.testing.assert_array_equal(result, image)
        assert not np.shares_memory(result, image)
    with pytest.raises(ValueError):
        crop_friend_lock(original, -1)


@pytest.mark.parametrize("kind", ["bgr", "gray", "alpha", "opaque", "transparent"])
def test_load_templates(tmp_path, kind):
    image = texture(4)
    if kind == "gray":
        image = image[:, :, 0]
    elif kind in ("alpha", "opaque", "transparent"):
        alpha = np.full(image.shape[:2], 0 if kind == "transparent" else 255, np.uint8)
        if kind == "alpha":
            alpha[:, :8] = 127
        image = np.dstack((image, alpha))
    path = tmp_path / "template.png"
    assert cv2.imwrite(str(path), image)
    template = load_template_with_mask(path)
    assert template.image.shape == (12, 20, 3)
    if kind == "alpha":
        np.testing.assert_array_equal(template.mask[:, :8], 0)
        np.testing.assert_array_equal(template.mask[:, 8:], 255)
    else:
        assert template.mask is None
    assert load_template_with_mask(None) is None
    assert load_template_with_mask(tmp_path / "missing.png") is None


def test_score_mask_and_invalid_regions():
    image = texture(5)
    region = image.copy()
    region[:, :8] = 0
    mask = np.full(image.shape[:2], 255, np.uint8)
    mask[:, :8] = 0
    assert match_template_score(region, TemplateWithMask(image, mask)) > 0.999
    assert match_template_score(image, image) > 0.999
    for region, template in [
        (image, None),
        (image[:0], image),
        (image[:3], image),
        (image[:, :3], image),
        (image, image[:0]),
    ]:
        assert match_template_score(region, template) == 0


def test_nonfinite_match_results(monkeypatch):
    for values, expected in [
        ([np.nan, np.inf, -np.inf], 0),
        ([np.nan, 0.8, np.inf], 0.8),
        ([-0.2, -0.1], 0),
        ([1.2], 1),
    ]:
        monkeypatch.setattr(cv2, "matchTemplate", lambda *args, v=values, **kw: np.array([v]))
        assert match_template_score(texture(1), texture(1)) == pytest.approx(expected)


@pytest.mark.parametrize("state", list(ScrollbarState))
def test_synthetic_scan(state):
    frame = np.zeros((720, 1280, 3), np.uint8)
    confirm, friend, mlb, skill = [texture(i) for i in range(4)]
    servant, ce = texture(10, 90, 162), texture(11, 30, 100)
    mask = np.full(servant.shape[:2], 255, np.uint8)
    mask[:5, 10:20] = 0
    for index, y in enumerate((180, 380)):
        paste(frame, confirm, 1080, y)
        paste(frame, servant if index == 0 else texture(12, 90, 162), 50, y - 8)
        frame[y - 8 : y + 82, 50:58] = 0
        paste(frame, ce, 50, y + 110)
        if index == 0:
            paste(frame, mlb, 174, y + 140)
            paste(frame, friend, 1110, y + 100)
            for x in (826, 916):
                paste(frame, skill, x, y + 130)
    if state != ScrollbarState.ABSENT:
        y = {ScrollbarState.TOP: 180, ScrollbarState.MOVED: 350, ScrollbarState.BOTTOM: 650}[state]
        frame[y : y + 20, 1242:1268] = 255
    scanner = SupportScreenScanner(
        confirm_template=TemplateWithMask(confirm),
        friend_template=TemplateWithMask(friend),
        mlb_template=TemplateWithMask(mlb),
        skill_ten_template=TemplateWithMask(skill),
    )
    snap = scanner.scan(
        frame, servant_templates={"s": TemplateWithMask(servant, mask)}, ce_templates={"ce": ce}
    )
    assert snap.scrollbar == state
    assert len(snap.rows) == 2
    first, second = snap.rows
    assert first.matched_servant == "s" and first.servant_score > 0.999
    assert second.matched_servant is None and second.servant_score == 0
    assert first.matched_ce == second.matched_ce == "ce"
    assert first.is_mlb and first.is_friend
    assert not second.is_mlb and not second.is_friend
    assert first.skills_maxed == (True, False, True)
    assert second.skills_maxed == (False, False, False)
    assert first.row_box == (48, 163, 1145, 185)
    assert first.click_point == (510, 255)
    assert [r.row_index for r in snap.rows] == [0, 1]


def test_anchors_nms_mask_and_clipped_roi():
    frame = np.zeros((720, 1280, 3), np.uint8)
    confirm = texture(20)
    for x, y in [(1080, 180), (1120, 185), (1080, 380), (1080, 675)]:
        paste(frame, confirm, x, y)
    anchors = find_row_anchors(
        frame, TemplateWithMask(confirm, np.full(confirm.shape[:2], 255, np.uint8))
    )
    assert len(anchors) == 3
    assert anchors[0].y in (180, 185)
    assert [a.y for a in anchors[1:]] == [380, 675]
    assert all(a.score > 0.999 for a in anchors)
    assert find_row_anchors(frame, confirm, search_roi=(1270, 710, 100, 100)) == ()
    assert find_row_anchors(frame, confirm, search_roi=(-20, -30, 40, 45)) == ()
    with pytest.raises(ValueError):
        find_row_anchors(frame, confirm, min_y_gap=0)


def test_truncated_row_and_missing_templates():
    frame = np.zeros((720, 1280, 3), np.uint8)
    confirm = texture(1)
    paste(frame, confirm, 1080, 675)
    scanner = SupportScreenScanner(confirm_template=TemplateWithMask(confirm))
    snap = scanner.scan(
        frame,
        servant_templates={"s": texture(2, 123, 162)},
        ce_templates={"ce": texture(3, 58, 162)},
    )
    (candidate,) = snap.rows
    assert candidate.row_box == (48, 658, 1145, 62)
    assert candidate.click_point == (510, 710)
    assert candidate.matched_servant is None and candidate.matched_ce is None
    assert not candidate.is_mlb and not candidate.is_friend
    assert candidate.skills_maxed == (False, False, False)
    empty = SupportScreenScanner.from_support_dir(None).scan(frame, no_supports_found=True)
    assert not empty.rows and empty.no_supports_found
    assert empty.scrollbar == ScrollbarState.ABSENT


@pytest.mark.parametrize("shape", [(0, 1280, 3), (720, 1280), (720, 1280, 4)])
def test_invalid_images(shape):
    frame = np.zeros(shape, np.uint8)
    with pytest.raises(ValueError):
        find_row_anchors(frame, texture(1))
    with pytest.raises(ValueError):
        SupportScreenScanner().scan(frame)


def test_size_boundary():
    scanner = SupportScreenScanner()
    assert scanner.scan(np.zeros((700, 1260, 3), np.uint8)).rows == ()
    for shape in [(699, 1280, 3), (720, 1259, 3)]:
        with pytest.raises(ValueError):
            scanner.scan(np.zeros(shape, np.uint8))


def test_scrollbar_top_template_precedence():
    frame = np.zeros((720, 1280, 3), np.uint8)
    top = texture(21)
    paste(frame, top, 1236, 172)
    frame[650:680, 1242:1268] = 255
    assert detect_scrollbar_state(frame) == ScrollbarState.BOTTOM
    assert detect_scrollbar_state(frame, top_template=TemplateWithMask(top)) == ScrollbarState.TOP


def test_real_support_fixture():
    root = Path(__file__).resolve().parents[2]
    fixture = root / "tests/fixtures/support/support_01.png"
    support_dir = root / "assets/resource/server/cn/image/support"
    if not fixture.exists() or not support_dir.exists():
        pytest.skip("Real support fixture or support templates unavailable")
    frame = cv2.imread(str(fixture))
    scanner = SupportScreenScanner.from_support_dir(support_dir)
    snap = scanner.scan(frame)
    assert len(snap.rows) == 3
    ys = [r.row_box[1] for r in snap.rows]
    assert ys[0] < ys[1] < ys[2]
    assert snap.scrollbar is ScrollbarState.TOP
    for candidate in snap.rows[:2]:
        assert candidate.is_friend
        assert candidate.is_mlb
        assert candidate.skills_maxed == (True, True, True)
    confirm_y = snap.rows[0].row_box[1] + 17
    servant = frame[confirm_y - 8 : confirm_y + 115, 50:212].copy()
    servant[:, :8] = texture(99, 123, 8)
    matched = scanner.scan(frame, servant_templates={"first": servant})
    assert matched.rows[0].matched_servant == "first"
    assert matched.rows[0].servant_score > 0.99
    assert matched.rows[1].matched_servant is None
