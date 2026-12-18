"""Localhost console API. The CLI must bind its ASGI server to 127.0.0.1."""

import asyncio
import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import anyio
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from fgo_maa.controllers import discover_playcover_windows, select_fgo_window
from fgo_maa.domain.bond_optimizer import BondOptimizerRequest, optimize_bond_teams
from fgo_maa.domain.game_data import (
    KNOWN_MULTI_FORM_SERVANTS,
    GameDataCatalog,
    expand_servant_display_names,
)
from fgo_maa.domain.roster import (
    DEFAULT_BOND_CE_CATALOG,
    OwnedBondCe,
    OwnedServantRecord,
    parse_chaldea_roster_json,
)
from fgo_maa.engine.runner import RunnerConfig
from fgo_maa.engine.telemetry import TelemetryStore
from fgo_maa.tasks.plugins import create_default_task_registry
from fgo_maa.web.coordinator import (
    RunAlreadyActiveError,
    RunCoordinator,
    extract_chaldea_team_metadata,
    resolve_plan_from_source,
)
from fgo_maa.web.presets import PresetStore
from fgo_maa.web.roster_store import (
    RosterStore,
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
    RunStartRequest,
    RunStopRequest,
    ServantCatalogItem,
    ServantFormInfo,
)


def _probe() -> dict[str, Any]:
    result = {"connected": False, "window_title": "", "playtools_address": "", "error": ""}
    try:
        window = select_fgo_window(discover_playcover_windows())
        if window:
            result.update(
                connected=True,
                window_title=window.window_title,
                playtools_address=window.playtools_address or "",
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
    telemetry_db: Path | None = None,
    presets_path: Path | None = None,
    roster_db: Path | str | None = None,
    log_dir: Path | None = None,
    static_dir: Path | None = None,
    runner_factory: Callable[[RunnerConfig], Any] | None = None,
    probe_fn: Callable[[], dict[str, Any]] | None = None,
    atlas_fetcher: Callable[[str], Any] | None = None,
) -> FastAPI:
    project_root = (project_root or Path(".")).resolve()
    telemetry_db = telemetry_db or project_root / "debug/telemetry.db"
    presets_path = presets_path or project_root / "data/presets.json"
    roster_db = roster_db if roster_db is not None else project_root / "data/roster.db"
    log_dir = log_dir or project_root / "debug/maa_logs"
    static_dir = (
        static_dir if static_dir is not None else Path(__file__).resolve().parent / "static"
    )
    catalog_path = project_root / "refs/BBC/BBchannel/servant_info_CH.json"
    master_path = project_root / "refs/BBC/BBchannel/master_info.json"
    catalog = GameDataCatalog.from_bbchannel_files(
        catalog_path if catalog_path.is_file() else None,
        master_path if master_path.is_file() else None,
    )
    presets = PresetStore(presets_path)
    roster_store = RosterStore(roster_db)

    atlas_dir = project_root / "data/atlas_cn"
    atlas_servants_by_sn: dict[str, dict[str, Any]] = {}
    atlas_servants_by_name: dict[str, dict[str, Any]] = {}
    atlas_master_equips: list[MasterEquipCatalogItem] = []
    atlas_command_codes: list[CommandCodeCatalogItem] = []

    def _load_local_atlas_cache() -> None:
        nonlocal atlas_servants_by_sn, atlas_servants_by_name
        nonlocal atlas_master_equips, atlas_command_codes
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
                parsed = parse_atlas_nice_servants(json.loads(svt_file.read_text(encoding="utf-8")))
                atlas_servants_by_sn = parsed
                atlas_servants_by_name = {
                    v["name"]: v for v in parsed.values() if v.get("name")
                }
                compact_file.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
                if atlas_fetcher is None and roster_store.atlas_meta_count() == 0:
                    roster_store.upsert_atlas_metadata(parsed)
            except Exception:
                pass
        mc_file = atlas_dir / "nice_mystic_code.json"
        if mc_file.is_file():
            try:
                atlas_master_equips = [
                    MasterEquipCatalogItem(**item)
                    for item in parse_atlas_mystic_codes(
                        json.loads(mc_file.read_text(encoding="utf-8"))
                    )
                ]
            except Exception:
                pass
        cc_file = atlas_dir / "nice_command_code.json"
        if cc_file.is_file():
            try:
                atlas_command_codes = [
                    CommandCodeCatalogItem(**item)
                    for item in parse_atlas_command_codes(
                        json.loads(cc_file.read_text(encoding="utf-8"))
                    )
                ]
            except Exception:
                pass

    _load_local_atlas_cache()

    coordinator = RunCoordinator(
        project_root=project_root,
        telemetry_db=telemetry_db,
        log_dir=log_dir,
        catalog=catalog,
        roster_store=roster_store,
        runner_factory=runner_factory,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await asyncio.to_thread(coordinator.shutdown)
        roster_store.close()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(_LocalOnly)
    app.state.coordinator = coordinator
    app.state.presets = presets
    app.state.roster = roster_store
    app.state.catalog = catalog

    def summary() -> dict[str, Any]:
        with TelemetryStore(telemetry_db if telemetry_db.exists() else ":memory:") as store:
            return store.get_global_stats().model_dump(mode="json")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "0.1.0"}

    @app.get("/api/status")
    def status():
        try:
            device = (probe_fn or _probe)()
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

    @app.post("/api/run/start")
    def start(req: RunStartRequest):
        preset = req.config
        if req.preset_id is not None:
            preset = presets.get(req.preset_id)
            if preset is None:
                raise HTTPException(404, "Preset not found")
        if preset is None:
            raise HTTPException(422, "Provide preset_id or config")
        try:
            return coordinator.start(preset, entry=req.entry)
        except RunAlreadyActiveError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/run/stop")
    def stop(req: RunStopRequest):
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
    def servants(q: str = "", sn: str = "", limit: int = Query(default=30, ge=0)):
        known = {form.sn for form in KNOWN_MULTI_FORM_SERVANTS}
        if sn.strip():
            found = catalog.get_by_sn(sn.strip())
            items = (found,) if found is not None else ()
        elif q.strip():
            exact = catalog.get_by_sn(q.strip())
            searched = list(catalog.search_servants(q, limit=limit))
            if exact is not None and all(s.sn != exact.sn for s in searched):
                searched = [exact, *searched[: max(0, limit - 1)]]
            items = tuple(searched)
        else:
            items = tuple(
                sorted(catalog.servants, key=lambda item: item.sn not in known)[:limit]
            )
        result = []
        for item in items:
            forms = [
                ServantFormInfo(**form.model_dump())
                for form in KNOWN_MULTI_FORM_SERVANTS
                if form.sn == item.sn
            ]
            atlas_info = atlas_servants_by_sn.get(item.sn) or atlas_servants_by_name.get(item.name)
            base_dump = item.model_dump()
            if atlas_info:
                if atlas_info.get("skill_names"):
                    base_dump["skill_names"] = atlas_info["skill_names"]
                if atlas_info.get("skill_target_kinds"):
                    base_dump["skill_target_kinds"] = atlas_info["skill_target_kinds"]
            result.append(
                ServantCatalogItem(
                    **base_dump,
                    avatar_url=atlas_info.get("avatar_url", "") if atlas_info else "",
                    skill_icons=atlas_info.get("skill_icons", []) if atlas_info else [],
                    forms=forms,
                    has_distinct_kits=any(form.distinct_kit for form in forms),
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
            )
        }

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
        count = roster_store.bulk_upsert_servants(parsed)
        return {
            "imported": count,
            "owned_count": sum(1 for item in parsed if item.owned),
        }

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
            res = sync_atlas_cn_metadata(
                roster_store,
                cache_path=(atlas_dir / "nice_servant.json") if atlas_fetcher is None else None,
                fetcher=atlas_fetcher,
            )
            if atlas_fetcher is None:
                compact_file = atlas_dir / "compact_servants.json"
                if compact_file.is_file():
                    compact_file.unlink()
                _load_local_atlas_cache()
            return res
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
        if not telemetry_db.exists():
            return []
        with TelemetryStore(telemetry_db) as store:
            return store.list_recent_sessions(limit=limit)

    @app.get("/api/stats/sessions/{session_id}")
    def session_detail(session_id: str):
        if telemetry_db.exists():
            with TelemetryStore(telemetry_db) as store:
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

    anomaly_dir = log_dir / "anomalies"

    def anomaly_file(filename: str) -> Path:
        if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".png"):
            raise HTTPException(400, "Expected a PNG basename")
        path = anomaly_dir / filename
        if path.is_symlink() or not path.is_file():
            raise HTTPException(404, "Anomaly screenshot not found")
        return path

    @app.get("/api/anomalies")
    def anomalies():
        records = []
        for path in anomaly_dir.glob("*.png"):
            if path.is_symlink() or not path.is_file() or ".." in path.name:
                continue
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

    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        if (static_dir / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            if path.split("/", 1)[0] in {"api", "ws"}:
                raise HTTPException(404, "Not found")
            return FileResponse(static_dir / "index.html")

    return app
