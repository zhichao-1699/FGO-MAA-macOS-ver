"""MaaFramework CustomAction bridge executing 3T BattlePlans on 1280x720 FGO screens."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from maa.context import Context
from maa.custom_action import CustomAction

from fgo_maa.domain.battle_state import BattleState, TurnContext
from fgo_maa.domain.card_planner import plan_command_cards
from fgo_maa.domain.plan import (
    AttackAction,
    BattlePlan,
    CardPriorityRule,
    CommandSpellAction,
    MasterSkillAction,
    NoOpAction,
    OrderChangeAction,
    ServantSkillAction,
    SkillTarget,
    TargetEnemyAction,
)
from fgo_maa.vision.card_parser import CommandCardParser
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
    COMMAND_SPELL_NP_CHARGE: tuple[int, int] = (640, 350)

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

    SKILL_CONFIRM_OK: tuple[int, int] = (840, 425)
    SPEEDUP_DISMISS: tuple[int, int] = (1130, 470)


@dataclass
class BattleSession:
    """Mutable per-run session shared between turn-skill and card-picking actions."""

    plan: BattlePlan
    card_parser: CommandCardParser
    state: BattleState = field(init=False)
    stage_detector: StageChangeDetector = field(default_factory=StageChangeDetector)
    current_turn: TurnContext | None = None
    pending_attack: AttackAction | None = None
    action_delay_sec: float = 0.35
    idle_poll_interval_sec: float = 0.45
    idle_wait_timeout_sec: float = 18.0
    skill_confirmation: bool = False

    def __post_init__(self) -> None:
        self.state = BattleState(self.plan)
        self.state.skill_confirmation = self.skill_confirmation

    def reset_for_new_run(self) -> None:
        self.state.reset(reset_skill_confirmation=False)
        self.stage_detector.reset()
        self.current_turn = None
        self.pending_attack = None

    @classmethod
    def from_battle_dir(
        cls,
        plan: BattlePlan,
        battle_image_dir: Path | None = None,
        *,
        action_delay_sec: float = 0.35,
        idle_poll_interval_sec: float = 0.45,
        idle_wait_timeout_sec: float = 18.0,
        skill_confirmation: bool = False,
    ) -> BattleSession:
        parser = CommandCardParser(
            weak_template=battle_image_dir / "weak.png" if battle_image_dir else None,
            resist_template=battle_image_dir / "resist.png" if battle_image_dir else None,
            stun_template=battle_image_dir / "stun.png" if battle_image_dir else None,
        )
        return cls(
            plan=plan,
            card_parser=parser,
            action_delay_sec=action_delay_sec,
            idle_poll_interval_sec=idle_poll_interval_sec,
            idle_wait_timeout_sec=idle_wait_timeout_sec,
            skill_confirmation=skill_confirmation,
        )


def _click(context: Context, pos: tuple[int, int], delay_sec: float) -> bool:
    ok = bool(context.tasker.controller.post_click(pos[0], pos[1]).wait().succeeded)
    if ok and delay_sec > 0:
        time.sleep(delay_sec)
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
) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        img = _screencap_fresh(context)
        if img is not None:
            reco = context.run_recognition("Battle_ClickAttack", img)
            if reco is not None and reco.hit:
                return True
        if speedup_tap:
            context.tasker.controller.post_click(*BattleCoords720p.SPEEDUP_DISMISS).wait()
        if poll_interval_sec > 0:
            time.sleep(poll_interval_sec)
    return False


class FgoM2BattleTurnAction(CustomAction):
    """Detects wave change, executes planned turn skills/order-change, then clicks Attack."""

    def __init__(self, session: BattleSession) -> None:
        super().__init__()
        self._session = session

    def _click_target(self, context: Context, target: SkillTarget) -> bool:
        if target is SkillTarget.TRANSFORM:
            time.sleep(max(self._session.action_delay_sec, 1.0))
            return True
        pos = BattleCoords720p.SKILL_TARGETS[target]
        return _click(context, pos, self._session.action_delay_sec)

    def _execute_action(self, context: Context, action) -> AttackAction | None:
        delay = self._session.action_delay_sec
        if isinstance(action, TargetEnemyAction):
            _click(context, BattleCoords720p.ENEMY_TARGETS[action.enemy], delay)
            return None

        if isinstance(action, ServantSkillAction):
            pos = BattleCoords720p.SERVANT_SKILLS[(action.servant, action.skill)]
            _click(context, pos, delay)
            if self._session.state.skill_confirmation:
                _click(context, BattleCoords720p.SKILL_CONFIRM_OK, delay)
            for target in action.targets:
                self._click_target(context, target)
            _click(context, BattleCoords720p.SPEEDUP_DISMISS, delay)
            _wait_battle_idle(
                context,
                timeout_sec=self._session.idle_wait_timeout_sec,
                poll_interval_sec=self._session.idle_poll_interval_sec,
            )
            return None

        if isinstance(action, MasterSkillAction):
            _click(context, BattleCoords720p.MASTER_SKILL_TOGGLE, delay)
            _click(context, BattleCoords720p.MASTER_SKILLS[action.skill], delay)
            if self._session.state.skill_confirmation:
                _click(context, BattleCoords720p.SKILL_CONFIRM_OK, delay)
            if action.target is not None:
                self._click_target(context, action.target)
            _click(context, BattleCoords720p.SPEEDUP_DISMISS, delay)
            _wait_battle_idle(
                context,
                timeout_sec=self._session.idle_wait_timeout_sec,
                poll_interval_sec=self._session.idle_poll_interval_sec,
            )
            return None

        if isinstance(action, OrderChangeAction):
            _click(context, BattleCoords720p.MASTER_SKILL_TOGGLE, delay)
            _click(context, BattleCoords720p.MASTER_SKILLS[3], delay)
            if self._session.state.skill_confirmation:
                _click(context, BattleCoords720p.SKILL_CONFIRM_OK, delay)
            _click(context, BattleCoords720p.ORDER_CHANGE_STARTING[action.starting], delay)
            _click(context, BattleCoords720p.ORDER_CHANGE_SUB[action.sub], delay)
            _click(context, BattleCoords720p.ORDER_CHANGE_CONFIRM, delay)
            _wait_battle_idle(
                context,
                timeout_sec=max(self._session.idle_wait_timeout_sec, 20.0),
                poll_interval_sec=self._session.idle_poll_interval_sec,
            )
            return None

        if isinstance(action, CommandSpellAction):
            _click(context, BattleCoords720p.COMMAND_SPELL_TOGGLE, delay)
            _click(context, BattleCoords720p.COMMAND_SPELL_NP_CHARGE, delay)
            if action.target is not None:
                self._click_target(context, action.target)
            _wait_battle_idle(
                context,
                timeout_sec=self._session.idle_wait_timeout_sec,
                poll_interval_sec=self._session.idle_poll_interval_sec,
            )
            return None

        if isinstance(action, AttackAction):
            return action

        if isinstance(action, NoOpAction):
            return None

        logger.warning("Unhandled turn action: %r", action)
        return None

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        img = _screencap_fresh(context)
        if img is None:
            return CustomAction.RunResult(success=False)

        stage_res = self._session.stage_detector.check_and_update(img)
        turn_ctx = self._session.state.begin_turn(stage_changed=stage_res.changed)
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
            atk = self._execute_action(context, action)
            if atk is not None:
                pending_attack = atk if pending_attack is None else pending_attack.merge(atk)

        self._session.current_turn = turn_ctx
        self._session.pending_attack = pending_attack

        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)
        ok = _click(context, (cx, cy), 0.0)
        return CustomAction.RunResult(success=ok)


class FgoM2PickCardsAction(CustomAction):
    """Parses 5 command cards, applies `plan_command_cards`, clicks NPs/cards + safe backup."""

    def __init__(self, session: BattleSession, on_turn_complete=None) -> None:
        super().__init__()
        self._session = session
        self._on_turn_complete = on_turn_complete

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        img = _screencap_fresh(context)
        if img is None:
            return CustomAction.RunResult(success=False)

        cards = self._session.card_parser.parse(img)
        priority = (
            self._session.current_turn.card_priority
            if self._session.current_turn is not None
            else CardPriorityRule()
        )
        selection = plan_command_cards(cards, priority, self._session.pending_attack)
        logger.info(
            "Card selection | picks=%s backup=%s",
            [(p.kind, p.slot) for p in selection.picks],
            selection.backup_cards,
        )

        has_np = False
        for pick in selection.picks:
            if pick.kind == "np":
                has_np = True
                pos = BattleCoords720p.NP_CARDS[pick.slot]
            else:
                pos = BattleCoords720p.FACE_CARDS[pick.slot]
            if not _click(context, pos, self._session.action_delay_sec):
                return CustomAction.RunResult(success=False)

        # Safety guard: if an NP failed to fire (e.g. <100% gauge), card screen stays open;
        # click remaining ranked backup cards until card screen exits.
        if has_np and selection.backup_cards:
            if self._session.action_delay_sec > 0:
                time.sleep(self._session.action_delay_sec)
            for backup_slot in selection.backup_cards:
                check_img = _screencap_fresh(context)
                if check_img is None:
                    break
                still_cards = context.run_recognition("Battle_SelectTempCards", check_img)
                if still_cards is None or not still_cards.hit:
                    break
                logger.warning("NP may not have fired; clicking backup card slot %d", backup_slot)
                _click(
                    context,
                    BattleCoords720p.FACE_CARDS[backup_slot],
                    self._session.action_delay_sec,
                )

        self._session.pending_attack = None
        if self._on_turn_complete is not None:
            self._on_turn_complete()
        return CustomAction.RunResult(success=True)
