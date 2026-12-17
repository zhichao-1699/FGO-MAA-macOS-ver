"""Party lifecycle, synthetic tracking, and optional live-capture regression."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from fgo_maa.domain import CardType, CommandCardSlot, ServantFieldState, SkillTarget, TeamSlot
from fgo_maa.vision import DynamicServantTracker, ServantTrackerCoords720p

C = ServantTrackerCoords720p


def noise(seed, height=50, width=50):
    return np.random.default_rng(seed).integers(0, 256, (height, width, 3), dtype=np.uint8)


def paste(frame, roi, patch):
    x, y, _, _ = roi
    frame[y : y + patch.shape[0], x : x + patch.shape[1]] = patch


def idle():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    for slot in (1, 2, 3):
        paste(frame, C.PORTRAIT_CHECK_ROIS[slot], noise(slot))
    return frame


def cards():
    return tuple(CommandCardSlot(slot=s) for s in range(1, 6))


def test_party_lifecycle():
    state = ServantFieldState()
    state.set_support_field_slot(3)
    assert state.apply_order_change(3, 2) == (TeamSlot.C, TeamSlot.E)
    assert state.support_field_slot() is None
    assert state.apply_order_change(1, 2) == (TeamSlot.A, TeamSlot.C)
    assert state.support_field_slot() == 1
    assert state.promote_next_sub(2) is TeamSlot.D
    state.mark_absent(3)
    assert state.sub_queue == []
    assert state.apply_order_change(3, 1) == (None, None)
    assert state.apply_order_change(2, 1) == (None, None)
    assert state.promote_next_sub(2) is TeamSlot.UNKNOWN
    assert state.field_slot_of(TeamSlot.F) is None
    for starting, sub in [(0, 1), (4, 1), (1, 0), (1, 4)]:
        with pytest.raises(ValueError):
            state.apply_order_change(starting, sub)
    state.reset_for_new_run()
    assert state.present_field_slots() == (1, 2, 3)
    assert state.support_field_slot() == 3
    state.reset_for_new_run(clear_cached_types=True)
    assert state.support_field_slot() is None


@pytest.mark.parametrize(
    "present,expected",
    [
        ((1, 2, 3), (SkillTarget.SERVANT_1, SkillTarget.SERVANT_2, SkillTarget.SERVANT_3)),
        ((1, 3), (SkillTarget.LEFT, SkillTarget.SERVANT_2, SkillTarget.RIGHT)),
        ((2, 3), (SkillTarget.SERVANT_1, SkillTarget.LEFT, SkillTarget.RIGHT)),
        ((3,), (SkillTarget.SERVANT_1, SkillTarget.SERVANT_2, SkillTarget.SERVANT_2)),
        ((), (SkillTarget.SERVANT_1, SkillTarget.SERVANT_2, SkillTarget.SERVANT_3)),
    ],
)
def test_target_mapping(present, expected):
    state = ServantFieldState()
    for slot in (1, 2, 3):
        if slot not in present:
            state.mark_absent(slot)
    targets = (SkillTarget.SERVANT_1, SkillTarget.SERVANT_2, SkillTarget.SERVANT_3)
    assert tuple(state.resolve_skill_target(t) for t in targets) == expected
    for target in set(SkillTarget) - set(targets):
        assert state.resolve_skill_target(target) is target


@pytest.mark.parametrize("duration", [None, 1, 2])
def test_np_types_forms_and_temporary_duration(duration):
    state = ServantFieldState()
    state.set_np_card_type(TeamSlot.A, CardType.ARTS)
    state.set_np_card_type(TeamSlot.A, CardType.BUSTER, transformed_form=True)
    assert state.effective_np_card_types() == {1: CardType.ARTS}
    state.mark_transformed(1)
    assert state.effective_np_card_type(1) is CardType.BUSTER
    state.set_temp_np_card_type(1, CardType.QUICK, duration_turns=duration)
    state.apply_order_change(1, 1)
    assert state.effective_np_card_type(1) is None
    state.apply_order_change(2, 1)
    assert state.effective_np_card_type(2) is CardType.QUICK
    state.advance_turn()
    if duration == 2:
        assert state.effective_np_card_type(2) is CardType.QUICK
        state.advance_turn()
    assert state.effective_np_card_type(2) is CardType.BUSTER
    state.mark_transformed(2, False)
    assert state.effective_np_card_type(2) is CardType.ARTS
    state.reset_for_new_run()
    assert state.effective_np_card_types() == {1: CardType.ARTS}
    state.mark_absent(1)
    assert state.effective_np_card_type(1) is None
    state.reset_for_new_run(clear_cached_types=True)
    assert state.effective_np_card_types() == {}


def test_presence_and_portrait_replacement():
    exist = noise(10, 12, 20)
    tracker = DynamicServantTracker(exist_template=exist)
    frame = idle()
    for slot in (1, 2, 3):
        paste(frame, C.EXIST_ROIS[slot], exist)
    obs = tracker.observe_battle_idle(frame)
    assert obs.present_slots == obs.needs_face_capture == (1, 2, 3)
    assert tracker.observe_battle_idle(frame).changed_slots == ()
    paste(frame, C.PORTRAIT_CHECK_ROIS[1], noise(11))
    assert tracker.observe_battle_idle(frame).changed_slots == (1,)
    assert tracker.state.deployed[1] is TeamSlot.D
    paste(frame, C.EXIST_ROIS[2], np.zeros((30, 56, 3), dtype=np.uint8))
    assert tracker.observe_battle_idle(frame).present_slots == (1, 3)
    assert tracker.state.sub_queue == []
    paste(frame, C.PORTRAIT_CHECK_ROIS[1], noise(12))
    assert tracker.observe_battle_idle(frame).needs_face_capture == (3,)
    assert tracker.state.deployed[1] is TeamSlot.UNKNOWN


def test_new_support_and_reset_caches():
    badge = noise(20, 15, 30)
    tracker = DynamicServantTracker(idle_support_badge_template=badge)
    frame = idle()
    paste(frame, C.IDLE_SUPPORT_BADGE_ROIS[3], badge)
    assert tracker.observe_battle_idle(frame).support_field_slot == 3
    tracker.register_face_card(3, noise(30), np_type=CardType.ARTS)
    tracker.reset_for_new_run()
    assert TeamSlot.C in tracker.face_patches
    paste(frame, C.PORTRAIT_CHECK_ROIS[3], noise(21))
    obs = tracker.observe_battle_idle(frame)
    assert obs.changed_slots == (3,)
    assert obs.support_field_slot == 3
    assert TeamSlot.C not in tracker.face_patches
    assert tracker.state.sub_queue == [TeamSlot.D, TeamSlot.E, TeamSlot.F]
    tracker.reset_for_new_run(clear_templates=True)
    assert tracker.check_patches == tracker.face_patches == {}
    assert tracker.state.effective_np_card_types() == {}


def test_transformation_and_details_registration():
    tracker = DynamicServantTracker()
    original = idle()
    tracker.observe_battle_idle(original)
    assert not tracker.record_transformation(1, original)
    frame = original.copy()
    paste(frame, C.PORTRAIT_CHECK_ROIS[1], noise(31))
    assert tracker.record_transformation(1, frame)
    assert tracker.observe_battle_idle(frame).changed_slots == ()
    assert tracker.record_transformation(1, frame)
    assert not tracker.record_transformation(1, original)
    details = np.zeros_like(frame)
    patch = noise(32, 32, 56)
    paste(details, C.DETAILS_FACE_CARD_ROI, patch)
    tracker.register_face_card_from_details(1, details, np_type=CardType.ARTS)
    tracker.register_face_card(1, noise(33, 32, 56), add_form=True, np_type=CardType.BUSTER)
    assert len(tracker.face_patches[TeamSlot.A]) == 2
    assert np.array_equal(tracker.face_patches[TeamSlot.A][0], patch)
    tracker.state.mark_transformed(1)
    assert tracker.state.effective_np_card_type(1) is CardType.BUSTER


@pytest.mark.parametrize("badge_visible", [False, True])
def test_card_ownership_badges_and_faces(badge_visible):
    badge = noise(40, 15, 30)
    tracker = DynamicServantTracker(card_support_badge_template=badge)
    tracker.state.set_support_field_slot(3)
    patches = {s: noise(40 + s, 32, 56) for s in (1, 2, 3)}
    for slot, patch in patches.items():
        tracker.register_face_card(slot, patch)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    expected = (1, 2, 1, 3, 2)
    for slot, owner in enumerate(expected, 1):
        paste(frame, C.CARD_FACE_SEARCH_ROIS[slot], patches[owner])
    if badge_visible:
        paste(frame, C.CARD_SUPPORT_BADGE_ROIS[4], badge)
        # A spurious support face is excluded once a real support badge is found.
        paste(frame, C.CARD_FACE_SEARCH_ROIS[5], patches[3])
        expected = (1, 2, 1, 3, None)
    supplied = tuple(reversed(cards()))
    result = tracker.assign_card_owners(frame, supplied)
    assert tuple(c.slot for c in result) == (5, 4, 3, 2, 1)
    assert tuple(c.servant_slot for c in reversed(result)) == expected
    assert all(c.servant_slot is None for c in supplied)
    blank = np.zeros_like(frame)
    known = tuple(c.model_copy(update={"servant_slot": 2}) for c in cards())
    assert tracker.assign_card_owners(blank, known) == known


@pytest.mark.parametrize(
    "frame",
    [
        np.zeros((0, 0, 3), np.uint8),
        np.zeros((720, 1280), np.uint8),
        np.zeros((599, 1280, 3), np.uint8),
        np.zeros((720, 1259, 3), np.uint8),
    ],
)
def test_invalid_frames(frame):
    tracker = DynamicServantTracker()
    with pytest.raises(ValueError):
        tracker.observe_battle_idle(frame)
    with pytest.raises(ValueError):
        tracker.assign_card_owners(frame, cards())


def test_invalid_hand_and_optional_templates(tmp_path):
    tracker = DynamicServantTracker.from_battle_dir(tmp_path)
    assert tracker.exist_template is None
    assert DynamicServantTracker.from_battle_dir(None).exist_template is None
    for supplied in (cards()[:4], cards()[:4] + (cards()[0],)):
        with pytest.raises(ValueError):
            tracker.assign_card_owners(idle(), supplied)


def test_real_battle_fixtures():
    root = Path(__file__).resolve().parents[2]
    idle_path = root / "tests/fixtures/battle_idle/battle_idle_01.png"
    cards_path = root / "tests/fixtures/battle_cards/battle_cards_01.png"
    battle_dir = root / "assets/resource/server/cn/image/battle"
    if not idle_path.is_file() or not cards_path.is_file() or not battle_dir.is_dir():
        pytest.skip("optional real battle captures unavailable")
    tracker = DynamicServantTracker.from_battle_dir(battle_dir)
    obs = tracker.observe_battle_idle(cv2.imread(str(idle_path)))
    assert obs.present_slots == (1, 2, 3)
    assert obs.support_field_slot == 3
    result = tracker.assign_card_owners(cv2.imread(str(cards_path)), cards())
    assert tuple(c.servant_slot for c in result) == (None, None, None, 3, None)
