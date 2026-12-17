"""MaaFramework runner, resource stacking, fixture capture/crop helpers, and M1 actions."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from maa.context import Context
from maa.controller import Controller
from maa.custom_action import CustomAction
from maa.define import MaaMacOSInputMethodEnum
from maa.resource import Resource
from maa.tasker import Tasker

from fgo_maa.agent.battle_actions import (
    BattleSession,
    FgoM2BattleTurnAction,
    FgoM2PickCardsAction,
)
from fgo_maa.agent.refill_actions import FgoM45RefillAction, RefillSession
from fgo_maa.agent.support_actions import FgoM3SupportSelectAction, SupportSession
from fgo_maa.controllers import (
    ControllerMode,
    DiscoveredTarget,
    FrameReport,
    analyze_frame,
    create_controller,
    discover_playcover_windows,
    select_fgo_window,
)
from fgo_maa.domain.plan import BattlePlan
from fgo_maa.domain.refill_policy import RefillPolicy
from fgo_maa.domain.support_policy import SupportClass, SupportPolicy, SupportSelectionMode
from fgo_maa.engine.telemetry import TelemetryStore
from fgo_maa.hooks import (
    BondGuardConfig,
    BondGuardHook,
    DropStopConfig,
    DropStopHook,
    HookBus,
    HookEvent,
    HookEventType,
    LifecycleHook,
    StuckCheckResult,
    StuckWatchdog,
    StuckWatchdogConfig,
    TeapotHook,
    TelemetryHook,
)

logger = logging.getLogger(__name__)

# Standard 1280x720 coordinates of the 5 command cards on FGO's Attack screen.
CARD_SLOTS_720P: tuple[tuple[int, int], ...] = (
    (130, 515),
    (385, 515),
    (640, 515),
    (895, 515),
    (1150, 515),
)


@dataclass
class RunStats:
    """Mutable runtime counters for an outer-loop session."""

    completed_runs: int = 0
    turns_played: int = 0
    stop_reason: str = ""


@dataclass(frozen=True)
class RunnerConfig:
    """Configuration for constructing an `FgoRunner`."""

    resource_dirs: tuple[Path, ...]
    log_dir: Path = Path("debug/maa_logs")
    save_draw: bool = True
    save_on_error: bool = True
    debug_mode: bool = False
    max_runs: int = 1
    allow_refill: bool = False
    plan: BattlePlan | None = None
    support_policy: SupportPolicy | None = None
    support_templates_dir: Path | None = None
    refill_policy: RefillPolicy | None = None
    bond_guard: BondGuardConfig | None = None
    drop_stop: DropStopConfig | None = None
    drop_templates: dict[str, Path] = field(default_factory=dict)
    watchdog: StuckWatchdogConfig | None = None
    skill_confirmation: bool = False
    battle_action_delay_sec: float = 0.35
    jitter_px: int = 0
    jitter_sec: float = 0.0
    no_speedup_tap: bool = False
    enable_telemetry: bool = False
    telemetry_db: Path = Path("debug/telemetry.db")
    teapot: bool = False
    max_teapots: int = 0
    extra_hooks: tuple[LifecycleHook, ...] = ()
    extra_override: dict[str, Any] = field(default_factory=dict)


def default_resource_dirs(project_root: Path, server: str = "cn") -> tuple[Path, ...]:
    """Return stacked MaaFramework resource directories (`base` then `server/<server>`)."""
    candidates = [
        project_root / "assets" / "resource" / "base",
        project_root / "assets" / "resource" / "server" / server.lower(),
    ]
    existing = tuple(p for p in candidates if p.exists())
    if not existing:
        raise FileNotFoundError(
            f"No resource directories found under {project_root / 'assets' / 'resource'}"
        )
    return existing


def load_resource_stack(resource_dirs: tuple[Path, ...]) -> Resource:
    """Load multiple MaaFramework resource bundles in overlay order."""
    if not resource_dirs:
        raise ValueError("resource_dirs must not be empty")
    resource = Resource()
    resource.use_cpu()
    for bundle_dir in resource_dirs:
        if not bundle_dir.exists():
            raise FileNotFoundError(f"Resource bundle directory does not exist: {bundle_dir}")
        job = resource.post_bundle(bundle_dir).wait()
        if not job.succeeded:
            raise RuntimeError(f"Failed to load MaaFramework resource bundle: {bundle_dir}")
    return resource


def connect_live_controller(
    *,
    mode: ControllerMode = ControllerMode.HYBRID,
    playtools_address: str | None = None,
    window_id: int | None = None,
    uuid: str = "",
    window_keyword: str | None = None,
    include_contact_byte: bool = True,
) -> tuple[Controller, DiscoveredTarget | None]:
    """Discover the running PlayCover FGO window (if needed) and connect a controller."""
    picked: DiscoveredTarget | None = None
    if mode in (ControllerMode.HYBRID, ControllerMode.MACOS) and (
        window_id is None or (mode is ControllerMode.HYBRID and not playtools_address)
    ):
        targets = discover_playcover_windows()
        picked = select_fgo_window(targets, keyword=window_keyword)
        if picked is not None:
            window_id = window_id if window_id is not None else picked.window_id
            playtools_address = playtools_address or picked.playtools_address
            uuid = uuid or picked.bundle_id

    controller = create_controller(
        mode,
        playtools_address=playtools_address,
        window_id=window_id,
        uuid=uuid,
        macos_input_method=MaaMacOSInputMethodEnum.PostToPid,
        include_contact_byte=include_contact_byte,
    )
    job = controller.post_connection().wait()
    if not job.succeeded:
        raise RuntimeError(
            f"Failed to connect {mode.value} controller "
            f"(window_id={window_id}, address={playtools_address})"
        )
    return controller, picked


def capture_frame(controller: Controller) -> tuple[np.ndarray, FrameReport]:
    """Capture a single BGR frame from a connected controller and run diagnostics."""
    job = controller.post_screencap().wait()
    if not job.succeeded:
        raise RuntimeError("Controller screencap failed")
    image = controller.cached_image
    if image is None or image.size == 0:
        raise RuntimeError("Controller returned empty image")
    return image, analyze_frame(image)


def crop_template_image(
    src_path: Path,
    x: int,
    y: int,
    width: int,
    height: int,
    dst_path: Path,
) -> tuple[int, int]:
    """Crop a lossless PNG template `(x, y, width, height)` from a captured fixture."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Crop width/height must be positive, got {width}x{height}")
    image = cv2.imread(str(src_path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(f"Failed to read source image: {src_path}")

    img_h, img_w = image.shape[:2]
    if x < 0 or y < 0 or x + width > img_w or y + height > img_h:
        raise ValueError(
            f"Crop box ({x}, {y}, {width}, {height}) out of bounds for image {img_w}x{img_h}"
        )

    cropped = image[y : y + height, x : x + width]
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(dst_path), cropped):
        raise RuntimeError(f"Failed to write cropped template: {dst_path}")
    return width, height


class _M1TempPickCardsAction(CustomAction):
    """Temporary M1 battle action: clicks 3 normal command cards to advance easy quests."""

    def __init__(self, stats: RunStats) -> None:
        super().__init__()
        self._stats = stats

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        ctrl = context.tasker.controller
        for x, y in CARD_SLOTS_720P[:3]:
            job = ctrl.post_click(x, y).wait()
            if not job.succeeded:
                return CustomAction.RunResult(success=False)
            time.sleep(0.28)
        self._stats.turns_played += 1
        return CustomAction.RunResult(success=True)


class _M4PartyStartAction(CustomAction):
    """Ensure Starlight Teapot toggle state before tapping Start Quest on Party screen."""

    def __init__(
        self,
        teapot_hook: TeapotHook,
        hook_bus: HookBus,
        session_id_getter,
        run_index_getter,
    ) -> None:
        super().__init__()
        self._teapot = teapot_hook
        self._hook_bus = hook_bus
        self._session_id_getter = session_id_getter
        self._run_index_getter = run_index_getter

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        ctrl = context.tasker.controller
        teapot_armed = False
        if ctrl.post_screencap().wait().succeeded and ctrl.cached_image is not None:

            def _click(x: int, y: int) -> bool:
                ok = bool(ctrl.post_click(x, y).wait().succeeded)
                if ok:
                    time.sleep(0.35)
                return ok

            teapot_armed = self._teapot.ensure_teapot_state(ctrl.cached_image, click_fn=_click)

        self._hook_bus.emit(
            HookEvent(
                event_type=HookEventType.PARTY_ENTERED,
                session_id=self._session_id_getter(),
                run_index=self._run_index_getter(),
                payload={"teapot_used": teapot_armed},
            )
        )
        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)
        ok = ctrl.post_click(cx, cy).wait().succeeded
        return CustomAction.RunResult(success=bool(ok))


class _M45ResultBondAction(CustomAction):
    """Inspect bond screen for max bond slots before advancing."""

    def __init__(self, bond_guard: BondGuardHook) -> None:
        super().__init__()
        self._bond_guard = bond_guard

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        ctrl = context.tasker.controller
        if ctrl.post_screencap().wait().succeeded and ctrl.cached_image is not None:
            triggered = self._bond_guard.inspect_bond_frame(ctrl.cached_image)
            if triggered:
                logger.warning("BondGuard triggered stop: %s", self._bond_guard.stop_reason)
        ok = ctrl.post_click(640, 620).wait().succeeded
        return CustomAction.RunResult(success=bool(ok))


class _M45ResultDropsAction(CustomAction):
    """Inspect drops screen for target items, emit DROPS_OBSERVED, and advance."""

    def __init__(
        self,
        drop_stop: DropStopHook,
        hook_bus: HookBus,
        session_id_getter,
        run_index_getter,
    ) -> None:
        super().__init__()
        self._drop_stop = drop_stop
        self._hook_bus = hook_bus
        self._session_id_getter = session_id_getter
        self._run_index_getter = run_index_getter

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        ctrl = context.tasker.controller
        if ctrl.post_screencap().wait().succeeded and ctrl.cached_image is not None:
            drops = self._drop_stop.inspect_drops_frame(ctrl.cached_image, record=False)
            if drops:
                self._hook_bus.emit(
                    HookEvent(
                        event_type=HookEventType.DROPS_OBSERVED,
                        session_id=self._session_id_getter(),
                        run_index=self._run_index_getter(),
                        payload={"drops": drops},
                    )
                )
        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)
        ok = ctrl.post_click(cx, cy).wait().succeeded
        return CustomAction.RunResult(success=bool(ok))


class _M1RepeatQuotaAction(CustomAction):
    """Tracks completed runs on Repeat screen; clicks Repeat if under quota, else stops."""

    def __init__(
        self,
        stats: RunStats,
        max_runs: int,
        on_new_run=None,
        on_run_completed=None,
        stop_guard_checker=None,
    ) -> None:
        super().__init__()
        self._stats = stats
        self._max_runs = max_runs
        self._on_new_run = on_new_run
        self._on_run_completed = on_run_completed
        self._stop_guard_checker = stop_guard_checker

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        self._stats.completed_runs += 1
        guard_reason = self._stop_guard_checker() if self._stop_guard_checker else ""
        quota_reached = self._max_runs > 0 and self._stats.completed_runs >= self._max_runs
        will_continue = not guard_reason and not quota_reached
        if self._on_run_completed is not None:
            self._on_run_completed(self._stats.completed_runs, will_continue)
        if not will_continue:
            self._stats.stop_reason = (
                guard_reason
                or f"Reached max_runs ({self._stats.completed_runs}/{self._max_runs})"
            )
            context.override_next(argv.node_name, ["OuterLoop_Stop"])
            return CustomAction.RunResult(success=True)

        if self._on_new_run is not None:
            self._on_new_run()

        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)
        ok = context.tasker.controller.post_click(cx, cy).wait().succeeded
        return CustomAction.RunResult(success=bool(ok))


def _find_image_subdir(resource_dirs: tuple[Path, ...], subdir: str) -> Path | None:
    for bundle_dir in reversed(resource_dirs):
        candidate = bundle_dir / "image" / subdir
        if candidate.exists():
            return candidate
    return None


def _needs_smart_support(policy: SupportPolicy | None) -> bool:
    if policy is None:
        return False
    return (
        policy.mode is not SupportSelectionMode.FIRST
        or policy.support_class is not SupportClass.NONE
    )


class FgoRunner:
    """High-level orchestrator binding MaaFramework Resource, Controller, and Tasker."""

    def __init__(self, config: RunnerConfig, controller: Controller | None = None) -> None:
        self.config = config
        self.stats = RunStats()
        self.battle_session: BattleSession | None = None
        self.support_session: SupportSession | None = None
        self.refill_session: RefillSession | None = None
        self.hook_bus = HookBus()
        self.telemetry_store: TelemetryStore | None = None
        self.telemetry_hook: TelemetryHook | None = None
        self.teapot_hook: TeapotHook | None = None
        self.bond_guard_hook: BondGuardHook | None = None
        self.drop_stop_hook: DropStopHook | None = None
        self.watchdog: StuckWatchdog | None = None
        self._active_session_id = ""
        self._current_run_index = 1
        self._run_turns_before = 0

        config.log_dir.mkdir(parents=True, exist_ok=True)
        Tasker.set_log_dir(config.log_dir)
        Tasker.set_save_draw(config.save_draw)
        Tasker.set_save_on_error(config.save_on_error)
        Tasker.set_debug_mode(config.debug_mode)

        self._setup_hooks()
        self.resource = load_resource_stack(config.resource_dirs)
        self._register_builtin_customs()

        self.tasker = Tasker()
        if not self.tasker.bind(self.resource, controller):
            raise RuntimeError("Failed to bind Resource/Controller to MaaFramework Tasker")

    def _setup_hooks(self) -> None:
        if self.config.enable_telemetry:
            self.telemetry_store = TelemetryStore(self.config.telemetry_db)
            self.telemetry_hook = TelemetryHook(self.telemetry_store)
            self.hook_bus.register(self.telemetry_hook)

        plan_teapot = bool(
            self.config.plan is not None and self.config.plan.extensions.get("teapot", False)
        )
        if self.config.teapot or plan_teapot:
            self.teapot_hook = TeapotHook.from_outer_dir(
                _find_image_subdir(self.config.resource_dirs, "outer"),
                enabled=True,
                max_teapots=self.config.max_teapots,
            )
            self.hook_bus.register(self.teapot_hook)

        if self.config.bond_guard is not None and self.config.bond_guard.enabled:
            self.bond_guard_hook = BondGuardHook.from_outer_dir(
                _find_image_subdir(self.config.resource_dirs, "outer"),
                self.config.bond_guard,
            )
            self.hook_bus.register(self.bond_guard_hook)

        if self.config.drop_stop is not None and self.config.drop_stop.enabled:
            loaded_drops: dict[str, np.ndarray] = {}
            for name, path in self.config.drop_templates.items():
                if path.is_file():
                    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
                    if img is not None:
                        loaded_drops[name] = img
            self.drop_stop_hook = DropStopHook(self.config.drop_stop, templates=loaded_drops)
            self.hook_bus.register(self.drop_stop_hook)

        if self.config.watchdog is not None and self.config.watchdog.enabled:
            self.watchdog = StuckWatchdog(self.config.watchdog)

        for hook in self.config.extra_hooks:
            self.hook_bus.register(hook, replace=True)

    def _check_stop_guards(self) -> str:
        if self.bond_guard_hook is not None and self.bond_guard_hook.stop_requested:
            return self.bond_guard_hook.stop_reason
        if self.drop_stop_hook is not None and self.drop_stop_hook.stop_requested:
            return self.drop_stop_hook.stop_reason
        return ""

    def _handle_watchdog_stuck(self, check: StuckCheckResult) -> None:
        logger.warning(
            "Stuck watchdog triggered (%.1fs stagnant), evidence saved to %s",
            check.stagnant_seconds,
            check.saved_path,
        )
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.ERROR_OCCURRED,
                session_id=self._active_session_id,
                run_index=self._current_run_index,
                payload={
                    "message": (
                        f"Screen stagnant for {check.stagnant_seconds:.1f}s "
                        f"(saved={check.saved_path})"
                    )
                },
            )
        )

    def _increment_turn(self) -> None:
        self.stats.turns_played += 1
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.TURN_COMPLETED,
                session_id=self._active_session_id,
                run_index=self._current_run_index,
                turn_index=self.stats.turns_played - self._run_turns_before,
            )
        )

    def _handle_run_completed(self, run_index: int, will_continue: bool) -> None:
        run_turns = self.stats.turns_played - self._run_turns_before
        self._run_turns_before = self.stats.turns_played
        teapot_used = self.teapot_hook.current_run_armed if self.teapot_hook is not None else False
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.RUN_COMPLETED,
                session_id=self._active_session_id,
                run_index=run_index,
                payload={"turns": run_turns, "teapot_used": teapot_used},
            )
        )
        if will_continue:
            self._current_run_index = run_index + 1
            self.hook_bus.emit(
                HookEvent(
                    event_type=HookEventType.RUN_START,
                    session_id=self._active_session_id,
                    run_index=self._current_run_index,
                )
            )

    def _set_stop_reason(self, reason: str) -> None:
        self.stats.stop_reason = reason

    def close(self) -> None:
        if self.telemetry_store is not None:
            self.telemetry_store.close()
            self.telemetry_store = None

    def _register_builtin_customs(self) -> None:
        self.resource.register_custom_action(
            "FgoM1TempPickCards",
            _M1TempPickCardsAction(self.stats),
        )
        if self.config.plan is not None:
            self.battle_session = BattleSession.from_battle_dir(
                self.config.plan,
                battle_image_dir=_find_image_subdir(self.config.resource_dirs, "battle"),
                action_delay_sec=self.config.battle_action_delay_sec,
                skill_confirmation=self.config.skill_confirmation,
                jitter_px=self.config.jitter_px,
                jitter_sec=self.config.jitter_sec,
                no_speedup_tap=self.config.no_speedup_tap,
                watchdog=self.watchdog,
                on_watchdog_stuck=self._handle_watchdog_stuck,
            )
            self.resource.register_custom_action(
                "FgoM2BattleTurn",
                FgoM2BattleTurnAction(self.battle_session),
            )
            self.resource.register_custom_action(
                "FgoM2PickCards",
                FgoM2PickCardsAction(
                    self.battle_session,
                    on_turn_complete=self._increment_turn,
                ),
            )

        effective_support = self.config.support_policy or (
            self.config.plan.support if self.config.plan is not None else None
        )
        if _needs_smart_support(effective_support):
            assert effective_support is not None
            self.support_session = SupportSession.from_dirs(
                effective_support,
                support_image_dir=_find_image_subdir(self.config.resource_dirs, "support"),
                user_templates_dir=self.config.support_templates_dir,
            )
            self.resource.register_custom_action(
                "FgoM3SupportSelect",
                FgoM3SupportSelectAction(
                    self.support_session,
                    on_stop_reason=self._set_stop_reason,
                ),
            )

        if self.teapot_hook is not None:
            self.resource.register_custom_action(
                "FgoM4PartyStart",
                _M4PartyStartAction(
                    self.teapot_hook,
                    self.hook_bus,
                    session_id_getter=lambda: self._active_session_id,
                    run_index_getter=lambda: self._current_run_index,
                ),
            )

        if self.config.refill_policy is not None and self.config.refill_policy.enabled:
            self.refill_session = RefillSession.from_refill_dir(
                self.config.refill_policy,
                _find_image_subdir(self.config.resource_dirs, "refill"),
            )
            self.resource.register_custom_action(
                "FgoM45Refill",
                FgoM45RefillAction(
                    self.refill_session,
                    on_stop_reason=self._set_stop_reason,
                ),
            )

        if self.bond_guard_hook is not None:
            self.resource.register_custom_action(
                "FgoM45ResultBond",
                _M45ResultBondAction(self.bond_guard_hook),
            )

        if self.drop_stop_hook is not None:
            self.resource.register_custom_action(
                "FgoM45ResultDrops",
                _M45ResultDropsAction(
                    self.drop_stop_hook,
                    self.hook_bus,
                    session_id_getter=lambda: self._active_session_id,
                    run_index_getter=lambda: self._current_run_index,
                ),
            )

        self.resource.register_custom_action(
            "FgoM1RepeatOrStop",
            _M1RepeatQuotaAction(
                self.stats,
                max_runs=self.config.max_runs,
                on_new_run=(
                    self.battle_session.reset_for_new_run
                    if self.battle_session is not None
                    else None
                ),
                on_run_completed=self._handle_run_completed,
                stop_guard_checker=self._check_stop_guards,
            ),
        )

    def run_task(
        self,
        entry: str = "OuterLoop_Start",
        pipeline_override: dict[str, Any] | None = None,
    ) -> bool:
        merged_override: dict[str, Any] = {}
        if self.support_session is not None:
            merged_override["Support_SelectFirst"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM3SupportSelect"},
                }
            }
        if self.teapot_hook is not None:
            merged_override["Party_StartQuest"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM4PartyStart"},
                }
            }
        if self.refill_session is not None:
            merged_override["Refill_DetectedStop"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM45Refill"},
                }
            }
        if self.bond_guard_hook is not None:
            merged_override["Result_Bond"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM45ResultBond"},
                }
            }
        if self.drop_stop_hook is not None:
            merged_override["Result_DropsNext"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM45ResultDrops"},
                }
            }
        if self.battle_session is not None:
            merged_override["Battle_ClickAttack"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM2BattleTurn"},
                }
            }
            merged_override["Battle_SelectTempCards"] = {
                "action": {
                    "type": "Custom",
                    "param": {"custom_action": "FgoM2PickCards"},
                }
            }
        for node_name, patch in self.config.extra_override.items():
            if node_name in merged_override and isinstance(patch, dict):
                merged_override[node_name] = {**merged_override[node_name], **patch}
            else:
                merged_override[node_name] = patch
        if pipeline_override:
            for node_name, patch in pipeline_override.items():
                if node_name in merged_override and isinstance(patch, dict):
                    merged_override[node_name] = {**merged_override[node_name], **patch}
                else:
                    merged_override[node_name] = patch

        self._current_run_index = 1
        self._run_turns_before = self.stats.turns_played
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.SESSION_START,
                payload={
                    "plan_name": self.config.plan.name if self.config.plan else "m1-basic",
                    "server": "cn",
                    "controller_mode": "hybrid",
                },
            )
        )
        if self.telemetry_hook is not None and self.telemetry_hook.active_session_id:
            self._active_session_id = self.telemetry_hook.active_session_id
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.RUN_START,
                session_id=self._active_session_id,
                run_index=self._current_run_index,
            )
        )

        ok = False
        try:
            job = self.tasker.post_task(entry, merged_override or None).wait()
            ok = bool(job.succeeded)
            return ok
        finally:
            self.hook_bus.emit(
                HookEvent(
                    event_type=HookEventType.SESSION_END,
                    session_id=self._active_session_id,
                    run_index=self.stats.completed_runs,
                    payload={
                        "status": "completed" if ok else "failed",
                        "stop_reason": self.stats.stop_reason or ("done" if ok else "task_failed"),
                    },
                )
            )
            self.close()
