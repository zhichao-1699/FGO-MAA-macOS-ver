"""MaaFramework CustomAction bridge for M3 smart support selection on 1280x720 screens."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from maa.context import Context
from maa.custom_action import CustomAction

from fgo_maa.domain.support_policy import (
    ScrollbarState,
    SkillDisplayMode,
    SupportActionKind,
    SupportClass,
    SupportPolicy,
    SupportScreenSnapshot,
    SupportSelectionStateMachine,
    matches_support_policy,
    policy_skill_requirements,
)
from fgo_maa.vision.ocr import AppleVisionOcrEngine, OcrEngine
from fgo_maa.vision.support_scanner import (
    SupportScreenScanner,
    TemplateWithMask,
    load_template_with_mask,
)

logger = logging.getLogger(__name__)


class SupportCoords720p:
    """Verified 1280x720 coordinates for CN PlayCover FGO support screen."""

    CLASS_TABS: dict[SupportClass, tuple[int, int]] = {
        SupportClass.ALL: (92, 128),
        SupportClass.SABER: (160, 128),
        SupportClass.ARCHER: (227, 128),
        SupportClass.LANCER: (295, 128),
        SupportClass.RIDER: (362, 128),
        SupportClass.CASTER: (430, 128),
        SupportClass.ASSASSIN: (497, 128),
        SupportClass.BERSERKER: (565, 128),
        SupportClass.EXTRA: (632, 128),
        SupportClass.MIX: (700, 128),
    }

    SKILL_DISPLAY_TOGGLE: tuple[int, int] = (847, 130)
    REFRESH_BUTTON: tuple[int, int] = (930, 130)
    REFRESH_CONFIRM_YES: tuple[int, int] = (740, 555)
    SCROLL_SWIPE_START: tuple[int, int] = (510, 580)
    SCROLL_SWIPE_END: tuple[int, int] = (510, 290)
    SCROLL_DURATION_MS: int = 500
    SCROLL_TOP_CLICK: tuple[int, int] = (1255, 195)
    FIRST_SUPPORT_FALLBACK: tuple[int, int] = (510, 290)


def load_named_templates(
    root_dir: Path | Sequence[Path | None] | None,
    names: tuple[str, ...],
) -> dict[str, TemplateWithMask]:
    """Load requested PNG templates (`<name>.png` or direct path) across ordered search dirs."""
    if not names:
        return {}
    search_dirs: list[Path] = []
    if isinstance(root_dir, Path):
        search_dirs = [root_dir]
    elif root_dir is not None:
        search_dirs = [d for d in root_dir if d is not None]
    loaded: dict[str, TemplateWithMask] = {}
    for name in names:
        candidates: list[Path] = []
        raw_path = Path(name)
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            for directory in search_dirs:
                candidates.append(directory / f"{name}.png")
                candidates.append(directory / name)
        for path in candidates:
            tpl = load_template_with_mask(path)
            if tpl is not None:
                loaded[name] = tpl
                break
        else:
            logger.warning("Support template not found for %r under %s", name, search_dirs)
    return loaded


@dataclass
class SupportSession:
    """Mutable per-runner support selection state shared across repeated quest runs."""

    policy: SupportPolicy
    scanner: SupportScreenScanner
    servant_templates: dict[str, TemplateWithMask] = field(default_factory=dict)
    ce_templates: dict[str, TemplateWithMask] = field(default_factory=dict)
    state_machine: SupportSelectionStateMachine = field(init=False)
    action_delay_sec: float = 0.45
    scroll_settle_sec: float = 0.55
    refresh_settle_sec: float = 1.4
    max_iterations: int = 80
    clock: Callable[[], float] = time.monotonic
    sleeper: Callable[[float], None] = time.sleep
    stop_event: threading.Event | None = None
    last_stop_reason: str = ""

    def __post_init__(self) -> None:
        self.state_machine = SupportSelectionStateMachine(self.policy)

    def is_stopping(self, context: Context | None = None) -> bool:
        if self.stop_event is not None and self.stop_event.is_set():
            return True
        if context is not None:
            tasker = getattr(context, "tasker", None)
            if tasker is not None and getattr(tasker, "stopping", False) is True:
                return True
        return False

    def sleep(self, seconds: float, context: Context | None = None) -> bool:
        """Sleep up to `seconds`; returns True if interrupted by stop request."""
        if seconds <= 0:
            return self.is_stopping(context)
        if self.sleeper is not time.sleep:
            self.sleeper(seconds)
            return self.is_stopping(context)
        if self.stop_event is not None:
            if self.stop_event.is_set():
                return True
            if self.stop_event.wait(seconds):
                return True
            return self.is_stopping(context)
        deadline = time.monotonic() + seconds
        while True:
            if self.is_stopping(context):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.05, remaining))

    def reset_for_new_run(self, *, reset_cooldown: bool = False) -> None:
        self.state_machine.reset(reset_cooldown=reset_cooldown)
        self.last_stop_reason = ""

    @classmethod
    def from_dirs(
        cls,
        policy: SupportPolicy,
        *,
        support_image_dir: Path | None = None,
        user_templates_dir: Path | None = None,
        extra_ce_dirs: Sequence[Path | None] = (),
        ocr_engine: OcrEngine | None = None,
        action_delay_sec: float = 0.45,
        scroll_settle_sec: float = 0.55,
        refresh_settle_sec: float = 1.4,
        stop_event: threading.Event | None = None,
    ) -> SupportSession:
        needs_ocr = _policy_needs_ocr(policy)
        effective_ocr = (
            ocr_engine
            if ocr_engine is not None
            else (AppleVisionOcrEngine() if needs_ocr else None)
        )
        scanner = SupportScreenScanner.from_support_dir(
            support_image_dir, ocr_engine=effective_ocr
        )
        servant_root = user_templates_dir / "servants" if user_templates_dir else None
        ce_roots: list[Path | None] = [
            user_templates_dir / "ces" if user_templates_dir else None,
            *extra_ce_dirs,
        ]
        all_servant_templates = tuple(
            dict.fromkeys((*policy.servants, *policy.ascension_portraits))
        )
        all_ce_templates = tuple(
            dict.fromkeys(
                (*policy.craft_essences, *policy.grand_normal_ces, *policy.grand_reward_ces)
            )
        )
        return cls(
            policy=policy,
            scanner=scanner,
            servant_templates=load_named_templates(servant_root, all_servant_templates),
            ce_templates=load_named_templates(ce_roots, all_ce_templates),
            action_delay_sec=action_delay_sec,
            scroll_settle_sec=scroll_settle_sec,
            refresh_settle_sec=refresh_settle_sec,
            stop_event=stop_event,
            max_iterations=max(120, (policy.max_updates + 1) * (policy.swipes_per_update + 6)),
        )


def _policy_needs_ocr(policy: SupportPolicy) -> bool:
    return bool(
        policy.servant_names
        or policy.np_names
        or policy.min_servant_level > 1
        or policy.min_np_level > 1
        or policy.min_class_score > 0
        or policy.min_grand_score > 0
        or _policy_needs_non_ten_skill_ocr(policy)
    )


def _policy_needs_non_ten_skill_ocr(policy: SupportPolicy) -> bool:
    return any(1 <= level <= 9 for level in policy.min_skill_levels) or any(
        1 <= level <= 9 for level in policy.min_append_levels
    )


def _merge_skill_snapshots(
    primary: SupportScreenSnapshot,
    secondary: SupportScreenSnapshot,
) -> SupportScreenSnapshot:
    """Merge Active and Append skill fields from two scans of the same scrolled support page."""
    if not primary.rows or not secondary.rows:
        return primary
    sec_by_idx = {r.row_index: r for r in secondary.rows}
    merged_rows = []
    for row in primary.rows:
        other = sec_by_idx.get(row.row_index)
        if other is None:
            merged_rows.append(row)
            continue
        updates: dict[str, object] = {}
        if secondary.skill_display_mode is SkillDisplayMode.APPEND:
            updates["append_skills_maxed"] = other.append_skills_maxed
            updates["append_levels"] = other.append_levels
        elif secondary.skill_display_mode is SkillDisplayMode.ACTIVE:
            updates["skills_maxed"] = other.skills_maxed
            updates["skill_levels"] = other.skill_levels
        merged_rows.append(row.model_copy(update=updates) if updates else row)
    return primary.model_copy(update={"rows": tuple(merged_rows)})


def _screencap_fresh(context: Context):
    ctrl = context.tasker.controller
    if not ctrl.post_screencap().wait().succeeded:
        return None
    return ctrl.cached_image


def _click(
    context: Context,
    pos: tuple[int, int],
    delay_sec: float,
    session: SupportSession,
) -> bool:
    if session.is_stopping(context):
        return False
    ok = bool(context.tasker.controller.post_click(pos[0], pos[1]).wait().succeeded)
    if session.is_stopping(context):
        return False
    if ok and delay_sec > 0:
        if session.sleep(delay_sec, context):
            return False
    return ok


class FgoM3SupportSelectAction(CustomAction):
    """Smart support selector combining SupportScreenScanner and SupportSelectionStateMachine."""

    def __init__(self, session: SupportSession, on_stop_reason=None) -> None:
        super().__init__()
        self._session = session
        self._on_stop_reason = on_stop_reason

    def _select_initial_class(self, context: Context) -> bool:
        if self._session.is_stopping(context):
            return False
        target_class = self._session.policy.support_class
        if target_class in (SupportClass.NONE,):
            return True
        pos = SupportCoords720p.CLASS_TABS.get(target_class)
        if pos is None:
            return True
        logger.info("Switching to support class tab: %s", target_class.value)
        return _click(context, pos, self._session.action_delay_sec, self._session)

    def _stop_with_reason(self, context: Context, node_name: str, reason: str) -> None:
        self._session.last_stop_reason = reason
        if self._on_stop_reason is not None:
            self._on_stop_reason(reason)
        context.override_next(node_name, ["OuterLoop_Stop"])

    def _scan_frame(
        self,
        img,
        *,
        enable_ocr: bool,
        read_skill_levels: bool,
    ) -> SupportScreenSnapshot:
        return self._session.scanner.scan(
            img,
            servant_templates=self._session.servant_templates,
            ce_templates=self._session.ce_templates,
            enable_ocr=enable_ocr,
            read_skill_levels=read_skill_levels,
        )

    def _toggle_skill_display_until(
        self,
        context: Context,
        desired: SkillDisplayMode,
        *,
        enable_ocr: bool,
        read_skill_levels: bool,
    ) -> SupportScreenSnapshot | None:
        """Click '技能显示切换' (up to 2 times) until the list shows `desired` skill mode."""
        for _ in range(2):
            if self._session.is_stopping(context):
                return None
            if not _click(
                context,
                SupportCoords720p.SKILL_DISPLAY_TOGGLE,
                max(self._session.action_delay_sec, 0.55),
                self._session,
            ):
                return None
            img = _screencap_fresh(context)
            if img is None or self._session.is_stopping(context):
                return None
            snap = self._scan_frame(
                img, enable_ocr=enable_ocr, read_skill_levels=read_skill_levels
            )
            if snap.skill_display_mode is desired:
                return snap
        return None

    def _ensure_skill_visibility(
        self,
        context: Context,
        snapshot: SupportScreenSnapshot,
        *,
        enable_ocr: bool,
        read_skill_levels: bool,
    ) -> SupportScreenSnapshot:
        policy = self._session.policy
        needs_active, needs_append = policy_skill_requirements(policy)
        if not needs_active and not needs_append:
            return snapshot
        cur_mode = snapshot.skill_display_mode
        if cur_mode is SkillDisplayMode.UNKNOWN:
            return snapshot

        # Single-mode policy: switch immediately if currently showing the opposite mode.
        if needs_active and not needs_append:
            if cur_mode is SkillDisplayMode.APPEND:
                switched = self._toggle_skill_display_until(
                    context,
                    SkillDisplayMode.ACTIVE,
                    enable_ocr=enable_ocr,
                    read_skill_levels=read_skill_levels,
                )
                return switched if switched is not None else snapshot
            return snapshot
        if needs_append and not needs_active:
            if cur_mode is SkillDisplayMode.ACTIVE:
                switched = self._toggle_skill_display_until(
                    context,
                    SkillDisplayMode.APPEND,
                    enable_ocr=enable_ocr,
                    read_skill_levels=read_skill_levels,
                )
                return switched if switched is not None else snapshot
            return snapshot

        # Both Active AND Append required: only toggle to verify the hidden dimension if at least
        # one row on this page already passes all currently visible filters!
        if cur_mode is SkillDisplayMode.ACTIVE:
            relaxed = policy.model_copy(
                update={
                    "append_skill_max": (False,) * 5,
                    "min_append_levels": (0,) * 5,
                }
            )
            other_mode = SkillDisplayMode.APPEND
        else:
            relaxed = policy.model_copy(
                update={
                    "skill_max": (False, False, False),
                    "min_skill_levels": (0, 0, 0),
                }
            )
            other_mode = SkillDisplayMode.ACTIVE
        if not any(matches_support_policy(row, relaxed) for row in snapshot.rows):
            return snapshot
        secondary = self._toggle_skill_display_until(
            context,
            other_mode,
            enable_ocr=False,
            read_skill_levels=read_skill_levels,
        )
        if secondary is None:
            return snapshot
        return _merge_skill_snapshots(snapshot, secondary)

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        self._session.reset_for_new_run(reset_cooldown=False)
        if not self._select_initial_class(context):
            return CustomAction.RunResult(success=False)

        enable_ocr = _policy_needs_ocr(self._session.policy)
        read_skill_levels = _policy_needs_non_ten_skill_ocr(self._session.policy)
        prev_list_crop: np.ndarray | None = None
        last_was_scroll = False
        for step in range(self._session.max_iterations):
            if self._session.is_stopping(context):
                return CustomAction.RunResult(success=False)
            img = _screencap_fresh(context)
            if img is None or self._session.is_stopping(context):
                return CustomAction.RunResult(success=False)

            snapshot = self._scan_frame(
                img,
                enable_ocr=enable_ocr,
                read_skill_levels=read_skill_levels,
            )
            cur_list_crop = img[185:690, 60:1180]
            if (
                last_was_scroll
                and prev_list_crop is not None
                and cur_list_crop.size
                and prev_list_crop.shape == cur_list_crop.shape
            ):
                diff = np.abs(
                    cur_list_crop.astype(np.float32) - prev_list_crop.astype(np.float32)
                )
                if float(diff.mean()) < 2.5:
                    snapshot = snapshot.model_copy(update={"scrollbar": ScrollbarState.BOTTOM})
            prev_list_crop = cur_list_crop.copy()
            last_was_scroll = False

            snapshot = self._ensure_skill_visibility(
                context,
                snapshot,
                enable_ocr=enable_ocr,
                read_skill_levels=read_skill_levels,
            )

            now = self._session.clock()
            decision = self._session.state_machine.decide(snapshot, now=now)
            row_brief = [
                f"{r.servant_name or r.matched_servant or '?'}"
                + (f"[{r.np_name[:10]}]" if r.np_name else "")
                + f"(lv={r.servant_level},np={r.np_level},cs={r.class_score}"
                + (f"/+{r.grand_score}" if r.grand_score is not None else "")
                + (f",sk={r.skill_levels}" if r.skill_levels is not None else "")
                + (f",ap={r.append_levels}" if r.append_levels is not None else "")
                + (
                    f",grand={r.grand_bond_ce_effect.value}"
                    f",nmlb={r.grand_normal_mlb},rmlb={r.grand_reward_mlb}"
                    if r.is_grand
                    else f",mlb={r.is_mlb}"
                )
                + f",fr={r.is_friend})"
                for r in snapshot.rows
            ]
            print(
                f"  [Support #{step + 1}] rows={row_brief} "
                f"bar={snapshot.scrollbar.value} -> {decision.kind.value}"
                + (f" ({decision.reason})" if decision.reason else ""),
                flush=True,
            )
            logger.info(
                "Support decision | kind=%s rows=%d scrollbar=%s wait=%.2fs reason=%s",
                decision.kind.value,
                len(snapshot.rows),
                snapshot.scrollbar.value,
                decision.wait_seconds,
                decision.reason,
            )

            if decision.kind is SupportActionKind.SELECT_ROW and decision.row is not None:
                ok = _click(
                    context,
                    decision.row.click_point,
                    self._session.action_delay_sec,
                    self._session,
                )
                return CustomAction.RunResult(success=ok)

            if decision.kind is SupportActionKind.SCROLL_DOWN:
                if self._session.is_stopping(context):
                    return CustomAction.RunResult(success=False)
                ctrl = context.tasker.controller
                sx, sy = SupportCoords720p.SCROLL_SWIPE_START
                ex, ey = SupportCoords720p.SCROLL_SWIPE_END
                ok = bool(
                    ctrl.post_swipe(
                        sx, sy, ex, ey, SupportCoords720p.SCROLL_DURATION_MS
                    )
                    .wait()
                    .succeeded
                )
                if not ok or self._session.is_stopping(context):
                    return CustomAction.RunResult(success=False)
                if self._session.scroll_settle_sec > 0:
                    if self._session.sleep(self._session.scroll_settle_sec, context):
                        return CustomAction.RunResult(success=False)
                last_was_scroll = True
                continue

            if decision.kind is SupportActionKind.SWITCH_CLASS and decision.target_class:
                pos = SupportCoords720p.CLASS_TABS[decision.target_class]
                if not _click(context, pos, self._session.action_delay_sec, self._session):
                    return CustomAction.RunResult(success=False)
                continue

            if decision.kind is SupportActionKind.REFRESH:
                if decision.wait_seconds > 0:
                    logger.info("Waiting %.2fs for support refresh cooldown", decision.wait_seconds)
                    if self._session.sleep(decision.wait_seconds, context):
                        return CustomAction.RunResult(success=False)
                if not _click(
                    context,
                    SupportCoords720p.REFRESH_BUTTON,
                    self._session.action_delay_sec,
                    self._session,
                ):
                    return CustomAction.RunResult(success=False)
                if not _click(
                    context,
                    SupportCoords720p.REFRESH_CONFIRM_YES,
                    self._session.refresh_settle_sec,
                    self._session,
                ):
                    return CustomAction.RunResult(success=False)
                self._session.state_machine.record_refresh(self._session.clock())
                if not self._select_initial_class(context):
                    return CustomAction.RunResult(success=False)
                continue

            if decision.kind is SupportActionKind.FALLBACK_FIRST:
                if not _click(
                    context,
                    SupportCoords720p.SCROLL_TOP_CLICK,
                    self._session.action_delay_sec,
                    self._session,
                ):
                    return CustomAction.RunResult(success=False)
                ok = _click(
                    context,
                    SupportCoords720p.FIRST_SUPPORT_FALLBACK,
                    self._session.action_delay_sec,
                    self._session,
                )
                return CustomAction.RunResult(success=ok)

            if decision.kind in (SupportActionKind.WAIT_MANUAL, SupportActionKind.ABORT):
                reason = f"Support selection stopped ({decision.kind.value}: {decision.reason})"
                self._stop_with_reason(context, argv.node_name, reason)
                return CustomAction.RunResult(success=True)

        self._stop_with_reason(context, argv.node_name, "Support selection exceeded max iterations")
        return CustomAction.RunResult(success=True)
