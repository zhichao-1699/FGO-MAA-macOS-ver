"""Single-run ownership and thread-to-async lifecycle delivery."""

import asyncio
import json
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fgo_maa.controllers import ControllerMode
from fgo_maa.domain.game_data import GameDataCatalog
from fgo_maa.domain.plan import BattlePlan, PlanParseError
from fgo_maa.engine.runner import FgoRunner, RunnerConfig, connect_live_controller
from fgo_maa.hooks import (
    AnomalyGuardConfig,
    BondGuardConfig,
    HookEvent,
    HookEventType,
    LifecycleHook,
    StuckWatchdogConfig,
)
from fgo_maa.importers.chaldea_importer import (
    decode_chaldea_share_url,
    import_chaldea_config,
    import_chaldea_share_url,
    is_chaldea_format,
    is_chaldea_share_url,
)
from fgo_maa.importers.fga_importer import import_fga_config, parse_fga_command
from fgo_maa.importers.yaml_loader import load_plan_yaml
from fgo_maa.web.roster_store import RosterStore
from fgo_maa.web.schemas import (
    PresetConfig,
    RunSettings,
    RunStateSnapshot,
    TeamSlotConfig,
    WebEventMessage,
)


class RunAlreadyActiveError(RuntimeError):
    """A run already owns the controller."""


def extract_chaldea_team_metadata(
    source_type: str, content: str, *, catalog: GameDataCatalog | None = None
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Best-effort extraction of Chaldea Laplace team servants & mystic code."""
    text = content.strip()
    raw: dict[str, Any] | None = None
    try:
        if source_type == "chaldea_url" or (source_type == "auto" and is_chaldea_share_url(text)):
            raw = decode_chaldea_share_url(text)
        elif source_type == "json" or (source_type == "auto" and text.startswith("{")):
            loaded = json.loads(text)
            if isinstance(loaded, dict) and is_chaldea_format(loaded):
                raw = loaded
    except Exception:
        return [], None
    if not isinstance(raw, dict):
        return [], None
    team = raw.get("team")
    if not isinstance(team, dict):
        return [], None

    members = team.get("onFieldSvts") or team.get("svts") or []
    servants: list[dict[str, Any]] = []
    if isinstance(members, list):
        for idx, member in enumerate(members[:6], start=1):
            if not isinstance(member, dict):
                continue
            sn = str(member.get("svtId") or member.get("sn") or member.get("id") or "")
            meta = catalog.get_by_sn(sn) if (catalog is not None and sn) else None
            servants.append(
                {
                    "slot": idx,
                    "sn": meta.sn if meta else sn,
                    "name": meta.name if meta else str(member.get("name") or sn),
                    "servant_class": meta.servant_class if meta else "",
                    "rarity": meta.rarity if meta else 5,
                    "np_color": meta.np_color.value if (meta and meta.np_color) else None,
                    "is_support": bool(
                        member.get("isSupport") or member.get("support") or member.get("isFriend")
                    ),
                }
            )
    mc_raw = team.get("mysticCode") or raw.get("mysticCode")
    master_equip: dict[str, Any] | None = None
    if mc_raw is not None:
        if isinstance(mc_raw, dict):
            mc_id = str(mc_raw.get("mcId") or mc_raw.get("id") or mc_raw.get("name") or "")
        else:
            mc_id = str(mc_raw)
        if mc_id:
            mc_meta = catalog.find_master_equip(mc_id) if catalog is not None else None
            master_equip = {
                "sn": str(mc_meta.sn) if mc_meta else mc_id,
                "name": mc_meta.name if mc_meta else mc_id,
            }
    return servants, master_equip


def resolve_plan_from_source(
    source_type: str, content: str, *, catalog: GameDataCatalog | None = None
) -> tuple[str, BattlePlan]:
    text = content.strip()
    if not text:
        raise PlanParseError("Plan source must not be empty")
    if source_type not in {"auto", "chaldea_url", "fga_cmd", "yaml", "json"}:
        raise PlanParseError(f"Unknown source type: {source_type}")
    try:
        if source_type == "chaldea_url" or (source_type == "auto" and is_chaldea_share_url(text)):
            return "chaldea_url", import_chaldea_share_url(text, catalog=catalog)
        if source_type == "json" or (source_type == "auto" and text.startswith("{")):
            data = json.loads(text)
            if not isinstance(data, dict):
                raise PlanParseError("JSON plan must be an object")
            if is_chaldea_format(data):
                return "chaldea_json", import_chaldea_config(data, catalog=catalog)
            return "fga_json", import_fga_config(data)
        if source_type == "yaml" or (source_type == "auto" and "\n" in text and ":" in text):
            # Reuse the canonical loader, including priority and command shorthand validation.
            with tempfile.NamedTemporaryFile(mode="w+", suffix=".yaml", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                return "yaml", load_plan_yaml(Path(f.name))
        return "fga_cmd", BattlePlan(name="inline-fga", waves=parse_fga_command(text))
    except (ValueError, TypeError, KeyError) as exc:
        raise PlanParseError(f"Invalid {source_type} plan: {exc}") from exc


def build_runner_config(
    preset: PresetConfig,
    *,
    project_root: Path,
    telemetry_db: Path,
    log_dir: Path,
    support_templates_dir: Path | None = None,
    master_ce_templates_dir: Path | None = None,
    run_settings: RunSettings | None = None,
    catalog: GameDataCatalog | None = None,
    extra_hooks: tuple[LifecycleHook, ...] = (),
) -> RunnerConfig:
    plan = preset.plan
    if plan is None and preset.plan_source.strip():
        _, plan = resolve_plan_from_source(
            preset.plan_source_type, preset.plan_source, catalog=catalog
        )
    rs = run_settings if run_settings is not None else preset
    extra_ce_dirs = tuple(
        d
        for d in (
            master_ce_templates_dir or (project_root / "database" / "master" / "ce_templates"),
            project_root / "assets" / "support_templates" / "ces",
        )
        if d is not None
    )
    return RunnerConfig(
        resource_dirs=(
            project_root / "assets/resource/base",
            project_root / "assets/resource/server/cn",
        ),
        log_dir=log_dir,
        plan=plan,
        max_runs=max(1, rs.max_runs),
        drain_remaining_ap=rs.drain_remaining_ap,
        support_policy=preset.support,
        support_templates_dir=support_templates_dir,
        extra_ce_template_dirs=extra_ce_dirs,
        refill_policy=rs.refill,
        teapot_mode=rs.teapot_mode,
        max_teapots=rs.max_teapots,
        storm_pod_mode=rs.storm_pod_mode,
        max_storm_pods=rs.max_storm_pods,
        bond_guard=BondGuardConfig(
            enabled=True,
            stop_on_max_bond=rs.stop_on_max_bond,
            stop_on_bond_9=rs.stop_on_bond_9,
            bond_9_min_next_exp=rs.bond_9_min_next_exp,
            ignore_slots=rs.ignore_bond_slots,
        ),
        watchdog=StuckWatchdogConfig(
            stuck_timeout_sec=rs.stuck_timeout_sec,
            stuck_dir=log_dir / "stuck",
        )
        if rs.stuck_timeout_sec > 0
        else None,
        anomaly_guard=AnomalyGuardConfig(screenshot_dir=log_dir / "anomalies")
        if rs.anomaly_guard_enabled
        else None,
        skill_confirmation=rs.skill_confirmation,
        auto_disable_skill_confirm=rs.auto_disable_skill_confirm,
        close_repeat_on_stop=rs.close_repeat_on_stop,
        auto_enter_last_quest=rs.auto_enter_last_quest,
        card_click_delay_sec=rs.card_click_delay_sec,
        jitter_px=rs.jitter_px,
        jitter_sec=rs.jitter_sec,
        no_speedup_tap=rs.no_speedup_tap,
        playtools_port=getattr(rs, "playtools_port", None),
        enable_telemetry=True,
        telemetry_db=telemetry_db,
        extra_hooks=extra_hooks,
    )


def _live_runner(cfg: RunnerConfig) -> FgoRunner:
    addr = f"localhost:{cfg.playtools_port}" if cfg.playtools_port else None
    ctrl, _ = connect_live_controller(mode=ControllerMode.HYBRID, playtools_address=addr)
    return FgoRunner(cfg, controller=ctrl)


class _EventHook:
    name = "web_console"
    enabled = True

    def __init__(self, coordinator: "RunCoordinator") -> None:
        self.coordinator = coordinator

    def on_event(self, event: HookEvent) -> None:
        self.coordinator._on_event(event)


class RunCoordinator:
    def __init__(
        self,
        *,
        project_root: Path,
        telemetry_db: Path,
        log_dir: Path,
        support_templates_dir: Path | None = None,
        master_ce_templates_dir: Path | None = None,
        catalog: GameDataCatalog | None = None,
        roster_store: RosterStore | None = None,
        runner_factory: Callable[[RunnerConfig], Any] | None = None,
        max_events: int = 300,
    ) -> None:
        self._project_root = project_root
        self._telemetry_db = telemetry_db
        self._log_dir = log_dir
        self._support_templates_dir = support_templates_dir
        self._master_ce_templates_dir = master_ce_templates_dir
        self._catalog = catalog
        self._roster_store = roster_store
        self._factory = runner_factory or _live_runner
        self._lock = threading.RLock()
        self._state = RunStateSnapshot()
        self._events: deque[WebEventMessage] = deque(maxlen=max(1, max_events))
        self._subscribers: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}
        self._seq = 0
        self._runner: Any = None
        self._thread: threading.Thread | None = None
        self._active_team_slots: tuple[TeamSlotConfig, ...] = ()
        self._soft_stop = False
        self._closed = False

    def update_catalog(self, catalog: GameDataCatalog | None) -> None:
        with self._lock:
            self._catalog = catalog

    def update_storage_paths(
        self,
        *,
        telemetry_db: Path,
        log_dir: Path,
        support_templates_dir: Path | None = None,
        roster_store: RosterStore | None = None,
    ) -> None:
        """Hot-rebind personal storage paths after live user_data migration."""
        with self._lock:
            self._telemetry_db = telemetry_db
            self._log_dir = log_dir
            self._support_templates_dir = support_templates_dir
            if roster_store is not None:
                self._roster_store = roster_store

    def _emit(self, kind: str, message: str = "", *, level: str = "info", **data: Any) -> None:
        # All publishers hold _lock, preserving sequence order across worker and API threads.
        self._seq += 1
        event = WebEventMessage(
            seq=self._seq,
            timestamp=time.time(),
            kind=kind,
            level=level,
            message=message,
            data=data,
        )
        self._events.append(event)
        for queue, loop in tuple(self._subscribers.items()):
            try:
                loop.call_soon_threadsafe(self._deliver, queue, event.model_copy(deep=True))
            except RuntimeError:
                self._subscribers.pop(queue, None)

    @staticmethod
    def _deliver(queue: asyncio.Queue, event: WebEventMessage) -> None:
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(event)

    def _state_event(self) -> None:
        self._emit("state", **self._state.model_dump(mode="json"))

    def _post_stop(self) -> None:
        runner = self._runner
        if runner is None:
            return
        req_stop = getattr(runner, "request_stop", None)
        if callable(req_stop):
            req_stop()
            return
        tasker = getattr(runner, "tasker", None)
        if tasker is not None:
            tasker.post_stop()

    def _sync_bond_events_to_roster(self, payload: dict[str, Any]) -> None:
        if self._roster_store is None or not self._active_team_slots:
            return
        owned_slots = [slot for slot in self._active_team_slots if not slot.is_support]
        handled_reading_slots: set[int] = set()

        raw_readings = payload.get("bond_slot_readings")
        if isinstance(raw_readings, (list, tuple)):
            for item in raw_readings:
                if not isinstance(item, dict):
                    continue
                slot_idx = item.get("slot")
                if not isinstance(slot_idx, int) or not 1 <= slot_idx <= len(owned_slots):
                    continue
                sn = owned_slots[slot_idx - 1].sn
                if not sn:
                    continue
                synced = self._roster_store.sync_servant_bond_reading(
                    sn,
                    lit_gem_count=int(item.get("lit_gem_count") or 0),
                    last_gem_full=bool(item.get("last_gem_full", True)),
                    next_exp=(
                        int(item["next_exp"]) if item.get("next_exp") is not None else None
                    ),
                    is_max=bool(item.get("is_max", False)),
                    catalog=self._catalog,
                )
                if synced is not None:
                    handled_reading_slots.add(slot_idx)

        for key in ("bond_up_slots", "bond_9_slots", "max_bond_slots"):
            raw_slots = payload.get(key)
            if not isinstance(raw_slots, (list, tuple)):
                continue
            for slot_idx in raw_slots:
                if (
                    not isinstance(slot_idx, int)
                    or not 1 <= slot_idx <= len(owned_slots)
                    or slot_idx in handled_reading_slots
                ):
                    continue
                sn = owned_slots[slot_idx - 1].sn
                if not sn:
                    continue
                if key == "bond_up_slots":
                    self._roster_store.increment_servant_bond(sn, delta=1, catalog=self._catalog)
                elif key == "bond_9_slots":
                    cur = self._roster_store.get_servant(sn, catalog=self._catalog)
                    if cur and cur.bond_level < 9:
                        self._roster_store.upsert_servant(
                            cur.model_copy(update={"owned": True, "bond_level": 9})
                        )
                elif key == "max_bond_slots":
                    cur = self._roster_store.get_servant(sn, catalog=self._catalog)
                    if cur and cur.bond_level < 10:
                        self._roster_store.upsert_servant(
                            cur.model_copy(
                                update={"owned": True, "bond_level": 10, "bond_capped": True}
                            )
                        )

    def _on_event(self, event: HookEvent) -> None:
        with self._lock:
            if event.event_type == HookEventType.TURN_COMPLETED:
                self._state.turns_played += 1
            elif event.event_type == HookEventType.RUN_COMPLETED:
                self._state.completed_runs += 1
            elif event.event_type == HookEventType.SESSION_END:
                self._state.stop_reason = event.payload.get("stop_reason", self._state.stop_reason)
            if any(
                key in event.payload
                for key in (
                    "bond_slot_readings",
                    "bond_up_slots",
                    "bond_9_slots",
                    "max_bond_slots",
                )
            ):
                self._sync_bond_events_to_roster(event.payload)
            kind, level = "hook", "info"
            if event.event_type == HookEventType.ERROR_OCCURRED:
                kind, level = "error", "error"
                self._state.last_error = str(event.payload.get("message", "Runner error"))
            if "anomaly_kind" in event.payload:
                self._state.last_anomaly = dict(event.payload)
                kind = "anomaly"
            self._emit(kind, event.event_type.value, level=level, **event.model_dump(mode="json"))
            self._state_event()
            if self._soft_stop and event.event_type == HookEventType.RUN_COMPLETED:
                self._post_stop()

    def start(
        self,
        preset: PresetConfig,
        *,
        run_settings: RunSettings | None = None,
        entry: str = "OuterLoop_Start",
    ) -> RunStateSnapshot:
        with self._lock:
            if self._state.state in ("running", "stopping_soft", "stopping_hard"):
                raise RunAlreadyActiveError("A run is already active")
            if self._closed:
                raise RuntimeError("Coordinator is shut down")
            cfg = build_runner_config(
                preset,
                project_root=self._project_root,
                telemetry_db=self._telemetry_db,
                log_dir=self._log_dir,
                support_templates_dir=self._support_templates_dir,
                master_ce_templates_dir=self._master_ce_templates_dir,
                run_settings=run_settings,
                catalog=self._catalog,
                extra_hooks=(_EventHook(self),),
            )
            effective_max_runs = (
                run_settings.max_runs if run_settings is not None else preset.max_runs
            )
            self._soft_stop = False
            self._active_team_slots = tuple(preset.team_slots)
            self._state = RunStateSnapshot(
                state="running",
                run_id=uuid4().hex,
                preset_name=preset.name,
                plan_name=cfg.plan.name if cfg.plan else "",
                max_runs=effective_max_runs,
                started_at=datetime.now(UTC).isoformat(),
            )
            self._state_event()
            self._thread = threading.Thread(target=self._work, args=(cfg, entry), daemon=True)
            self._thread.start()
            return self.get_state()

    def _work(self, cfg: RunnerConfig, entry: str) -> None:
        runner = None
        try:
            runner = self._factory(cfg)
            with self._lock:
                self._runner = runner
                cancelled = self._state.state == "stopping_hard"
                if self._soft_stop and hasattr(runner, "stats"):
                    runner.stats.stop_reason = "soft_stop"
            if cancelled:
                self._post_stop()
            else:
                result = runner.run_task(entry=entry)
                with self._lock:
                    if result is False and self._state.state == "running":
                        self._state.last_error = self._state.last_error or "Runner task failed"
        except Exception as exc:
            with self._lock:
                self._state.last_error = str(exc)
                self._emit("error", str(exc), level="error")
        finally:
            if hasattr(runner, "close"):
                try:
                    runner.close()
                except Exception as exc:
                    with self._lock:
                        self._state.last_error = str(exc)
                        self._emit("error", str(exc), level="error")
            with self._lock:
                stats = getattr(runner, "stats", None)
                if stats is not None:
                    for field in ("completed_runs", "turns_played"):
                        setattr(
                            self._state,
                            field,
                            max(
                                getattr(self._state, field),
                                getattr(stats, field, 0),
                            ),
                        )
                    self._state.stop_reason = stats.stop_reason or self._state.stop_reason
                self._state.state = "error" if self._state.last_error else "idle"
                self._runner = None
                self._state_event()

    def stop(self, mode: Literal["soft", "hard"] = "soft") -> RunStateSnapshot:
        if mode not in ("soft", "hard"):
            raise ValueError("Stop mode must be soft or hard")
        with self._lock:
            if self._state.state not in ("running", "stopping_soft", "stopping_hard"):
                return self.get_state()
            if self._state.state == "stopping_hard":
                return self.get_state()
            self._state.state = "stopping_soft" if mode == "soft" else "stopping_hard"
            self._state.stop_reason = f"{mode}_stop"
            if hasattr(self._runner, "stats"):
                self._runner.stats.stop_reason = f"{mode}_stop"
            if mode == "soft":
                self._soft_stop = True
            else:
                self._post_stop()
            self._emit("log", f"{mode.capitalize()} stop requested")
            self._state_event()
            return self.get_state()

    def get_state(self) -> RunStateSnapshot:
        with self._lock:
            return self._state.model_copy(deep=True)

    def recent_events(self, limit: int = 100) -> list[WebEventMessage]:
        with self._lock:
            return (
                [e.model_copy(deep=True) for e in list(self._events)[-limit:]] if limit > 0 else []
            )

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> asyncio.Queue[WebEventMessage]:
        with self._lock:
            queue: asyncio.Queue[WebEventMessage] = asyncio.Queue(maxsize=self._events.maxlen)
            self._subscribers[queue] = loop
            return queue

    def unsubscribe(self, queue: asyncio.Queue[WebEventMessage]) -> None:
        with self._lock:
            self._subscribers.pop(queue, None)

    def shutdown(self, timeout_sec: float = 2.0) -> None:
        with self._lock:
            self._closed = True
            self.stop("hard")
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout_sec)
