# Spec M4-02: Chaldea/Laplace 导入器与任务插件注册表/状态机

## 1. 目标与非目标
- **目标**：实现 Milestone 4 的外部模拟器导入器与可插拔任务插件核心状态机（全部零 `maa` 依赖、100% 离线可测）及完备单元测试：
  1. `src/fgo_maa/importers/chaldea_importer.py`：将 Chaldea / Laplace 战斗模拟器导出的 JSON 剧本无损转换为统一 `BattlePlan` IR，并提供格式自动嗅探 `is_chaldea_format`；
  2. `src/fgo_maa/tasks/base.py`：独立任务插件协议 `TaskPlugin`、结果模型 `TaskResult` 与注册表 `TaskRegistry`；
  3. `src/fgo_maa/tasks/planners.py`：4 个高频效率工具的纯领域状态机与规则引擎：
     - 无限池抽箱（`LotteryConfig` / `LotteryStateMachine`，支持联动礼物盒）；
     - 礼物盒筛选与国服 OCR 堆叠数解析（`GiftBoxFilterConfig` / `parse_gift_stack_count` / `GiftBoxPlanner`）；
     - 普通技能 + 附加技能升级（`SkillUpgradeConfig` / `SkillUpgradeStateMachine`）；
     - 每日多关卡队列编排（`DailyQueueConfig` / `DailyQueuePlanner`）。
- **非目标**：
  - 不接触 `maa`（`MaaFramework`）、`cv2`、`numpy`、控制器点击或 `cli.py`（均由主控后续桥接）。

## 2. 允许创建/修改的文件白名单（严禁改动白名单外任何文件）
- `src/fgo_maa/importers/__init__.py`（仅追加导出 Chaldea 导入器公开符号，保留全部既有导出）
- `src/fgo_maa/importers/chaldea_importer.py`
- `src/fgo_maa/tasks/__init__.py`
- `src/fgo_maa/tasks/base.py`
- `src/fgo_maa/tasks/planners.py`
- `tests/unit/test_chaldea_importer.py`
- `tests/unit/test_tasks_planners.py`

## 3. 架构约束
- 所有白名单模块 **严禁** `import maa`、`import cv2` 或 `import numpy`。
- 仅使用 Python 标准库与 `pydantic` v2（以及 `fgo_maa.domain`）。
- 必须通过 `ruff check`（行宽 ≤ 100，规则 `E, F, I, B, UP`）与全部目标 `pytest`。

## 4. 精确接口与数据契约

### 4.1 `src/fgo_maa/importers/chaldea_importer.py`
复用 `fgo_maa.domain.plan` 与 `fgo_maa.domain.support_policy`：

1. **格式嗅探 `is_chaldea_format(data: Mapping[str, Any]) -> bool`**：
   - 若 `data` 为 mapping 且非空：
     - 满足以下任一特征即视为 Chaldea / Laplace 格式（同时排除典型 FGA 配置含 `autoskill_cmd`）：
       - 含 `"format"` / `"source"` 字段且小写包含 `"chaldea"` 或 `"laplace"`；
       - 或含 `"laplace"` / `"battle_actions"` / `"turns"`（且不含 `"autoskill_cmd"`）；
       - 或含 `"waves"` 且 `"waves"` 为列表且不含 `"autoskill_cmd"`。

2. **动作与剧本转换 `import_chaldea_config(data: Mapping[str, Any]) -> BattlePlan`**：
   - 非 `Mapping` 抛 `PlanParseError`。
   - **元信息**：
     - `name`: 取 `data.get("name") or data.get("title") or "unnamed"`；
     - `notes`: 取 `data.get("notes") or data.get("description") or ""`；
     - `party`: 若提供整型 `1..15` 直接保留（非法抛 `PlanParseError`）。
   - **支持的两种结构**：
     - **结构 A（分波次 `waves`）**：`waves: [{"turns": [{"actions": [...]}], "card_priority": ...}, ...]`（也兼容每个 wave 直接是动作列表列表 `[[action, ...], ...]`）；
     - **结构 B（扁平回合 `turns` / `battle_actions`）**：`turns: [{"wave": 1, "actions": [...]}, ...]`，按 `wave`（1-based 整数，缺省为 `1`）分组组装为有序 `WavePlan`（若 wave 跳号如 1 -> 3，中间补空 `WavePlan()`，波次号 `< 1` 抛 `PlanParseError`）。
   - **支持的动作对象格式**（字段名做合理兼容，未知动作或越界参数一律抛 `PlanParseError`）：
     - **从者技能**（`type` / `kind` 为 `"servant_skill"`, `"skill"`, `"S"`）：
       - `servant`（`1..3`）、`skill`（`1..3`），若用 Laplace 扁平 `index`（`1..9`）则 `servant = (index-1)//3 + 1, skill = (index-1)%3 + 1`；
       - 可选 `target`（单值）或 `targets`（列表）：支持整数 `1/2/3`（映射 `SERVANT_1/2/3`）、字符串 `"1"/"2"/"3"/"servant_1"/"left"/"right"/"transform"/"choice_2_a"...`；
       - 输出 `ServantSkillAction`。
     - **御主技能**（`"master_skill"`, `"master"`, `"M"`）：
       - `skill`（`1..3`）、可选 `target`；输出 `MasterSkillAction`。
     - **换人**（`"order_change"`, `"swap"`, `"X"`）：
       - `starting`（或 `front` / `from`, `1..3`）、`sub`（或 `back` / `to`, `1..3`）；输出 `OrderChangeAction`。
     - **切换敌方目标**（`"target_enemy"`, `"enemy"`, `"T"`）：
       - `enemy`（或 `target`, `1..3`）；输出 `TargetEnemyAction`。
     - **令咒**（`"command_spell"`, `"CS"`）：
       - `spell`（默认 `1`）、可选 `target`；输出 `CommandSpellAction`。
     - **宝具 / 攻击**（`"np"`, `"attack"`, `"NP"`, `"A"`）：
       - 支持单宝具 `servant: int`（`1..3`）或多宝具 `nps: list[int]`（元素 `1..3`），及可选 `cards_before_np: int`（`0..2`，默认 `0`）；
       - 同回合内相邻多个 `AttackAction` 自动按 `.merge(...)` 合并！
     - **空操作**（`"noop"`, `"pass"`）：输出 `NoOpAction`。
   - **可选卡序与进阶选项**：
     - `card_priority` / `default_card_priority`：若为字符串则调用 `CardPriorityRule.from_fga_string(...)`；
     - `card_options` / `default_card_options`：透传校验 `AdvancedCardOptions`；
     - `support`：透传校验 `SupportPolicy`；
     - `extensions`：保留原样并自动写入 `extensions["source"] = "chaldea"`（不覆盖已有 `"source"`）。

3. **文件加载 `load_chaldea_json_file(path: Path) -> BattlePlan`**：
   - 读取 UTF-8 JSON 并调用 `import_chaldea_config`，IO / JSON 错误统一包装为 `PlanParseError`。

### 4.2 `src/fgo_maa/tasks/base.py`

1. **枚举与模型**：
   - `TaskKind(StrEnum)`: `BATTLE = "battle"`, `LOTTERY = "lottery"`, `GIFT_BOX = "gift_box"`, `SKILL_UPGRADE = "skill_upgrade"`, `DAILY_QUEUE = "daily_queue"`
   - `TaskResult(BaseModel, frozen=True)`:
     - `task_name: str`
     - `kind: TaskKind`
     - `succeeded: bool`
     - `items_processed: int = Field(default=0, ge=0)`
     - `stop_reason: str = ""`
     - `metrics: dict[str, Any] = Field(default_factory=dict)`
2. **协议与注册表**：
   - `@runtime_checkable class TaskPlugin(Protocol)`:
     - `name: str`
     - `kind: TaskKind`
     - `description: str`
   - `class TaskRegistry`:
     - `register(self, plugin: TaskPlugin, *, replace: bool = False) -> None`（重名且 `replace=False` 抛 `ValueError`）
     - `unregister(self, name: str) -> bool`
     - `get(self, name: str) -> TaskPlugin | None`
     - `list_plugins(self, *, kind: TaskKind | None = None) -> tuple[TaskPlugin, ...]`

### 4.3 `src/fgo_maa/tasks/planners.py`

1. **无限池抽箱（Lottery）**：
   - `LotteryActionKind(StrEnum)`: `SPIN = "spin"`, `RESET_BOX = "reset_box"`, `OPEN_GIFT_BOX = "open_gift_box"`, `STOP = "stop"`
   - `LotteryConfig(BaseModel, frozen=True)`:
     - `target_boxes: int = Field(default=10, ge=1, le=5000)`
     - `reset_when_grand_prize_obtained: bool = False`（默认抽空当前箱重置；开启后大奖到手即重置）
     - `auto_open_gift_box: bool = True`（礼物盒满时自动联动清理礼物盒而非直接中止）
     - `max_gift_box_trips: int = Field(default=20, ge=0, le=500)`
   - `LotteryObservation(BaseModel, frozen=True)`:
     - `can_spin: bool = True`
     - `can_reset: bool = False`
     - `grand_prize_obtained: bool = False`
     - `box_empty: bool = False`
     - `gift_box_full: bool = False`
   - `LotteryDecision(BaseModel, frozen=True)`:
     - `kind: LotteryActionKind`
     - `reason: str = ""`
   - `LotteryStateMachine`:
     - 属性：`config`, `boxes_completed: int`, `spins_performed: int`, `gift_box_trips: int`
     - `decide(self, obs: LotteryObservation) -> LotteryDecision`：
       1. 若 `obs.gift_box_full`：若 `config.auto_open_gift_box` 且 `gift_box_trips < config.max_gift_box_trips` → 返回 `OPEN_GIFT_BOX`；否则 `STOP(reason="gift_box_full")`；
       2. 若 `obs.box_empty` 或（`config.reset_when_grand_prize_obtained and obs.grand_prize_obtained and obs.can_reset`）：
          - 若 `boxes_completed + 1 >= config.target_boxes` 且 `obs.box_empty` → `STOP(reason="target_boxes_reached")`（或若 `obs.can_reset` 且尚未达标则 `RESET_BOX`）；更明确约定：
            - 当 `boxes_completed >= config.target_boxes` → 立即 `STOP(reason="target_boxes_reached")`；
            - 触发重置条件（`obs.box_empty` 或 `config.reset_when_grand_prize_obtained and obs.grand_prize_obtained`）且 `obs.can_reset` 时：若 `boxes_completed + 1 >= config.target_boxes` 直接 `STOP(reason="target_boxes_reached")`（已抽满目标箱数无需多点一次重置），否则返回 `RESET_BOX`；
       3. 若 `obs.can_spin` → 返回 `SPIN`；
       4. 否则 → `STOP(reason="insufficient_currency_or_blocked")`。
     - `record_spin(self, count: int = 1) -> None`
     - `record_box_reset(self) -> None`（`boxes_completed += 1`）
     - `record_gift_box_trip(self) -> None`（`gift_box_trips += 1`）

2. **礼物盒筛选与国服 OCR 解析（Gift Box）**：
   - `GiftItemCategory(StrEnum)`: `EMBER_GOLD = "ember_gold"`, `EMBER_SILVER = "ember_silver"`, `APPLE = "apple"`, `OTHER = "other"`
   - `GiftBoxFilterConfig(BaseModel, frozen=True)`:
     - `max_ember_stack: int = Field(default=4, ge=0, le=100)`（仅领取堆叠数 `<= max_ember_stack` 的狗粮，0 表示不限）
     - `claim_gold_embers: bool = True`
     - `claim_silver_embers: bool = True`
     - `claim_apples: bool = False`
     - `claim_other: bool = False`
     - `max_claims: int = Field(default=200, ge=1, le=5000)`
     - `max_null_swipes: int = Field(default=3, ge=1, le=20)`
   - `GiftItemObservation(BaseModel, frozen=True)`:
     - `category: GiftItemCategory`
     - `stack_text: str = ""`（OCR 原始文本，如 `"×3"`, `"x 5"`, `"10个"`）
     - `stack_count: int | None = None`（若未显式给出，决策函数自动调 `parse_gift_stack_count(stack_text)`）
   - `parse_gift_stack_count(ocr_text: str) -> int | None`：
     - 兼容国服 PPOCRv4 常见输出与杂字符：全角数字转半角、识别 `"×3"` / `"x5"` / `"X 12"` / `"3个"` / `"× 1"` / 常见误识别（`O/o -> 0`, `l/I -> 1`, `S -> 5` 仅当紧跟在 `x/×` 后且无合法数字时兜底），提取正整数 `1..999`；无有效数字或 `<= 0` 返回 `None`。
   - `should_claim_gift_item(item: GiftItemObservation, config: GiftBoxFilterConfig) -> bool`：
     - `EMBER_GOLD`：需 `config.claim_gold_embers` 为真；若 `config.max_ember_stack > 0`，必须解析出合法 `count` 且 `count <= config.max_ember_stack`（无法解析堆叠数时保守返回 `False`，防止误领 50 堆叠存仓狗粮！）；
     - `EMBER_SILVER`：需 `config.claim_silver_embers` 为真，同样遵守 `max_ember_stack` 规则；
     - `APPLE`：返回 `config.claim_apples`；
     - `OTHER`：返回 `config.claim_other`。

3. **普通技能 + 附加技能升级（Skill Upgrade）**：
   - `SkillCategory(StrEnum)`: `NORMAL = "normal"`, `APPEND = "append"`
   - `SkillTargetSpec(BaseModel, frozen=True)`:
     - `category: SkillCategory`
     - `slot: int`（`NORMAL` 校验 `1..3`；`APPEND` 校验 `1..5`）
     - `current_level: int = Field(ge=1, le=10)`
     - `target_level: int = Field(ge=1, le=10)`（校验 `target_level >= current_level`）
   - `SkillUpgradeActionKind(StrEnum)`: `SWITCH_TAB = "switch_tab"`, `SELECT_SKILL = "select_skill"`, `CLICK_ENHANCE = "click_enhance"`, `SKIP_SKILL = "skip_skill"`, `DONE = "done"`
   - `SkillUpgradeDecision(BaseModel, frozen=True)`:
     - `kind: SkillUpgradeActionKind`
     - `category: SkillCategory | None = None`
     - `slot: int | None = None`
     - `reason: str = ""`
   - `SkillUpgradeStateMachine`:
     - `__init__(self, targets: Sequence[SkillTargetSpec], *, active_tab: SkillCategory = SkillCategory.NORMAL) -> None`
     - 属性：`active_tab`, `selected_skill: tuple[SkillCategory, int] | None`, `levels: dict[tuple[SkillCategory, int], int]`, `skipped: set[tuple[SkillCategory, int]]`, `enhancements_done: int`
     - `next_decision(self, *, can_enhance_current: bool = True) -> SkillUpgradeDecision`：
       - 按 `targets` 顺序找第一个未跳过且当前等级 `< target_level` 的技能；
       - 若全部完成或跳过 → 返回 `DONE`；
       - 若 `active_tab != target.category` → 返回 `SWITCH_TAB(category=target.category)`；
       - 若 `selected_skill != (target.category, target.slot)` → 返回 `SELECT_SKILL(category=target.category, slot=target.slot)`；
       - 若 `not can_enhance_current`（素材/QP 不足导致按钮灰显）→ 返回 `SKIP_SKILL(category=target.category, slot=target.slot, reason="insufficient_materials_or_qp")`；
       - 否则 → 返回 `CLICK_ENHANCE(category=target.category, slot=target.slot)`。
     - `record_tab_switched(self, category: SkillCategory) -> None`
     - `record_skill_selected(self, category: SkillCategory, slot: int) -> None`
     - `record_enhanced(self) -> None`（当前选中技能等级 `+1`，`enhancements_done += 1`）
     - `record_skipped(self, category: SkillCategory, slot: int) -> None`（加入 `skipped`，若当前选中为该技能则清空 `selected_skill`）

4. **每日多关卡队列编排（Daily Queue）**：
   - `QueueFailurePolicy(StrEnum)`: `STOP = "stop"`, `SKIP = "skip"`
   - `DailyQueueItem(BaseModel, frozen=True)`:
     - `name: str`（非空）
     - `kind: TaskKind = TaskKind.BATTLE`
     - `plan_path: str | None = None`
     - `fga_cmd: str | None = None`
     - `max_runs: int = Field(default=1, ge=1, le=500)`
     - `ap_per_run: int = Field(default=40, ge=0, le=200)`
     - `teapot: bool = False`
     - `enabled: bool = True`
     - `params: dict[str, Any] = Field(default_factory=dict)`
   - `DailyQueueConfig(BaseModel, frozen=True)`:
     - `name: str = "daily-queue"`
     - `items: tuple[DailyQueueItem, ...] = ()`
     - `ap_budget: int | None = Field(default=None, ge=0)`（总 AP 预算，超过预算的后续项按剩余 AP 自动缩减 `max_runs` 或跳过）
     - `on_failure: QueueFailurePolicy = QueueFailurePolicy.SKIP`
   - `PlannedQueueStep(BaseModel, frozen=True)`:
     - `item: DailyQueueItem`
     - `planned_runs: int`
     - `estimated_ap: int`
   - `DailyQueuePlanner`:
     - `plan_steps(config: DailyQueueConfig) -> tuple[PlannedQueueStep, ...]`：
       - 过滤 `enabled=False` 项；
       - 若 `config.ap_budget is None`：每项按原 `max_runs` 排程；
       - 若 `config.ap_budget` 非空：维护 `remaining_ap`，对 `ap_per_run == 0` 的非耗体任务（如 `gift_box`/`skill_upgrade`）直接按 `max_runs` 排程；对耗体任务取 `affordable = min(item.max_runs, remaining_ap // item.ap_per_run)`，若 `affordable > 0` 则排入并扣除 `affordable * item.ap_per_run`，否则跳过！
     - `should_continue_after_result(config: DailyQueueConfig, result: TaskResult) -> bool`：成功返回 `True`；失败时 `SKIP -> True`，`STOP -> False`。

### 4.4 包导出
- `src/fgo_maa/importers/__init__.py` 追加导出：`import_chaldea_config`, `is_chaldea_format`, `load_chaldea_json_file`。
- `src/fgo_maa/tasks/__init__.py` 导出 `base.py` 与 `planners.py` 全部公开符号。

## 5. 必须覆盖的测试清单
1. `tests/unit/test_chaldea_importer.py`：
   - `is_chaldea_format`：正确区分 Chaldea/Laplace JSON vs FGA JSON（含 `autoskill_cmd`）；
   - 结构 A（`waves`）与结构 B（扁平 `turns` 带 `wave` 号及跳号补空波次）；
   - 全部动作映射（从者技能含扁平 `index=1..9`、多目标/变身/抉择、御主技能、换人、敌方目标、令咒、单/多宝具相邻合并、`cards_before_np`、`noop`）；
   - 可选 `card_priority`、`card_options`、`support` 与 `extensions["source"] == "chaldea"` 透传；
   - 文件加载与非法输入（越界槽位、未知动作、非法 JSON）抛 `PlanParseError`。
2. `tests/unit/test_tasks_planners.py`：
   - `TaskRegistry`：注册、冲突报错、`replace=True`、按 `TaskKind` 过滤；
   - `LotteryStateMachine`：正常抽箱、抽满重置、大奖提前重置、到达 `target_boxes` 停止、满礼物盒触发 `OPEN_GIFT_BOX` 与超次停止；
   - `parse_gift_stack_count` & `should_claim_gift_item`：国服各种 OCR 文本（`"×3"`, `"x 10"`, `"５个"`, `"×S"`, 乱码）与保守防误领 50 堆叠狗粮；
   - `SkillUpgradeStateMachine`：同时包含普通技能（1..3）与附加技能（1..5）的切页签、选中、升级递增、素材不足自动跳过继续下一个技能直至 `DONE`；校验 `NORMAL` 槽位 `4` 报错与 `APPEND` 槽位 `5` 合法；
   - `DailyQueuePlanner`：过滤禁用项、AP 预算精准缩减与跳过（非耗体任务如礼物盒不受 AP 预算阻断）、`on_failure` 策略判定。

## 6. 验收命令（Codex 交回前必须运行并全部通过）
```bash
PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest tests/unit/test_chaldea_importer.py tests/unit/test_tasks_planners.py
/Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/ruff check src/fgo_maa/importers src/fgo_maa/tasks tests/unit/test_chaldea_importer.py tests/unit/test_tasks_planners.py
```
