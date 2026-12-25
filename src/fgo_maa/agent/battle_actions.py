"""MaaFramework CustomAction bridge executing 3T BattlePlans on 1280x720 FGO screens."""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from maa.context import Context
from maa.custom_action import CustomAction

from fgo_maa.domain.battle_state import BattleState, TurnContext
from fgo_maa.domain.card_planner import (
    matches_hand_condition,
    plan_command_cards,
    select_by_card_strategies,
    should_shuffle_cards,
)
from fgo_maa.domain.plan import (
    AdvancedCardOptions,
    AttackAction,
    BattlePlan,
    CardPriorityRule,
    CommandSpellAction,
    CommandSpellEffect,
    MasterSkillAction,
    NoOpAction,
    OrderChangeAction,
    ServantSkillAction,
    SkillTarget,
    TargetEnemyAction,
)
from fgo_maa.hooks.guards import StuckCheckResult, StuckWatchdog
from fgo_maa.vision.card_parser import CommandCardParser
from fgo_maa.vision.ocr import AppleVisionOcrEngine, OcrBox, OcrEngine
from fgo_maa.vision.servant_tracker import DynamicServantTracker
from fgo_maa.vision.stage_diff import StageChangeDetector

logger = logging.getLogger(__name__)


class BattleCoords720p:
    """Verified 1280x720 coordinates for CN PlayCover FGO battle UI."""

    SERVANT_SKILLS: dict[tuple[int, int], tuple[int, int]] = {
        (1, 1): (74, 579),
        (1, 2): (162, 579),
        (1, 3): (250, 579),
        (2, 1): (392, 579),
        (2, 2): (480, 579),
        (2, 3): (568, 579),
        (3, 1): (709, 579),
        (3, 2): (797, 579),
        (3, 3): (885, 579),
    }

    MASTER_SKILL_TOGGLE: tuple[int, int] = (1192, 315)
    MASTER_SKILLS: dict[int, tuple[int, int]] = {
        1: (911, 315),
        2: (1001, 315),
        3: (1081, 315),
    }

    COMMAND_SPELL_TOGGLE: tuple[int, int] = (1055, 115)
    COMMAND_SPELL_HEAL: tuple[int, int] = (640, 235)
    COMMAND_SPELL_NP_CHARGE: tuple[int, int] = (640, 350)
    COMMAND_SPELL_REVIVE: tuple[int, int] = (640, 465)

    SKILL_TARGETS: dict[SkillTarget, tuple[int, int]] = {
        SkillTarget.SERVANT_1: (350, 440),
        SkillTarget.SERVANT_2: (640, 440),
        SkillTarget.SERVANT_3: (970, 440),
        SkillTarget.LEFT: (495, 440),
        SkillTarget.RIGHT: (805, 440),
        SkillTarget.CHOICE_2_A: (640, 440),
        SkillTarget.CHOICE_2_B: (875, 440),
        SkillTarget.CHOICE_3_A: (540, 440),
        SkillTarget.CHOICE_3_B: (790, 440),
        SkillTarget.CHOICE_3_C: (975, 440),
    }

    ORDER_CHANGE_STARTING: dict[int, tuple[int, int]] = {
        1: (140, 350),
        2: (340, 350),
        3: (540, 350),
    }
    ORDER_CHANGE_SUB: dict[int, tuple[int, int]] = {
        1: (740, 350),
        2: (940, 350),
        3: (1140, 350),
    }
    ORDER_CHANGE_CONFIRM: tuple[int, int] = (640, 630)

    ENEMY_TARGETS: dict[int, tuple[int, int]] = {
        1: (145, 45),
        2: (385, 45),
        3: (625, 45),
    }
    # 6-enemy wave layout on 1280x720 (front row 1-3, back row 4-6).
    ENEMY_TARGETS_6: dict[int, tuple[int, int]] = {
        1: (155, 118),
        2: (395, 118),
        3: (635, 118),
        4: (155, 48),
        5: (395, 48),
        6: (635, 48),
    }

    NP_CARDS: dict[int, tuple[int, int]] = {
        1: (410, 205),
        2: (640, 205),
        3: (870, 205),
    }
    FACE_CARDS: dict[int, tuple[int, int]] = {
        1: (130, 515),
        2: (385, 515),
        3: (640, 515),
        4: (895, 515),
        5: (1150, 515),
    }

    SKILL_CONFIRM_OK: tuple[int, int] = (852, 425)
    SKILL_CONFIRM_CANCEL: tuple[int, int] = (425, 425)
    BATTLE_MENU_BUTTON: tuple[int, int] = (1192, 205)
    BATTLE_MENU_SKILL_CONFIRM_TOGGLE: tuple[int, int] = (899, 383)
    BATTLE_MENU_CLOSE: tuple[int, int] = (1176, 114)
    SPEEDUP_DISMISS: tuple[int, int] = (1130, 470)

    SERVANT_OPEN_DETAILS: dict[int, tuple[int, int]] = {
        1: (162, 405),
        2: (480, 405),
        3: (797, 405),
    }
    SERVANT_DETAILS_INFO_TAB: tuple[int, int] = (310, 55)
    SERVANT_DETAILS_CLOSE: tuple[int, int] = (1130, 470)
    ATTACK_BACK_BUTTON: tuple[int, int] = (1200, 685)
    BATTLE_ATTACK_BUTTON: tuple[int, int] = (1135, 605)


@dataclass
class BattleSession:
    """Mutable per-run session shared between turn-skill and card-picking actions."""

    plan: BattlePlan
    card_parser: CommandCardParser
    state: BattleState = field(init=False)
    stage_detector: StageChangeDetector = field(default_factory=StageChangeDetector)
    servant_tracker: DynamicServantTracker = field(default_factory=DynamicServantTracker)
    current_turn: TurnContext | None = None
    pending_attack: AttackAction | None = None
    action_delay_sec: float = 0.35
    card_click_delay_sec: float | None = None
    pre_skill_delay_sec: float = 0.0
    idle_poll_interval_sec: float = 0.45
    idle_wait_timeout_sec: float = 18.0
    skill_confirmation: bool = False
    enable_details_capture: bool = False
    shuffle_master_skill: int = 3
    shuffled_this_run: bool = False
    jitter_px: int = 0
    jitter_sec: float = 0.0
    no_speedup_tap: bool = False
    auto_disable_skill_confirm: bool = False
    ocr_engine: OcrEngine | None = None
    _skill_confirm_checked: bool = False
    watchdog: StuckWatchdog | None = None
    on_watchdog_stuck: Callable[[StuckCheckResult], None] | None = None
    stop_event: threading.Event | None = None

    def __post_init__(self) -> None:
        self.state = BattleState(self.plan)
        self.state.skill_confirmation = self.skill_confirmation

    def reset_for_new_run(self) -> None:
        self.state.reset(reset_skill_confirmation=False)
        self.stage_detector.reset()
        self.servant_tracker.reset_for_new_run(clear_templates=False)
        self.current_turn = None
        self.pending_attack = None
        self.shuffled_this_run = False

    @classmethod
    def from_battle_dir(
        cls,
        plan: BattlePlan,
        battle_image_dir: Path | None = None,
        *,
        action_delay_sec: float = 0.35,
        card_click_delay_sec: float | None = None,
        pre_skill_delay_sec: float = 0.0,
        idle_poll_interval_sec: float = 0.45,
        idle_wait_timeout_sec: float = 18.0,
        skill_confirmation: bool = False,
        enable_details_capture: bool | None = None,
        shuffle_master_skill: int = 3,
        jitter_px: int = 0,
        jitter_sec: float = 0.0,
        no_speedup_tap: bool = False,
        auto_disable_skill_confirm: bool = False,
        ocr_engine: OcrEngine | None = None,
        watchdog: StuckWatchdog | None = None,
        on_watchdog_stuck: Callable[[StuckCheckResult], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> BattleSession:
        parser = CommandCardParser(
            weak_template=battle_image_dir / "weak.png" if battle_image_dir else None,
            resist_template=battle_image_dir / "resist.png" if battle_image_dir else None,
            stun_template=battle_image_dir / "stun.png" if battle_image_dir else None,
        )
        tracker = DynamicServantTracker.from_battle_dir(battle_image_dir)
        details_flag = (
            plan.needs_servant_tracking()
            if enable_details_capture is None
            else enable_details_capture
        )
        effective_ocr = (
            ocr_engine
            if ocr_engine is not None
            else (AppleVisionOcrEngine() if auto_disable_skill_confirm else None)
        )
        return cls(
            plan=plan,
            card_parser=parser,
            servant_tracker=tracker,
            action_delay_sec=action_delay_sec,
            card_click_delay_sec=card_click_delay_sec,
            pre_skill_delay_sec=pre_skill_delay_sec,
            idle_poll_interval_sec=idle_poll_interval_sec,
            idle_wait_timeout_sec=idle_wait_timeout_sec,
            skill_confirmation=skill_confirmation,
            enable_details_capture=details_flag,
            shuffle_master_skill=shuffle_master_skill,
            jitter_px=jitter_px,
            jitter_sec=jitter_sec,
            no_speedup_tap=no_speedup_tap,
            auto_disable_skill_confirm=auto_disable_skill_confirm,
            ocr_engine=effective_ocr,
            watchdog=watchdog,
            on_watchdog_stuck=on_watchdog_stuck,
            stop_event=stop_event,
        )


def detect_skill_confirm_dialog(boxes: tuple[OcrBox, ...]) -> tuple[int, int] | None:
    """Return Cancel button coords if OCR detects an active Skill Confirmation dialog."""
    full_text = " ".join(box.text for box in boxes)
    has_prompt = any(kw in full_text for kw in ("使用技能", "技能使用", "是否使用", "发动技能"))
    if not has_prompt:
        return None
    for box in boxes:
        cleaned = box.text.strip()
        if box.y < 340:
            continue
        if cleaned == "否" or any(kw in cleaned for kw in ("取消", "关闭")):
            return (box.x + box.w // 2, box.y + box.h // 2)
    return BattleCoords720p.SKILL_CONFIRM_CANCEL


def find_skill_confirm_setting_toggle(boxes: tuple[OcrBox, ...]) -> tuple[int, int] | None:
    """Locate the Battle Menu toggle for '技能使用确认' if it is currently ON ('开'/'ON').

    In CN FGO Battle Menu (`1280x720`), '技能使用确认' sits directly on the Battle Menu
    with a single circular toggle immediately to its right (left of '宝具动画匀速').
    Returns the toggle center ONLY when it is currently ON so clicking turns it OFF;
    returns None if already OFF ('关'/'OFF') or not visible.
    """
    label_box: OcrBox | None = None
    for box in boxes:
        if any(kw in box.text for kw in ("技能使用确认", "使用确认", "技能确认")):
            label_box = box
            break
    if label_box is None:
        return None
    label_cy = label_box.y + label_box.h // 2
    label_right = label_box.x + label_box.w
    # Only consider boxes immediately to the right of '技能使用确认' so we never click
    # the neighboring '宝具动画匀速' toggle further right.
    nearby = [
        box
        for box in boxes
        if box is not label_box
        and abs((box.y + box.h // 2) - label_cy) <= 36
        and label_right - 4 <= box.x <= label_right + 100
    ]
    if not nearby:
        return None
    toggle = min(nearby, key=lambda b: b.x)
    cleaned = toggle.text.strip().upper()
    if any(kw in cleaned for kw in ("关", "OFF", "关闭", "否")):
        return None
    if any(kw in cleaned for kw in ("开", "ON", "开启", "是")):
        return (toggle.x + toggle.w // 2, toggle.y + toggle.h // 2)
    return None


def _is_stopping(context: Context | None, stop_event: threading.Event | None) -> bool:
    if stop_event is not None and stop_event.is_set():
        return True
    if context is not None:
        tasker = getattr(context, "tasker", None)
        if tasker is not None and getattr(tasker, "stopping", False) is True:
            return True
    return False


def _sleep_interruptible(
    delay_sec: float,
    *,
    context: Context | None = None,
    stop_event: threading.Event | None = None,
) -> bool:
    """Sleep up to `delay_sec`; returns True immediately if a stop was requested."""
    if delay_sec <= 0:
        return _is_stopping(context, stop_event)
    if stop_event is not None:
        if stop_event.is_set():
            return True
        if stop_event.wait(delay_sec):
            return True
        return _is_stopping(context, stop_event)
    deadline = time.monotonic() + delay_sec
    while True:
        if _is_stopping(context, None):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.05, remaining))


def _click(
    context: Context,
    pos: tuple[int, int],
    delay_sec: float,
    *,
    jitter_px: int = 0,
    jitter_sec: float = 0.0,
    stop_event: threading.Event | None = None,
) -> bool:
    if _is_stopping(context, stop_event):
        return False
    x, y = pos
    if jitter_px > 0:
        x = max(0, min(1279, x + random.randint(-jitter_px, jitter_px)))
        y = max(0, min(719, y + random.randint(-jitter_px, jitter_px)))
    ok = bool(context.tasker.controller.post_click(x, y).wait().succeeded)
    if _is_stopping(context, stop_event):
        return False
    total_delay = delay_sec + (random.uniform(0.0, jitter_sec) if jitter_sec > 0 else 0.0)
    if ok and total_delay > 0:
        if _sleep_interruptible(total_delay, context=context, stop_event=stop_event):
            return False
    return ok


def _screencap_fresh(context: Context):
    ctrl = context.tasker.controller
    if not ctrl.post_screencap().wait().succeeded:
        return None
    return ctrl.cached_image


def _wait_battle_idle(
    context: Context,
    *,
    timeout_sec: float,
    poll_interval_sec: float,
    speedup_tap: bool = True,
    watchdog: StuckWatchdog | None = None,
    on_watchdog_stuck: Callable[[StuckCheckResult], None] | None = None,
    stop_event: threading.Event | None = None,
) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if _is_stopping(context, stop_event):
            return False
        img = _screencap_fresh(context)
        if _is_stopping(context, stop_event):
            return False
        if img is not None:
            if watchdog is not None:
                check = watchdog.check(img, now=time.monotonic(), label="battle_idle_wait")
                if check.is_stuck and on_watchdog_stuck is not None:
                    on_watchdog_stuck(check)
            reco = context.run_recognition("Battle_ClickAttack", img)
            if reco is not None and reco.hit:
                return True
        if _is_stopping(context, stop_event):
            return False
        if speedup_tap:
            context.tasker.controller.post_click(*BattleCoords720p.SPEEDUP_DISMISS).wait()
        if poll_interval_sec > 0:
            if _sleep_interruptible(poll_interval_sec, context=context, stop_event=stop_event):
                return False
    return False


class FgoM2BattleTurnAction(CustomAction):
    """Detects wave change, executes planned turn skills/order-change, then clicks Attack."""

    def __init__(self, session: BattleSession) -> None:
        super().__init__()
        self._session = session

    def _stopping(self, context: Context) -> bool:
        return _is_stopping(context, self._session.stop_event)

    def _tap(self, context: Context, pos: tuple[int, int], delay_sec: float | None = None) -> bool:
        return _click(
            context,
            pos,
            self._session.action_delay_sec if delay_sec is None else delay_sec,
            jitter_px=self._session.jitter_px,
            jitter_sec=self._session.jitter_sec,
            stop_event=self._session.stop_event,
        )

    def _wait_idle(self, context: Context, *, timeout_sec: float | None = None) -> bool:
        return _wait_battle_idle(
            context,
            timeout_sec=self._session.idle_wait_timeout_sec
            if timeout_sec is None
            else timeout_sec,
            poll_interval_sec=self._session.idle_poll_interval_sec,
            speedup_tap=not self._session.no_speedup_tap,
            watchdog=self._session.watchdog,
            on_watchdog_stuck=self._session.on_watchdog_stuck,
            stop_event=self._session.stop_event,
        )

    def _click_target(self, context: Context, target: SkillTarget) -> bool:
        if self._stopping(context):
            return False
        if target is SkillTarget.TRANSFORM:
            return not _sleep_interruptible(
                max(self._session.action_delay_sec, 1.0),
                context=context,
                stop_event=self._session.stop_event,
            )
        resolved = self._session.servant_tracker.state.resolve_skill_target(target)
        pos = BattleCoords720p.SKILL_TARGETS[resolved]
        return self._tap(context, pos)

    def _capture_details_face_cards(self, context: Context, slots: tuple[int, ...]) -> None:
        delay = self._session.action_delay_sec
        for slot in slots:
            if self._stopping(context):
                return
            if not self._tap(context, BattleCoords720p.SERVANT_OPEN_DETAILS[slot], delay):
                return
            if not self._tap(context, BattleCoords720p.SERVANT_DETAILS_INFO_TAB, max(delay, 0.45)):
                return
            details_img = _screencap_fresh(context)
            if self._stopping(context):
                return
            if (
                details_img is not None
                and details_img.shape[0] >= 240
                and details_img.shape[1] >= 360
            ):
                self._session.servant_tracker.register_face_card_from_details(slot, details_img)
            self._tap(context, BattleCoords720p.SERVANT_DETAILS_CLOSE, delay)

    def _observe_field(self, context: Context, img) -> None:
        if img is None or img.ndim != 3 or img.shape[0] < 700 or img.shape[1] < 1260:
            return
        obs = self._session.servant_tracker.observe_battle_idle(img)
        if self._session.enable_details_capture and obs.needs_face_capture:
            self._capture_details_face_cards(context, obs.needs_face_capture)

    def _maybe_disable_skill_confirmation(
        self,
        context: Context,
        skill_pos: tuple[int, int],
        *,
        reopen_pos: tuple[int, int] | None = None,
    ) -> bool:
        """If an unexpected Skill Confirmation dialog popped up, disable it in Battle Menu."""
        if (
            not self._session.auto_disable_skill_confirm
            or self._session._skill_confirm_checked
            or self._session.state.skill_confirmation
            or self._session.ocr_engine is None
        ):
            return False
        self._session._skill_confirm_checked = True
        frame = _screencap_fresh(context)
        if frame is None or not frame.size:
            return False
        cancel_pos = detect_skill_confirm_dialog(self._session.ocr_engine.recognize(frame))
        if cancel_pos is None:
            return False

        print(
            f"  [SkillConfirm] Detected unexpected Skill Confirmation dialog; "
            f"canceling at {cancel_pos} and disabling in Battle Menu",
            flush=True,
        )
        logger.info("Detected Skill Confirmation dialog; auto-disabling in Battle Menu")
        delay = max(self._session.action_delay_sec, 0.55)
        if not self._tap(context, cancel_pos, delay):
            return False
        if not self._tap(context, BattleCoords720p.BATTLE_MENU_BUTTON, max(delay, 0.7)):
            return False

        menu_frame = _screencap_fresh(context)
        if self._stopping(context):
            return False
        if menu_frame is not None and menu_frame.size:
            boxes = self._session.ocr_engine.recognize(menu_frame)
            toggle_pos = find_skill_confirm_setting_toggle(boxes)
            if toggle_pos is not None:
                print(
                    f"  [SkillConfirm] Toggling '技能使用确认' OFF at {toggle_pos}",
                    flush=True,
                )
                if not self._tap(context, toggle_pos, delay):
                    return False
            else:
                logger.info("Battle Menu '技能使用确认' toggle not ON or not found; skipping click")
        if not self._tap(context, BattleCoords720p.BATTLE_MENU_CLOSE, max(delay, 0.6)):
            return False

        if not self._wait_idle(context, timeout_sec=6.0) and self._stopping(context):
            return False
        if reopen_pos is not None:
            if not self._tap(context, reopen_pos):
                return False
        self._tap(context, skill_pos)
        return True

    def _execute_action(self, context: Context, action) -> AttackAction | None:
        self._action_failed = False
        if self._stopping(context):
            return None
        if isinstance(action, TargetEnemyAction):
            coords = (
                BattleCoords720p.ENEMY_TARGETS_6
                if (action.six_enemy_layout or action.enemy > 3)
                else BattleCoords720p.ENEMY_TARGETS
            )
            if not self._tap(context, coords[action.enemy]):
                self._action_failed = True
            return None

        if isinstance(action, ServantSkillAction):
            if self._session.pre_skill_delay_sec > 0:
                if _sleep_interruptible(
                    self._session.pre_skill_delay_sec,
                    context=context,
                    stop_event=self._session.stop_event,
                ):
                    return None
            pos = BattleCoords720p.SERVANT_SKILLS[(action.servant, action.skill)]
            if not self._tap(context, pos):
                self._action_failed = True
                return None
            if self._session.state.skill_confirmation:
                if not self._tap(context, BattleCoords720p.SKILL_CONFIRM_OK):
                    self._action_failed = True
                    return None
            else:
                self._maybe_disable_skill_confirmation(context, pos)
            if self._stopping(context):
                return None
            for target in action.targets:
                if not self._click_target(context, target):
                    self._action_failed = True
                    return None
            if not self._session.no_speedup_tap:
                if not self._tap(context, BattleCoords720p.SPEEDUP_DISMISS):
                    self._action_failed = True
                    return None
            if not self._wait_idle(context) and self._stopping(context):
                return None
            if SkillTarget.TRANSFORM in action.targets and not self._stopping(context):
                fresh = _screencap_fresh(context)
                if fresh is not None and fresh.shape[0] >= 700 and fresh.shape[1] >= 1260:
                    self._session.servant_tracker.record_transformation(action.servant, fresh)
            return None

        if isinstance(action, MasterSkillAction):
            if self._session.pre_skill_delay_sec > 0:
                if _sleep_interruptible(
                    self._session.pre_skill_delay_sec,
                    context=context,
                    stop_event=self._session.stop_event,
                ):
                    return None
            if not self._tap(context, BattleCoords720p.MASTER_SKILL_TOGGLE):
                self._action_failed = True
                return None
            m_pos = BattleCoords720p.MASTER_SKILLS[action.skill]
            if not self._tap(context, m_pos):
                self._action_failed = True
                return None
            if self._session.state.skill_confirmation:
                if not self._tap(context, BattleCoords720p.SKILL_CONFIRM_OK):
                    self._action_failed = True
                    return None
            else:
                self._maybe_disable_skill_confirmation(
                    context, m_pos, reopen_pos=BattleCoords720p.MASTER_SKILL_TOGGLE
                )
            if self._stopping(context):
                return None
            if action.target is not None:
                if not self._click_target(context, action.target):
                    self._action_failed = True
                    return None
            if not self._session.no_speedup_tap:
                if not self._tap(context, BattleCoords720p.SPEEDUP_DISMISS):
                    self._action_failed = True
                    return None
            self._wait_idle(context)
            return None

        if isinstance(action, OrderChangeAction):
            if not self._tap(context, BattleCoords720p.MASTER_SKILL_TOGGLE):
                self._action_failed = True
                return None
            if not self._tap(context, BattleCoords720p.MASTER_SKILLS[3]):
                self._action_failed = True
                return None
            if self._session.state.skill_confirmation:
                if not self._tap(context, BattleCoords720p.SKILL_CONFIRM_OK):
                    self._action_failed = True
                    return None
            if not self._tap(context, BattleCoords720p.ORDER_CHANGE_STARTING[action.starting]):
                self._action_failed = True
                return None
            if not self._tap(context, BattleCoords720p.ORDER_CHANGE_SUB[action.sub]):
                self._action_failed = True
                return None
            if not self._tap(context, BattleCoords720p.ORDER_CHANGE_CONFIRM):
                self._action_failed = True
                return None
            if not self._wait_idle(
                context, timeout_sec=max(self._session.idle_wait_timeout_sec, 20.0)
            ) and self._stopping(context):
                return None
            self._session.servant_tracker.state.apply_order_change(action.starting, action.sub)
            if not self._stopping(context):
                self._observe_field(context, _screencap_fresh(context))
            return None

        if isinstance(action, CommandSpellAction):
            if not self._tap(context, BattleCoords720p.COMMAND_SPELL_TOGGLE):
                self._action_failed = True
                return None
            spell_pos = {
                CommandSpellEffect.HEAL: BattleCoords720p.COMMAND_SPELL_HEAL,
                CommandSpellEffect.NP_CHARGE: BattleCoords720p.COMMAND_SPELL_NP_CHARGE,
                CommandSpellEffect.REVIVE: BattleCoords720p.COMMAND_SPELL_REVIVE,
            }[action.effect]
            if not self._tap(context, spell_pos):
                self._action_failed = True
                return None
            if action.target is not None:
                if not self._click_target(context, action.target):
                    self._action_failed = True
                    return None
            self._wait_idle(context)
            return None

        if isinstance(action, AttackAction):
            return action

        if isinstance(action, NoOpAction):
            return None

        logger.warning("Unhandled turn action: %r", action)
        return None

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if self._stopping(context):
            return CustomAction.RunResult(success=False)
        img = _screencap_fresh(context)
        if img is None or self._stopping(context):
            return CustomAction.RunResult(success=False)

        stage_res = self._session.stage_detector.check_and_update(img)
        turn_ctx = self._session.state.begin_turn(stage_changed=stage_res.changed)
        if turn_ctx.total_turn > 1:
            self._session.servant_tracker.state.advance_turn()
        self._observe_field(context, img)
        if self._stopping(context):
            return CustomAction.RunResult(success=False)
        logger.info(
            "Battle turn start | wave=%d turn=%d total=%d stage_changed=%s (sim=%.3f) actions=%d",
            turn_ctx.wave_index + 1,
            turn_ctx.turn_in_wave + 1,
            turn_ctx.total_turn,
            stage_res.changed,
            stage_res.similarity,
            len(turn_ctx.actions),
        )

        pending_attack: AttackAction | None = None
        for action in turn_ctx.actions:
            if self._stopping(context):
                return CustomAction.RunResult(success=False)
            atk = self._execute_action(context, action)
            if self._stopping(context) or self._action_failed:
                return CustomAction.RunResult(success=False)
            if atk is not None:
                pending_attack = atk if pending_attack is None else pending_attack.merge(atk)

        if self._stopping(context):
            return CustomAction.RunResult(success=False)

        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)

        # Peek command cards if this turn has hand-conditional skill blocks.
        if turn_ctx.conditional_blocks:
            if not self._tap(context, (cx, cy), max(self._session.action_delay_sec, 0.8)):
                return CustomAction.RunResult(success=False)
            if self._stopping(context):
                return CustomAction.RunResult(success=False)
            cards_img = _screencap_fresh(context)
            matched_actions = []
            if cards_img is not None:
                peek_cards = self._session.card_parser.parse(cards_img)
                if cards_img.ndim == 3 and cards_img.shape[0] >= 600 and cards_img.shape[1] >= 1260:
                    peek_cards = self._session.servant_tracker.assign_card_owners(
                        cards_img, peek_cards
                    )
                for block in turn_ctx.conditional_blocks:
                    if matches_hand_condition(peek_cards, block.condition):
                        matched_actions.extend(block.actions)
                        if block.stop_on_match:
                            break
            if not matched_actions:
                self._session.current_turn = turn_ctx
                self._session.pending_attack = pending_attack
                return CustomAction.RunResult(success=True)
            # Return to battle idle, run matched conditional skills, then re-open Attack.
            if not self._tap(context, BattleCoords720p.ATTACK_BACK_BUTTON):
                return CustomAction.RunResult(success=False)
            if not self._wait_idle(context) and self._stopping(context):
                return CustomAction.RunResult(success=False)
            for action in matched_actions:
                if self._stopping(context):
                    return CustomAction.RunResult(success=False)
                atk = self._execute_action(context, action)
                if self._stopping(context) or self._action_failed:
                    return CustomAction.RunResult(success=False)
                if atk is not None:
                    pending_attack = atk if pending_attack is None else pending_attack.merge(atk)

        if self._stopping(context):
            return CustomAction.RunResult(success=False)
        self._session.current_turn = turn_ctx
        self._session.pending_attack = pending_attack
        ok = self._tap(context, (cx, cy), 0.0)
        return CustomAction.RunResult(success=ok)


class FgoM2PickCardsAction(CustomAction):
    """Parses 5 command cards, applies `plan_command_cards`, clicks NPs/cards + safe backup."""

    def __init__(self, session: BattleSession, on_turn_complete=None) -> None:
        super().__init__()
        self._session = session
        self._on_turn_complete = on_turn_complete

    def _resolve_card_options(self) -> AdvancedCardOptions | None:
        base = (
            self._session.current_turn.card_options
            if self._session.current_turn is not None
            else self._session.plan.default_card_options
        )
        if base is None:
            return None
        tracked_np_types = self._session.servant_tracker.state.effective_np_card_types()
        if not tracked_np_types:
            return base
        merged_np_types = {**tracked_np_types, **base.np_card_types}
        return base.model_copy(update={"np_card_types": merged_np_types})

    def _stopping(self, context: Context) -> bool:
        return _is_stopping(context, self._session.stop_event)

    def _perform_shuffle(self, context: Context):
        delay = self._session.action_delay_sec
        se = self._session.stop_event
        logger.info("Triggering Master card shuffle (skill %d)", self._session.shuffle_master_skill)
        if not _click(context, BattleCoords720p.ATTACK_BACK_BUTTON, delay, stop_event=se):
            return None
        _wait_battle_idle(
            context,
            timeout_sec=self._session.idle_wait_timeout_sec,
            poll_interval_sec=self._session.idle_poll_interval_sec,
            speedup_tap=False,
            stop_event=se,
        )
        if self._stopping(context):
            return None
        if not _click(context, BattleCoords720p.MASTER_SKILL_TOGGLE, delay, stop_event=se):
            return None
        if not _click(
            context,
            BattleCoords720p.MASTER_SKILLS[self._session.shuffle_master_skill],
            delay,
            stop_event=se,
        ):
            return None
        if self._session.state.skill_confirmation:
            if not _click(context, BattleCoords720p.SKILL_CONFIRM_OK, delay, stop_event=se):
                return None
        if not _click(context, BattleCoords720p.SPEEDUP_DISMISS, delay, stop_event=se):
            return None
        _wait_battle_idle(
            context,
            timeout_sec=self._session.idle_wait_timeout_sec,
            poll_interval_sec=self._session.idle_poll_interval_sec,
            stop_event=se,
        )
        if self._stopping(context):
            return None
        if not _click(
            context, BattleCoords720p.BATTLE_ATTACK_BUTTON, max(delay, 1.0), stop_event=se
        ):
            return None
        return _screencap_fresh(context)

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if self._stopping(context):
            return CustomAction.RunResult(success=False)
        img = _screencap_fresh(context)
        if img is None or self._stopping(context):
            return CustomAction.RunResult(success=False)

        cards = self._session.card_parser.parse(img)
        if img.ndim == 3 and img.shape[0] >= 600 and img.shape[1] >= 1260:
            cards = self._session.servant_tracker.assign_card_owners(img, cards)

        options = self._resolve_card_options()
        if (
            options is not None
            and not self._session.shuffled_this_run
            and should_shuffle_cards(cards, options.shuffle_mode, self._session.pending_attack)
        ):
            self._session.shuffled_this_run = True
            new_img = self._perform_shuffle(context)
            if self._stopping(context):
                return CustomAction.RunResult(success=False)
            if new_img is not None:
                cards = self._session.card_parser.parse(new_img)
                if new_img.ndim == 3 and new_img.shape[0] >= 600 and new_img.shape[1] >= 1260:
                    cards = self._session.servant_tracker.assign_card_owners(new_img, cards)

        priority = (
            self._session.current_turn.card_priority
            if self._session.current_turn is not None
            else CardPriorityRule()
        )
        strategies = (
            self._session.current_turn.card_strategies
            if self._session.current_turn is not None
            else ()
        )
        selection = (
            select_by_card_strategies(cards, strategies, priority) if strategies else None
        )
        if selection is None:
            selection = plan_command_cards(
                cards, priority, self._session.pending_attack, options=options
            )
        logger.info(
            "Card selection | picks=%s backup=%s",
            [(p.kind, p.slot) for p in selection.picks],
            selection.backup_cards,
        )

        card_delay = (
            self._session.card_click_delay_sec
            if self._session.card_click_delay_sec is not None
            else self._session.action_delay_sec
        )
        for pick in selection.picks:
            if self._stopping(context):
                return CustomAction.RunResult(success=False)
            if pick.kind == "np":
                pos = BattleCoords720p.NP_CARDS[pick.slot]
            else:
                pos = BattleCoords720p.FACE_CARDS[pick.slot]
            if not _click(
                context,
                pos,
                card_delay,
                jitter_px=self._session.jitter_px,
                jitter_sec=self._session.jitter_sec,
                stop_event=self._session.stop_event,
            ):
                return CustomAction.RunResult(success=False)

        # Safety guard: if an NP failed to fire (<100% gauge) OR a brief frame stutter
        # dropped one of the 3 card clicks, the card screen remains open; verify and tap
        # remaining ranked backup cards until the card screen exits.
        if selection.backup_cards:
            if card_delay > 0:
                if _sleep_interruptible(
                    card_delay, context=context, stop_event=self._session.stop_event
                ):
                    return CustomAction.RunResult(success=False)
            for backup_slot in selection.backup_cards:
                if self._stopping(context):
                    return CustomAction.RunResult(success=False)
                check_img = _screencap_fresh(context)
                if check_img is None or self._stopping(context):
                    break
                still_cards = context.run_recognition("Battle_SelectTempCards", check_img)
                if still_cards is None or not still_cards.hit:
                    break
                logger.warning(
                    "Card screen still open after 3 picks (NP unready or stutter); "
                    "clicking backup card slot %d",
                    backup_slot,
                )
                if not _click(
                    context,
                    BattleCoords720p.FACE_CARDS[backup_slot],
                    card_delay,
                    jitter_px=self._session.jitter_px,
                    jitter_sec=self._session.jitter_sec,
                    stop_event=self._session.stop_event,
                ):
                    return CustomAction.RunResult(success=False)

        if self._stopping(context):
            return CustomAction.RunResult(success=False)
        self._session.pending_attack = None
        if self._on_turn_complete is not None:
            self._on_turn_complete()
        return CustomAction.RunResult(success=True)
