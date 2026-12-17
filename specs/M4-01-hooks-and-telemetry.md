# Spec M4-01: 战斗生命周期 Hook 事件总线与 SQLite Telemetry 统计存储

## 1. 目标与非目标
- **目标**：实现 Milestone 4 扩展生态的两大基础设施模块（均零 `maa` 依赖、100% 离线可测）及完备单元测试：
  1. `src/fgo_maa/hooks/events.py` & `src/fgo_maa/hooks/builtin.py`：不可变生命周期事件模型、容错隔离的 `HookBus` 事件总线、自动记账的 `TelemetryHook` 与可插拔 `NotifierHook`；
  2. `src/fgo_maa/engine/telemetry.py`：基于 Python 标准库 `sqlite3` 的刷本会话、单局耗时/回合/茶壶与掉落统计持久化存储及 JSONL 导出器。
- **非目标**：
  - 不接触 `maa`（`MaaFramework`）、`engine/runner.py`、`cli.py` 或星见茶壶控制器点击逻辑（均由主控后续桥接）。

## 2. 允许创建/修改的文件白名单（严禁改动白名单外任何文件）
- `src/fgo_maa/hooks/__init__.py`
- `src/fgo_maa/hooks/events.py`
- `src/fgo_maa/hooks/builtin.py`
- `src/fgo_maa/engine/__init__.py`（仅追加导出 `telemetry.py` 公开符号，保留全部既有导出）
- `src/fgo_maa/engine/telemetry.py`
- `tests/unit/test_hooks_and_telemetry.py`

## 3. 架构约束
- `src/fgo_maa/hooks/` 与 `src/fgo_maa/engine/telemetry.py` **严禁** `import maa`、`import cv2` 或 `import numpy`。
- 仅使用 Python 标准库（`sqlite3`, `json`, `uuid`, `datetime`, `pathlib`, `dataclasses`, `enum`, `typing`, `logging` 等）与 `pydantic` v2。
- 必须通过 `ruff check`（行宽 ≤ 100，规则 `E, F, I, B, UP`）与全部目标 `pytest`。

## 4. 精确接口与数据契约

### 4.1 `src/fgo_maa/hooks/events.py`

1. **枚举 `HookEventType(StrEnum)`**：
   - `SESSION_START = "session_start"`
   - `RUN_START = "run_start"`
   - `SUPPORT_SELECTED = "support_selected"`
   - `PARTY_ENTERED = "party_entered"`
   - `WAVE_CHANGED = "wave_changed"`
   - `TURN_STARTED = "turn_started"`
   - `TURN_COMPLETED = "turn_completed"`
   - `DROPS_OBSERVED = "drops_observed"`
   - `RUN_COMPLETED = "run_completed"`
   - `SESSION_END = "session_end"`
   - `ERROR_OCCURRED = "error_occurred"`

2. **不可变事件与错误模型（Pydantic v2 `ConfigDict(frozen=True)`）**：
   - `HookEvent(BaseModel)`:
     - `event_type: HookEventType`
     - `timestamp: float = Field(default_factory=time.time)`（Unix 秒时间戳）
     - `session_id: str = ""`
     - `run_index: int = Field(default=0, ge=0)`（1-based 局号，0 表示会话级事件）
     - `wave_index: int | None = None`（0-based）
     - `turn_index: int | None = None`（1-based 单局回合号）
     - `payload: dict[str, Any] = Field(default_factory=dict)`
   - `HookDispatchError(BaseModel)`:
     - `hook_name: str`
     - `event_type: HookEventType`
     - `error_type: str`
     - `message: str`

3. **Hook 协议与事件总线**：
   - `@runtime_checkable class LifecycleHook(Protocol)`:
     - `name: str`
     - `enabled: bool`
     - `on_event(self, event: HookEvent) -> None`
   - `class HookBus`:
     - `__init__(self) -> None`
     - `register(self, hook: LifecycleHook, *, replace: bool = False) -> None`：
       - 若 `hook.name` 已存在且 `replace=False`，抛 `ValueError`；`replace=True` 则替换原位（或覆盖后保留注册顺序）。
     - `unregister(self, name: str) -> bool`：移除指定 Hook，存在返回 `True`，否则 `False`。
     - `get(self, name: str) -> LifecycleHook | None`
     - `list_hooks(self) -> tuple[LifecycleHook, ...]`（按注册顺序）
     - `emit(self, event: HookEvent, *, strict: bool = False) -> tuple[HookDispatchError, ...]`：
       - 按注册顺序遍历全部 `hook.enabled is True` 的 Hook 调用 `hook.on_event(event)`；
       - 若某 Hook 抛出异常：
         - 当 `strict=True` 时立即向上抛出原异常；
         - 当 `strict=False`（默认，防 Hook 故障拖垮核心战斗循环）时捕获异常，构造 `HookDispatchError` 收集并继续执行其余 Hook；
       - 返回本次派发产生的 `tuple[HookDispatchError, ...]`。

### 4.2 `src/fgo_maa/engine/telemetry.py`

1. **不可变记录与聚合模型（Pydantic v2 `ConfigDict(frozen=True)`）**：
   - `DropItemRecord(BaseModel)`:
     - `item_name: str`（非空去首尾空格，空串抛 `ValueError`）
     - `count: int = Field(default=1, ge=1)`
   - `RunRecord(BaseModel)`:
     - `run_id: int`
     - `session_id: str`
     - `run_index: int`
     - `duration_sec: float`
     - `turns: int`
     - `waves: int`
     - `ap_spent: int`
     - `teapot_used: bool`
     - `status: str`
     - `recorded_at: str`（ISO-8601 UTC 字符串）
     - `drops: tuple[DropItemRecord, ...] = ()`
   - `SessionRecord(BaseModel)`:
     - `session_id: str`
     - `plan_name: str`
     - `server: str`
     - `controller_mode: str`
     - `status: str`
     - `stop_reason: str`
     - `started_at: str`
     - `finished_at: str | None = None`
     - `metadata: dict[str, Any] = Field(default_factory=dict)`
   - `SessionSummary(BaseModel)`:
     - `session: SessionRecord`
     - `completed_runs: int`
     - `failed_runs: int`
     - `total_duration_sec: float`
     - `avg_duration_sec: float`（0 局时为 `0.0`）
     - `min_duration_sec: float | None`（0 局时为 `None`）
     - `max_duration_sec: float | None`（0 局时为 `None`）
     - `total_turns: int`
     - `total_ap_spent: int`
     - `teapots_used: int`
     - `drop_totals: dict[str, int]`（各掉落物总数量，按键名排序）
     - `drop_rates: dict[str, float]`（各掉落物每完成局平均掉落数 `total / completed_runs`，0 局时为空 dict `{}`）
   - `GlobalStats(BaseModel)`:
     - `total_sessions: int`
     - `total_completed_runs: int`
     - `total_turns: int`
     - `total_duration_sec: float`
     - `avg_run_duration_sec: float`
     - `total_ap_spent: int`
     - `total_teapots_used: int`
     - `drop_totals: dict[str, int]`

2. **SQLite 存储类 `TelemetryStore`**：
   - `__init__(self, db_path: Path | str = ":memory:") -> None`：
     - 若为文件路径且父目录不存在，自动创建父目录；
     - 启用 `PRAGMA foreign_keys = ON`（对文件库启用 `PRAGMA journal_mode = WAL`）；
     - 幂等创建三张表：`sessions`、`runs`（外键关联 `sessions.session_id`）、`drops`（外键关联 `runs.id`）及必要索引。
   - 支持上下文管理器 `__enter__` / `__exit__` 及 `close() -> None`。
   - `start_session(self, *, plan_name: str = "unnamed", server: str = "cn", controller_mode: str = "hybrid", session_id: str | None = None, metadata: Mapping[str, Any] | None = None) -> str`：
     - 插入一条 `status="running"` 的会话记录，返回 `session_id`（未传入则用 `uuid4().hex[:12]` 生成）。
   - `finish_session(self, session_id: str, *, status: str = "completed", stop_reason: str = "") -> None`：
     - 更新 `status`、`stop_reason`、`finished_at`；若 `session_id` 不存在抛 `KeyError`。
   - `record_run(self, session_id: str, *, run_index: int, duration_sec: float, turns: int = 0, waves: int = 0, ap_spent: int = 0, teapot_used: bool = False, status: str = "completed", drops: Sequence[DropItemRecord | tuple[str, int]] = ()) -> int`：
     - 校验 `run_index >= 1`、`duration_sec >= 0.0`、`turns >= 0`、`waves >= 0`、`ap_spent >= 0`（非法抛 `ValueError`）；
     - 校验 `session_id` 存在（否则抛 `KeyError`）；
     - 在同一事务中写入 `runs` 与对应的 `drops` 行，返回新插入的 `run_id`。
   - `list_runs(self, session_id: str) -> tuple[RunRecord, ...]`：按 `run_index` 升序返回该会话所有局记录（含各自 `drops`）。
   - `get_session(self, session_id: str) -> SessionRecord`：不存在抛 `KeyError`。
   - `get_session_summary(self, session_id: str) -> SessionSummary`：按上述定义汇总统计（`completed_runs` 仅统计 `status == "completed"` 的局，`avg/min/max_duration_sec` 基于 completed 局计算；`failed_runs` 统计非 `"completed"` 局）。
   - `list_recent_sessions(self, *, limit: int = 20) -> tuple[SessionRecord, ...]`：按插入倒序（最新在前）返回至多 `limit` 条会话。
   - `get_global_stats(self) -> GlobalStats`：汇总全库统计。
   - `export_session_jsonl(self, session_id: str, output_path: Path) -> int`：
     - 写出 JSONL 文件：第 1 行为 `{"record_type": "session", ...}`，随后每行为一条 `{"record_type": "run", ...}`；返回写出的总行数。

### 4.3 `src/fgo_maa/hooks/builtin.py`

1. **`TelemetryHook`**：
   - `__init__(self, store: TelemetryStore, *, name: str = "telemetry", enabled: bool = True) -> None`
   - 订阅 `HookBus` 事件自动记账：
     - `SESSION_START`：调用 `store.start_session(...)`（从 `event.payload` 取 `plan_name`, `server`, `controller_mode`, `metadata`，使用 `event.session_id` 若非空），保存 `self.active_session_id`；
     - `RUN_START`：重置本局暂存态（记录开始时间戳、清空暂存 `drops`、`turns=0`、`waves=0`、`teapot_used=False`）；
     - `WAVE_CHANGED`：累计本局波次；
     - `TURN_COMPLETED`：累计本局回合数；
     - `PARTY_ENTERED`：若 `event.payload.get("teapot_used")` 为真，标记本局 `teapot_used=True`；
     - `DROPS_OBSERVED`：解析 `event.payload.get("drops", ())`（支持 `DropItemRecord`、`{"item_name": ..., "count": ...}` 或 `(name, count)`）追加至本局暂存掉落；
     - `RUN_COMPLETED`：将本局写入 `store.record_run(...)`（`duration_sec` 优先取 `event.payload.get("duration_sec")`，缺省按 `max(0.0, event.timestamp - run_start_ts)` 计算；`turns` 优先取 `event.payload.get("turns")` 否则用累计值；`ap_spent` 取 `event.payload.get("ap_spent", 0)`；`teapot_used` 取 `bool(event.payload.get("teapot_used", pending_teapot))`；`status` 取 `event.payload.get("status", "completed")`；合并 payload 中的 `drops` 与暂存 `drops`）；
     - `SESSION_END`：若 `active_session_id` 非空，调用 `store.finish_session(...)` 并清空 `active_session_id`。

2. **`NotificationMessage(BaseModel, frozen=True)` & `NotifierHook`**：
   - `NotificationMessage`: `title: str`, `body: str`, `event_type: HookEventType`, `session_id: str`, `run_index: int`
   - `NotifierHook`:
     - `__init__(self, *, sender: Callable[[NotificationMessage], None] | None = None, notify_on: Collection[HookEventType] = (HookEventType.SESSION_END, HookEventType.ERROR_OCCURRED), name: str = "notifier", enabled: bool = True) -> None`
     - 公开属性 `sent_messages: list[NotificationMessage]`（记录每次发出的通知，便于测试与控制台查看）；
     - 收到命中 `notify_on` 的事件时，构造简洁清晰的中文/双语 `NotificationMessage`，追加到 `sent_messages`，若 `sender` 非空则调用 `sender(msg)`。

### 4.4 包导出
- `src/fgo_maa/hooks/__init__.py` 导出：`HookBus`, `HookDispatchError`, `HookEvent`, `HookEventType`, `LifecycleHook`, `NotificationMessage`, `NotifierHook`, `TelemetryHook`。
- `src/fgo_maa/engine/__init__.py` 追加导出：`DropItemRecord`, `GlobalStats`, `RunRecord`, `SessionRecord`, `SessionSummary`, `TelemetryStore`。

## 5. 必须覆盖的测试清单
`tests/unit/test_hooks_and_telemetry.py`：
1. `HookBus`：注册、重复注册报错、`replace=True` 替换、注销、`enabled=False` 跳过、按注册顺序派发、默认 `strict=False` 异常隔离不阻断后续 Hook 并返回 `HookDispatchError`、`strict=True` 直接抛异常；
2. `TelemetryStore`：
   - 内存库与 `tmp_path` 持久化文件库（关闭重开后数据完整保留）；
   - 多会话 + 多局记录 + 掉落物聚合、`avg/min/max_duration_sec`、含失败局时 `completed_runs`/`failed_runs` 与 `drop_rates` 正确性、0 局会话的边界值；
   - `list_recent_sessions` 排序与 `limit`、`get_global_stats` 跨会话汇总；
   - `export_session_jsonl` 格式与行数校验；
   - 非法参数（负数耗时、空掉落名、未知 `session_id`）精确抛 `ValueError`/`KeyError`；
3. `TelemetryHook`：通过 `HookBus.emit` 驱动完整 `SESSION_START -> RUN_START -> PARTY_ENTERED(teapot) -> WAVE_CHANGED -> TURN_COMPLETED -> DROPS_OBSERVED -> RUN_COMPLETED -> SESSION_END` 生命周期，核验 SQLite 中落盘汇总完全准确；
4. `NotifierHook`：验证仅对订阅事件触发通知、回调 `sender` 被调用且 `sent_messages` 内容准确、`enabled=False` 不触发。

## 6. 验收命令（Codex 交回前必须运行并全部通过）
```bash
PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest tests/unit/test_hooks_and_telemetry.py
/Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/ruff check src/fgo_maa/hooks src/fgo_maa/engine tests/unit/test_hooks_and_telemetry.py
```
