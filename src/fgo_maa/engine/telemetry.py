"""Offline SQLite telemetry with atomic run/drop writes and JSONL export."""

import json
import math
import sqlite3
import threading
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DropItemRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_name: str
    count: int = Field(default=1, ge=1)

    @field_validator("item_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("item_name must not be empty")
        return value


class RunRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: int
    session_id: str
    run_index: int
    duration_sec: float
    turns: int
    waves: int
    ap_spent: int
    teapot_used: bool
    status: str
    recorded_at: str
    drops: tuple[DropItemRecord, ...] = ()


class SessionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: str
    plan_name: str
    server: str
    controller_mode: str
    status: str
    stop_reason: str
    started_at: str
    finished_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SessionSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    session: SessionRecord
    completed_runs: int
    failed_runs: int
    total_duration_sec: float
    avg_duration_sec: float
    min_duration_sec: float | None
    max_duration_sec: float | None
    total_turns: int
    total_ap_spent: int
    teapots_used: int
    drop_totals: dict[str, int]
    drop_rates: dict[str, float]


class GlobalStats(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_sessions: int
    total_completed_runs: int
    total_turns: int
    total_duration_sec: float
    avg_run_duration_sec: float
    total_ap_spent: int
    total_teapots_used: int
    drop_totals: dict[str, int]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _drop_totals(runs: Sequence[RunRecord]) -> dict[str, int]:
    totals: Counter[str] = Counter()
    for run in runs:
        for drop in run.drops:
            totals[drop.item_name] += drop.count
    return dict(sorted(totals.items()))


class TelemetryStore:
    def __init__(self, db_path: Path | str = ":memory:") -> None:
        path = str(db_path)
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        if path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY, plan_name TEXT NOT NULL,
                server TEXT NOT NULL, controller_mode TEXT NOT NULL,
                status TEXT NOT NULL, stop_reason TEXT NOT NULL,
                started_at TEXT NOT NULL, finished_at TEXT, metadata TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
                run_index INTEGER NOT NULL, duration_sec REAL NOT NULL, turns INTEGER NOT NULL,
                waves INTEGER NOT NULL, ap_spent INTEGER NOT NULL, teapot_used INTEGER NOT NULL,
                status TEXT NOT NULL, recorded_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS drops (
                id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id),
                item_name TEXT NOT NULL, count INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS runs_session_index ON runs(session_id, run_index);
            CREATE INDEX IF NOT EXISTS drops_run_id ON drops(run_id);
        """)

    def __enter__(self) -> "TelemetryStore":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def start_session(
        self,
        *,
        plan_name: str = "unnamed",
        server: str = "cn",
        controller_mode: str = "hybrid",
        session_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> str:
        session_id = uuid4().hex[:12] if session_id is None else session_id
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    plan_name,
                    server,
                    controller_mode,
                    "running",
                    "",
                    _now(),
                    None,
                    json.dumps(dict(metadata) if metadata is not None else {}, ensure_ascii=False),
                ),
            )
        return session_id

    def finish_session(
        self,
        session_id: str,
        *,
        status: str = "completed",
        stop_reason: str = "",
    ) -> None:
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "UPDATE sessions SET status = ?, stop_reason = ?, finished_at = ? "
                "WHERE session_id = ?",
                (status, stop_reason, _now(), session_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(session_id)

    def record_run(
        self,
        session_id: str,
        *,
        run_index: int,
        duration_sec: float,
        turns: int = 0,
        waves: int = 0,
        ap_spent: int = 0,
        teapot_used: bool = False,
        status: str = "completed",
        drops: Sequence[DropItemRecord | tuple[str, int]] = (),
    ) -> int:
        if run_index < 1:
            raise ValueError("run_index must be >= 1")
        if not math.isfinite(duration_sec) or duration_sec < 0:
            raise ValueError("duration_sec must be finite and >= 0")
        if turns < 0 or waves < 0 or ap_spent < 0:
            raise ValueError("turns, waves and ap_spent must be >= 0")
        with self._lock:
            self.get_session(session_id)
            parsed = tuple(
                drop
                if isinstance(drop, DropItemRecord)
                else DropItemRecord(item_name=drop[0], count=drop[1])
                for drop in drops
            )
            with self._connection:
                cursor = self._connection.execute(
                    "INSERT INTO runs (session_id, run_index, duration_sec, turns, waves, "
                    "ap_spent, teapot_used, status, recorded_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        session_id,
                        run_index,
                        duration_sec,
                        turns,
                        waves,
                        ap_spent,
                        teapot_used,
                        status,
                        _now(),
                    ),
                )
                run_id = cursor.lastrowid
                assert run_id is not None
                self._connection.executemany(
                    "INSERT INTO drops (run_id, item_name, count) VALUES (?, ?, ?)",
                    [(run_id, drop.item_name, drop.count) for drop in parsed],
                )
            return run_id

    def list_runs(self, session_id: str) -> tuple[RunRecord, ...]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT id AS run_id, * FROM runs WHERE session_id = ? ORDER BY run_index, id",
                (session_id,),
            ).fetchall()
            return tuple(
                RunRecord(
                    **dict(row),
                    drops=tuple(
                        DropItemRecord(**dict(drop))
                        for drop in self._connection.execute(
                            "SELECT item_name, count FROM drops WHERE run_id = ? ORDER BY id",
                            (row["run_id"],),
                        )
                    ),
                )
                for row in rows
            )

    @staticmethod
    def _session(row: sqlite3.Row) -> SessionRecord:
        values = dict(row)
        values["metadata"] = json.loads(values["metadata"])
        return SessionRecord(**values)

    def get_session(self, session_id: str) -> SessionRecord:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            raise KeyError(session_id)
        return self._session(row)

    def get_session_summary(self, session_id: str) -> SessionSummary:
        with self._lock:
            session = self.get_session(session_id)
            runs = self.list_runs(session_id)
        durations = [run.duration_sec for run in runs if run.status == "completed"]
        totals = _drop_totals(runs)
        return SessionSummary(
            session=session,
            completed_runs=len(durations),
            failed_runs=len(runs) - len(durations),
            total_duration_sec=sum(run.duration_sec for run in runs),
            avg_duration_sec=sum(durations) / len(durations) if durations else 0.0,
            min_duration_sec=min(durations, default=None),
            max_duration_sec=max(durations, default=None),
            total_turns=sum(run.turns for run in runs),
            total_ap_spent=sum(run.ap_spent for run in runs),
            teapots_used=sum(run.teapot_used for run in runs),
            drop_totals=totals,
            drop_rates={name: count / len(durations) for name, count in totals.items()}
            if durations
            else {},
        )

    def list_recent_sessions(self, *, limit: int = 20) -> tuple[SessionRecord, ...]:
        if limit < 0:
            raise ValueError("limit must be >= 0")
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM sessions ORDER BY rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return tuple(self._session(row) for row in rows)

    def get_global_stats(self) -> GlobalStats:
        with self._lock:
            sessions = self._connection.execute("SELECT session_id FROM sessions").fetchall()
            runs = tuple(run for row in sessions for run in self.list_runs(row["session_id"]))
        durations = [run.duration_sec for run in runs if run.status == "completed"]
        return GlobalStats(
            total_sessions=len(sessions),
            total_completed_runs=len(durations),
            total_turns=sum(run.turns for run in runs),
            total_duration_sec=sum(run.duration_sec for run in runs),
            avg_run_duration_sec=sum(durations) / len(durations) if durations else 0.0,
            total_ap_spent=sum(run.ap_spent for run in runs),
            total_teapots_used=sum(run.teapot_used for run in runs),
            drop_totals=_drop_totals(runs),
        )

    def export_session_jsonl(self, session_id: str, output_path: Path) -> int:
        session = self.get_session(session_id)
        runs = self.list_runs(session_id)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as output:
            for kind, record in [("session", session), *(("run", run) for run in runs)]:
                output.write(
                    json.dumps(
                        {"record_type": kind, **record.model_dump(mode="json")},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return 1 + len(runs)
