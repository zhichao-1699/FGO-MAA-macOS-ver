"""720p servant identity tracking using small portrait and badge templates."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from fgo_maa.domain.card_planner import CommandCardSlot
from fgo_maa.domain.plan import CardType
from fgo_maa.domain.servant_state import ServantFieldState, TeamSlot


class ServantTrackerCoords720p:
    EXIST_ROIS = {1: (100, 655, 56, 30), 2: (418, 655, 56, 30), 3: (735, 655, 56, 30)}
    PORTRAIT_CHECK_ROIS = {1: (155, 430, 50, 50), 2: (473, 430, 50, 50), 3: (790, 430, 50, 50)}
    IDLE_SUPPORT_BADGE_ROIS = {
        1: (175, 378, 135, 50),
        2: (492, 378, 135, 50),
        3: (810, 378, 135, 50),
    }
    CARD_CENTERS_X = (130, 385, 640, 895, 1150)
    CARD_SUPPORT_BADGE_ROIS = {
        1: (135, 400, 110, 45),
        2: (390, 400, 110, 45),
        3: (645, 400, 110, 45),
        4: (900, 400, 110, 45),
        5: (1155, 400, 110, 45),
    }
    CARD_FACE_SEARCH_ROIS = {
        1: (25, 360, 210, 175),
        2: (280, 360, 210, 175),
        3: (535, 360, 210, 175),
        4: (790, 360, 210, 175),
        5: (1045, 360, 210, 175),
    }
    DETAILS_FACE_CARD_ROI = (297, 205, 56, 32)


@dataclass(frozen=True)
class IdleObservation:
    present_slots: tuple[int, ...]
    support_field_slot: int | None
    changed_slots: tuple[int, ...]
    needs_face_capture: tuple[int, ...]


def _validate(frame: np.ndarray, min_height: int = 1, min_width: int = 1) -> None:
    if (
        not isinstance(frame, np.ndarray)
        or frame.ndim != 3
        or frame.shape[2] != 3
        or frame.shape[0] < min_height
        or frame.shape[1] < min_width
    ):
        raise ValueError("expected a nonempty three-channel image of sufficient size")


def _crop(frame: np.ndarray, roi: tuple[int, int, int, int]) -> np.ndarray:
    x, y, w, h = roi
    return frame[y : y + h, x : x + w]


def _score(image: np.ndarray, template: np.ndarray | None) -> float:
    if template is None or not template.size or not image.size:
        return -1.0
    if image.shape[0] < template.shape[0] or image.shape[1] < template.shape[1]:
        return -1.0
    return float(cv2.minMaxLoc(cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED))[1])


class DynamicServantTracker:
    def __init__(
        self,
        *,
        exist_template: np.ndarray | None = None,
        idle_support_badge_template: np.ndarray | None = None,
        card_support_badge_template: np.ndarray | None = None,
        exist_threshold: float = 0.72,
        portrait_same_threshold: float = 0.75,
        support_badge_threshold: float = 0.80,
        face_match_threshold: float = 0.55,
    ) -> None:
        self.state = ServantFieldState()
        self.exist_template = exist_template
        self.idle_support_badge_template = idle_support_badge_template
        self.card_support_badge_template = card_support_badge_template
        self.exist_threshold = exist_threshold
        self.portrait_same_threshold = portrait_same_threshold
        self.support_badge_threshold = support_badge_threshold
        self.face_match_threshold = face_match_threshold
        self.check_patches: dict[TeamSlot, list[np.ndarray]] = {}
        self.face_patches: dict[TeamSlot, list[np.ndarray]] = {}

    @classmethod
    def from_battle_dir(cls, battle_dir: Path | None, **kwargs) -> DynamicServantTracker:
        for key, filename in (
            ("exist_template", "servant_exist.png"),
            ("idle_support_badge_template", "support_badge_idle.png"),
            ("card_support_badge_template", "support_badge_card.png"),
        ):
            path = battle_dir / filename if battle_dir is not None else None
            if key not in kwargs and path is not None and path.is_file():
                kwargs[key] = cv2.imread(str(path), cv2.IMREAD_COLOR)
        return cls(**kwargs)

    def reset_for_new_run(self, *, clear_templates: bool = False) -> None:
        self.state.reset_for_new_run(clear_cached_types=clear_templates)
        if clear_templates:
            self.check_patches.clear()
            self.face_patches.clear()

    def observe_battle_idle(self, frame_bgr: np.ndarray) -> IdleObservation:
        _validate(frame_bgr, 700, 1260)
        coords = ServantTrackerCoords720p
        changed = []
        for slot in (1, 2, 3):
            if (
                self.exist_template is not None
                and self.exist_template.size
                and _score(_crop(frame_bgr, coords.EXIST_ROIS[slot]), self.exist_template)
                < self.exist_threshold
            ):
                self.state.mark_absent(slot)
                continue
            is_support = (
                _score(
                    _crop(frame_bgr, coords.IDLE_SUPPORT_BADGE_ROIS[slot]),
                    self.idle_support_badge_template,
                )
                >= self.support_badge_threshold
            )
            patch = _crop(frame_bgr, coords.PORTRAIT_CHECK_ROIS[slot]).copy()
            team = self.state.deployed.get(slot)
            if team is None or team is TeamSlot.UNKNOWN:
                continue
            if team not in self.check_patches:
                self.check_patches[team] = [patch]
                if is_support:
                    self.state.set_support_field_slot(slot)
                continue
            different = max(_score(patch, p) for p in self.check_patches[team]) < (
                self.portrait_same_threshold
            )
            was_support = self.state.support_team_slot == team
            support_changed = (
                self.idle_support_badge_template is not None and was_support != is_support
            )
            if was_support and is_support and different:
                self.check_patches[team] = [patch]
                self.face_patches.pop(team, None)
                self.state.form_np_types.pop(team, None)
                self.state.transformed_np_types.pop(team, None)
                changed.append(slot)
            elif different or support_changed:
                new_team = self.state.promote_next_sub(slot)
                changed.append(slot)
                if new_team is not TeamSlot.UNKNOWN:
                    self.check_patches[new_team] = [patch]
                    if is_support:
                        self.state.set_support_field_slot(slot)
        present = self.state.present_field_slots()
        needs = tuple(
            s
            for s in present
            if self.state.deployed[s] is not TeamSlot.UNKNOWN
            and self.state.deployed[s] not in self.face_patches
        )
        return IdleObservation(present, self.state.support_field_slot(), tuple(changed), needs)

    def register_face_card(
        self,
        field_slot: int,
        face_patch_bgr: np.ndarray,
        *,
        np_type: CardType | None = None,
        add_form: bool = False,
    ) -> None:
        _validate(face_patch_bgr)
        team = self.state.deployed[field_slot]
        if not add_form:
            self.face_patches[team] = []
        self.face_patches.setdefault(team, []).append(face_patch_bgr.copy())
        if np_type is not None:
            self.state.set_np_card_type(team, np_type, transformed_form=add_form)

    def register_face_card_from_details(
        self,
        field_slot: int,
        details_frame_bgr: np.ndarray,
        *,
        np_type: CardType | None = None,
        add_form: bool = False,
    ) -> None:
        _validate(details_frame_bgr, 237, 353)
        self.register_face_card(
            field_slot,
            _crop(details_frame_bgr, ServantTrackerCoords720p.DETAILS_FACE_CARD_ROI),
            np_type=np_type,
            add_form=add_form,
        )

    def record_transformation(self, field_slot: int, idle_frame_bgr: np.ndarray) -> bool:
        _validate(idle_frame_bgr, 700, 1260)
        team = self.state.deployed[field_slot]
        patch = _crop(idle_frame_bgr, ServantTrackerCoords720p.PORTRAIT_CHECK_ROIS[field_slot])
        forms = self.check_patches.setdefault(team, [patch.copy()])
        original_score = _score(patch, forms[0])
        transformed = False
        if len(forms) == 1 and original_score < self.portrait_same_threshold:
            forms.append(patch.copy())
            transformed = True
        elif len(forms) >= 2:
            transformed = _score(patch, forms[1]) > original_score
        self.state.mark_transformed(field_slot, transformed)
        return transformed

    def assign_card_owners(
        self, cards_frame_bgr: np.ndarray, cards: Sequence[CommandCardSlot]
    ) -> tuple[CommandCardSlot, ...]:
        _validate(cards_frame_bgr, 600, 1260)
        if len(cards) != 5 or {c.slot for c in cards} != {1, 2, 3, 4, 5}:
            raise ValueError("cards must contain exactly slots 1 through 5")
        coords = ServantTrackerCoords720p
        support = self.state.support_field_slot()
        owners = {}
        if support is not None:
            for card in cards:
                if (
                    _score(
                        _crop(cards_frame_bgr, coords.CARD_SUPPORT_BADGE_ROIS[card.slot]),
                        self.card_support_badge_template,
                    )
                    >= self.support_badge_threshold
                ):
                    owners[card.slot] = support
        badge_found = bool(owners)
        for card in cards:
            if card.slot in owners:
                continue
            region = _crop(cards_frame_bgr, coords.CARD_FACE_SEARCH_ROIS[card.slot])
            best_score, best_slot = -1.0, None
            for slot, team in self.state.deployed.items():
                if badge_found and slot == support:
                    continue
                for patch in self.face_patches.get(team, []):
                    score = _score(region, patch)
                    if score > best_score:
                        best_score, best_slot = score, slot
            if best_score >= self.face_match_threshold:
                owners[card.slot] = best_slot
        return tuple(
            c.model_copy(update={"servant_slot": owners.get(c.slot, c.servant_slot)}) for c in cards
        )
