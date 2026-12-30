"""MaaFramework runner, resource stacking, fixture capture/crop helpers, and M1 actions."""

from __future__ import annotations

import logging
import threading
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
    AnomalyDetection,
    AnomalyGuard,
    AnomalyGuardConfig,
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
    ToggleMode,
)
from fgo_maa.vision.ocr import AppleVisionOcrEngine, OcrEngine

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
    drain_remaining_ap: bool = False
    max_drain_extra_runs: int = 20
    allow_refill: bool = False
    plan: BattlePlan | None = None
    support_policy: SupportPolicy | None = None
    support_templates_dir: Path | None = None
    extra_ce_template_dirs: tuple[Path, ...] = ()
    refill_policy: RefillPolicy | None = None
    bond_guard: BondGuardConfig | None = None
    drop_stop: DropStopConfig | None = None
    drop_templates: dict[str, Path] = field(default_factory=dict)
    watchdog: StuckWatchdogConfig | None = None
    watchdog_poll_interval_sec: float = 2.0
    anomaly_guard: AnomalyGuardConfig | None = None
    anomaly_ocr_engine: OcrEngine | None = None
    skill_confirmation: bool = False
    auto_disable_skill_confirm: bool = False
    battle_action_delay_sec: float = 0.35
    card_click_delay_sec: float | None = None
    jitter_px: int = 0
    jitter_sec: float = 0.0
    no_speedup_tap: bool = False
    playtools_port: int | None = None
    enable_telemetry: bool = False
    telemetry_db: Path = Path("debug/telemetry.db")
    teapot: bool = False
    max_teapots: int = 0
    teapot_mode: ToggleMode | None = None
    storm_pod_mode: ToggleMode = ToggleMode.IGNORE
    max_storm_pods: int = 0
    close_repeat_on_stop: bool = False
    auto_enter_last_quest: bool = True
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
        if window_id is not None:
            picked = next((t for t in targets if t.window_id == window_id), None)
        else:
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


def _runner_is_stopping(context: Context | None, stop_event: threading.Event | None) -> bool:
    if stop_event is not None and stop_event.is_set():
        return True
    if context is not None:
        tasker = getattr(context, "tasker", None)
        if tasker is not None and getattr(tasker, "stopping", False) is True:
            return True
    return False


def _runner_sleep(
    delay_sec: float,
    *,
    context: Context | None = None,
    stop_event: threading.Event | None = None,
) -> bool:
    if delay_sec <= 0:
        return _runner_is_stopping(context, stop_event)
    if stop_event is not None:
        return bool(stop_event.wait(delay_sec)) or _runner_is_stopping(context, stop_event)
    time.sleep(delay_sec)
    return _runner_is_stopping(context, None)


class _M1TempPickCardsAction(CustomAction):
    """Temporary M1 battle action: clicks 3 normal command cards to advance easy quests."""

    def __init__(self, stats: RunStats, stop_event: threading.Event | None = None) -> None:
        super().__init__()
        self._stats = stats
        self._stop_event = stop_event

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        ctrl = context.tasker.controller
        for x, y in CARD_SLOTS_720P[:3]:
            if _runner_is_stopping(context, self._stop_event):
                return CustomAction.RunResult(success=False)
            job = ctrl.post_click(x, y).wait()
            if not job.succeeded:
                return CustomAction.RunResult(success=False)
            if _runner_sleep(0.28, context=context, stop_event=self._stop_event):
                return CustomAction.RunResult(success=False)
        self._stats.turns_played += 1
        return CustomAction.RunResult(success=True)


class _M4PartyStartAction(CustomAction):
    """Ensure Teapot & Storm Pod toggle states before tapping Start Quest on Party screen."""

    def __init__(
        self,
        teapot_hook: TeapotHook,
        hook_bus: HookBus,
        session_id_getter,
        run_index_getter,
        stop_event: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self._teapot = teapot_hook
        self._hook_bus = hook_bus
        self._session_id_getter = session_id_getter
        self._run_index_getter = run_index_getter
        self._stop_event = stop_event

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if _runner_is_stopping(context, self._stop_event):
            return CustomAction.RunResult(success=False)
        ctrl = context.tasker.controller

        def _screencap():
            if _runner_is_stopping(context, self._stop_event):
                return None
            if ctrl.post_screencap().wait().succeeded:
                return ctrl.cached_image
            return None

        def _click(x: int, y: int) -> bool:
            if _runner_is_stopping(context, self._stop_event):
                return False
            ok = bool(ctrl.post_click(x, y).wait().succeeded)
            if ok and _runner_sleep(0.35, context=context, stop_event=self._stop_event):
                return False
            return ok

        armed = self._teapot.ensure_party_toggles(screencap_fn=_screencap, click_fn=_click)
        if _runner_is_stopping(context, self._stop_event) or self._teapot.last_disable_failed:
            if self._teapot.last_disable_failed:
                logger.error("Aborting quest start: failed to disable teapot/storm pod toggle.")
            return CustomAction.RunResult(success=False)

        self._hook_bus.emit(
            HookEvent(
                event_type=HookEventType.PARTY_ENTERED,
                session_id=self._session_id_getter(),
                run_index=self._run_index_getter(),
                payload={
                    "teapot_used": bool(armed.get("teapot", False)),
                    "storm_pod_used": bool(armed.get("storm_pod", False)),
                },
            )
        )
        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)
        ok = ctrl.post_click(cx, cy).wait().succeeded
        return CustomAction.RunResult(success=bool(ok))


class _M45ResultBondAction(CustomAction):
    """Inspect bond screen for max/9-bond guards and emit live bond progress for writeback."""

    def __init__(
        self,
        bond_guard: BondGuardHook,
        hook_bus: HookBus | None = None,
        session_id_getter=None,
        run_index_getter=None,
    ) -> None:
        super().__init__()
        self._bond_guard = bond_guard
        self._hook_bus = hook_bus
        self._session_id_getter = session_id_getter
        self._run_index_getter = run_index_getter

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        ctrl = context.tasker.controller
        if ctrl.post_screencap().wait().succeeded and ctrl.cached_image is not None:
            triggered = self._bond_guard.inspect_bond_frame(
                ctrl.cached_image,
                read_all_slots=True,
            )
            if triggered:
                logger.warning("BondGuard triggered stop: %s", self._bond_guard.stop_reason)
            if self._hook_bus is not None and (
                self._bond_guard.last_readings
                or self._bond_guard.triggered_slots
                or self._bond_guard.triggered_bond_9_slots
            ):
                self._hook_bus.emit(
                    HookEvent(
                        event_type=HookEventType.BOND_OBSERVED,
                        session_id=self._session_id_getter() if self._session_id_getter else "",
                        run_index=self._run_index_getter() if self._run_index_getter else 0,
                        payload={
                            "bond_slot_readings": [
                                r.to_dict() for r in self._bond_guard.last_readings
                            ],
                            "max_bond_slots": list(self._bond_guard.triggered_slots),
                            "bond_9_slots": list(self._bond_guard.triggered_bond_9_slots),
                        },
                    )
                )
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


REPEAT_CLOSE_BUTTON_720P: tuple[int, int] = (440, 586)
LAST_PLAYED_QUEST_CARD_720P: tuple[int, int] = (850, 182)


class _M1RepeatQuotaAction(CustomAction):
    """Tracks completed runs on Repeat screen; adjusts toggles, clicks Repeat or stops cleanly."""

    def __init__(
        self,
        stats: RunStats,
        max_runs: int,
        on_new_run=None,
        on_run_completed=None,
        stop_guard_checker=None,
        teapot_hook: TeapotHook | None = None,
        close_repeat_on_stop: bool = False,
        require_battle_turn_to_count: bool = False,
        drain_remaining_ap: bool = False,
        max_drain_extra_runs: int = 20,
        stop_event: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self._stats = stats
        self._max_runs = max(1, max_runs)
        self._drain_remaining_ap = drain_remaining_ap
        self._max_drain_extra_runs = max(0, max_drain_extra_runs)
        self._on_new_run = on_new_run
        self._on_run_completed = on_run_completed
        self._stop_guard_checker = stop_guard_checker
        self._teapot_hook = teapot_hook
        self._close_repeat_on_stop = close_repeat_on_stop
        self._require_battle_turn_to_count = require_battle_turn_to_count
        self._stop_event = stop_event
        self._last_recorded_turns = 0

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if _runner_is_stopping(context, self._stop_event):
            return CustomAction.RunResult(success=False)
        ctrl = context.tasker.controller
        guard_reason = self._stop_guard_checker() if self._stop_guard_checker else ""
        has_new_battle = self._stats.turns_played > self._last_recorded_turns

        if has_new_battle or not self._require_battle_turn_to_count:
            self._stats.completed_runs += 1
            self._last_recorded_turns = self._stats.turns_played
            if self._drain_remaining_ap:
                hard_cap = self._max_runs + self._max_drain_extra_runs
                quota_reached = self._stats.completed_runs >= hard_cap
            else:
                quota_reached = self._stats.completed_runs >= self._max_runs
            will_continue = not guard_reason and not quota_reached
            if self._on_run_completed is not None:
                self._on_run_completed(self._stats.completed_runs, will_continue)
            if _runner_is_stopping(context, self._stop_event):
                will_continue = False
        else:
            # Started directly on Repeat Quest dialog (BUG-04): do not over-count run 0.
            will_continue = not guard_reason

        if not will_continue:
            self._stats.stop_reason = (
                self._stats.stop_reason
                or guard_reason
                or (
                    f"Reached drain safety cap ({self._stats.completed_runs}/"
                    f"{self._max_runs}+{self._max_drain_extra_runs})"
                    if self._drain_remaining_ap
                    else f"Reached max_runs ({self._stats.completed_runs}/{self._max_runs})"
                )
            )
            if self._close_repeat_on_stop and not _runner_is_stopping(context, self._stop_event):
                ctrl.post_click(*REPEAT_CLOSE_BUTTON_720P).wait()
                _runner_sleep(0.45, context=context, stop_event=self._stop_event)
            context.override_next(argv.node_name, ["OuterLoop_Stop"])
            return CustomAction.RunResult(success=True)

        if self._teapot_hook is not None:
            if ctrl.post_screencap().wait().succeeded and ctrl.cached_image is not None:

                def _click_toggle(x: int, y: int) -> bool:
                    if _runner_is_stopping(context, self._stop_event):
                        return False
                    ok = bool(ctrl.post_click(x, y).wait().succeeded)
                    if ok and _runner_sleep(0.35, context=context, stop_event=self._stop_event):
                        return False
                    return ok

                self._teapot_hook.ensure_repeat_toggles(
                    ctrl.cached_image, click_fn=_click_toggle
                )
                if self._teapot_hook.last_disable_failed:
                    logger.error(
                        "Aborting repeat quest: failed to disable teapot/storm pod toggle."
                    )
                    return CustomAction.RunResult(success=False)

        if _runner_is_stopping(context, self._stop_event):
            return CustomAction.RunResult(success=False)

        if self._on_new_run is not None:
            self._on_new_run()

        box = argv.box
        cx = int(box[0] + box[2] // 2)
        cy = int(box[1] + box[3] // 2)
        ok = ctrl.post_click(cx, cy).wait().succeeded
        return CustomAction.RunResult(success=bool(ok))


class _M46FirstClearDoneAction(CustomAction):
    """Handles first-clear quests that return to quest list without a Repeat Quest dialog."""

    def __init__(
        self,
        stats: RunStats,
        max_runs: int,
        on_new_run=None,
        on_run_completed=None,
        stop_guard_checker=None,
        auto_enter_last_quest: bool = True,
        drain_remaining_ap: bool = False,
        max_drain_extra_runs: int = 20,
        stop_event: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self._stats = stats
        self._max_runs = max(1, max_runs)
        self._drain_remaining_ap = drain_remaining_ap
        self._max_drain_extra_runs = max(0, max_drain_extra_runs)
        self._on_new_run = on_new_run
        self._on_run_completed = on_run_completed
        self._stop_guard_checker = stop_guard_checker
        self._auto_enter_last_quest = auto_enter_last_quest
        self._stop_event = stop_event

    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if _runner_is_stopping(context, self._stop_event):
            return CustomAction.RunResult(success=False)
        self._stats.completed_runs += 1
        guard_reason = self._stop_guard_checker() if self._stop_guard_checker else ""
        if self._drain_remaining_ap:
            hard_cap = self._max_runs + self._max_drain_extra_runs
            quota_reached = self._stats.completed_runs >= hard_cap
        else:
            quota_reached = self._stats.completed_runs >= self._max_runs
        will_continue = (
            not guard_reason and not quota_reached and self._auto_enter_last_quest
        )
        if self._on_run_completed is not None:
            self._on_run_completed(self._stats.completed_runs, will_continue)
        if _runner_is_stopping(context, self._stop_event):
            will_continue = False
        if not will_continue:
            self._stats.stop_reason = (
                self._stats.stop_reason
                or guard_reason
                or (
                    f"Reached drain safety cap ({self._stats.completed_runs}/"
                    f"{self._max_runs}+{self._max_drain_extra_runs})"
                    if self._drain_remaining_ap
                    else f"Reached max_runs ({self._stats.completed_runs}/{self._max_runs})"
                )
            )
            context.override_next(argv.node_name, ["OuterLoop_Stop"])
            return CustomAction.RunResult(success=True)

        if self._on_new_run is not None:
            self._on_new_run()
        ok = context.tasker.controller.post_click(*LAST_PLAYED_QUEST_CARD_720P).wait().succeeded
        context.override_next(argv.node_name, ["OuterLoop_Start"])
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
        or bool(policy.servant_names)
        or bool(policy.np_names)
        or bool(policy.craft_essences)
        or bool(policy.grand_normal_ces)
        or bool(policy.grand_reward_ces)
        or bool(policy.ascension_portraits)
        or policy.min_class_score > 0
        or policy.min_grand_score > 0
        or policy.min_servant_level > 1
        or policy.min_np_level > 1
        or policy.grand_servant
        or any(policy.skill_max)
        or any(level > 0 for level in policy.min_skill_levels)
        or any(policy.append_skill_max)
        or any(level > 0 for level in policy.min_append_levels)
    )


class FgoRunner:
    """High-level orchestrator binding MaaFramework Resource, Controller, and Tasker."""

    def __init__(self, config: RunnerConfig, controller: Controller | None = None) -> None:
        self.config = config
        self._controller = controller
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
        self.anomaly_guard: AnomalyGuard | None = None
        self._active_session_id = ""
        self._current_run_index = 1
        self._run_turns_before = 0
        self.stop_event = threading.Event()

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
        effective_teapot_mode = self.config.teapot_mode
        if effective_teapot_mode is None and (self.config.teapot or plan_teapot):
            effective_teapot_mode = ToggleMode.ON
        if (
            effective_teapot_mode not in (None, ToggleMode.IGNORE)
            or self.config.storm_pod_mode is not ToggleMode.IGNORE
        ):
            self.teapot_hook = TeapotHook.from_outer_dir(
                _find_image_subdir(self.config.resource_dirs, "outer"),
                enabled=effective_teapot_mode is ToggleMode.ON,
                max_teapots=self.config.max_teapots,
                teapot_mode=effective_teapot_mode or ToggleMode.IGNORE,
                storm_pod_mode=self.config.storm_pod_mode,
                max_storm_pods=self.config.max_storm_pods,
            )
            self.hook_bus.register(self.teapot_hook)

        if self.config.bond_guard is not None and self.config.bond_guard.enabled:
            bond_ocr = AppleVisionOcrEngine()
            self.bond_guard_hook = BondGuardHook.from_outer_dir(
                _find_image_subdir(self.config.resource_dirs, "outer"),
                self.config.bond_guard,
                ocr_engine=bond_ocr,
            )
            self.hook_bus.register(self.bond_guard_hook)

        if self.config.drop_stop is not None and self.config.drop_stop.enabled:
            loaded_drops: dict[str, np.ndarray] = {}
            for name, path in self.config.drop_templates.items():
                if not path.is_file():
                    raise FileNotFoundError(
                        f"Drop-stop template for {name!r} not found at {path}"
                    )
                img = cv2.imread(str(path), cv2.IMREAD_COLOR)
                if img is None:
                    raise ValueError(
                        f"Drop-stop template for {name!r} could not be decoded: {path}"
                    )
                loaded_drops[name] = img
            self.drop_stop_hook = DropStopHook(self.config.drop_stop, templates=loaded_drops)
            self.hook_bus.register(self.drop_stop_hook)

        if self.config.watchdog is not None and self.config.watchdog.enabled:
            self.watchdog = StuckWatchdog(self.config.watchdog)

        if self.config.anomaly_guard is not None and self.config.anomaly_guard.enabled:
            anom_ocr = (
                self.config.anomaly_ocr_engine
                if self.config.anomaly_ocr_engine is not None
                else AppleVisionOcrEngine()
            )
            self.anomaly_guard = AnomalyGuard(self.config.anomaly_guard, ocr_engine=anom_ocr)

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

    def _handle_anomaly_detected(self, det: AnomalyDetection) -> None:
        logger.warning(
            "Anomaly guard triggered (%s, cue=%r), evidence=%s",
            det.kind.value if det.kind else "unknown",
            det.matched_cue,
            det.screenshot_path,
        )
        print(f"  [AnomalyGuard] {det.reason}", flush=True)
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.ERROR_OCCURRED,
                session_id=self._active_session_id,
                run_index=self._current_run_index,
                payload={
                    "anomaly_kind": det.kind.value if det.kind else "unknown",
                    "matched_cue": det.matched_cue,
                    "screenshot_path": det.screenshot_path,
                    "message": det.reason,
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
        run_waves = (
            self.battle_session.state.wave_index + 1 if self.battle_session is not None else 0
        )
        teapot_used = self.teapot_hook.current_run_armed if self.teapot_hook is not None else False
        storm_pod_used = (
            self.teapot_hook.current_run_storm_pod_armed if self.teapot_hook is not None else False
        )
        self.hook_bus.emit(
            HookEvent(
                event_type=HookEventType.RUN_COMPLETED,
                session_id=self._active_session_id,
                run_index=run_index,
                payload={
                    "turns": run_turns,
                    "waves": run_waves,
                    "teapot_used": teapot_used,
                    "storm_pod_used": storm_pod_used,
                },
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

    def request_stop(self, reason: str = "") -> None:
        """Immediately interrupt in-flight Python actions and stop MaaFramework Tasker."""
        if reason and not self.stats.stop_reason:
            self.stats.stop_reason = reason
        self.stop_event.set()
        try:
            self.tasker.post_stop()
        except Exception:
            logger.warning("Failed to post_stop on tasker")

    def close(self) -> None:
        if self.telemetry_store is not None:
            self.telemetry_store.close()
            self.telemetry_store = None

    def _register_builtin_customs(self) -> None:
        self.resource.register_custom_action(
            "FgoM1TempPickCards",
            _M1TempPickCardsAction(self.stats, stop_event=self.stop_event),
        )
        if self.config.plan is not None:
            self.battle_session = BattleSession.from_battle_dir(
                self.config.plan,
                battle_image_dir=_find_image_subdir(self.config.resource_dirs, "battle"),
                action_delay_sec=self.config.battle_action_delay_sec,
                card_click_delay_sec=self.config.card_click_delay_sec,
                skill_confirmation=self.config.skill_confirmation,
                auto_disable_skill_confirm=self.config.auto_disable_skill_confirm,
                jitter_px=self.config.jitter_px,
                jitter_sec=self.config.jitter_sec,
                no_speedup_tap=self.config.no_speedup_tap,
                watchdog=self.watchdog,
                on_watchdog_stuck=self._handle_watchdog_stuck,
                stop_event=self.stop_event,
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
                extra_ce_dirs=self.config.extra_ce_template_dirs,
                stop_event=self.stop_event,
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
                    stop_event=self.stop_event,
                ),
            )

        if self.config.refill_policy is not None and self.config.refill_policy.enabled:
            self.refill_session = RefillSession.from_refill_dir(
                self.config.refill_policy,
                _find_image_subdir(self.config.resource_dirs, "refill"),
                stop_event=self.stop_event,
            )
            effective_max_runs = max(1, self.config.max_runs)
            self.resource.register_custom_action(
                "FgoM45Refill",
                FgoM45RefillAction(
                    self.refill_session,
                    on_stop_reason=self._set_stop_reason,
                    refill_allowed_checker=(
                        lambda: not (
                            self.config.drain_remaining_ap
                            and self.stats.completed_runs >= effective_max_runs
                        )
                    ),
                ),
            )

        if self.bond_guard_hook is not None:
            self.resource.register_custom_action(
                "FgoM45ResultBond",
                _M45ResultBondAction(
                    self.bond_guard_hook,
                    hook_bus=self.hook_bus,
                    session_id_getter=lambda: self._active_session_id,
                    run_index_getter=lambda: self._current_run_index,
                ),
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
                teapot_hook=self.teapot_hook,
                close_repeat_on_stop=self.config.close_repeat_on_stop,
                require_battle_turn_to_count=True,
                drain_remaining_ap=self.config.drain_remaining_ap,
                max_drain_extra_runs=self.config.max_drain_extra_runs,
                stop_event=self.stop_event,
            ),
        )
        self.resource.register_custom_action(
            "FgoM46FirstClearDone",
            _M46FirstClearDoneAction(
                self.stats,
                max_runs=self.config.max_runs,
                on_new_run=(
                    self.battle_session.reset_for_new_run
                    if self.battle_session is not None
                    else None
                ),
                on_run_completed=self._handle_run_completed,
                stop_guard_checker=self._check_stop_guards,
                auto_enter_last_quest=self.config.auto_enter_last_quest,
                drain_remaining_ap=self.config.drain_remaining_ap,
                max_drain_extra_runs=self.config.max_drain_extra_runs,
                stop_event=self.stop_event,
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
        if not self.config.auto_enter_last_quest:
            merged_override["QuestList_ClickLastPlayed"] = {"enabled": False}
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

        stop_watchdog = threading.Event()
        watchdog_thread: threading.Thread | None = None
        if (self.watchdog is not None or self.anomaly_guard is not None) and (
            self._controller is not None
        ):
            if self.watchdog is not None:
                self.watchdog.reset()
            if self.anomaly_guard is not None:
                self.anomaly_guard.reset()

            def _outer_watchdog_loop() -> None:
                poll_sec = max(0.2, self.config.watchdog_poll_interval_sec)
                while not stop_watchdog.wait(poll_sec):
                    if self.stop_event.is_set():
                        return
                    now = time.monotonic()
                    connected = getattr(self._controller, "connected", True)
                    if connected is False and self.anomaly_guard is not None:
                        det = self.anomaly_guard.record_controller_failure(
                            "controller disconnected"
                        )
                        if det.triggered:
                            self._handle_anomaly_detected(det)
                            self.request_stop(det.reason)
                            return
                        continue

                    try:
                        frame = self._controller.cached_image
                    except Exception as exc:
                        frame = None
                        if self.anomaly_guard is not None:
                            det = self.anomaly_guard.record_controller_failure(str(exc))
                            if det.triggered:
                                self._handle_anomaly_detected(det)
                                self.request_stop(det.reason)
                                return
                        continue

                    if frame is None or not getattr(frame, "size", 0):
                        if self.anomaly_guard is not None:
                            det = self.anomaly_guard.record_controller_failure("empty frame")
                            if det.triggered:
                                self._handle_anomaly_detected(det)
                                self.request_stop(det.reason)
                                return
                        continue

                    stagnant_sec = 0.0
                    if self.watchdog is not None:
                        check = self.watchdog.check(frame, now=now, label="outer_loop")
                        stagnant_sec = check.stagnant_seconds
                        if check.is_stuck:
                            self._handle_watchdog_stuck(check)
                            self.request_stop(
                                f"Stuck watchdog triggered ({check.stagnant_seconds:.1f}s stagnant)"
                            )
                            return

                    if self.anomaly_guard is not None:
                        det = self.anomaly_guard.check_frame(
                            frame,
                            now=now,
                            force_ocr=stagnant_sec >= 4.0,
                        )
                        if det.triggered:
                            self._handle_anomaly_detected(det)
                            self.request_stop(det.reason)
                            return

            watchdog_thread = threading.Thread(
                target=_outer_watchdog_loop,
                name="fgo-outer-watchdog",
                daemon=True,
            )
            watchdog_thread.start()

        ok = False
        try:
            if self.stop_event.is_set():
                return False
            job = self.tasker.post_task(entry, merged_override or None).wait()
            ok = bool(job.succeeded)
            return ok
        finally:
            stop_watchdog.set()
            if watchdog_thread is not None:
                watchdog_thread.join(timeout=1.0)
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
