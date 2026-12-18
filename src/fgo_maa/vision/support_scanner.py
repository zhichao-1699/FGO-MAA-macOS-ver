"""Template-based support list analysis, independent of controllers."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from fgo_maa.domain.support_policy import (
    GrandBondCeEffect,
    ScrollbarState,
    SkillDisplayMode,
    SupportRowCandidate,
    SupportScreenSnapshot,
)
from fgo_maa.vision.ocr import OcrBox, OcrEngine


class SupportLayout720p:
    CONFIRM_SEARCH_ROI = (1070, 160, 140, 540)
    ROW_X = 48
    ROW_WIDTH = 1145
    ROW_TOP_OFFSET = -17
    ROW_HEIGHT = 185
    CLICK_X = 510
    CLICK_DY = 75
    SERVANT_BOX_X = 50
    SERVANT_BOX_W = 162
    SERVANT_DY_START = -8
    SERVANT_DY_END = 115
    CE_BOX_X = 50
    CE_BOX_W = 162
    CE_DY_START = 110
    CE_DY_END = 168
    MLB_STAR_X = 174
    MLB_STAR_W = 40
    MLB_DY_START = 130
    MLB_DY_END = 168
    FRIEND_ICON_X = 1110
    FRIEND_ICON_W = 72
    FRIEND_DY_START = 96
    FRIEND_DY_END = 158
    SKILL_HEADER_X = 824
    SKILL_HEADER_W = 28
    SKILL_HEADER_DY_START = 88
    SKILL_HEADER_DY_END = 112
    SKILL_TEN_XS = (826, 871, 916)
    APPEND_SLOT_XS = (826, 864, 902, 940, 978)
    SKILL_TEN_W = 35
    SKILL_TEN_DY_START = 128
    SKILL_TEN_DY_END = 158
    SKILL_ICON_W = 38
    SKILL_ICON_DY_START = 116
    SKILL_ICON_DY_END = 154
    SCROLLBAR_X = 1236
    SCROLLBAR_W = 38
    SCROLLBAR_TOP_Y = 172
    SCROLLBAR_TOP_H = 72
    SCROLLBAR_BOTTOM_Y = 636
    SCROLLBAR_BOTTOM_H = 76
    GRAND_INDICATOR_X = 214
    GRAND_INDICATOR_W = 102
    GRAND_INDICATOR_DY_START = -16
    GRAND_INDICATOR_DY_END = 22
    GRAND_CE_X = 214
    GRAND_CE_W = 168
    GRAND_NORMAL_DY_START = 10
    GRAND_NORMAL_DY_END = 66
    GRAND_REWARD_DY_START = 112
    GRAND_REWARD_DY_END = 168
    GRAND_BOND_EFFECT_X = 215
    GRAND_BOND_EFFECT_W = 40
    GRAND_BOND_EFFECT_DY_START = 60
    GRAND_BOND_EFFECT_DY_END = 100
    GRAND_MLB_X = 344
    GRAND_MLB_W = 38
    DEFAULT_FRIEND_LOCK_CROP_LEFT = 8


@dataclass(frozen=True)
class TemplateWithMask:
    image: np.ndarray
    mask: np.ndarray | None = None


@dataclass(frozen=True)
class SupportRowAnchor:
    x: int
    y: int
    score: float


def load_template_with_mask(path: Path | None) -> TemplateWithMask | None:
    if path is None or not path.exists():
        return None
    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if raw is None:
        return None
    if raw.ndim == 2:
        return TemplateWithMask(cv2.cvtColor(raw, cv2.COLOR_GRAY2BGR))
    if raw.shape[2] == 4:
        alpha = raw[:, :, 3]
        opaque = alpha > 127
        mask = opaque.astype(np.uint8) * 255 if opaque.any() and not opaque.all() else None
        return TemplateWithMask(raw[:, :, :3].copy(), mask)
    return TemplateWithMask(raw.copy())


def crop_friend_lock(
    template_bgr: np.ndarray,
    crop_left: int = SupportLayout720p.DEFAULT_FRIEND_LOCK_CROP_LEFT,
) -> np.ndarray:
    if crop_left < 0:
        raise ValueError("crop_left must be nonnegative")
    if crop_left == 0 or template_bgr.shape[1] <= crop_left + 8:
        return template_bgr.copy()
    return template_bgr[:, crop_left:].copy()


def _match(region: np.ndarray, template: TemplateWithMask | np.ndarray | None) -> np.ndarray:
    if template is None:
        return np.empty((0, 0))
    image = template.image if isinstance(template, TemplateWithMask) else template
    if (
        not region.size
        or not image.size
        or region.shape[0] < image.shape[0]
        or region.shape[1] < image.shape[1]
    ):
        return np.empty((0, 0))
    mask = template.mask if isinstance(template, TemplateWithMask) else None
    if mask is not None:
        return cv2.matchTemplate(region, image, cv2.TM_CCOEFF_NORMED, mask=mask)
    return cv2.matchTemplate(region, image, cv2.TM_CCOEFF_NORMED)


def match_template_score(
    region_bgr: np.ndarray, template: TemplateWithMask | np.ndarray | None
) -> float:
    result = _match(region_bgr, template)
    finite = result[np.isfinite(result)]
    return float(np.clip(finite.max(), 0.0, 1.0)) if finite.size else 0.0


def detect_mlb_star(
    region_bgr: np.ndarray,
    mlb_template: TemplateWithMask | np.ndarray | None,
    *,
    threshold: float = 0.75,
) -> tuple[bool, float]:
    """Match the star, with a compact bright core/gold rim fallback for flicker."""
    template_image = (
        mlb_template.image if isinstance(mlb_template, TemplateWithMask) else mlb_template
    )
    # Constant templates produce undefined normalized correlation in OpenCV.
    textured = (
        template_image is not None
        and template_image.size
        and np.any(np.var(template_image.astype(np.float32), axis=(0, 1)) > 0)
    )
    score = match_template_score(region_bgr, mlb_template) if textured else 0.0
    if score >= threshold:
        return True, score
    if not region_bgr.size:
        return False, score
    hsv = cv2.cvtColor(region_bgr, cv2.COLOR_BGR2HSV)
    hue, saturation, value = cv2.split(hsv)
    gold = (hue >= 14) & (hue <= 42) & (saturation >= 75) & (value >= 165)
    bright = value >= 220
    count, labels, stats, centers = cv2.connectedComponentsWithStats(
        (gold | bright).astype(np.uint8), connectivity=8
    )
    height, width = value.shape
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        cx, cy = centers[index]
        if not (
            4 <= w <= width * 0.8
            and 4 <= h <= height * 0.8
            and 0.4 <= w / h <= 2.5
            and 8 <= area <= width * height * 0.5
            and 0.15 * width <= cx <= 0.85 * width
            and 0.15 * height <= cy <= 0.85 * height
        ):
            continue
        component = labels == index
        core = bright & component
        rim = gold & component
        if np.count_nonzero(core) >= 3 and np.count_nonzero(rim) >= 5:
            # A star/diamond tapers at its top and bottom, unlike a card rectangle.
            widths = np.count_nonzero(component[y : y + h, x : x + w], axis=1)
            if min(widths[0], widths[-1]) < widths.max() * 0.8:
                return True, score
    return False, score


def _row_ocr_fields(
    boxes: tuple[OcrBox, ...],
    anchor_y: int,
    *,
    min_text_x: int = 235,
) -> dict:
    fields = {}
    names = []
    np_parts = []
    append = [0] * 5
    append_seen = False
    for box in sorted(boxes, key=lambda b: (b.y, b.x)):
        dy = box.y - anchor_y
        text = box.text.strip()
        if 50 <= box.x <= 230 and -25 <= dy <= 35:
            level = re.search(r"(\d{1,3})\s*/\s*\d{2,3}", text) or re.search(
                r"(?:等级|级|級|Lv\.?)\s*(\d{1,3})", text, re.IGNORECASE
            )
            if level:
                value = int(level[1])
                if 1 <= value <= 120:
                    fields["servant_level"] = value
        if min_text_x <= box.x <= 810:
            if 95 <= dy <= 145:
                np_match = re.search(r"(?:等级|级|級|Lv\.?)\s*([1-5])(?:\D|$)", text, re.IGNORECASE)
                if np_match:
                    fields["np_level"] = int(np_match[1])
                # Skip short standalone '宝具' / garbled label+card-icon boxes at the left.
                if not (box.x < 460 and len(text) <= 5 and ("宝具" in text or "具" in text)):
                    cleaned_np = re.sub(r"^宝具\s*[:：]?\s*", "", text)
                    cleaned_np = re.sub(
                        r"\s*(?:等级|级|級|Lv\.?)\s*[1-5].*$", "", cleaned_np, flags=re.IGNORECASE
                    )
                    cleaned_np = cleaned_np.strip(" :：*※•·▲△")
                    if cleaned_np and cleaned_np not in ("宝具", "从者"):
                        np_parts.append(cleaned_np)
            elif 55 <= dy <= 105:
                if text in ("从者", "宝具"):
                    continue
                name = re.sub(r"^从者\s*[:：]?\s*", "", text).strip(" :：")
                if name and name != "宝具":
                    names.append(name)
        if 990 <= box.x <= 1095 and 100 <= dy <= 165:
            dual = re.search(r"\+?(\d+)\s*/\s*\+?(\d+)", text)
            if dual:
                cs_val, gs_val = int(dual[1]), int(dual[2])
                if 0 <= cs_val <= 999:
                    fields["class_score"] = cs_val
                if 0 <= gs_val <= 999:
                    fields["grand_score"] = gs_val
            else:
                score = re.search(r"\+?(\d+)", text)
                if score and 0 <= int(score[1]) <= 999:
                    fields["class_score"] = int(score[1])
        if 815 <= box.x <= 1055 and 35 <= dy <= 100:
            app_match = re.fullmatch(r"\s*(?:Lv\.?\s*)?(10|[1-9])\s*", text, re.IGNORECASE)
            if app_match:
                append[min(4, (box.x - 815) // 48)] = int(app_match[1])
                append_seen = True
    if names:
        fields["servant_name"] = " ".join(names)
    if np_parts:
        fields["np_name"] = " ".join(np_parts)
    if append_seen:
        fields["append_levels"] = tuple(append)
        fields["append_skills_maxed"] = tuple(level == 10 for level in append)
    return fields


def detect_skill_display_mode(
    frame_bgr: np.ndarray,
    anchors: tuple[SupportRowAnchor, ...],
    boxes: tuple[OcrBox, ...] = (),
) -> SkillDisplayMode:
    """Detect if support rows show Active ('持有技能') or Append ('追加技能').

    Calibrated identically across both Grand Battle and Normal Quest 720p CN layouts:
    the header icon at `(824..852, anchor.y + 88..+112)` is gold/yellow for '持有技能'
    and cyan/blue for '追加技能'. Falls back to OCR header text when needed.
    """
    layout = SupportLayout720p
    yellow_votes = 0
    cyan_votes = 0
    for anchor in anchors:
        if anchor.y + layout.SKILL_HEADER_DY_END > frame_bgr.shape[0]:
            continue
        hdr = _crop(
            frame_bgr,
            layout.SKILL_HEADER_X,
            anchor.y + layout.SKILL_HEADER_DY_START,
            layout.SKILL_HEADER_W,
            layout.SKILL_HEADER_DY_END - layout.SKILL_HEADER_DY_START,
        )
        if not hdr.size:
            continue
        hsv = cv2.cvtColor(hdr, cv2.COLOR_BGR2HSV)
        yellow_frac = float(
            (
                (hsv[:, :, 0] >= 12)
                & (hsv[:, :, 0] <= 38)
                & (hsv[:, :, 1] >= 80)
                & (hsv[:, :, 2] >= 100)
            ).mean()
        )
        cyan_frac = float(
            (
                (hsv[:, :, 0] >= 85)
                & (hsv[:, :, 0] <= 118)
                & (hsv[:, :, 1] >= 80)
                & (hsv[:, :, 2] >= 100)
            ).mean()
        )
        if yellow_frac >= 0.08 and yellow_frac > cyan_frac * 2.0:
            yellow_votes += 1
        elif cyan_frac >= 0.10 and cyan_frac > yellow_frac * 2.0:
            cyan_votes += 1
    if cyan_votes > yellow_votes:
        return SkillDisplayMode.APPEND
    if yellow_votes > cyan_votes:
        return SkillDisplayMode.ACTIVE

    for box in boxes:
        if 815 <= box.x <= 960:
            if any(kw in box.text for kw in ("追加", "逭加", "附加")):
                return SkillDisplayMode.APPEND
            if any(kw in box.text for kw in ("持有", "特有")):
                return SkillDisplayMode.ACTIVE
    return SkillDisplayMode.UNKNOWN


def _extract_outline_digit_patch(dig_bgr: np.ndarray) -> np.ndarray | None:
    """Isolate pure-white skill level digits bordered by their dark outline."""
    if not dig_bgr.size:
        return None
    dhsv = cv2.cvtColor(dig_bgr, cv2.COLOR_BGR2HSV)
    white = ((dhsv[:, :, 1] <= 85) & (dhsv[:, :, 2] >= 185)).astype(np.uint8)
    if int(np.count_nonzero(white)) < 6:
        return None
    dark = (dhsv[:, :, 2] <= 105).astype(np.uint8)
    dark_dil = cv2.dilate(dark, np.ones((5, 5), np.uint8), iterations=1)
    n_cc, labels, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=8)
    clean = np.zeros_like(white)
    for ci in range(1, n_cc):
        _cx, _cy, _cw, ch, area = stats[ci]
        if area < 6 or ch < 7:
            continue
        comp = labels == ci
        if int(np.count_nonzero(comp & (dark_dil > 0))) >= 4:
            clean[comp] = 255
    return clean if int(np.count_nonzero(clean)) >= 6 else None


def _batch_read_skill_digits(
    frame_bgr: np.ndarray,
    pending_slots: list[tuple[int, int, int, int]],
    ocr_engine: OcrEngine | None,
) -> dict[tuple[int, int], int]:
    """Read non-10 unlocked skill digits in ONE batched OCR call."""
    if not pending_slots or ocr_engine is None:
        return {}
    band_rows: list[np.ndarray] = []
    band_keys: list[tuple[int, int]] = []
    for row_i, slot_i, x, anchor_y in pending_slots:
        # Strictly inset inside the 34x34 skill icon so left/bottom bright row gaps are excluded.
        dig = _crop(frame_bgr, x + 4, anchor_y + 131, 24, 20)
        mask = _extract_outline_digit_patch(dig)
        if mask is None:
            continue
        big = cv2.resize(
            255 - mask,
            (dig.shape[1] * 3, dig.shape[0] * 3),
            interpolation=cv2.INTER_CUBIC,
        )
        _, big = cv2.threshold(big, 160, 255, cv2.THRESH_BINARY)
        row_img = np.full((big.shape[0] + 30, big.shape[1] + 220, 3), 255, dtype=np.uint8)
        cv2.putText(
            row_img,
            f"Skill {slot_i + 1}:",
            (12, 15 + big.shape[0] - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.3,
            (0, 0, 0),
            3,
            cv2.LINE_AA,
        )
        row_img[15 : 15 + big.shape[0], 185 : 185 + big.shape[1]] = cv2.cvtColor(
            big, cv2.COLOR_GRAY2BGR
        )
        band_rows.append(row_img)
        band_keys.append((row_i, slot_i))

    if not band_rows:
        return {}
    band_h = band_rows[0].shape[0]
    batch = np.vstack(band_rows)
    boxes = ocr_engine.recognize(batch)
    parsed: dict[tuple[int, int], int] = {}
    for box in sorted(boxes, key=lambda b: (b.y, b.x)):
        band_idx = (box.y + box.h // 2) // band_h
        if not 0 <= band_idx < len(band_keys):
            continue
        key = band_keys[band_idx]
        text = box.text.strip()
        if box.x < 150:
            # Handle merged prefix like 'Skill1: 6' or 'Skill4:6'
            m = re.search(r"Skill\s*[1-5]\s*[:：]\s*(10|[1-9])\b", text, re.IGNORECASE)
            if m:
                parsed[key] = int(m[1])
            continue
        m = re.search(r"(10|[1-9])", text)
        if m:
            parsed[key] = int(m[1])
    return parsed


def _is_skill_slot_locked(frame_bgr: np.ndarray, x: int, anchor_y: int) -> bool:
    """Return True if a skill slot icon is dimmed/locked (max HSV V < 130 inside icon)."""
    inner = _crop(frame_bgr, x + 6, anchor_y + 120, 28, 30)
    if inner.shape[0] < 20 or inner.shape[1] < 20:
        return False
    hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    return float(hsv[:, :, 2].max()) < 130.0


def _validate_frame(frame: np.ndarray) -> None:
    if frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
        raise ValueError("frame must be a nonempty three-channel image")


def _box(frame: np.ndarray, x: int, y: int, w: int, h: int) -> tuple[int, int, int, int]:
    height, width = frame.shape[:2]
    left, top = min(width, max(0, x)), min(height, max(0, y))
    right, bottom = min(width, max(0, x + w)), min(height, max(0, y + h))
    return left, top, max(0, right - left), max(0, bottom - top)


def _crop(frame: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    x, y, w, h = _box(frame, x, y, w, h)
    return frame[y : y + h, x : x + w]


def find_row_anchors(
    frame_bgr: np.ndarray,
    confirm_template: TemplateWithMask | np.ndarray,
    *,
    search_roi: tuple[int, int, int, int] = SupportLayout720p.CONFIRM_SEARCH_ROI,
    threshold: float = 0.80,
    min_y_gap: int = 120,
) -> tuple[SupportRowAnchor, ...]:
    _validate_frame(frame_bgr)
    if min_y_gap <= 0:
        raise ValueError("min_y_gap must be positive")
    x, y, w, h = _box(frame_bgr, *search_roi)
    scores = _match(_crop(frame_bgr, x, y, w, h), confirm_template).copy()
    scores[~np.isfinite(scores)] = -np.inf
    anchors = []
    while scores.size:
        peak_y, peak_x = np.unravel_index(np.argmax(scores), scores.shape)
        score = float(scores[peak_y, peak_x])
        if not np.isfinite(score) or score < threshold:
            break
        anchors.append(SupportRowAnchor(x + int(peak_x), y + int(peak_y), score))
        scores[max(0, peak_y - min_y_gap + 1) : peak_y + min_y_gap, :] = -np.inf
    return tuple(sorted(anchors, key=lambda anchor: anchor.y))


def detect_scrollbar_state(
    frame_bgr: np.ndarray,
    *,
    top_template: TemplateWithMask | None = None,
    top_threshold: float = 0.80,
) -> ScrollbarState:
    _validate_frame(frame_bgr)
    layout = SupportLayout720p
    if (
        top_template is not None
        and match_template_score(
            _crop(
                frame_bgr,
                layout.SCROLLBAR_X,
                layout.SCROLLBAR_TOP_Y,
                layout.SCROLLBAR_W,
                layout.SCROLLBAR_TOP_H,
            ),
            top_template,
        )
        >= top_threshold
    ):
        return ScrollbarState.TOP
    track = _crop(frame_bgr, 1242, 172, 26, 540)
    if not track.size:
        return ScrollbarState.ABSENT
    hsv = cv2.cvtColor(track, cv2.COLOR_BGR2HSV)
    white = (hsv[:, :, 2] > 205) & (hsv[:, :, 1] < 60)
    top = np.count_nonzero(white[:73])
    bottom = np.count_nonzero(white[464:])
    if np.count_nonzero(white) < 150:
        return ScrollbarState.ABSENT
    if top >= 150 and top >= bottom:
        return ScrollbarState.TOP
    if bottom >= 150:
        return ScrollbarState.BOTTOM
    return ScrollbarState.MOVED


class SupportScreenScanner:
    def __init__(
        self,
        *,
        ocr_engine: OcrEngine | None = None,
        confirm_template: TemplateWithMask | None = None,
        friend_template: TemplateWithMask | None = None,
        mlb_template: TemplateWithMask | None = None,
        skill_ten_template: TemplateWithMask | None = None,
        scrollbar_top_template: TemplateWithMask | None = None,
        grand_indicator_template: TemplateWithMask | None = None,
        grand_bond_np_template: TemplateWithMask | None = None,
        grand_bond_default_template: TemplateWithMask | None = None,
        grand_threshold: float = 0.72,
        confirm_threshold: float = 0.80,
        servant_threshold: float = 0.78,
        ce_threshold: float = 0.78,
        mlb_threshold: float = 0.75,
        friend_threshold: float = 0.80,
        skill_ten_threshold: float = 0.75,
        friend_lock_crop_left: int = SupportLayout720p.DEFAULT_FRIEND_LOCK_CROP_LEFT,
    ) -> None:
        if friend_lock_crop_left < 0:
            raise ValueError("friend_lock_crop_left must be nonnegative")
        self.ocr_engine = ocr_engine
        self.grand_indicator_template = grand_indicator_template
        self.grand_bond_np_template = grand_bond_np_template
        self.grand_bond_default_template = grand_bond_default_template
        self.grand_threshold = grand_threshold
        self.confirm_template = confirm_template
        self.friend_template = friend_template
        self.mlb_template = mlb_template
        self.skill_ten_template = skill_ten_template
        self.scrollbar_top_template = scrollbar_top_template
        self.confirm_threshold = confirm_threshold
        self.servant_threshold = servant_threshold
        self.ce_threshold = ce_threshold
        self.mlb_threshold = mlb_threshold
        self.friend_threshold = friend_threshold
        self.skill_ten_threshold = skill_ten_threshold
        self.friend_lock_crop_left = friend_lock_crop_left

    @classmethod
    def from_support_dir(cls, support_dir: Path | None, **kwargs) -> "SupportScreenScanner":
        filenames = {
            "grand_indicator_template": "grand_indicator.png",
            "grand_bond_np_template": "grand_bond_np.png",
            "grand_bond_default_template": "grand_bond_default.png",
            "confirm_template": "confirm_setup.png",
            "friend_template": "friend_icon.png",
            "mlb_template": "limit_broken.png",
            "skill_ten_template": "skill_ten.png",
            "scrollbar_top_template": "scrollbar_top.png",
        }
        templates = {
            key: load_template_with_mask(support_dir / name if support_dir else None)
            for key, name in filenames.items()
        }
        templates.update(kwargs)
        return cls(**templates)

    def _best_match(self, region, templates, threshold, *, crop_left=0):
        best_name, best_score = None, 0.0
        for name, template in (templates or {}).items():
            if crop_left:
                if isinstance(template, TemplateWithMask):
                    template = TemplateWithMask(
                        crop_friend_lock(template.image, crop_left),
                        crop_friend_lock(template.mask, crop_left)
                        if template.mask is not None
                        else None,
                    )
                else:
                    template = crop_friend_lock(template, crop_left)
            score = match_template_score(region, template)
            if score >= threshold and (best_name is None or score > best_score):
                best_name, best_score = name, score
        return best_name, best_score

    def scan(
        self,
        frame_bgr: np.ndarray,
        *,
        servant_templates: Mapping[str, TemplateWithMask | np.ndarray] | None = None,
        ce_templates: Mapping[str, TemplateWithMask | np.ndarray] | None = None,
        no_supports_found: bool = False,
        enable_ocr: bool = False,
        read_skill_levels: bool = False,
    ) -> SupportScreenSnapshot:
        _validate_frame(frame_bgr)
        if frame_bgr.shape[0] < 700 or frame_bgr.shape[1] < 1260:
            raise ValueError("support frame must be at least 1260 pixels wide and 700 high")
        scrollbar = detect_scrollbar_state(frame_bgr, top_template=self.scrollbar_top_template)
        anchors = (
            ()
            if self.confirm_template is None
            else find_row_anchors(
                frame_bgr, self.confirm_template, threshold=self.confirm_threshold
            )
        )
        boxes = (
            self.ocr_engine.recognize(frame_bgr)
            if enable_ocr and self.ocr_engine is not None
            else ()
        )
        skill_mode = detect_skill_display_mode(frame_bgr, anchors, boxes)
        layout = SupportLayout720p

        # Pre-scan visible skill slots (3 Active or 5 Append) using locked + skill_ten fast path,
        # batching any remaining unlocked non-10 slots into at most ONE OCR call across all rows.
        slot_xs = (
            layout.APPEND_SLOT_XS
            if skill_mode is SkillDisplayMode.APPEND
            else layout.SKILL_TEN_XS
        )
        raw_slot_levels: list[list[int | None]] = []
        raw_slot_maxed: list[list[bool]] = []
        pending_ocr_slots: list[tuple[int, int, int, int]] = []
        for row_i, anchor in enumerate(anchors):
            row_lvls: list[int | None] = []
            row_maxed: list[bool] = []
            row_in_bounds = anchor.y + layout.SKILL_ICON_DY_END <= frame_bgr.shape[0]
            for slot_i, sx in enumerate(slot_xs):
                if not row_in_bounds:
                    row_lvls.append(None)
                    row_maxed.append(False)
                    continue
                ten_hit = (
                    self.skill_ten_template is not None
                    and match_template_score(
                        _crop(
                            frame_bgr,
                            max(0, sx - 2),
                            anchor.y + layout.SKILL_TEN_DY_START - 2,
                            layout.SKILL_TEN_W + 5,
                            layout.SKILL_TEN_DY_END - layout.SKILL_TEN_DY_START + 2,
                        ),
                        self.skill_ten_template,
                    )
                    >= self.skill_ten_threshold
                )
                if ten_hit:
                    row_lvls.append(10)
                    row_maxed.append(True)
                elif _is_skill_slot_locked(frame_bgr, sx, anchor.y):
                    row_lvls.append(0)
                    row_maxed.append(False)
                else:
                    row_lvls.append(None)
                    row_maxed.append(False)
                    if read_skill_levels and self.ocr_engine is not None:
                        pending_ocr_slots.append((row_i, slot_i, sx, anchor.y))
            raw_slot_levels.append(row_lvls)
            raw_slot_maxed.append(row_maxed)

        if pending_ocr_slots:
            ocr_digits = _batch_read_skill_digits(frame_bgr, pending_ocr_slots, self.ocr_engine)
            for (row_i, slot_i), lvl in ocr_digits.items():
                raw_slot_levels[row_i][slot_i] = lvl
                if lvl >= 10:
                    raw_slot_maxed[row_i][slot_i] = True

        candidates = []
        for index, anchor in enumerate(anchors):

            def region(x, w, start, end, *, anchor_y=anchor.y):
                return _crop(frame_bgr, x, anchor_y + start, w, end - start)

            servant, servant_score = self._best_match(
                region(
                    layout.SERVANT_BOX_X,
                    layout.SERVANT_BOX_W,
                    layout.SERVANT_DY_START,
                    layout.SERVANT_DY_END,
                ),
                servant_templates,
                self.servant_threshold,
                crop_left=self.friend_lock_crop_left,
            )
            ce, ce_score = self._best_match(
                region(layout.CE_BOX_X, layout.CE_BOX_W, layout.CE_DY_START, layout.CE_DY_END),
                ce_templates,
                self.ce_threshold,
            )

            def detected(template, threshold, x, w, start, end):
                return (
                    template is not None
                    and match_template_score(region(x, w, start, end), template) >= threshold
                )

            # Detect Grand Battle 3-CE row via calibrated '概念礼装' header ROI first,
            # so Grand rows exclude '牵绊礼装' placeholder text inside the 3-CE column (x<385).
            is_grand_tpl = detected(
                self.grand_indicator_template,
                self.grand_threshold,
                layout.GRAND_INDICATOR_X,
                layout.GRAND_INDICATOR_W,
                layout.GRAND_INDICATOR_DY_START,
                layout.GRAND_INDICATOR_DY_END,
            )
            ocr_fields = _row_ocr_fields(boxes, anchor.y, min_text_x=385 if is_grand_tpl else 235)
            is_grand = is_grand_tpl or ocr_fields.get("grand_score") is not None
            if is_grand and not is_grand_tpl:
                ocr_fields = _row_ocr_fields(boxes, anchor.y, min_text_x=385)
            grand_ces = [None, None]
            grand_mlbs = [False, False]
            bond_effect = GrandBondCeEffect.IGNORE
            if is_grand:
                for ce_index, (start, end) in enumerate(
                    (
                        (layout.GRAND_NORMAL_DY_START, layout.GRAND_NORMAL_DY_END),
                        (layout.GRAND_REWARD_DY_START, layout.GRAND_REWARD_DY_END),
                    )
                ):
                    grand_ces[ce_index], _ = self._best_match(
                        region(layout.GRAND_CE_X, layout.GRAND_CE_W, start, end),
                        ce_templates,
                        self.ce_threshold,
                    )
                    grand_mlbs[ce_index] = detect_mlb_star(
                        region(layout.GRAND_MLB_X, layout.GRAND_MLB_W, start, end),
                        self.mlb_template,
                        threshold=self.mlb_threshold,
                    )[0]
                effect, _ = self._best_match(
                    region(
                        layout.GRAND_BOND_EFFECT_X,
                        layout.GRAND_BOND_EFFECT_W,
                        layout.GRAND_BOND_EFFECT_DY_START,
                        layout.GRAND_BOND_EFFECT_DY_END,
                    ),
                    {
                        GrandBondCeEffect.NP_50: self.grand_bond_np_template,
                        GrandBondCeEffect.DEFAULT: self.grand_bond_default_template,
                    },
                    self.grand_threshold,
                )
                if effect is not None:
                    bond_effect = effect

            slot_lvls_i = raw_slot_levels[index]
            slot_maxed_i = tuple(raw_slot_maxed[index])
            skill_kwargs: dict[str, object] = {}
            if skill_mode is SkillDisplayMode.APPEND:
                # Preserve any OCR fields, then override append fields with calibrated 5-slot scan.
                skill_kwargs["skills_maxed"] = (False, False, False)
                skill_kwargs["append_skills_maxed"] = slot_maxed_i
                if any(v is not None for v in slot_lvls_i):
                    skill_kwargs["append_levels"] = tuple(v or 0 for v in slot_lvls_i)
            else:
                skill_kwargs["skills_maxed"] = slot_maxed_i
                if any(v is not None for v in slot_lvls_i):
                    skill_kwargs["skill_levels"] = tuple(v or 0 for v in slot_lvls_i)

            merged_fields = {**ocr_fields, **skill_kwargs}
            candidates.append(
                SupportRowCandidate(
                    row_index=index,
                    click_point=(
                        layout.CLICK_X,
                        min(frame_bgr.shape[0] - 10, max(10, anchor.y + layout.CLICK_DY)),
                    ),
                    row_box=_box(
                        frame_bgr,
                        layout.ROW_X,
                        anchor.y + layout.ROW_TOP_OFFSET,
                        layout.ROW_WIDTH,
                        layout.ROW_HEIGHT,
                    ),
                    is_grand=is_grand,
                    grand_normal_ce=grand_ces[0],
                    grand_reward_ce=grand_ces[1],
                    grand_normal_mlb=grand_mlbs[0],
                    grand_reward_mlb=grand_mlbs[1],
                    grand_bond_ce_effect=bond_effect,
                    matched_servant=servant,
                    servant_score=servant_score,
                    matched_ce=ce,
                    ce_score=ce_score,
                    is_mlb=detect_mlb_star(
                        region(
                            layout.MLB_STAR_X,
                            layout.MLB_STAR_W,
                            layout.MLB_DY_START,
                            layout.MLB_DY_END,
                        ),
                        self.mlb_template,
                        threshold=self.mlb_threshold,
                    )[0],
                    is_friend=detected(
                        self.friend_template,
                        self.friend_threshold,
                        layout.FRIEND_ICON_X,
                        layout.FRIEND_ICON_W,
                        layout.FRIEND_DY_START,
                        layout.FRIEND_DY_END,
                    ),
                    **merged_fields,
                )
            )
        return SupportScreenSnapshot(
            rows=tuple(candidates),
            scrollbar=scrollbar,
            no_supports_found=no_supports_found,
            skill_display_mode=skill_mode,
        )
