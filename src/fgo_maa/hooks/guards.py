"""Offline bond/drop stop guards and screenshot-based stagnation detection."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field, field_validator

from fgo_maa.engine.telemetry import DropItemRecord
from fgo_maa.hooks.events import HookEvent, HookEventType
from fgo_maa.vision.ocr import OcrEngine

BOND_SLOT_CENTERS_X_720P: tuple[int, ...] = (192, 416, 640, 864, 1088)
BOND_GEM_ROW1_Y_RANGE_720P = (424, 444)
BOND_GEM_MID_Y_RANGE_720P = (445, 465)
BOND_GEM_MID_TIP_Y_RANGE_720P = (451, 459)
BOND_GEM_ROW2_Y_RANGE_720P = (460, 479)
BOND_GEM_X_OFFSETS_720P = (-64, -32, 0, 32, 64)
BOND_GEM_HIGH_BIG_X_OFFSET_720P = -58
BOND_GEM_HIGH_X_OFFSETS_720P = (-25, 0, 25, 48, 73)
BOND_NEXT_EXP_Y_RANGE_720P = (520, 565)
BOND_TEXT_Y_RANGE_720P: tuple[int, int] = (480, 545)
BOND_SLOT_HALF_WIDTH_720P: int = 105
DROPS_SEARCH_ROI_720P: tuple[int, int, int, int] = (115, 75, 1050, 410)


@dataclass(frozen=True)
class BondSlotReading:
    """Observed post-battle bond status for one own servant slot (1..5)."""

    slot: int
    lit_gem_count: int
    last_gem_full: bool
    next_exp: int | None = None
    is_max: bool = False

    def to_dict(self) -> dict[str, int | bool | None]:
        return {
            "slot": self.slot,
            "lit_gem_count": self.lit_gem_count,
            "last_gem_full": self.last_gem_full,
            "next_exp": self.next_exp,
            "is_max": self.is_max,
        }


def _validate_frame(frame: np.ndarray) -> None:
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError("Expected a nonempty three-channel BGR image")
    if not frame.size:
        raise ValueError("Expected a nonempty three-channel BGR image")


def _match(image: np.ndarray, template: np.ndarray) -> np.ndarray | None:
    _validate_frame(template)
    if image.shape[0] < template.shape[0] or image.shape[1] < template.shape[1]:
        return None
    # A spatially constant template has undefined normalized correlation.
    if not np.any(np.var(template.astype(np.float32), axis=(0, 1)) > 0):
        return None
    return cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)


class BondGuardConfig(BaseModel, frozen=True):
    enabled: bool = True
    stop_on_max_bond: bool = True
    stop_on_bond_9: bool = False
    bond_9_min_next_exp: int = Field(default=180_000, ge=0)
    ignore_slots: tuple[int, ...] = ()
    match_threshold: float = Field(default=0.78, ge=0.1, le=1.0)

    @field_validator("ignore_slots")
    @classmethod
    def validate_slots(cls, slots: tuple[int, ...]) -> tuple[int, ...]:
        if any(slot < 1 or slot > 5 for slot in slots):
            raise ValueError("ignore_slots must contain slots 1..5")
        return slots


def detect_max_bond_slots(
    frame_bgr: np.ndarray,
    bond_max_template: np.ndarray | None,
    *,
    threshold: float = 0.78,
) -> tuple[int, ...]:
    _validate_frame(frame_bgr)
    if frame_bgr.shape[0] < 550 or frame_bgr.shape[1] < 1200:
        raise ValueError("Bond detection requires an image at least 1200x550")
    if bond_max_template is None:
        return ()
    slots = []
    y1, y2 = BOND_TEXT_Y_RANGE_720P
    for slot, x in enumerate(BOND_SLOT_CENTERS_X_720P, 1):
        roi = frame_bgr[y1:y2, x - BOND_SLOT_HALF_WIDTH_720P : x + BOND_SLOT_HALF_WIDTH_720P]
        scores = _match(roi, bond_max_template)
        if scores is not None and float(scores.max()) >= threshold:
            slots.append(slot)
    return tuple(slots)


def detect_bond_9_slots(
    frame_bgr: np.ndarray,
    *,
    ocr_engine: OcrEngine | None = None,
    ocr_boxes: tuple | None = None,
    min_next_exp: int = 180_000,
) -> tuple[int, ...]:
    """Require completed gem 9 and an unfilled gem 10; OCR rejects near-full 8→9."""
    _validate_frame(frame_bgr)
    if frame_bgr.shape[0] < 565 or frame_bgr.shape[1] < 1200:
        raise ValueError("Bond-9 detection requires an image at least 1200x565")
    if min_next_exp < 0:
        raise ValueError("min_next_exp must be nonnegative")
    y1, y2 = BOND_GEM_ROW2_Y_RANGE_720P
    hsv = cv2.cvtColor(frame_bgr[y1:y2], cv2.COLOR_BGR2HSV)
    lit = (hsv[:, :, 1] >= 70) & (hsv[:, :, 2] >= 110)
    boxes = (
        ocr_boxes
        if ocr_boxes is not None
        else (ocr_engine.recognize(frame_bgr) if ocr_engine is not None else ())
    )
    slots = []
    for slot, cx in enumerate(BOND_SLOT_CENTERS_X_720P, 1):
        fractions = [
            float(lit[:, cx + dx - 9 : cx + dx + 10].mean()) for dx in BOND_GEM_X_OFFSETS_720P
        ]
        if (
            min(fractions[:3]) < 0.50
            or fractions[4] >= 0.35
            or fractions[3] < 0.58
            or float(lit[:, cx + 32 : cx + 42].mean()) < 0.50
        ):
            continue
        slot_boxes = sorted(
            (
                box
                for box in boxes
                if abs(box.x + box.w / 2 - cx) <= BOND_SLOT_HALF_WIDTH_720P
                and BOND_NEXT_EXP_Y_RANGE_720P[0] <= box.y <= BOND_NEXT_EXP_Y_RANGE_720P[1]
            ),
            key=lambda b: (b.y, b.x),
        )
        text = " ".join(box.text for box in slot_boxes)
        next_exp = re.search(r"NEXT\s*[:：]?\s*([0-9][0-9,，]*)", text, re.IGNORECASE)
        if next_exp and int(next_exp[1].replace(",", "").replace("，", "")) < min_next_exp:
            continue
        slots.append(slot)
    return tuple(slots)


def read_bond_screen_slots(
    frame_bgr: np.ndarray,
    *,
    bond_max_template: np.ndarray | None = None,
    ocr_engine: OcrEngine | None = None,
    ocr_boxes: tuple | None = None,
    max_threshold: float = 0.78,
) -> tuple[BondSlotReading, ...]:
    """Read gem fill state, NEXT exp, and max-bond status for slots 1..5 on Result_Bond."""
    _validate_frame(frame_bgr)
    if frame_bgr.shape[0] < 570 or frame_bgr.shape[1] < 1200:
        return ()

    max_slots_tpl = set(
        detect_max_bond_slots(frame_bgr, bond_max_template, threshold=max_threshold)
    )
    boxes = (
        ocr_boxes
        if ocr_boxes is not None
        else (ocr_engine.recognize(frame_bgr) if ocr_engine is not None else ())
    )

    hsv = cv2.cvtColor(frame_bgr[420:485], cv2.COLOR_BGR2HSV)
    lit = (hsv[:, :, 1] >= 70) & (hsv[:, :, 2] >= 110)

    r1_y0, r1_y1 = BOND_GEM_ROW1_Y_RANGE_720P[0] - 420, BOND_GEM_ROW1_Y_RANGE_720P[1] - 420
    r2_y0, r2_y1 = BOND_GEM_ROW2_Y_RANGE_720P[0] - 420, BOND_GEM_ROW2_Y_RANGE_720P[1] - 420
    m_y0, m_y1 = BOND_GEM_MID_Y_RANGE_720P[0] - 420, BOND_GEM_MID_Y_RANGE_720P[1] - 420
    tip_y0, tip_y1 = BOND_GEM_MID_TIP_Y_RANGE_720P[0] - 420, BOND_GEM_MID_TIP_Y_RANGE_720P[1] - 420

    readings: list[BondSlotReading] = []
    for slot, cx in enumerate(BOND_SLOT_CENTERS_X_720P, 1):
        slot_boxes = sorted(
            (
                box
                for box in boxes
                if abs(box.x + box.w / 2 - cx) <= BOND_SLOT_HALF_WIDTH_720P
                and 475 <= box.y <= 575
            ),
            key=lambda b: (b.y, b.x),
        )
        slot_text = " ".join(box.text for box in slot_boxes)
        is_max = (slot in max_slots_tpl) or ("最大值" in slot_text) or ("MAX" in slot_text.upper())
        next_match = re.search(r"NEXT\s*[:：]?\s*([0-9][0-9,，]*)", slot_text, re.IGNORECASE)
        next_exp = (
            int(next_match.group(1).replace(",", "").replace("，", ""))
            if (next_match and not is_max)
            else None
        )

        # Skip empty slots (neither max-bond nor NEXT text nor any lit gems)
        r1_full = [
            float(lit[r1_y0:r1_y1, cx + dx - 9 : cx + dx + 10].mean())
            for dx in BOND_GEM_X_OFFSETS_720P
        ]
        big_x = cx + BOND_GEM_HIGH_BIG_X_OFFSET_720P
        big10 = float(lit[m_y0:m_y1, big_x - 10 : big_x + 11].mean())
        is_high_layout = (max(r1_full) < 0.22) and (big10 >= 0.35)

        if is_high_layout:
            lit_count = 10
            last_full = True
            for dx in BOND_GEM_HIGH_X_OFFSETS_720P:
                full = float(lit[m_y0:m_y1, cx + dx - 8 : cx + dx + 9].mean())
                tip = float(lit[tip_y0:tip_y1, cx + dx + 5 : cx + dx + 10].mean())
                if full >= 0.06:
                    lit_count += 1
                    last_full = tip >= 0.35
                else:
                    break
        else:
            lit_count = 0
            last_full = True
            for row_y0, row_y1 in ((r1_y0, r1_y1), (r2_y0, r2_y1)):
                for dx in BOND_GEM_X_OFFSETS_720P:
                    full = float(lit[row_y0:row_y1, cx + dx - 9 : cx + dx + 10].mean())
                    right = float(lit[row_y0:row_y1, cx + dx + 1 : cx + dx + 10].mean())
                    if full >= 0.05:
                        lit_count += 1
                        last_full = right >= 0.25
                    else:
                        break
                else:
                    continue
                break

        if not is_max and next_exp is None and lit_count == 0:
            continue

        readings.append(
            BondSlotReading(
                slot=slot,
                lit_gem_count=lit_count,
                last_gem_full=last_full,
                next_exp=next_exp,
                is_max=is_max,
            )
        )
    return tuple(readings)


class BondGuardHook:
    def __init__(
        self,
        config: BondGuardConfig,
        *,
        bond_max_template: np.ndarray | None = None,
        ocr_engine: OcrEngine | None = None,
        name: str = "bond_guard",
    ) -> None:
        self.config = config
        self.enabled = config.enabled
        self.name = name
        self.bond_max_template = bond_max_template
        self.ocr_engine = ocr_engine
        self.triggered_bond_9_slots: tuple[int, ...] = ()
        self.stop_requested = False
        self.stop_reason = ""
        self.triggered_slots: tuple[int, ...] = ()
        self.last_readings: tuple[BondSlotReading, ...] = ()

    @classmethod
    def from_outer_dir(
        cls,
        outer_dir: Path | None,
        config: BondGuardConfig,
        *,
        ocr_engine: OcrEngine | None = None,
    ) -> "BondGuardHook":
        path = outer_dir / "bond_max.png" if outer_dir is not None else None
        template = cv2.imread(str(path)) if path is not None and path.is_file() else None
        return cls(config, bond_max_template=template, ocr_engine=ocr_engine)

    def inspect_bond_frame(
        self,
        frame_bgr: np.ndarray,
        *,
        read_all_slots: bool = False,
    ) -> tuple[int, ...]:
        if not self.enabled:
            return ()
        need_ocr = (
            self.ocr_engine is not None
            and (self.config.stop_on_bond_9 or read_all_slots)
        )
        ocr_boxes = self.ocr_engine.recognize(frame_bgr) if need_ocr else None
        if read_all_slots:
            self.last_readings = read_bond_screen_slots(
                frame_bgr,
                bond_max_template=self.bond_max_template,
                ocr_boxes=ocr_boxes if ocr_boxes is not None else (),
                max_threshold=self.config.match_threshold,
            )
        slots = (
            tuple(
                slot
                for slot in detect_max_bond_slots(
                    frame_bgr,
                    self.bond_max_template,
                    threshold=self.config.match_threshold,
                )
                if slot not in self.config.ignore_slots
            )
            if self.config.stop_on_max_bond
            else ()
        )
        bond_9_slots = (
            tuple(
                slot
                for slot in detect_bond_9_slots(
                    frame_bgr,
                    ocr_engine=self.ocr_engine,
                    ocr_boxes=ocr_boxes,
                    min_next_exp=self.config.bond_9_min_next_exp,
                )
                if slot not in self.config.ignore_slots
            )
            if self.config.stop_on_bond_9
            else ()
        )
        if slots or bond_9_slots:
            self.stop_requested = True
            self.triggered_slots = slots
            self.triggered_bond_9_slots = bond_9_slots
            reasons = []
            if slots:
                reasons.append(f"Maximum bond reached in slots: {slots}")
            if bond_9_slots:
                reasons.append(f"Bond-9 reached in slots: {bond_9_slots}")
            self.stop_reason = "; ".join(reasons)
        return tuple(sorted(set(slots + bond_9_slots)))

    def on_event(self, event: HookEvent) -> None:
        if event.event_type == HookEventType.SESSION_START:
            self.stop_requested = False
            self.stop_reason = ""
            self.triggered_slots = ()
            self.triggered_bond_9_slots = ()
        frame = event.payload.get("bond_frame")
        if isinstance(frame, np.ndarray):
            self.inspect_bond_frame(frame)


class DropStopTarget(BaseModel, frozen=True):
    name: str
    target_count: int = Field(default=1, ge=1, le=9999)
    threshold: float = Field(default=0.80, ge=0.1, le=1.0)

    @field_validator("name")
    @classmethod
    def validate_name(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("name must not be empty")
        return name.strip()


class DropStopConfig(BaseModel, frozen=True):
    enabled: bool = True
    targets: tuple[DropStopTarget, ...] = ()
    stop_when_all_reached: bool = False


def count_drop_matches(
    frame_bgr: np.ndarray,
    template_bgr: np.ndarray,
    *,
    search_roi: tuple[int, int, int, int] = DROPS_SEARCH_ROI_720P,
    threshold: float = 0.80,
    min_distance: int = 55,
) -> int:
    _validate_frame(frame_bgr)
    x, y, width, height = search_roi
    if x < 0 or y < 0 or width <= 0 or height <= 0 or min_distance < 0:
        raise ValueError("Invalid search ROI or suppression distance")
    scores = _match(frame_bgr[y : y + height, x : x + width], template_bgr)
    if scores is None:
        return 0
    ys, xs = np.where(scores >= threshold)
    order = np.argsort(-scores[ys, xs], kind="stable")
    kept: list[tuple[int, int]] = []
    for index in order:
        point = (int(xs[index]), int(ys[index]))
        if all((point[0] - px) ** 2 + (point[1] - py) ** 2 > min_distance**2 for px, py in kept):
            kept.append(point)
    return len(kept)


class DropStopHook:
    def __init__(
        self,
        config: DropStopConfig,
        *,
        templates: Mapping[str, np.ndarray] | None = None,
        name: str = "drop_stop",
    ) -> None:
        self.config = config
        self.enabled = config.enabled
        self.name = name
        self.templates = dict(templates or {})
        self.counts = dict.fromkeys((target.name for target in config.targets), 0)
        self.stop_requested = False
        self.stop_reason = ""

    def _record(self, drops: tuple[DropItemRecord, ...]) -> None:
        for drop in drops:
            if drop.item_name in self.counts:
                self.counts[drop.item_name] += drop.count
        reached = [self.counts[t.name] >= t.target_count for t in self.config.targets]
        if reached and (all(reached) if self.config.stop_when_all_reached else any(reached)):
            self.stop_requested = True
            names = [t.name for t, done in zip(self.config.targets, reached, strict=True) if done]
            self.stop_reason = f"Drop targets reached: {', '.join(names)}"

    def inspect_drops_frame(
        self, frame_bgr: np.ndarray, *, record: bool = True
    ) -> tuple[DropItemRecord, ...]:
        if not self.enabled:
            return ()
        drops = []
        for name in self.counts:
            target = next(t for t in self.config.targets if t.name == name)
            if name not in self.templates:
                continue
            count = count_drop_matches(frame_bgr, self.templates[name], threshold=target.threshold)
            if count:
                drops.append(DropItemRecord(item_name=name, count=count))
        result = tuple(drops)
        if record:
            self._record(result)
        return result

    def on_event(self, event: HookEvent) -> None:
        if event.event_type == HookEventType.SESSION_START:
            self.counts = dict.fromkeys(self.counts, 0)
            self.stop_requested = False
            self.stop_reason = ""
        elif self.enabled and event.event_type == HookEventType.DROPS_OBSERVED:
            drops = tuple(
                value
                if isinstance(value, DropItemRecord)
                else DropItemRecord(**value)
                if isinstance(value, Mapping)
                else DropItemRecord(item_name=value[0], count=value[1])
                for value in event.payload.get("drops", ())
            )
            self._record(drops)


class StuckWatchdogConfig(BaseModel, frozen=True):
    enabled: bool = True
    stuck_timeout_sec: float = Field(default=30.0, gt=0.0, le=600.0)
    diff_threshold: float = Field(default=1.5, ge=0.0, le=255.0)
    stuck_dir: Path = Path("debug/stuck")


@dataclass(frozen=True)
class StuckCheckResult:
    is_stuck: bool
    stagnant_seconds: float
    mean_abs_diff: float
    saved_path: Path | None = None


class StuckWatchdog:
    def __init__(self, config: StuckWatchdogConfig) -> None:
        self.config = config
        self.reset()

    def reset(self) -> None:
        self._reference: np.ndarray | None = None
        self.last_change_ts: float | None = None

    def check(
        self,
        frame_bgr: np.ndarray,
        *,
        now: float,
        label: str = "stuck",
    ) -> StuckCheckResult:
        _validate_frame(frame_bgr)
        gray = cv2.resize(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY), (160, 90))
        diff = (
            0.0
            if self._reference is None
            else float(
                np.mean(np.abs(gray.astype(np.float32) - self._reference.astype(np.float32)))
            )
        )
        if self._reference is None or diff >= self.config.diff_threshold:
            self._reference = gray
            self.last_change_ts = now
            return StuckCheckResult(False, 0.0, diff)
        assert self.last_change_ts is not None
        elapsed = max(0.0, now - self.last_change_ts)
        if self.config.enabled and elapsed >= self.config.stuck_timeout_sec:
            # Keep evidence inside the configured directory even for externally supplied labels.
            safe_label = Path(label).name or "stuck"
            path: Path | None = self.config.stuck_dir / f"{safe_label}_{int(now)}.png"
            try:
                assert path is not None
                path.parent.mkdir(parents=True, exist_ok=True)
                if not cv2.imwrite(str(path), frame_bgr):
                    path = None
            except Exception:
                # Never let screenshot persistence failure block stopping a stuck run.
                path = None
            self._reference = gray
            self.last_change_ts = now
            return StuckCheckResult(True, elapsed, diff, path)
        return StuckCheckResult(False, elapsed, diff)
