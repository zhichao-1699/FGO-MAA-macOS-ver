"""Command card color (HSV ring) and affinity/stun template recognition on 1280x720 frames."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from fgo_maa.domain.card_planner import CommandCardSlot
from fgo_maa.domain.plan import CardAffinity, CardType

CARD_CENTERS_X_720P: tuple[int, ...] = (130, 385, 640, 895, 1150)


def classify_card_color_hsv(patch_bgr: np.ndarray) -> CardType | None:
    """Classify Buster/Arts/Quick from the saturated color ring of a command card banner."""
    if patch_bgr.size == 0 or patch_bgr.ndim != 3 or patch_bgr.shape[2] != 3:
        return None
    hsv = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    sat_mask = (s > 120) & (v > 80)

    ratios: dict[CardType, float] = {
        CardType.BUSTER: float((((h <= 12) | (h >= 168)) & sat_mask).mean()),
        CardType.QUICK: float(((h >= 40) & (h <= 85) & sat_mask).mean()),
        CardType.ARTS: float(((h >= 95) & (h <= 135) & sat_mask).mean()),
    }
    ordered = sorted(ratios.items(), key=lambda kv: kv[1], reverse=True)
    best_type, best_ratio = ordered[0]
    second_ratio = ordered[1][1]
    if best_ratio < 0.08 or (second_ratio > 0 and best_ratio < second_ratio * 1.8):
        return None
    return best_type


def _match_template(
    region_bgr: np.ndarray,
    template_bgr: np.ndarray | None,
    threshold: float,
) -> bool:
    if template_bgr is None:
        return False
    if (
        region_bgr.shape[0] < template_bgr.shape[0]
        or region_bgr.shape[1] < template_bgr.shape[1]
    ):
        return False
    score = float(cv2.matchTemplate(region_bgr, template_bgr, cv2.TM_CCOEFF_NORMED).max())
    return score >= threshold


def _load_optional_template(path: Path | None) -> np.ndarray | None:
    if path is None or not path.exists():
        return None
    return cv2.imread(str(path), cv2.IMREAD_COLOR)


class CommandCardParser:
    """Parses all 5 command card slots on FGO's 1280x720 Attack screen."""

    def __init__(
        self,
        *,
        weak_template: Path | None = None,
        resist_template: Path | None = None,
        stun_template: Path | None = None,
        affinity_threshold: float = 0.78,
        stun_threshold: float = 0.78,
    ) -> None:
        self._weak_tpl = _load_optional_template(weak_template)
        self._resist_tpl = _load_optional_template(resist_template)
        self._stun_tpl = _load_optional_template(stun_template)
        self._affinity_threshold = affinity_threshold
        self._stun_threshold = stun_threshold

    def parse(self, frame_bgr: np.ndarray) -> tuple[CommandCardSlot, ...]:
        if frame_bgr.ndim != 3 or frame_bgr.shape[0] < 620 or frame_bgr.shape[1] < 1260:
            raise ValueError(
                f"Expected 1280x720 BGR attack frame, got shape {frame_bgr.shape}"
            )
        img_w = frame_bgr.shape[1]
        slots: list[CommandCardSlot] = []
        for idx, cx in enumerate(CARD_CENTERS_X_720P, start=1):
            x1 = max(0, cx - 95)
            x2 = min(img_w, cx + 95)
            banner_patch = frame_bgr[510:610, x1:x2]
            card_type = classify_card_color_hsv(banner_patch)

            bx1 = max(0, cx + 15)
            bx2 = min(img_w, cx + 120)
            badge_region = frame_bgr[365:430, bx1:bx2]

            affinity = CardAffinity.NORMAL
            if _match_template(badge_region, self._weak_tpl, self._affinity_threshold):
                affinity = CardAffinity.WEAK
            elif _match_template(badge_region, self._resist_tpl, self._affinity_threshold):
                affinity = CardAffinity.RESIST

            stun_region = frame_bgr[430:590, x1:x2]
            stunned = _match_template(stun_region, self._stun_tpl, self._stun_threshold)

            slots.append(
                CommandCardSlot(
                    slot=idx,
                    card_type=card_type,
                    affinity=affinity,
                    stunned=stunned,
                )
            )
        return tuple(slots)
