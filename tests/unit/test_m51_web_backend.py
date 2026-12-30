"""Offline integration coverage for the local console and worker lifecycle."""

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from fgo_maa.engine.runner import RunStats
from fgo_maa.engine.telemetry import TelemetryStore
from fgo_maa.hooks import HookEvent, HookEventType, ToggleMode
from fgo_maa.web import PresetConfig, PresetStore, RunCoordinator, create_app
from fgo_maa.web.coordinator import build_runner_config, resolve_plan_from_source


class FakeRunner:
    def __init__(self, cfg):
        self.cfg = cfg
        self.stats = RunStats()
        self.tasker = self
        self.ready = threading.Event()
        self.finish_run = threading.Event()
        self.stopped = threading.Event()
        self.anomaly = False
        self.entry = ""

    def emit(self, kind, **payload):
        event = HookEvent(event_type=kind, run_index=1, payload=payload)
        for hook in self.cfg.extra_hooks:
            hook.on_event(event)

    def post_stop(self):
        self.stopped.set()

    def run_task(self, entry):
        self.entry = entry
        self.emit(HookEventType.RUN_START)
        self.ready.set()
        deadline = time.monotonic() + 5
        while not self.stopped.is_set() and not self.finish_run.wait(0.005):
            if time.monotonic() > deadline:
                raise RuntimeError("Test did not release runner")
        if not self.stopped.is_set():
            self.stats.turns_played = 1
            self.emit(HookEventType.TURN_COMPLETED)
            if self.anomaly:
                self.emit(
                    HookEventType.ERROR_OCCURRED,
                    anomaly_kind="network_error",
                    message="Offline",
                    screenshot_path="offline.png",
                )
            self.stats.completed_runs = 1
            self.emit(HookEventType.RUN_COMPLETED)
        self.emit(HookEventType.SESSION_END, stop_reason=self.stats.stop_reason or "done")
        return True


class Factory:
    def __init__(self):
        self.runners = []
        self.created = threading.Event()

    def __call__(self, cfg):
        runner = FakeRunner(cfg)
        self.runners.append(runner)
        self.created.set()
        return runner

    def active(self):
        assert self.created.wait(2)
        runner = self.runners[-1]
        assert runner.ready.wait(2)
        return runner


def wait_done(coordinator):
    deadline = time.monotonic() + 3
    while coordinator.get_state().state in {"running", "stopping_soft", "stopping_hard"}:
        assert time.monotonic() < deadline
        time.sleep(0.005)
    return coordinator.get_state()


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path, probe_fn=lambda: {"connected": False, "error": ""})
    with TestClient(app) as client:
        yield client


def test_health_status_tasks_and_missing_db(client, tmp_path):
    assert client.get("/api/health").json() == {"status": "ok", "version": "0.1.0"}
    status = client.get("/api/status").json()
    assert status["run"]["state"] == "idle"
    assert status["device"]["connected"] is False
    assert status["telemetry"]["total_sessions"] == 0
    assert not (tmp_path / "debug/telemetry.db").exists()
    tasks = client.get("/api/tasks").json()
    assert len(tasks) == 4
    assert all(set(task) == {"name", "kind", "description"} for task in tasks)
    assert client.get("/api/stats/sessions").json() == []
    assert client.get("/api/stats/sessions/missing").status_code == 404


def test_store_crud_and_concurrent_writes(tmp_path):
    path = tmp_path / "nested/presets.json"
    store = PresetStore(path)
    assert store.list() == []
    assert store.get("missing") is None
    assert not store.delete("missing")
    original = PresetConfig(name="first")
    saved = store.upsert(original)
    assert saved.updated_at and not original.updated_at
    assert PresetStore(path).get(saved.id) == saved
    updated = store.upsert(saved.model_copy(update={"name": "updated"}))
    assert store.list() == [updated]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: store.upsert(PresetConfig(name=str(i))), range(12)))
    assert len(PresetStore(path).list()) == 13
    assert store.delete(saved.id)
    assert store.get(saved.id) is None
    assert not store.delete(saved.id)
    assert store.list() == sorted(store.list(), key=lambda p: p.updated_at, reverse=True)


def test_presets_api(client):
    assert client.get("/api/presets").json() == []
    preset = client.post("/api/presets", json={"name": "test", "extra": "ignored"}).json()
    assert preset["updated_at"]
    assert len(preset["id"]) == 10
    assert "extra" not in preset
    preset["name"] = "edited"
    assert client.post("/api/presets", json=preset).json()["name"] == "edited"
    assert len(client.get("/api/presets").json()) == 1
    assert client.delete(f"/api/presets/{preset['id']}").json() == {"deleted": True}
    assert client.delete(f"/api/presets/{preset['id']}").status_code == 404
    assert client.post("/api/presets", json={"name": ""}).status_code == 422


@pytest.mark.parametrize(
    ("source_type", "content", "detected"),
    [
        ("auto", "b2gh25,#,ef5,#,ai14", "fga_cmd"),
        (
            "yaml",
            "name: shorthand\nfga_command: a1\ndefault_card_priority: WB,WA,WQ,B,A,Q,RB,RA,RQ",
            "yaml",
        ),
        ("auto", "name: yaml\nfga_command: a1", "yaml"),
        (
            "json",
            json.dumps({"format": "chaldea", "name": "c", "waves": [{"turns": []}]}),
            "chaldea_json",
        ),
        ("auto", json.dumps({"name": "f", "autoskill_cmd": "a1"}), "fga_json"),
    ],
)
def test_plan_import(client, source_type, content, detected):
    response = client.post(
        "/api/plans/import", json={"source_type": source_type, "content": content}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["detected_format"] == detected
    assert set(data["summary"]) == {"name", "wave_count", "turn_count", "action_count"}
    assert data["summary"]["name"] == data["plan"]["name"]
    if detected == "fga_cmd":
        assert data["summary"]["wave_count"] == 3
        assert data["summary"]["turn_count"] == 3


@pytest.mark.parametrize(
    ("source_type", "content"),
    [
        ("fga_cmd", "invalid!"),
        ("yaml", "- item"),
        ("json", "[]"),
        ("json", "{bad"),
        ("yaml", "waves: []\nfga_command: a1"),
        ("auto", "   "),
    ],
)
def test_invalid_import(client, source_type, content):
    assert (
        client.post(
            "/api/plans/import",
            json={
                "source_type": source_type,
                "content": content,
            },
        ).status_code
        == 400
    )


def test_share_url_uses_existing_importer(monkeypatch):
    from fgo_maa.web import coordinator as module

    expected = resolve_plan_from_source("fga_cmd", "a1")[1]
    calls = []
    monkeypatch.setattr(module, "is_chaldea_share_url", lambda text: text == "share")
    monkeypatch.setattr(
        module, "import_chaldea_share_url", lambda text, **kwargs: calls.append(text) or expected
    )
    assert resolve_plan_from_source("auto", "share") == ("chaldea_url", expected)
    assert calls == ["share"]


def test_catalog_metadata_and_expansion(tmp_path):
    path = tmp_path / "refs/BBC/BBchannel/servant_info_CH.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "ordinary": {"SN": "1", "star": 3},
                "妖精骑士兰斯洛特": {"SN": "304800", "star": 5, "class": "Lancer"},
                "Archetype: Earth": {"SN": "2300500", "star": 5},
            }
        )
    )
    with TestClient(create_app(tmp_path)) as client:
        items = client.get("/api/catalog/servants?limit=2").json()
        assert len(items) == 2
        assert all(item["forms"] for item in items)
        melusine = client.get("/api/catalog/servants", params={"q": "妖精骑士兰斯洛特"}).json()[0]
        assert melusine["has_distinct_kits"] is True
        assert len(melusine["forms"]) == 2
        data = {"servant_names": ["Archetype: Earth"]}
        assert client.post("/api/support/expand-names", json=data).json()["expanded"] == [
            "Archetype: Earth",
            "爱尔奎特·布伦史塔德",
        ]
        data["exact"] = True
        assert client.post("/api/support/expand-names", json=data).json()["expanded"] == [
            "Archetype: Earth",
        ]
        assert client.get("/api/catalog/servants?limit=0").json() == []


def test_runner_config_wiring(tmp_path):
    hook = object()
    preset = PresetConfig(
        name="config",
        plan_source="a1",
        max_runs=7,
        teapot_mode=ToggleMode.ON,
        max_teapots=2,
        storm_pod_mode=ToggleMode.OFF,
        max_storm_pods=3,
        stop_on_bond_9=True,
        ignore_bond_slots=(2,),
        skill_confirmation=True,
        jitter_px=4,
        jitter_sec=0.5,
        no_speedup_tap=True,
    )
    cfg = build_runner_config(
        preset,
        project_root=tmp_path,
        telemetry_db=tmp_path / "t.db",
        log_dir=tmp_path / "logs",
        extra_hooks=(hook,),
    )
    assert cfg.plan.name == "inline-fga"
    assert cfg.support_policy == preset.support
    assert cfg.refill_policy == preset.refill
    assert cfg.max_runs == 7
    assert cfg.teapot_mode == ToggleMode.ON and cfg.max_teapots == 2
    assert cfg.storm_pod_mode == ToggleMode.OFF and cfg.max_storm_pods == 3
    assert cfg.bond_guard.ignore_slots == (2,)
    assert cfg.bond_guard.stop_on_bond_9 and cfg.bond_guard.bond_9_min_next_exp == 200_000
    assert cfg.watchdog.stuck_timeout_sec == 60
    assert cfg.anomaly_guard.screenshot_dir == tmp_path / "logs/anomalies"
    assert cfg.extra_hooks == (hook,) and cfg.enable_telemetry
    assert cfg.skill_confirmation and cfg.auto_disable_skill_confirm
    assert cfg.close_repeat_on_stop and cfg.auto_enter_last_quest
    assert cfg.no_speedup_tap and cfg.jitter_px == 4 and cfg.jitter_sec == 0.5
    off = build_runner_config(
        PresetConfig(name="off", stuck_timeout_sec=0, anomaly_guard_enabled=False),
        project_root=tmp_path,
        telemetry_db=tmp_path / "t.db",
        log_dir=tmp_path,
    )
    assert off.watchdog is off.anomaly_guard is None
    assert (
        off.bond_guard is not None
        and off.bond_guard.enabled
        and not off.bond_guard.stop_on_max_bond
        and not off.bond_guard.stop_on_bond_9
    )


@pytest.mark.parametrize("mode", ["soft", "hard"])
def test_run_stop_concurrency_and_websocket(tmp_path, mode):
    factory = Factory()
    app = create_app(tmp_path, runner_factory=factory)
    with TestClient(app) as client, client.websocket_connect("/ws/events") as ws:
        init = ws.receive_json()
        assert init["type"] == "init" and init["state"]["state"] == "idle"
        assert client.post("/api/run/start", json={}).status_code == 422
        assert client.post("/api/run/start", json={"preset_id": "absent"}).status_code == 404
        assert (
            client.post(
                "/api/run/start",
                json={
                    "config": {
                        "name": "bad",
                        "plan_source": "invalid!",
                    }
                },
            ).status_code
            == 400
        )
        preset = client.post("/api/presets", json={"name": "run", "plan_source": "a1"}).json()
        request = {"preset_id": preset["id"], "entry": "CustomEntry"}
        start = client.post("/api/run/start", json=request)
        assert start.status_code == 200 and start.json()["state"] == "running"
        runner = factory.active()
        assert runner.entry == "CustomEntry"
        assert client.post("/api/run/start", json=request).status_code == 409
        live = ws.receive_json()
        assert live["kind"] == "state" and live["seq"] >= 1
        stop = client.post("/api/run/stop", json={"mode": mode})
        assert stop.json()["state"] == f"stopping_{mode}"
        if mode == "soft":
            assert not runner.stopped.is_set()
            assert runner.stats.stop_reason == "soft_stop"
            runner.finish_run.set()
        assert runner.stopped.wait(2)
        state = wait_done(app.state.coordinator)
        assert state.state == "idle"
        assert state.completed_runs == (1 if mode == "soft" else 0)
        assert state.turns_played == (1 if mode == "soft" else 0)
        events = client.get("/api/events").json()
        assert any(e["kind"] == "log" for e in events)
        assert any(e["message"] == "run_start" for e in events)
        assert len({e["seq"] for e in events}) == len(events)
        assert client.get("/api/events?limit=0").json() == []
        assert client.post("/api/run/stop", json={}).json()["state"] == "idle"


def test_anomaly_propagation_and_files(tmp_path):
    factory = Factory()
    app = create_app(tmp_path, runner_factory=factory)
    directory = tmp_path / "debug/maa_logs/anomalies"
    directory.mkdir(parents=True)
    (directory / "offline.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (directory / "secret.png").symlink_to(tmp_path / "secret")
    with TestClient(app) as client:
        client.post("/api/run/start", json={"config": {"name": "anomaly"}})
        runner = factory.active()
        runner.anomaly = True
        runner.finish_run.set()
        state = wait_done(app.state.coordinator)
        assert state.last_anomaly["anomaly_kind"] == "network_error"
        assert state.last_error == "Offline"
        assert any(e.kind == "anomaly" for e in app.state.coordinator.recent_events())
        files = client.get("/api/anomalies").json()
        assert len(files) == 1 and files[0]["name"] == "offline.png"
        response = client.get(files[0]["url"])
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        assert response.content == (directory / "offline.png").read_bytes()
        for name in ("%2e%2e%2fsecret.png", "a..png", "bad.txt", "folder%2Fx.png"):
            assert client.get(f"/api/anomalies/{name}").status_code in (400, 404)
        assert client.get("/api/anomalies/missing.png").status_code == 404
        assert client.get("/api/anomalies/secret.png").status_code == 404


def test_real_telemetry(tmp_path):
    db = tmp_path / "telemetry.db"
    with TelemetryStore(db) as store:
        session_id = store.start_session(plan_name="offline")
        store.record_run(
            session_id,
            run_index=1,
            duration_sec=12,
            turns=3,
            ap_spent=40,
            teapot_used=True,
            drops=[("bone", 2)],
        )
        store.finish_session(session_id)
    with TestClient(create_app(tmp_path, telemetry_db=db)) as client:
        summary = client.get("/api/stats/summary").json()
        assert summary["total_completed_runs"] == 1
        assert summary["total_turns"] == 3 and summary["drop_totals"] == {"bone": 2}
        assert client.get("/api/stats/sessions?limit=1").json()[0]["session_id"] == session_id
        detail = client.get(f"/api/stats/sessions/{session_id}").json()
        assert detail["completed_runs"] == 1 and detail["total_ap_spent"] == 40
        assert client.get("/api/stats/sessions/unknown").status_code == 404


def test_static_and_localhost_boundaries(tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html>console</html>")
    (static / "assets/app.js").write_text("console.log('ok')")
    with TestClient(create_app(tmp_path, static_dir=static)) as client:
        assert client.get("/workshop").text == "<html>console</html>"
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/api/unknown").status_code == 404
        assert client.get("/ws/unknown").status_code == 404
        assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 403
        assert (
            client.post(
                "/api/run/stop",
                json={},
                headers={
                    "origin": "https://evil.example",
                },
            ).status_code
            == 403
        )
    with TestClient(create_app(tmp_path), client=("192.168.1.2", 1234)) as remote:
        assert remote.get("/api/health").status_code == 403


def test_probe_failure_is_safe(tmp_path):
    def fail():
        raise RuntimeError("not available")

    with TestClient(create_app(tmp_path, probe_fn=fail)) as client:
        response = client.get("/api/status")
        assert response.status_code == 200
        assert response.json()["device"]["error"] == "not available"


def test_stop_during_factory_and_shutdown(tmp_path):
    entered, release = threading.Event(), threading.Event()
    runners = []

    def slow_factory(cfg):
        entered.set()
        assert release.wait(2)
        runner = FakeRunner(cfg)
        runners.append(runner)
        return runner

    coordinator = RunCoordinator(
        project_root=tmp_path,
        telemetry_db=tmp_path / "t.db",
        log_dir=tmp_path,
        runner_factory=slow_factory,
        max_events=3,
    )
    coordinator.start(PresetConfig(name="slow"))
    assert entered.wait(2)
    assert coordinator.stop("hard").state == "stopping_hard"
    assert coordinator.stop("soft").state == "stopping_hard"
    release.set()
    assert wait_done(coordinator).state == "idle"
    assert runners[0].stopped.is_set()
    assert not runners[0].ready.is_set()
    assert len(coordinator.recent_events()) == 3
    coordinator.shutdown()


def test_factory_failure_and_snapshot_isolation(tmp_path):
    def fail(cfg):
        raise RuntimeError("connection failed")

    coordinator = RunCoordinator(
        project_root=tmp_path, telemetry_db=tmp_path / "t.db", log_dir=tmp_path, runner_factory=fail
    )
    coordinator.start(PresetConfig(name="failure"))
    state = wait_done(coordinator)
    assert state.state == "error" and state.last_error == "connection failed"
    state.last_error = "modified"
    assert coordinator.get_state().last_error == "connection failed"
    loop = asyncio.new_event_loop()
    queue = coordinator.subscribe(loop)
    coordinator.unsubscribe(queue)
    loop.close()
    coordinator.shutdown()


def test_normal_completion_restart_and_active_shutdown(tmp_path):
    factory = Factory()
    coordinator = RunCoordinator(
        project_root=tmp_path,
        telemetry_db=tmp_path / "t.db",
        log_dir=tmp_path,
        runner_factory=factory,
    )
    first = coordinator.start(PresetConfig(name="first"))
    factory.active().finish_run.set()
    done = wait_done(coordinator)
    assert done.state == "idle" and done.completed_runs == 1 and done.turns_played == 1
    assert done.stop_reason == "done"
    factory.created.clear()
    second = coordinator.start(PresetConfig(name="second"))
    assert second.run_id != first.run_id and second.completed_runs == 0
    runner = factory.active()
    coordinator.shutdown()
    assert runner.stopped.is_set() and coordinator.get_state().state == "idle"


def test_websocket_disconnect_unsubscribes(client):
    coordinator = client.app.state.coordinator
    with client.websocket_connect("/ws/events") as websocket:
        assert websocket.receive_json()["type"] == "init"
        assert len(coordinator._subscribers) == 1
    assert len(coordinator._subscribers) == 0


def test_cli_web_subcommand_defaults():
    from fgo_maa.cli import build_parser

    args = build_parser().parse_args(["web", "--port", "9000", "--no-browser"])
    assert args.command == "web"
    assert args.port == 9000
    assert args.no_browser is True
