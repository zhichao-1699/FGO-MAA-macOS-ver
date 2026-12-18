"""Localhost console API. The CLI must bind its ASGI server to 127.0.0.1."""

import asyncio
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
from fgo_maa.domain.game_data import (
    KNOWN_MULTI_FORM_SERVANTS,
    GameDataCatalog,
    expand_servant_display_names,
)
from fgo_maa.engine.runner import RunnerConfig
from fgo_maa.engine.telemetry import TelemetryStore
from fgo_maa.tasks.plugins import create_default_task_registry
from fgo_maa.web.coordinator import (
    RunAlreadyActiveError,
    RunCoordinator,
    resolve_plan_from_source,
)
from fgo_maa.web.presets import PresetStore
from fgo_maa.web.schemas import (
    ExpandNamesRequest,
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
    log_dir: Path | None = None,
    static_dir: Path | None = None,
    runner_factory: Callable[[RunnerConfig], Any] | None = None,
    probe_fn: Callable[[], dict[str, Any]] | None = None,
) -> FastAPI:
    project_root = (project_root or Path(".")).resolve()
    telemetry_db = telemetry_db or project_root / "debug/telemetry.db"
    presets_path = presets_path or project_root / "data/presets.json"
    log_dir = log_dir or project_root / "debug/maa_logs"
    static_dir = (
        static_dir if static_dir is not None else Path(__file__).resolve().parent / "static"
    )
    catalog_path = project_root / "refs/BBC/BBchannel/servant_info_CH.json"
    catalog = (
        GameDataCatalog.from_bbchannel_files(catalog_path)
        if catalog_path.is_file()
        else GameDataCatalog()
    )
    presets = PresetStore(presets_path)
    coordinator = RunCoordinator(
        project_root=project_root,
        telemetry_db=telemetry_db,
        log_dir=log_dir,
        catalog=catalog,
        runner_factory=runner_factory,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await asyncio.to_thread(coordinator.shutdown)

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(_LocalOnly)
    app.state.coordinator = coordinator
    app.state.presets = presets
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
        )

    @app.get("/api/catalog/servants")
    def servants(q: str = "", limit: int = Query(default=30, ge=0)):
        known = {form.sn for form in KNOWN_MULTI_FORM_SERVANTS}
        items = (
            catalog.search_servants(q, limit=limit)
            if q.strip()
            else sorted(catalog.servants, key=lambda item: item.sn not in known)[:limit]
        )
        result = []
        for item in items:
            forms = [
                ServantFormInfo(**form.model_dump())
                for form in KNOWN_MULTI_FORM_SERVANTS
                if form.sn == item.sn
            ]
            result.append(
                ServantCatalogItem(
                    **item.model_dump(),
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
