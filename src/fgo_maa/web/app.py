"""Localhost console API. The CLI must bind its ASGI server to 127.0.0.1."""

import asyncio
import base64
import ctypes
import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

import anyio
import cv2
import numpy as np
from fastapi import (
    FastAPI,
    HTTPException,
    Query,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi import Request as FastAPIRequest
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from fgo_maa.controllers import (
    ControllerMode,
    LaunchConfig,
    advance_boot_to_home,
    discover_playcover_windows,
    launch_playcover_app,
    select_fgo_window,
    wait_for_fgo_window,
)
from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
from fgo_maa.domain.game_data import (
    GameDataCatalog,
    ServantFormProfile,
    classify_form_category,
    expand_grand_class_group,
    expand_servant_display_names,
)
from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    OwnedBondCe,
    OwnedServantRecord,
    compute_bond_to_next,
    default_servant_cost,
    find_unknown_capture_servant_ids,
    parse_chaldea_bond_ces_json,
    parse_chaldea_roster_json,
    parse_fgo_capture_response,
)
from fgo_maa.engine.runner import RunnerConfig, connect_live_controller
from fgo_maa.engine.telemetry import TelemetryStore
from fgo_maa.tasks import (
    LotteryConfig,
    LotteryTaskPlugin,
    SkillUpgradeConfig,
    SkillUpgradeTaskPlugin,
    create_default_task_registry,
    parse_skill_target_spec_string,
)
from fgo_maa.vision.support_scanner import (
    SupportLayout720p,
    find_row_anchors,
    load_template_with_mask,
    match_template_score,
)
from fgo_maa.web.coordinator import (
    RunAlreadyActiveError,
    RunCoordinator,
    extract_chaldea_team_metadata,
    resolve_plan_from_source,
)
from fgo_maa.web.presets import PresetStore, RunSettingsStore
from fgo_maa.web.roster_store import (
    RosterStore,
    fetch_atlas_cn_servants,
    parse_atlas_command_codes,
    parse_atlas_mystic_codes,
    parse_atlas_nice_servants,
    sync_atlas_cn_metadata,
)
from fgo_maa.web.schemas import (
    BondCeCatalogItem,
    ChaldeaRosterImportRequest,
    CommandCodeCatalogItem,
    ExpandNamesRequest,
    MasterEquipCatalogItem,
    PlanImportRequest,
    PlanImportResponse,
    PresetConfig,
    RunSettings,
    RunStartRequest,
    RunStopRequest,
    ServantCatalogItem,
    ServantFormInfo,
)
from fgo_maa.web.storage import (
    build_master_database,
    default_storage_config_path,
    load_master_multi_form_profiles,
    migrate_legacy_user_data,
    migrate_user_data_directory,
    normalize_target_user_data_dir,
    read_user_storage_config,
    resolve_active_master_db_dir,
    resolve_default_user_data_dir,
    resolve_storage_layout,
    write_user_storage_config,
)


class TaskDryRunRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    task_name: str
    params: dict[str, Any] = {}


class CeUploadDetectRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    image_base64: str = Field(min_length=16)


class CeTemplateCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1, max_length=40)
    image_base64: str = Field(min_length=16)
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=16)
    h: int = Field(ge=12)
    auto_inset: bool = True


class CeTemplateAutoFetchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1, max_length=60)
    atlas_id: int | None = Field(default=None, ge=1)
    save_name: str = Field(default="", max_length=40)


class StorageMigrateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mode: Literal["default", "custom"] = "custom"
    target_dir: str = Field(default="", max_length=1024)
    strategy: Literal["auto", "migrate", "switch_only"] = "auto"


# Common CN FGO CE nicknames mapped to official CN CE names for auto-template search.
CE_COMMON_ALIASES: dict[str, str] = {
    "黑杯": "黑之圣杯",
    "满破黑杯": "黑之圣杯",
    "宝石": "万华镜",
    "宝石翁": "万华镜",
    "满破宝石": "万华镜",
    "虚数": "虚数魔术",
    "宇宙棱镜": "2030年的碎片",
    "2030": "2030年的碎片",
    "午餐": "迦勒底午餐时光",
    "下午茶": "迦勒底下午茶时光",
    "肖像": "英灵肖像",
    "魔道元帅": "魔道元帅",
    "幻想公主": "幻想公主",
    "苍玉": "苍玉之魔法少女",
    "天之晚餐": "天之晚餐",
    "醉贞": "圣夜的晚餐",
    "相扑": "黄金相扑～岩场～",
    "看板娘": "唠唠叨叨看板娘",
    "看板": "唠唠叨叨看板娘",
    "九首牛魔罗王": "九首牛魔罗王",
    "牛魔王": "九首牛魔罗王",
    "鲤鱼": "遮那王流离谭",
    "捉迷藏": "老成之翁",
    "芙尔摩斯": "名侦探芙尔摩斯",
    "蒙娜丽莎": "蒙娜丽莎",
    "贝拉丽莎": "贝拉丽莎",
    "小达芬奇": "贝拉丽莎",
    "个人训练": "迦勒底午餐时光",
    "魔性菩萨": "魔性菩萨",
    "菩萨": "魔性菩萨",
    "极恶非道": "极恶非道",
    "羁绊礼装": "",
}


def _crop_atlas_equip_face_720p(raw_bytes: bytes) -> np.ndarray:
    """Convert Atlas Academy 150x68 EquipFace PNG into verified 720p inner-art template (37x103)."""
    buf = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise ValueError("无法解码 Atlas 礼装图片")
    h, w = img.shape[:2]
    scale = 1.050
    resized = cv2.resize(
        img,
        (max(16, int(round(w * scale))), max(12, int(round(h * scale)))),
        interpolation=cv2.INTER_AREA,
    )
    rh, rw = resized.shape[:2]
    y0, y1 = int(rh * 0.20), int(rh * 0.72)
    x0, x1 = int(rw * 0.10), int(rw * 0.75)
    crop = resized[y0:y1, x0:x1]
    if crop.shape[0] < 12 or crop.shape[1] < 24:
        raise ValueError("礼装卡面尺寸异常")
    return crop


def _ensure_macos_display_init() -> None:
    if sys.platform == "darwin":
        try:
            ctypes.CDLL(
                "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
            ).CGMainDisplayID()
        except Exception:
            pass


def _decode_base64_bgr(raw: str) -> np.ndarray:
    payload = raw.split(",", 1)[1] if "," in raw else raw
    try:
        data = base64.b64decode(payload, validate=False)
    except Exception as exc:
        raise ValueError(f"Invalid base64 image: {exc}") from exc
    buf = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None or not img.size:
        raise ValueError("Unable to decode PNG/JPG image")
    return img


def _encode_bgr_data_url(img: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("Failed to encode PNG")
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _detect_ce_boxes_on_frame(frame_bgr: np.ndarray, support_dir: Path) -> list[dict[str, Any]]:
    """Detect visible Normal / Grand CE bounding boxes on a 1280x720 support screenshot."""
    confirm_tpl = load_template_with_mask(support_dir / "confirm_setup.png")
    if confirm_tpl is None:
        return []
    grand_tpl = load_template_with_mask(support_dir / "grand_indicator.png")
    anchors = find_row_anchors(frame_bgr, confirm_tpl)
    layout = SupportLayout720p
    h_img, w_img = frame_bgr.shape[:2]
    boxes: list[dict[str, Any]] = []
    for idx, anchor in enumerate(anchors):
        is_grand = False
        if grand_tpl is not None:
            gy0 = max(0, anchor.y + layout.GRAND_INDICATOR_DY_START)
            gy1 = min(h_img, anchor.y + layout.GRAND_INDICATOR_DY_END)
            gx0 = max(0, layout.GRAND_INDICATOR_X)
            gx1 = min(w_img, layout.GRAND_INDICATOR_X + layout.GRAND_INDICATOR_W)
            if gy1 > gy0 and gx1 > gx0:
                is_grand = match_template_score(frame_bgr[gy0:gy1, gx0:gx1], grand_tpl) >= 0.72
        if is_grand:
            ny0 = max(0, anchor.y + layout.GRAND_NORMAL_DY_START)
            ny1 = min(h_img, anchor.y + layout.GRAND_NORMAL_DY_END)
            if ny1 - ny0 >= 30:
                boxes.append(
                    {
                        "label": f"第{idx + 1}行 · 冠位通常礼装",
                        "row_index": idx,
                        "slot_kind": "grand_normal",
                        "x": layout.GRAND_CE_X,
                        "y": ny0,
                        "w": layout.GRAND_CE_W,
                        "h": ny1 - ny0,
                    }
                )
            ry0 = max(0, anchor.y + layout.GRAND_REWARD_DY_START)
            ry1 = min(h_img, anchor.y + layout.GRAND_REWARD_DY_END)
            if ry1 - ry0 >= 30:
                boxes.append(
                    {
                        "label": f"第{idx + 1}行 · 冠位奖励礼装",
                        "row_index": idx,
                        "slot_kind": "grand_reward",
                        "x": layout.GRAND_CE_X,
                        "y": ry0,
                        "w": layout.GRAND_CE_W,
                        "h": ry1 - ry0,
                    }
                )
        else:
            cy0 = max(0, anchor.y + layout.CE_DY_START)
            cy1 = min(h_img, anchor.y + layout.CE_DY_END)
            if cy1 - cy0 >= 30:
                boxes.append(
                    {
                        "label": f"第{idx + 1}行 · 概念礼装",
                        "row_index": idx,
                        "slot_kind": "normal",
                        "x": layout.CE_BOX_X,
                        "y": cy0,
                        "w": layout.CE_BOX_W,
                        "h": cy1 - cy0,
                    }
                )
    return boxes


def _probe(custom_port: int | None = None) -> dict[str, Any]:
    result = {"connected": False, "window_title": "", "playtools_address": "", "error": ""}
    try:
        window = select_fgo_window(discover_playcover_windows())
        if window:
            addr = f"localhost:{custom_port}" if custom_port else (window.playtools_address or "")
            result.update(
                connected=True,
                window_title=window.window_title,
                playtools_address=addr,
            )
    except Exception as exc:
        result["error"] = str(exc)
    return result


class _LocalOnly:
    """Reject non-loopback peers and browser origins, including WebSockets."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = dict(scope.get("headers", []))
            raw_host = headers.get(b"host", b"").decode()
            try:
                host = urlsplit(f"http://{raw_host}").hostname or ""
            except ValueError:
                host = ""
            peer = (scope.get("client") or ("", 0))[0]
            # testclient is Starlette's in-process transport, never a network peer.
            local = {"127.0.0.1", "::1", "localhost", "testclient", "testserver"}
            origin = headers.get(b"origin")
            try:
                origin_ok = origin is None or urlsplit(origin.decode()).hostname in local
            except ValueError:
                origin_ok = False
            if peer not in {"127.0.0.1", "::1", "testclient"} or host not in local or not origin_ok:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await JSONResponse({"detail": "Localhost only"}, status_code=403)(
                        scope,
                        receive,
                        send,
                    )
                return
        await self.app(scope, receive, send)


def create_app(
    project_root: Path | None = None,
    *,
    master_db_dir: Path | None = None,
    user_data_dir: Path | None = None,
    storage_config_path: Path | None = None,
    telemetry_db: Path | None = None,
    presets_path: Path | None = None,
    run_settings_path: Path | None = None,
    roster_db: Path | str | None = None,
    log_dir: Path | None = None,
    static_dir: Path | None = None,
    runner_factory: Callable[[RunnerConfig], Any] | None = None,
    probe_fn: Callable[[], dict[str, Any]] | None = None,
    atlas_fetcher: Callable[[str], Any] | None = None,
    auto_shutdown_grace_sec: float | None = None,
    auto_shutdown_startup_timeout_sec: float = 45.0,
    on_auto_shutdown: Callable[[], None] | None = None,
) -> FastAPI:
    root = (project_root or Path(".")).resolve()
    use_default_cfg = (
        storage_config_path is None
        and user_data_dir is None
        and str(roster_db) != ":memory:"
        and (
            getattr(sys, "frozen", False)
            or (
                root.name == "source"
                and ((root.parent / "user_data").is_dir() or (root.parent / "AGENTS.md").is_file())
            )
        )
    )
    active_storage_cfg_path: Path | None = (
        storage_config_path
        if storage_config_path is not None
        else (default_storage_config_path() if use_default_cfg else None)
    )
    layout = resolve_storage_layout(
        root,
        master_db_dir=master_db_dir,
        user_data_dir=user_data_dir,
        storage_config_path=active_storage_cfg_path,
        roster_db=roster_db,
        presets_path=presets_path,
        run_settings_path=run_settings_path,
        telemetry_db=telemetry_db,
        log_dir=log_dir,
    )
    migrated_files = migrate_legacy_user_data(layout)

    if static_dir is None:
        meipass = getattr(sys, "_MEIPASS", None)
        frozen_static = Path(meipass) / "fgo_maa" / "web" / "static" if meipass else None
        if frozen_static is not None and frozen_static.is_dir():
            static_dir = frozen_static
        else:
            static_dir = Path(__file__).resolve().parent / "static"

    # Load offline Master DB first (shareable, zero-network);
    # prefer writable user_data/master_cache when newer than bundled database/master;
    # fallback to legacy refs/BBC + data/atlas_cn.
    bbc_svt_file = root / "refs/BBC/BBchannel/servant_info_CH.json"
    bbc_mc_file = root / "refs/BBC/BBchannel/master_info.json"

    def _active_master_dir() -> Path:
        return resolve_active_master_db_dir(layout)

    def _resolve_master_file(filename: str) -> Path:
        active_file = _active_master_dir() / filename
        if active_file.is_file():
            return active_file
        return layout.master_db_dir / filename

    def _load_catalog() -> GameDataCatalog:
        svts_file = _resolve_master_file("servants.json")
        mcs_file = _resolve_master_file("master_equips.json")
        if svts_file.is_file():
            return GameDataCatalog.from_master_db_files(
                svts_file,
                mcs_file if mcs_file.is_file() else None,
            )
        return GameDataCatalog.from_bbchannel_files(
            bbc_svt_file if bbc_svt_file.is_file() else None,
            bbc_mc_file if bbc_mc_file.is_file() else None,
        )

    catalog = _load_catalog()

    presets = PresetStore(layout.presets_path)
    run_settings_store = RunSettingsStore(layout.run_settings_path)
    actual_roster_db: Path | str = ":memory:" if str(roster_db) == ":memory:" else layout.roster_db
    roster_store = RosterStore(actual_roster_db)

    atlas_dir = root / "data/atlas_cn"
    atlas_servants_by_sn: dict[str, dict[str, Any]] = {}
    atlas_servants_by_name: dict[str, dict[str, Any]] = {}
    atlas_master_equips: list[MasterEquipCatalogItem] = []
    atlas_command_codes: list[CommandCodeCatalogItem] = []
    master_equips_catalog: list[dict[str, Any]] = []
    multi_form_profiles: tuple[ServantFormProfile, ...] = ()
    master_meta: dict[str, Any] = {}

    def _hydrate_master_and_atlas(*, reload_catalog: bool = False) -> None:
        nonlocal catalog
        nonlocal atlas_servants_by_sn, atlas_servants_by_name
        nonlocal atlas_master_equips, atlas_command_codes, master_equips_catalog
        nonlocal multi_form_profiles, master_meta

        active_dir = _active_master_dir()
        master_svts_file = _resolve_master_file("servants.json")
        master_mcs_file = _resolve_master_file("master_equips.json")
        master_ccs_file = _resolve_master_file("command_codes.json")
        master_eqs_file = _resolve_master_file("equips.json")
        master_meta_file = _resolve_master_file("meta.json")

        if reload_catalog:
            catalog = _load_catalog()
            app.state.catalog = catalog
            coordinator.update_catalog(catalog)

        multi_form_profiles = load_master_multi_form_profiles(active_dir)
        if not multi_form_profiles and active_dir != layout.master_db_dir:
            multi_form_profiles = load_master_multi_form_profiles(layout.master_db_dir)
        if master_meta_file.is_file():
            try:
                master_meta = json.loads(master_meta_file.read_text(encoding="utf-8"))
            except Exception:
                master_meta = {}

        if master_svts_file.is_file():
            try:
                raw_svts = json.loads(master_svts_file.read_text(encoding="utf-8"))
                if isinstance(raw_svts, list):
                    parsed = {str(item["sn"]): item for item in raw_svts if item.get("sn")}
                    atlas_servants_by_sn = parsed
                    atlas_servants_by_name = {
                        v["name"]: v for v in parsed.values() if v.get("name")
                    }
                    # Bind public master metadata purely in memory so user_data/roster.db
                    # stays strictly personal-specific with zero duplicated public rows.
                    if atlas_fetcher is None or reload_catalog:
                        roster_store.set_master_metadata(parsed)
            except Exception:
                pass
        else:
            compact_file = atlas_dir / "compact_servants.json"
            svt_file = atlas_dir / "nice_servant.json"
            if compact_file.is_file():
                try:
                    parsed = json.loads(compact_file.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        atlas_servants_by_sn = parsed
                        atlas_servants_by_name = {
                            v["name"]: v for v in parsed.values() if v.get("name")
                        }
                        if atlas_fetcher is None and roster_store.atlas_meta_count() == 0:
                            roster_store.upsert_atlas_metadata(parsed)
                except Exception:
                    pass
            elif svt_file.is_file():
                try:
                    parsed = parse_atlas_nice_servants(
                        json.loads(svt_file.read_text(encoding="utf-8"))
                    )
                    atlas_servants_by_sn = parsed
                    atlas_servants_by_name = {
                        v["name"]: v for v in parsed.values() if v.get("name")
                    }
                    compact_file.write_text(
                        json.dumps(parsed, ensure_ascii=False), encoding="utf-8"
                    )
                    if atlas_fetcher is None and (
                        roster_store.atlas_meta_count() == 0
                        or (
                            any(v.get("trait_variants") for v in parsed.values())
                            and roster_store.atlas_variant_count() == 0
                        )
                        or (
                            any(v.get("bond_growth") for v in parsed.values())
                            and roster_store.atlas_bond_growth_count() == 0
                        )
                    ):
                        roster_store.upsert_atlas_metadata(parsed)
                except Exception:
                    pass

        if master_mcs_file.is_file():
            try:
                raw_mcs = json.loads(master_mcs_file.read_text(encoding="utf-8"))
                atlas_master_equips = [
                    MasterEquipCatalogItem(
                        **item,
                        has_order_change="order_change" in (item.get("skill_target_kinds") or ()),
                    )
                    for item in raw_mcs
                ]
            except Exception:
                pass
        elif (atlas_dir / "nice_mystic_code.json").is_file():
            try:
                raw_mcs = parse_atlas_mystic_codes(
                    json.loads((atlas_dir / "nice_mystic_code.json").read_text(encoding="utf-8"))
                )
                atlas_master_equips = [
                    MasterEquipCatalogItem(
                        **item,
                        has_order_change="order_change" in (item.get("skill_target_kinds") or ()),
                    )
                    for item in raw_mcs
                ]
            except Exception:
                pass

        if master_ccs_file.is_file():
            try:
                atlas_command_codes = [
                    CommandCodeCatalogItem(**item)
                    for item in json.loads(master_ccs_file.read_text(encoding="utf-8"))
                ]
            except Exception:
                pass
        elif (atlas_dir / "nice_command_code.json").is_file():
            try:
                atlas_command_codes = [
                    CommandCodeCatalogItem(**item)
                    for item in parse_atlas_command_codes(
                        json.loads(
                            (atlas_dir / "nice_command_code.json").read_text(encoding="utf-8")
                        )
                    )
                ]
            except Exception:
                pass

        if master_eqs_file.is_file():
            try:
                loaded_eqs = json.loads(master_eqs_file.read_text(encoding="utf-8"))
                if isinstance(loaded_eqs, list):
                    master_equips_catalog = loaded_eqs
            except Exception:
                pass

    _hydrate_master_and_atlas()

    coordinator = RunCoordinator(
        project_root=root,
        telemetry_db=layout.telemetry_db,
        log_dir=layout.log_dir,
        support_templates_dir=layout.user_data_dir / "support_templates",
        master_ce_templates_dir=layout.master_ce_templates_dir,
        catalog=catalog,
        roster_store=roster_store,
        runner_factory=runner_factory,
    )

    launch_lock = threading.Lock()
    launch_stop_event = threading.Event()
    launch_state: dict[str, Any] = {
        "status": "idle",
        "message": "",
        "entered_home": False,
        "taps_sent": 0,
        "confirmations_clicked": 0,
        "matched_keyword": "",
    }

    ws_lifecycle = {
        "active": 0,
        "had_client": False,
        "last_disconnect_mono": 0.0,
        "shutdown_triggered": False,
    }

    async def _watch_browser_lifecycle() -> None:
        started_mono = time.monotonic()
        grace = float(auto_shutdown_grace_sec or 0.0)
        while not ws_lifecycle["shutdown_triggered"]:
            await asyncio.sleep(0.35)
            now = time.monotonic()
            if ws_lifecycle["active"] > 0:
                continue
            if ws_lifecycle["had_client"]:
                if now - ws_lifecycle["last_disconnect_mono"] >= grace:
                    ws_lifecycle["shutdown_triggered"] = True
                    await asyncio.to_thread(coordinator.stop, "hard")
                    if on_auto_shutdown is not None:
                        on_auto_shutdown()
                    return
            elif now - started_mono >= auto_shutdown_startup_timeout_sec:
                ws_lifecycle["shutdown_triggered"] = True
                if on_auto_shutdown is not None:
                    on_auto_shutdown()
                return

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        watcher: asyncio.Task[None] | None = None
        if auto_shutdown_grace_sec is not None and auto_shutdown_grace_sec >= 0:
            watcher = asyncio.create_task(_watch_browser_lifecycle())
        try:
            yield
        finally:
            if watcher is not None:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
            launch_stop_event.set()
            await asyncio.to_thread(coordinator.shutdown)
            roster_store.close()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(_LocalOnly)
    app.state.coordinator = coordinator
    app.state.presets = presets
    app.state.run_settings = run_settings_store
    app.state.roster = roster_store
    app.state.catalog = catalog
    app.state.storage = layout
    app.state.ws_lifecycle = ws_lifecycle

    def summary() -> dict[str, Any]:
        db_path = layout.telemetry_db
        with TelemetryStore(db_path if db_path.exists() else ":memory:") as store:
            return store.get_global_stats().model_dump(mode="json")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "0.1.0"}

    def _build_storage_info() -> dict[str, Any]:
        active_master = _active_master_dir()
        default_ud = resolve_default_user_data_dir(root).resolve()
        cfg = (
            read_user_storage_config(active_storage_cfg_path)
            if active_storage_cfg_path is not None
            else {}
        )
        configured = bool(cfg.get("configured")) if active_storage_cfg_path is not None else True
        has_default_data = (default_ud / "roster.db").is_file() or (
            default_ud / "presets.json"
        ).is_file()
        return {
            "framework_root": str(layout.framework_root),
            "master_db_dir": str(active_master),
            "bundled_master_db_dir": str(layout.master_db_dir),
            "master_cache_dir": str(layout.master_cache_dir),
            "master_db_ready": _resolve_master_file("servants.json").is_file(),
            "master_meta": master_meta,
            "user_data_dir": str(layout.user_data_dir),
            "default_user_data_dir": str(default_ud),
            "storage_configured": configured,
            "needs_storage_setup": (active_storage_cfg_path is not None and not configured),
            "has_existing_default_data": has_default_data,
            "files": {
                "roster_db": str(actual_roster_db),
                "presets_json": str(layout.presets_path),
                "run_settings_json": str(layout.run_settings_path),
                "telemetry_db": str(layout.telemetry_db),
                "log_dir": str(layout.log_dir),
            },
            "migrated_legacy_files": migrated_files,
        }

    @app.get("/api/system/storage")
    def system_storage():
        return _build_storage_info()

    @app.post("/api/system/storage/pick-folder")
    def pick_storage_folder():
        if sys.platform != "darwin":
            raise HTTPException(400, "当前仅支持在 macOS 上调起原生文件夹选择器")
        script = (
            'try\n'
            '  POSIX path of (choose folder with prompt "选择 FGO-MAA 个人数据存放文件夹")\n'
            'on error number -128\n'
            '  return "__CANCELLED__"\n'
            'end try'
        )
        try:
            proc = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
        except Exception as exc:
            raise HTTPException(500, f"调起访达选择器失败：{exc}") from exc
        out = (proc.stdout or "").strip()
        if proc.returncode != 0 or out == "__CANCELLED__" or not out:
            return {"cancelled": True, "path": "", "resolved_user_data_dir": ""}
        chosen = Path(out).expanduser().resolve()
        resolved = normalize_target_user_data_dir(chosen)
        return {
            "cancelled": False,
            "path": str(chosen),
            "resolved_user_data_dir": str(resolved),
        }

    @app.post("/api/system/storage/migrate")
    def migrate_storage(req: StorageMigrateRequest):
        nonlocal layout, presets, run_settings_store, roster_store, actual_roster_db, anomaly_dirs
        if coordinator.get_state().state != "idle":
            raise HTTPException(409, "自动刷本运行中，请先停机后再更改或迁移个人数据目录")
        if str(actual_roster_db) == ":memory:":
            raise HTTPException(400, "内存测试模式不支持迁移个人数据目录")

        default_ud = resolve_default_user_data_dir(root).resolve()
        if req.mode == "default":
            target_dir = default_ud
        else:
            raw_target = req.target_dir.strip()
            if not raw_target:
                raise HTTPException(400, "请先选择或填写目标文件夹路径")
            target_dir = normalize_target_user_data_dir(raw_target)

        old_dir = layout.user_data_dir.resolve()
        forbidden = [layout.master_db_dir]
        if layout.framework_root.resolve() != default_ud.parent.resolve():
            forbidden.append(layout.framework_root)
        # Close SQLite cleanly before WAL-consistent backup copy, then rebind immediately.
        roster_store.close()
        try:
            mig_res = migrate_user_data_directory(
                old_dir,
                target_dir,
                forbidden_roots=forbidden,
                strategy=req.strategy,
            )
            new_layout = resolve_storage_layout(
                root,
                master_db_dir=layout.master_db_dir,
                user_data_dir=target_dir,
            )
            new_layout.user_data_dir.mkdir(parents=True, exist_ok=True)
            new_layout.log_dir.mkdir(parents=True, exist_ok=True)
            if active_storage_cfg_path is not None:
                write_user_storage_config(
                    new_layout.user_data_dir,
                    config_path=active_storage_cfg_path,
                )
            layout = new_layout
            actual_roster_db = layout.roster_db
            roster_store = RosterStore(actual_roster_db)
            presets = PresetStore(layout.presets_path)
            run_settings_store = RunSettingsStore(layout.run_settings_path)
            anomaly_dirs = [layout.log_dir / "anomalies"]
            coordinator.update_storage_paths(
                telemetry_db=layout.telemetry_db,
                log_dir=layout.log_dir,
                support_templates_dir=layout.user_data_dir / "support_templates",
                roster_store=roster_store,
            )
            app.state.storage = layout
            app.state.roster = roster_store
            app.state.presets = presets
            app.state.run_settings = run_settings_store
            _hydrate_master_and_atlas(reload_catalog=True)
        except ValueError as exc:
            roster_store = RosterStore(actual_roster_db)
            coordinator.update_storage_paths(
                telemetry_db=layout.telemetry_db,
                log_dir=layout.log_dir,
                support_templates_dir=layout.user_data_dir / "support_templates",
                roster_store=roster_store,
            )
            _hydrate_master_and_atlas(reload_catalog=False)
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            roster_store = RosterStore(actual_roster_db)
            coordinator.update_storage_paths(
                telemetry_db=layout.telemetry_db,
                log_dir=layout.log_dir,
                support_templates_dir=layout.user_data_dir / "support_templates",
                roster_store=roster_store,
            )
            _hydrate_master_and_atlas(reload_catalog=False)
            raise HTTPException(500, f"迁移个人数据失败：{exc}") from exc

        return {
            **mig_res,
            "storage": _build_storage_info(),
        }

    @app.get("/api/status")
    def status():
        try:
            custom_port = run_settings_store.get().playtools_port
            device = probe_fn() if probe_fn is not None else _probe(custom_port)
        except Exception as exc:
            device = {
                "connected": False,
                "window_title": "",
                "playtools_address": "",
                "error": str(exc),
            }
        return {"run": coordinator.get_state(), "device": device, "telemetry": summary()}

    @app.get("/api/events")
    def events(limit: int = Query(default=100, ge=0)):
        return coordinator.recent_events(limit)

    @app.get("/api/run-settings")
    def get_run_settings():
        return run_settings_store.get()

    @app.put("/api/run-settings")
    def save_run_settings(settings: RunSettings):
        return run_settings_store.save(settings)

    @app.post("/api/run/start")
    def start(req: RunStartRequest):
        preset = req.config
        if req.preset_id is not None:
            preset = presets.get(req.preset_id)
            if preset is None:
                raise HTTPException(404, "Preset not found")
        if preset is None:
            raise HTTPException(422, "Provide preset_id or config")
        effective_run_settings = req.run_settings
        if effective_run_settings is None and req.preset_id is not None:
            effective_run_settings = run_settings_store.get()
        try:
            return coordinator.start(preset, run_settings=effective_run_settings, entry=req.entry)
        except RunAlreadyActiveError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/run/stop")
    def stop(req: RunStopRequest):
        if req.mode == "hard":
            launch_stop_event.set()
        return coordinator.stop(req.mode)

    @app.post("/api/plans/import")
    def import_plan(req: PlanImportRequest):
        try:
            detected, plan = resolve_plan_from_source(req.source_type, req.content, catalog=catalog)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        team_servants, master_equip = extract_chaldea_team_metadata(
            req.source_type, req.content, catalog=catalog
        )
        turns = [turn for wave in plan.waves for turn in wave.turns]
        return PlanImportResponse(
            detected_format=detected,
            plan=plan.model_dump(mode="json"),
            summary={
                "name": plan.name,
                "wave_count": len(plan.waves),
                "turn_count": len(turns),
                "action_count": sum(len(turn.actions) for turn in turns),
            },
            team_servants=team_servants,
            master_equip=master_equip,
        )

    @app.get("/api/catalog/master-equips")
    def master_equips():
        if atlas_master_equips:
            return atlas_master_equips
        return [
            MasterEquipCatalogItem(
                sn=str(item.sn),
                name=item.name,
                skill_names=list(item.skill_names),
                skill_target_kinds=[k.value for k in item.skill_target_kinds],
                has_order_change=any(k.value == "order_change" for k in item.skill_target_kinds),
            )
            for item in catalog.master_equips
        ]

    @app.get("/api/catalog/command-codes")
    def command_codes(q: str = "", limit: int = Query(default=60, ge=0)):
        query = q.strip().casefold()
        items = (
            [c for c in atlas_command_codes if query in c.name.casefold() or query in c.id]
            if query
            else atlas_command_codes
        )
        return sorted(items, key=lambda c: (-c.rarity, c.id))[:limit]

    @app.get("/api/catalog/servants")
    def servants(
        response: Response,
        q: str = "",
        sn: str = "",
        servant_class: str = "",
        rarity: int | None = Query(default=None, ge=0, le=5),
        owned_only: bool = False,
        bond_min: int | None = Query(default=None, ge=0, le=15),
        bond_max: int | None = Query(default=None, ge=0, le=15),
        bond_capped: bool | None = None,
        form_category: str = "",
        sort: str = "featured",
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=30, ge=0, le=600),
    ):
        forms_by_sn: dict[str, list[ServantFormProfile]] = {}
        for form in multi_form_profiles:
            forms_by_sn.setdefault(form.sn, []).append(form)
        known = set(forms_by_sn.keys())

        def _cno(item: Any) -> int:
            cno = getattr(item, "collection_no", 0) or 0
            if cno:
                return int(cno)
            info = atlas_servants_by_sn.get(item.sn)
            return int(info.get("collection_no") or 0) if info else 0

        def _sn_num(sn_val: str) -> int:
            try:
                return int(sn_val)
            except ValueError:
                return 0

        sn_clean = sn.strip()
        if sn_clean:
            found = catalog.get_by_sn(sn_clean)
            candidates = [found] if found is not None else []
            single_rec = roster_store.get_servant(sn_clean) if found is not None else None
            roster_map = {single_rec.sn: single_rec} if single_rec is not None else {}
        else:
            roster_map = {rec.sn: rec for rec in roster_store.list_servants()}
            if q.strip():
                exact = catalog.get_by_sn(q.strip())
                searched = list(catalog.search_servants(q, limit=600))
                if exact is not None and all(s.sn != exact.sn for s in searched):
                    searched = [exact, *searched]
                candidates = searched
            else:
                candidates = list(catalog.servants)

        def _bond_growth_for(item_sn: str, owned_rec: OwnedServantRecord | None) -> tuple[int, ...]:
            if owned_rec is not None and owned_rec.bond_growth:
                return owned_rec.bond_growth
            info = atlas_servants_by_sn.get(item_sn)
            raw_bg = info.get("bond_growth") if info else None
            return tuple(int(x) for x in raw_bg) if raw_bg else ()

        # Apply optional class / rarity / ownership / bond / form_category filters
        allowed_class_set: set[str] = set()
        if servant_class.strip():
            for token in servant_class.split(","):
                for exp in expand_grand_class_group(token):
                    allowed_class_set.add(exp.casefold())

        filtered: list[
            tuple[Any, OwnedServantRecord | None, list[ServantFormProfile], str, int | None]
        ] = []
        for item in candidates:
            if allowed_class_set:
                ic = item.servant_class.casefold()
                if ic not in allowed_class_set:
                    continue
            if rarity is not None and item.rarity != rarity:
                continue
            owned_rec = roster_map.get(item.sn)
            is_owned = bool(owned_rec and owned_rec.owned)
            if owned_only and not is_owned:
                continue
            b_lv = owned_rec.bond_level if owned_rec else 0
            b_cap = bool(owned_rec and (owned_rec.bond_capped or owned_rec.bond_level >= 15))
            if bond_min is not None and b_lv < bond_min:
                continue
            if bond_max is not None and b_lv > bond_max:
                continue
            if bond_capped is not None and b_cap != bond_capped:
                continue
            item_forms = forms_by_sn.get(item.sn, [])
            cat = classify_form_category(item_forms)
            if form_category:
                if form_category == "distinct_kit" and not cat.startswith("distinct_kit"):
                    continue
                elif form_category == "multi_form" and cat == "normal":
                    continue
                elif form_category not in {"distinct_kit", "multi_form"} and cat != form_category:
                    continue
            b_pts = owned_rec.bond_points if owned_rec else 0
            bg = _bond_growth_for(item.sn, owned_rec)
            b_next = compute_bond_to_next(b_lv, b_pts, bg) if is_owned else None
            filtered.append((item, owned_rec, item_forms, cat, b_next))

        # Deterministic ordering (preserve search relevance when q is set and sort is default)
        if sort == "id_desc":
            filtered.sort(
                key=lambda row: (
                    _cno(row[0]) == 0,
                    -_cno(row[0]),
                    -_sn_num(row[0].sn),
                    row[0].sn,
                )
            )
        elif sort == "bond_desc":
            filtered.sort(
                key=lambda row: (
                    not bool(row[1] and row[1].owned),
                    -(row[1].bond_level if row[1] else 0),
                    -(row[1].bond_points if row[1] else 0),
                    _cno(row[0]) == 0,
                    _cno(row[0]),
                    row[0].sn,
                )
            )
        elif sort == "bond_asc":
            filtered.sort(
                key=lambda row: (
                    not bool(row[1] and row[1].owned),
                    row[1].bond_level if row[1] else 0,
                    row[1].bond_points if row[1] else 0,
                    _cno(row[0]) == 0,
                    _cno(row[0]),
                    row[0].sn,
                )
            )
        elif sort == "bond_next_asc":
            filtered.sort(
                key=lambda row: (
                    not bool(row[1] and row[1].owned),
                    row[4] is None or row[4] == 0 or bool(row[1] and row[1].bond_capped),
                    row[4] if (row[4] is not None and row[4] > 0) else 999_999_999,
                    -(row[1].bond_level if row[1] else 0),
                    _cno(row[0]) == 0,
                    _cno(row[0]),
                    row[0].sn,
                )
            )
        elif sort == "rarity":
            filtered.sort(
                key=lambda row: (-row[0].rarity, _cno(row[0]) == 0, _cno(row[0]), row[0].sn)
            )
        elif sort == "featured" and not q.strip():
            filtered.sort(
                key=lambda row: (
                    row[0].sn not in known,
                    -row[0].rarity,
                    _cno(row[0]),
                    row[0].sn,
                )
            )
        elif not q.strip() or sort == "id_asc":
            filtered.sort(
                key=lambda row: (_cno(row[0]) == 0, _cno(row[0]), _sn_num(row[0].sn), row[0].sn)
            )

        response.headers["X-Total-Count"] = str(len(filtered))
        page_items = filtered[offset : offset + limit] if limit > 0 else []

        result = []
        for item, owned_rec, item_forms, cat, b_next in page_items:
            forms = [ServantFormInfo(**form.model_dump()) for form in item_forms]
            atlas_info = atlas_servants_by_sn.get(item.sn) or atlas_servants_by_name.get(item.name)
            base_dump = item.model_dump()
            if (
                not base_dump.get("collection_no")
                and atlas_info
                and atlas_info.get("collection_no")
            ):
                base_dump["collection_no"] = int(atlas_info["collection_no"])
            if atlas_info:
                if atlas_info.get("skill_names"):
                    base_dump["skill_names"] = atlas_info["skill_names"]
                if atlas_info.get("skill_target_kinds"):
                    base_dump["skill_target_kinds"] = atlas_info["skill_target_kinds"]
            cost = (
                owned_rec.cost
                if owned_rec is not None
                else int(
                    atlas_info.get("cost", default_servant_cost(item.rarity, item.sn))
                    if atlas_info
                    else default_servant_cost(item.rarity, item.sn)
                )
            )
            np_names_list: list[str] = list(
                atlas_info.get("np_names", []) if atlas_info else []
            )
            for form in forms:
                for np_nm in form.np_names:
                    if np_nm and np_nm not in np_names_list:
                        np_names_list.append(np_nm)
            result.append(
                ServantCatalogItem(
                    **base_dump,
                    cost=cost,
                    np_names=np_names_list,
                    avatar_url=atlas_info.get("avatar_url", "") if atlas_info else "",
                    skill_icons=atlas_info.get("skill_icons", []) if atlas_info else [],
                    forms=forms,
                    has_distinct_kits=any(form.distinct_kit for form in forms),
                    form_category=cat,
                    owned=bool(owned_rec and owned_rec.owned),
                    bond_level=owned_rec.bond_level if owned_rec else 0,
                    bond_capped=owned_rec.bond_capped if owned_rec else False,
                    bond_points=owned_rec.bond_points if owned_rec else 0,
                    bond_limit=owned_rec.bond_limit if owned_rec else 10,
                    bond_to_next=b_next,
                )
            )
        return result

    @app.post("/api/support/expand-names")
    def expand_names(req: ExpandNamesRequest):
        return {
            "expanded": req.servant_names
            if req.exact
            else expand_servant_display_names(
                req.servant_names,
                np_names=req.np_names,
                catalog=catalog,
                profiles=multi_form_profiles,
            )
        }

    # --- Support CE Image Templates (Built-in Master DB + Personal Custom) ---
    support_asset_dir = root / "assets" / "resource" / "server" / "cn" / "image" / "support"

    def _safe_ce_name(raw_name: str) -> str:
        cleaned = raw_name.strip()
        if (
            not cleaned
            or len(cleaned) > 40
            or "/" in cleaned
            or "\\" in cleaned
            or ".." in cleaned
            or "\x00" in cleaned
        ):
            raise HTTPException(400, "礼装名称不能为空且不能包含路径分隔符")
        return cleaned

    @app.get("/api/support/ce-templates")
    def list_ce_templates():
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        # 1. Personal custom templates (highest priority)
        if layout.user_ce_templates_dir.is_dir():
            for path in sorted(layout.user_ce_templates_dir.glob("*.png")):
                if path.is_symlink() or not path.is_file():
                    continue
                nm = path.stem
                seen.add(nm)
                items.append(
                    {
                        "name": nm,
                        "source": "custom",
                        "category": "custom",
                        "image_url": f"/api/support/ce-templates/image/custom/{quote(path.name)}",
                    }
                )
        # 2. Built-in offline Master DB templates
        index_meta: dict[str, dict[str, Any]] = {}
        index_file = layout.master_ce_templates_dir / "index.json"
        if index_file.is_file():
            try:
                for entry in json.loads(index_file.read_text(encoding="utf-8")):
                    if isinstance(entry, dict) and entry.get("name"):
                        index_meta[str(entry["name"])] = entry
            except Exception:
                pass
        if layout.master_ce_templates_dir.is_dir():
            # Preserve index.json order first, then any extra PNGs
            ordered_names = list(index_meta.keys()) + [
                p.stem
                for p in sorted(layout.master_ce_templates_dir.glob("*.png"))
                if p.stem not in index_meta
            ]
            for nm in ordered_names:
                path = layout.master_ce_templates_dir / f"{nm}.png"
                if nm in seen or not path.is_file() or path.is_symlink():
                    continue
                seen.add(nm)
                meta_e = index_meta.get(nm, {})
                items.append(
                    {
                        "name": nm,
                        "source": "builtin",
                        "category": str(meta_e.get("category", "bond")),
                        "image_url": f"/api/support/ce-templates/image/builtin/{quote(path.name)}",
                    }
                )
        return items

    @app.get("/api/support/ce-templates/image/{source}/{filename}")
    def get_ce_template_image(source: str, filename: str):
        if source not in {"builtin", "custom"}:
            raise HTTPException(404, "Invalid template source")
        if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".png"):
            raise HTTPException(400, "Invalid filename")
        base_dir = (
            layout.user_ce_templates_dir if source == "custom" else layout.master_ce_templates_dir
        )
        path = base_dir / filename
        if not path.is_file() or path.is_symlink():
            raise HTTPException(404, "Template not found")
        return FileResponse(path, media_type="image/png")

    @app.post("/api/support/ce-templates/capture")
    def capture_support_for_ce():
        _ensure_macos_display_init()
        try:
            custom_port = run_settings_store.get().playtools_port
            addr = f"localhost:{custom_port}" if custom_port else None
            ctrl, _ = connect_live_controller(mode=ControllerMode.HYBRID, playtools_address=addr)
            if not ctrl.post_screencap().wait().succeeded or ctrl.cached_image is None:
                raise RuntimeError("截取游戏画面失败")
            frame = ctrl.cached_image
            if frame.shape[1] != 1280 or frame.shape[0] != 720:
                frame = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
            boxes = _detect_ce_boxes_on_frame(frame, support_asset_dir)
            return {
                "image_base64": _encode_bgr_data_url(frame),
                "width": int(frame.shape[1]),
                "height": int(frame.shape[0]),
                "detected_boxes": boxes,
            }
        except Exception as exc:
            raise HTTPException(502, f"获取游戏画面失败：{exc}") from exc

    @app.post("/api/support/ce-templates/detect-upload")
    def detect_uploaded_support_for_ce(req: CeUploadDetectRequest):
        try:
            frame = _decode_base64_bgr(req.image_base64)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        h, w = frame.shape[:2]
        if w > 0 and h > 0 and (w != 1280 or h != 720):
            ratio = w / h
            if abs(ratio - 16.0 / 9.0) <= 0.08:
                frame = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
        boxes = _detect_ce_boxes_on_frame(frame, support_asset_dir)
        return {
            "image_base64": _encode_bgr_data_url(frame),
            "width": int(frame.shape[1]),
            "height": int(frame.shape[0]),
            "detected_boxes": boxes,
        }

    @app.post("/api/support/ce-templates/create")
    def create_custom_ce_template(req: CeTemplateCreateRequest):
        clean_name = _safe_ce_name(req.name)
        try:
            frame = _decode_base64_bgr(req.image_base64)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        h_img, w_img = frame.shape[:2]
        x0 = max(0, min(w_img - 1, req.x))
        y0 = max(0, min(h_img - 1, req.y))
        x1 = max(x0 + 1, min(w_img, req.x + req.w))
        y1 = max(y0 + 1, min(h_img, req.y + req.h))
        crop = frame[y0:y1, x0:x1]
        if req.auto_inset and crop.shape[0] >= 36 and crop.shape[1] >= 80:
            ch, cw = crop.shape[:2]
            # Trim outer frame & right MLB star so template matches both MLB and non-MLB rows.
            ix0, ix1 = int(cw * 0.10), int(cw * 0.76)
            iy0, iy1 = int(ch * 0.16), int(ch * 0.80)
            if ix1 - ix0 >= 24 and iy1 - iy0 >= 16:
                crop = crop[iy0:iy1, ix0:ix1]
        if crop.shape[0] < 10 or crop.shape[1] < 16:
            raise HTTPException(400, "框选区域过小，无法生成礼装模板")
        layout.user_ce_templates_dir.mkdir(parents=True, exist_ok=True)
        out_path = layout.user_ce_templates_dir / f"{clean_name}.png"
        if not cv2.imwrite(str(out_path), crop):
            raise HTTPException(500, "保存礼装模板失败")
        return {
            "name": clean_name,
            "source": "custom",
            "category": "custom",
            "width": int(crop.shape[1]),
            "height": int(crop.shape[0]),
            "image_url": f"/api/support/ce-templates/image/custom/{quote(out_path.name)}",
        }

    @app.get("/api/support/ce-catalog")
    def search_ce_catalog(q: str = "", limit: int = Query(default=20, ge=1, le=50)):
        raw_q = q.strip()
        if not raw_q:
            # Return top 5-star non-bond CEs as quick suggestions
            top = [e for e in master_equips_catalog if e.get("rarity", 0) >= 5][:limit]
            return top
        mapped = CE_COMMON_ALIASES.get(raw_q, "")
        q_norm = raw_q.casefold()
        m_norm = mapped.casefold() if mapped else ""

        def _score(entry: dict[str, Any]) -> int:
            nm = str(entry.get("name", "")).casefold()
            eid = str(entry.get("id", ""))
            cno = str(entry.get("collection_no", ""))
            if nm == q_norm or (m_norm and nm == m_norm) or eid == q_norm or cno == q_norm:
                return 0
            if nm.startswith(q_norm) or (m_norm and nm.startswith(m_norm)):
                return 1
            if q_norm in nm or (m_norm and m_norm in nm):
                return 2
            return 9

        matched = [
            (s, e) for e in master_equips_catalog if (s := _score(e)) < 9
        ]
        matched.sort(
            key=lambda pair: (
                pair[0],
                -int(pair[1].get("rarity", 0)),
                int(pair[1].get("collection_no", 0)),
            )
        )
        return [e for _, e in matched[:limit]]

    @app.post("/api/support/ce-templates/auto-fetch")
    def auto_fetch_ce_template(req: CeTemplateAutoFetchRequest):
        query_name = req.name.strip()
        resolved_id = req.atlas_id
        resolved_name = query_name
        if resolved_id is None:
            alias_target = CE_COMMON_ALIASES.get(query_name, "")
            candidates = [query_name] + ([alias_target] if alias_target else [])
            # 1. Exact match in offline Master DB equips.json
            hit: dict[str, Any] | None = None
            for cand in candidates:
                cn = cand.casefold()
                hit = next(
                    (e for e in master_equips_catalog if str(e.get("name", "")).casefold() == cn),
                    None,
                )
                if hit is not None:
                    break
            # 2. Substring match (prefer higher rarity)
            if hit is None:
                subs = [
                    e
                    for e in master_equips_catalog
                    if any(
                        c.casefold() in str(e.get("name", "")).casefold()
                        for c in candidates
                        if c
                    )
                ]
                if subs:
                    subs.sort(
                        key=lambda e: (
                            -int(e.get("rarity", 0)),
                            len(str(e.get("name", ""))),
                            int(e.get("collection_no", 0)),
                        )
                    )
                    hit = subs[0]
            # 3. Online Atlas Academy CN basic_equip.json fallback if offline catalog absent
            if hit is None and not master_equips_catalog:
                try:
                    req_basic = Request(
                        "https://api.atlasacademy.io/export/CN/basic_equip.json",
                        headers={"User-Agent": "fgo-maa/1.0"},
                    )
                    with urlopen(req_basic, timeout=15) as resp:
                        online_eqs = json.loads(resp.read().decode("utf-8"))
                    for cand in candidates:
                        cn = cand.casefold()
                        hit = next(
                            (e for e in online_eqs if str(e.get("name", "")).casefold() == cn),
                            None,
                        )
                        if hit is not None:
                            break
                    if hit is None:
                        subs = [
                            e
                            for e in online_eqs
                            if any(
                                c.casefold() in str(e.get("name", "")).casefold()
                                for c in candidates
                                if c
                            )
                        ]
                        if subs:
                            hit = subs[0]
                except Exception as exc:
                    raise HTTPException(502, f"在线查询 Atlas 礼装库失败：{exc}") from exc
            if hit is None:
                raise HTTPException(404, f"未在图鉴中找到名为「{query_name}」的概念礼装")
            resolved_id = int(hit["id"])
            resolved_name = str(hit.get("name") or query_name).strip()

        clean_name = _safe_ce_name(req.save_name.strip() or resolved_name)
        face_url = f"https://static.atlasacademy.io/CN/EquipFaces/f_{resolved_id}0.png"
        try:
            img_req = Request(face_url, headers={"User-Agent": "fgo-maa/1.0"})
            with urlopen(img_req, timeout=15) as resp:
                raw_bytes = resp.read()
        except Exception as exc:
            raise HTTPException(
                502, f"从 Atlas Academy 下载礼装卡面失败（ID={resolved_id}）：{exc}"
            ) from exc

        try:
            crop = _crop_atlas_equip_face_720p(raw_bytes)
        except ValueError as exc:
            raise HTTPException(502, str(exc)) from exc

        layout.user_ce_templates_dir.mkdir(parents=True, exist_ok=True)
        out_path = layout.user_ce_templates_dir / f"{clean_name}.png"
        if not cv2.imwrite(str(out_path), crop):
            raise HTTPException(500, "保存自动生成的礼装模板失败")
        return {
            "name": clean_name,
            "official_name": resolved_name,
            "atlas_id": resolved_id,
            "source": "custom",
            "category": "custom",
            "width": int(crop.shape[1]),
            "height": int(crop.shape[0]),
            "image_url": f"/api/support/ce-templates/image/custom/{quote(out_path.name)}",
        }

    @app.delete("/api/support/ce-templates/{name}")
    def delete_custom_ce_template(name: str):
        clean_name = _safe_ce_name(name)
        target_path = layout.user_ce_templates_dir / f"{clean_name}.png"
        if not target_path.is_file() or target_path.is_symlink():
            raise HTTPException(404, "未找到该自定义礼装模板")
        target_path.unlink()
        return {"deleted": True, "name": clean_name}

    # --- One-Click Game Launch (PlayCover CN FGO -> Home Screen) ---
    @app.get("/api/device/launch-status")
    def get_launch_status():
        with launch_lock:
            return dict(launch_state)

    @app.post("/api/device/launch-game")
    def trigger_launch_game():
        if coordinator.get_state().state != "idle":
            raise HTTPException(409, "自动刷本运行中，请先停止当前任务再启动游戏")
        with launch_lock:
            if launch_state["status"] in ("launching", "waiting_window", "advancing_boot"):
                return dict(launch_state)
            launch_stop_event.clear()
            launch_state.update(
                status="launching",
                message="正在启动 PlayCover 国服 FGO...",
                entered_home=False,
                taps_sent=0,
                confirmations_clicked=0,
                matched_keyword="",
            )

        def _launch_worker() -> None:
            try:
                _ensure_macos_display_init()
                custom_port = run_settings_store.get().playtools_port
                target = select_fgo_window(discover_playcover_windows())
                if launch_stop_event.is_set() or coordinator.get_state().state != "idle":
                    raise RuntimeError("启动流程已取消")
                if target is None or (not target.playtools_address and not custom_port):
                    if not launch_playcover_app("com.bilibili.fatego"):
                        raise RuntimeError("拉起 PlayCover FGO 失败，请确认已安装国服 FGO")
                    with launch_lock:
                        launch_state.update(
                            status="waiting_window",
                            message="已拉起游戏，等待 PlayTools 就绪...",
                        )
                    target = wait_for_fgo_window(timeout_sec=45.0, poll_interval_sec=1.5)
                if launch_stop_event.is_set() or coordinator.get_state().state != "idle":
                    raise RuntimeError("启动流程已取消")
                resolved_addr = (
                    f"localhost:{custom_port}"
                    if custom_port
                    else (target.playtools_address if target else None)
                )
                if target is None or not resolved_addr:
                    raise RuntimeError("未检测到 PlayCover FGO 窗口或 PlayTools 地址")

                if launch_stop_event.wait(1.5):
                    raise RuntimeError("启动流程已取消")
                with launch_lock:
                    launch_state.update(
                        status="advancing_boot",
                        message="已连接窗口，正在自动跳过片头/公告直至主界面...",
                    )
                ctrl, _ = connect_live_controller(
                    mode=ControllerMode.HYBRID,
                    window_id=target.window_id,
                    playtools_address=resolved_addr,
                    uuid=target.bundle_id,
                )

                def _check_cancel() -> None:
                    if launch_stop_event.is_set() or coordinator.get_state().state != "idle":
                        raise RuntimeError("启动流程已取消")

                def _cap():
                    _check_cancel()
                    if ctrl.post_screencap().wait().succeeded:
                        return ctrl.cached_image
                    return None

                def _clk(x: int, y: int) -> bool:
                    _check_cancel()
                    return bool(ctrl.post_click(x, y).wait().succeeded)

                def _sleep(sec: float) -> None:
                    if launch_stop_event.wait(sec):
                        raise RuntimeError("启动流程已取消")
                    _check_cancel()

                res = advance_boot_to_home(
                    screencap_fn=_cap,
                    click_fn=_clk,
                    config=LaunchConfig(enter_home_timeout_sec=120.0, poll_interval_sec=2.0),
                    sleeper=_sleep,
                )
                with launch_lock:
                    launch_state.update(
                        status="entered_home" if res.entered_home else "error",
                        message=(
                            f"已进入游戏主界面（{res.matched_keyword}）"
                            if res.entered_home
                            else res.reason
                        ),
                        entered_home=res.entered_home,
                        taps_sent=res.taps_sent,
                        confirmations_clicked=res.confirmations_clicked,
                        matched_keyword=res.matched_keyword,
                    )
            except Exception as exc:
                with launch_lock:
                    launch_state.update(
                        status="error",
                        message=str(exc),
                        entered_home=False,
                    )

        threading.Thread(target=_launch_worker, name="fgo-game-launcher", daemon=True).start()
        with launch_lock:
            return dict(launch_state)

    @app.get("/api/presets")
    def list_presets():
        return presets.list()

    @app.post("/api/presets")
    def upsert_preset(preset: PresetConfig):
        return presets.upsert(preset)

    @app.delete("/api/presets/{preset_id}")
    def delete_preset(preset_id: str):
        if not presets.delete(preset_id):
            raise HTTPException(404, "Preset not found")
        return {"deleted": True}

    @app.get("/api/roster")
    def get_roster():
        items = roster_store.list_servants(catalog=catalog)
        return {
            "servants": [s.model_dump(mode="json") for s in items],
            "stats": {
                "total": len(items),
                "owned": sum(1 for s in items if s.owned),
                "grand": sum(1 for s in items if s.owned and s.is_grand),
                "atlas_synced": roster_store.atlas_meta_count(),
            },
        }

    @app.put("/api/roster/servants/{sn}")
    def update_roster_servant(sn: str, record: OwnedServantRecord):
        if record.sn != sn:
            record = record.model_copy(update={"sn": sn})
        saved = roster_store.upsert_servant(record)
        return saved.model_dump(mode="json")

    @app.post("/api/roster/import-chaldea")
    def import_chaldea_roster(req: ChaldeaRosterImportRequest):
        try:
            parsed = parse_chaldea_roster_json(req.data, catalog=catalog)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        parsed_ces: list[OwnedBondCe] = []
        if isinstance(req.data, dict):
            cno_by_atlas_id = {
                int(e["id"]): int(e["collection_no"])
                for e in master_equips_catalog
                if e.get("id") and e.get("collection_no")
            }
            parsed_ces = parse_chaldea_bond_ces_json(req.data, cno_by_atlas_id)
        cleared, purged, count = roster_store.replace_servants_atomic(
            parsed,
            clear_existing=(req.mode == "overwrite"),
            catalog=catalog,
            bond_ces=parsed_ces or None,
        )
        bond_ces_imported = sum(1 for ce in parsed_ces if ce.owned)
        return {
            "imported": count,
            "owned_count": sum(1 for item in parsed if item.owned),
            "bond_ces_imported": bond_ces_imported,
            "purged_legacy": purged,
            "cleared_previous": cleared,
            "mode": req.mode,
        }

    @app.post("/api/roster/import-capture")
    async def import_capture_roster(
        request: FastAPIRequest,
        mode: Literal["merge", "overwrite"] = Query(default="merge"),
    ):
        raw_body = await request.body()
        if not raw_body or not raw_body.strip():
            raise HTTPException(400, "抓包内容为空")
        effective_mode = mode
        capture_input: Any = raw_body
        content_type = (request.headers.get("content-type") or "").lower()
        if "application/json" in content_type:
            try:
                body_json = json.loads(raw_body.decode("utf-8"))
            except Exception as exc:
                raise HTTPException(400, f"JSON 解析失败：{exc}") from exc
            if isinstance(body_json, dict) and "content" in body_json and "cache" not in body_json:
                capture_input = body_json["content"]
                req_mode = body_json.get("mode")
                if req_mode in ("merge", "overwrite"):
                    effective_mode = req_mode
            else:
                capture_input = body_json

        try:
            parsed_svts, parsed_ces = parse_fgo_capture_response(capture_input, catalog=catalog)
            unknown_sns = find_unknown_capture_servant_ids(capture_input, catalog=catalog)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        cleared, purged, count = roster_store.replace_servants_atomic(
            parsed_svts,
            clear_existing=(effective_mode == "overwrite"),
            catalog=catalog,
            bond_ces=parsed_ces or None,
        )
        bond_ces_imported = sum(1 for ce in parsed_ces if ce.owned)
        return {
            "imported": count,
            "owned_count": sum(1 for item in parsed_svts if item.owned),
            "grand_count": sum(1 for item in parsed_svts if item.is_grand),
            "bond_points_count": sum(1 for item in parsed_svts if item.bond_points > 0),
            "bond_ces_imported": bond_ces_imported,
            "skipped_unknown_count": len(unknown_sns),
            "skipped_unknown_sns": unknown_sns[:20],
            "purged_legacy": purged,
            "cleared_previous": cleared,
            "mode": effective_mode,
        }

    @app.post("/api/roster/import-auto")
    async def import_auto_roster(
        request: FastAPIRequest,
        mode: Literal["merge", "overwrite"] = Query(default="merge"),
    ):
        """Auto-detect FGO toplogin capture (Base64/URL/JSON) vs Chaldea JSON and import."""
        raw_body = await request.body()
        if not raw_body or not raw_body.strip():
            raise HTTPException(400, "导入内容为空")

        effective_mode = mode
        payload_bytes = raw_body
        parsed_json: Any = None
        stripped = raw_body.strip()
        if stripped.startswith((b"{", b"[")):
            try:
                parsed_json = json.loads(stripped.decode("utf-8"))
            except Exception:
                parsed_json = None

        if (
            isinstance(parsed_json, dict)
            and "content" in parsed_json
            and "cache" not in parsed_json
            and "servants" not in parsed_json
            and "users" not in parsed_json
        ):
            req_mode = parsed_json.get("mode")
            if req_mode in ("merge", "overwrite"):
                effective_mode = req_mode
            inner = parsed_json["content"]
            if isinstance(inner, (dict, list)):
                parsed_json = inner
                payload_bytes = json.dumps(inner, ensure_ascii=False).encode("utf-8")
            else:
                payload_bytes = str(inner).encode("utf-8")
                parsed_json = None
                try:
                    if str(inner).strip().startswith(("{", "[")):
                        parsed_json = json.loads(str(inner))
                except Exception:
                    parsed_json = None

        is_chaldea_json = False
        if isinstance(parsed_json, list):
            is_chaldea_json = True
        elif isinstance(parsed_json, dict):
            has_capture_keys = (
                isinstance(parsed_json.get("cache"), dict)
                or "userSvtCollection" in parsed_json
                or "userSvt" in parsed_json
            )
            has_chaldea_keys = any(
                k in parsed_json for k in ("servants", "users", "user", "data")
            )
            if has_chaldea_keys and not has_capture_keys:
                is_chaldea_json = True

        if is_chaldea_json:
            try:
                parsed_svts = parse_chaldea_roster_json(parsed_json, catalog=catalog)
            except ValueError as exc:
                raise HTTPException(400, f"Chaldea 数据解析失败：{exc}") from exc
            parsed_ces: list[OwnedBondCe] = []
            if isinstance(parsed_json, dict):
                cno_by_atlas_id = {
                    int(e["id"]): int(e["collection_no"])
                    for e in master_equips_catalog
                    if e.get("id") and e.get("collection_no")
                }
                parsed_ces = parse_chaldea_bond_ces_json(parsed_json, cno_by_atlas_id)
            cleared, purged, count = roster_store.replace_servants_atomic(
                parsed_svts,
                clear_existing=(effective_mode == "overwrite"),
                catalog=catalog,
                bond_ces=parsed_ces or None,
            )
            return {
                "detected_format": "chaldea",
                "imported": count,
                "owned_count": sum(1 for item in parsed_svts if item.owned),
                "grand_count": sum(1 for item in parsed_svts if item.is_grand),
                "bond_points_count": sum(1 for item in parsed_svts if item.bond_points > 0),
                "bond_ces_imported": sum(1 for ce in parsed_ces if ce.owned),
                "skipped_unknown_count": 0,
                "skipped_unknown_sns": [],
                "purged_legacy": purged,
                "cleared_previous": cleared,
                "mode": effective_mode,
            }

        capture_input: Any = parsed_json if isinstance(parsed_json, dict) else payload_bytes
        try:
            parsed_svts, parsed_ces = parse_fgo_capture_response(capture_input, catalog=catalog)
            unknown_sns = find_unknown_capture_servant_ids(capture_input, catalog=catalog)
        except ValueError as exc:
            raise HTTPException(
                400,
                f"无法识别为 FGO 抓包响应或 Chaldea JSON：{exc}",
            ) from exc

        cleared, purged, count = roster_store.replace_servants_atomic(
            parsed_svts,
            clear_existing=(effective_mode == "overwrite"),
            catalog=catalog,
            bond_ces=parsed_ces or None,
        )
        return {
            "detected_format": "fgo_capture",
            "imported": count,
            "owned_count": sum(1 for item in parsed_svts if item.owned),
            "grand_count": sum(1 for item in parsed_svts if item.is_grand),
            "bond_points_count": sum(1 for item in parsed_svts if item.bond_points > 0),
            "bond_ces_imported": sum(1 for ce in parsed_ces if ce.owned),
            "skipped_unknown_count": len(unknown_sns),
            "skipped_unknown_sns": unknown_sns[:20],
            "purged_legacy": purged,
            "cleared_previous": cleared,
            "mode": effective_mode,
        }

    @app.delete("/api/roster/servants")
    def clear_roster_servants(reset_bond_ces: bool = Query(default=False)):
        cleared = roster_store.clear_servants()
        if reset_bond_ces:
            roster_store.reset_bond_ces()
        return {"cleared": cleared, "reset_bond_ces": reset_bond_ces}

    @app.post("/api/roster/bond-up/{sn}")
    def bond_up_servant(sn: str, delta: int = Query(default=1, ge=1, le=15)):
        updated = roster_store.increment_servant_bond(sn, delta=delta, catalog=catalog)
        if updated is None:
            raise HTTPException(404, "Servant not found")
        return updated.model_dump(mode="json")

    @app.get("/api/roster/bond-ces")
    def get_bond_ces():
        owned_map = {item.ce_id: item for item in roster_store.list_bond_ces()}
        result = []
        for ce in DEFAULT_BOND_CE_CATALOG:
            st = owned_map.get(ce.id)
            result.append(
                BondCeCatalogItem(
                    id=ce.id,
                    name=ce.name,
                    cost=ce.cost,
                    atlas_id=ce.atlas_id,
                    icon_url=ce.icon_url,
                    bonus_percent=ce.bonus_percent,
                    bonus_flat=ce.bonus_flat,
                    non_mlb_percent=ce.non_mlb_percent,
                    non_mlb_flat=ce.non_mlb_flat,
                    required_traits=list(ce.required_traits),
                    required_all_traits=list(ce.required_all_traits),
                    required_classes=list(ce.required_classes),
                    self_only=ce.self_only,
                    note=ce.note,
                    owned=st.owned if st else False,
                    mlb=st.mlb if st else True,
                    count=st.count if st else 1,
                )
            )
        return result

    @app.put("/api/roster/bond-ces")
    def update_bond_ces(items: list[OwnedBondCe]):
        roster_store.save_bond_ces(items)
        return get_bond_ces()

    @app.post("/api/catalog/sync-atlas")
    def sync_atlas():
        try:
            is_frozen_bundle = getattr(sys, "frozen", False) and (
                ".app" in layout.master_db_dir.parts
                or any(p.endswith(".app") for p in layout.master_db_dir.parts)
            )
            raw_servants = fetch_atlas_cn_servants(fetcher=atlas_fetcher)
            cache_target = (
                (atlas_dir / "nice_servant.json")
                if (atlas_fetcher is None and not is_frozen_bundle)
                else None
            )
            res = sync_atlas_cn_metadata(
                roster_store,
                cache_path=cache_target,
                fetcher=lambda _url: raw_servants,
                persist_to_personal_db=False,
            )
            # In frozen `.app` (read-only code-signed bundle) or test-mocked runs,
            # persist compiled Master DB into writable `user_data/master_cache/`
            # seeded from bundled `master_db_dir`, then immediately reload `catalog`
            # so newly released CN servants are visible & importable right away and
            # survive app restarts.
            target_master_dir = (
                layout.master_cache_dir
                if (is_frozen_bundle or atlas_fetcher is not None)
                else layout.master_db_dir
            )
            seed_dir = (
                layout.master_db_dir
                if target_master_dir != layout.master_db_dir
                else None
            )
            meta = build_master_database(
                atlas_dir=(atlas_dir if atlas_fetcher is None and not is_frozen_bundle else None),
                output_dir=target_master_dir,
                raw_servants=raw_servants,
                seed_master_dir=seed_dir,
                bbc_servant_path=(
                    bbc_svt_file
                    if (atlas_fetcher is None and bbc_svt_file.is_file())
                    else None
                ),
                bbc_master_path=(
                    bbc_mc_file
                    if (atlas_fetcher is None and bbc_mc_file.is_file())
                    else None
                ),
            )
            _hydrate_master_and_atlas(reload_catalog=True)
            return {
                **res,
                "total_servants": int(meta.get("servant_count") or len(catalog.servants)),
            }
        except Exception as exc:
            raise HTTPException(502, f"Atlas CN sync failed: {exc}") from exc

    @app.post("/api/optimizer/bond")
    def optimize_bond(req: BondOptimizerRequest):
        servants_list = roster_store.list_servants(catalog=catalog)
        owned_ces = roster_store.list_bond_ces()
        try:
            recs = optimize_bond_teams(servants_list, owned_ces, req)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"recommendations": [rec.model_dump(mode="json") for rec in recs]}

    app.get("/api/stats/summary")(summary)

    @app.get("/api/stats/sessions")
    def sessions(limit: int = Query(default=20, ge=0)):
        if not layout.telemetry_db.exists():
            return []
        with TelemetryStore(layout.telemetry_db) as store:
            return store.list_recent_sessions(limit=limit)

    @app.get("/api/stats/sessions/{session_id}")
    def session_detail(session_id: str):
        if layout.telemetry_db.exists():
            with TelemetryStore(layout.telemetry_db) as store:
                try:
                    return store.get_session_summary(session_id)
                except KeyError:
                    pass
        raise HTTPException(404, "Session not found")

    @app.get("/api/tasks")
    def tasks():
        return [
            {"name": p.name, "kind": p.kind, "description": p.description}
            for p in create_default_task_registry().list_plugins()
        ]

    @app.post("/api/tasks/dry-run")
    def task_dry_run(req: TaskDryRunRequest):
        registry = create_default_task_registry()
        try:
            plugin = registry.get(req.task_name)
        except KeyError as exc:
            raise HTTPException(404, f"Unknown task plugin: {req.task_name}") from exc
        try:
            if isinstance(plugin, LotteryTaskPlugin):
                res = plugin.dry_run(
                    LotteryConfig(
                        target_boxes=int(req.params.get("target_boxes", 10)),
                        reset_when_grand_prize_obtained=bool(
                            req.params.get("reset_when_grand_prize_obtained", False)
                        ),
                        auto_open_gift_box=bool(req.params.get("auto_open_gift_box", True)),
                    )
                )
                return res.model_dump(mode="json")
            if isinstance(plugin, SkillUpgradeTaskPlugin):
                raw_specs = req.params.get("targets") or ["normal:1:1->10"]
                targets = tuple(parse_skill_target_spec_string(str(s)) for s in raw_specs)
                res = plugin.dry_run(SkillUpgradeConfig(targets=targets))
                return res.model_dump(mode="json")
            return {"status": "preview_ready", "task": plugin.name, "metrics": {}}
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc

    anomaly_dirs = [layout.log_dir / "anomalies"]
    legacy_anomaly_dir = root / "debug/maa_logs/anomalies"
    if log_dir is None and legacy_anomaly_dir != anomaly_dirs[0]:
        anomaly_dirs.append(legacy_anomaly_dir)

    def anomaly_file(filename: str) -> Path:
        if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".png"):
            raise HTTPException(400, "Expected a PNG basename")
        for directory in anomaly_dirs:
            path = directory / filename
            if path.is_symlink():
                raise HTTPException(404, "Anomaly screenshot not found")
            if path.is_file():
                return path
        raise HTTPException(404, "Anomaly screenshot not found")

    @app.get("/api/anomalies")
    def anomalies():
        records = []
        seen_names: set[str] = set()
        for directory in anomaly_dirs:
            if not directory.is_dir():
                continue
            for path in directory.glob("*.png"):
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or ".." in path.name
                    or path.name in seen_names
                ):
                    continue
                seen_names.add(path.name)
                stat = path.stat()
                records.append(
                    {
                        "name": path.name,
                        "size_bytes": stat.st_size,
                        "modified_at": stat.st_mtime,
                        "url": f"/api/anomalies/{quote(path.name)}",
                    }
                )
        return sorted(records, key=lambda item: item["modified_at"], reverse=True)

    @app.get("/api/anomalies/{filename:path}")
    def anomaly(filename: str):
        return FileResponse(anomaly_file(filename), media_type="image/png")

    @app.websocket("/ws/events")
    async def stream(websocket: WebSocket):
        await websocket.accept()
        ws_lifecycle["active"] += 1
        ws_lifecycle["had_client"] = True
        queue = coordinator.subscribe(asyncio.get_running_loop())

        async def send_events(last_seq: int):
            while True:
                event = await queue.get()
                if event.seq > last_seq:
                    await websocket.send_json(event.model_dump(mode="json"))
                    last_seq = event.seq

        try:
            recent = coordinator.recent_events()
            last_seq = recent[-1].seq if recent else 0
            await websocket.send_json(
                {
                    "type": "init",
                    "state": coordinator.get_state().model_dump(),
                    "events": [e.model_dump() for e in recent],
                }
            )
            async with anyio.create_task_group() as group:
                group.start_soon(send_events, last_seq)
                try:
                    while (await websocket.receive())["type"] != "websocket.disconnect":
                        pass
                finally:
                    group.cancel_scope.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            coordinator.unsubscribe(queue)
            ws_lifecycle["active"] = max(0, ws_lifecycle["active"] - 1)
            if ws_lifecycle["active"] == 0:
                ws_lifecycle["last_disconnect_mono"] = time.monotonic()

    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        if (static_dir / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            if path.split("/", 1)[0] in {"api", "ws"}:
                raise HTTPException(404, "Not found")
            return FileResponse(
                static_dir / "index.html",
                headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
            )

    return app
