# Spec M2-01: BattlePlan IR 与 YAML / FGA 剧本导入器

## 1. 目标与非目标
- **目标**：实现与页面/框架完全解耦的纯 Python FGO 战斗剧本内部表示（`BattlePlan` IR），以及可插拔的 **FGA 紧凑语法 / `.fga` JSON 导入器** 与 **YAML 读写加载器**，并附带完备的 `pytest` 单元测试。
- **非目标**：
  - 不接触 `maa`（`MaaFramework`）、OpenCV、PlayCover 或任何 UI/控制器代码。
  - 不实现选卡执行算法（属于 `M2-02`）或 Chaldea 转换器（属于 `M4`，但模型需预留 `extensions` 字段）。

## 2. 允许创建/修改的文件白名单（严禁改动白名单外任何文件）
- `src/fgo_maa/domain/__init__.py`
- `src/fgo_maa/domain/plan.py`
- `src/fgo_maa/importers/__init__.py`
- `src/fgo_maa/importers/fga_importer.py`
- `src/fgo_maa/importers/yaml_loader.py`
- `tests/unit/test_battle_plan_and_importers.py`

## 3. 架构约束
- **零框架依赖**：仅允许使用 Python 3.12 标准库、`pydantic>=2` 与 `pyyaml`（`yaml`）；**严禁** `import maa` 或 `import cv2`。
- 代码必须通过 `ruff check`（行宽 ≤ 100，规则 `E, F, I, B, UP`）。
- 不可变值对象与 Pydantic 模型全部使用完整类型注解。

## 4. 精确接口与数据契约

### 4.1 `src/fgo_maa/domain/plan.py`
定义以下枚举、异常与 Pydantic v2 模型（`BaseModel`, `model_config = ConfigDict(frozen=True)`）：

1. **异常**：
   - `PlanParseError(ValueError)`: 所有 DSL / YAML / `.fga` 解析错误统一抛出该异常，携带清晰错误信息。

2. **枚举（`StrEnum`）**：
   - `CardType`: `BUSTER = "buster"`, `ARTS = "arts"`, `QUICK = "quick"`
   - `CardAffinity`: `WEAK = "weak"`, `NORMAL = "normal"`, `RESIST = "resist"`
   - `SkillTarget`:
     - `SERVANT_1 = "servant_1"`（FGA `1`）
     - `SERVANT_2 = "servant_2"`（FGA `2`）
     - `SERVANT_3 = "servant_3"`（FGA `3`）
     - `LEFT = "left"`（FGA `7`）
     - `RIGHT = "right"`（FGA `8`）
     - `TRANSFORM = "transform"`（FGA `M`）
     - `CHOICE_2_A = "choice_2_a"`（FGA `[Ch2A]` 及旧码 `K`）
     - `CHOICE_2_B = "choice_2_b"`（FGA `[Ch2B]` 及旧码 `U`）
     - `CHOICE_3_A = "choice_3_a"`（FGA `[Ch3A]`）
     - `CHOICE_3_B = "choice_3_b"`（FGA `[Ch3B]`）
     - `CHOICE_3_C = "choice_3_c"`（FGA `[Ch3C]`）

3. **卡色优先级模型**：
   - `CardPriorityItem(BaseModel)`: `affinity: CardAffinity`, `card_type: CardType`
   - `DEFAULT_CARD_PRIORITY: tuple[CardPriorityItem, ...]`: 9 项标准默认顺序：
     `WB, WA, WQ, B, A, Q, RB, RA, RQ`（即 Weak B/A/Q → Normal B/A/Q → Resist B/A/Q）。
   - `CardPriorityRule(BaseModel)`:
     - `items: tuple[CardPriorityItem, ...] = DEFAULT_CARD_PRIORITY`
     - 校验：`len(items) == 9` 且 9 个 `(affinity, card_type)` 组合必须两两互异（覆盖全部 3×3 组合），否则抛校验错误。
     - 类方法 `from_fga_string(cls, raw: str) -> CardPriorityRule`：解析如 `"WB, WA, WQ, B, A, Q, RB, RA, RQ"`（允许空格、大小写不敏感、单字符 `B/A/Q` 表示 `Normal`、两字符 `WB/XA/RQ` 等，非法长度/非法字符/非 9 项抛 `PlanParseError`）。
     - 实例方法 `to_fga_string(self) -> str`：输出 `"WB, WA, WQ, B, A, Q, RB, RA, RQ"`（`Normal` 省略 `X`）。

4. **回合动作联合类型（Discriminated Union on `kind`）**：
   - `ServantSkillAction`: `kind: Literal["servant_skill"] = "servant_skill"`, `servant: int` (`1..3`), `skill: int` (`1..3`), `targets: tuple[SkillTarget, ...] = ()`
   - `MasterSkillAction`: `kind: Literal["master_skill"] = "master_skill"`, `skill: int` (`1..3`), `target: SkillTarget | None = None`
   - `CommandSpellAction`: `kind: Literal["command_spell"] = "command_spell"`, `spell: int = 1`（FGA `o` 对应充能令咒 `1`）, `target: SkillTarget | None = None`
   - `OrderChangeAction`: `kind: Literal["order_change"] = "order_change"`, `starting: int` (`1..3`), `sub: int` (`1..3`)
   - `TargetEnemyAction`: `kind: Literal["target_enemy"] = "target_enemy"`, `enemy: int` (`1..3`)
   - `AttackAction`: `kind: Literal["attack"] = "attack"`, `nps: tuple[int, ...] = ()`（元素为 `1..3`，保持释放顺序）, `cards_before_np: int = 0`（`0..2`）
     - 校验：`nps` 中每个值在 `1..3`；`cards_before_np` 在 `0..2`。
     - 方法 `merge(self, other: AttackAction) -> AttackAction`：与 FGA `Atk + Atk` 一致——`nps = self.nps + other.nps`，若 `other.cards_before_np > 0` 则取 `other.cards_before_np` 否则保留 `self.cards_before_np`。
   - `NoOpAction`: `kind: Literal["noop"] = "noop"`
   - `TurnAction = Annotated[ServantSkillAction | MasterSkillAction | CommandSpellAction | OrderChangeAction | TargetEnemyAction | AttackAction | NoOpAction, Field(discriminator="kind")]`

5. **回合 / 波次 / 完整剧本模型**：
   - `TurnPlan(BaseModel)`: `actions: tuple[TurnAction, ...] = ()`
   - `WavePlan(BaseModel)`:
     - `turns: tuple[TurnPlan, ...] = ()`
     - `card_priority: CardPriorityRule | None = None`（`None` 时回退到 `BattlePlan.default_card_priority`）
   - `BattlePlan(BaseModel)`:
     - `name: str = "unnamed"`
     - `notes: str = ""`
     - `party: int | None = None`（`None` 或 `1..15`）
     - `waves: tuple[WavePlan, ...] = ()`
     - `default_card_priority: CardPriorityRule = Field(default_factory=CardPriorityRule)`
     - `extensions: dict[str, Any] = Field(default_factory=dict)`（预留给茶壶/助战/Chaldea 元数据）
     - 方法 `actions_for(self, wave_index: int, turn_index: int) -> tuple[TurnAction, ...]`：0-based 索引越界时安全返回 `()`（不抛异常）。
     - 方法 `card_priority_for(self, wave_index: int) -> CardPriorityRule`：若该波次存在且有独立 `card_priority` 则返回它，否则返回 `default_card_priority`。

### 4.2 `src/fgo_maa/importers/fga_importer.py`
提供以下公开函数：
1. `parse_fga_command(command: str) -> tuple[WavePlan, ...]`
   - 精确兼容 FGA `AutoSkillCommand.parse` 语法：
     - 波次分隔符 `,#,`；回合分隔符 `,`；忽略首尾空白（以及每回合内空白字符，便于排版）。
     - 从者技能：`a/b/c` → `(servant=1, skill=1/2/3)`；`d/e/f` → `(2, 1/2/3)`；`g/h/i` → `(3, 1/2/3)`。
     - 御主技能：`j/k/l` → `skill=1/2/3`（可选单个目标）。
     - 令咒：`o` → `CommandSpellAction(spell=1, target=...)`（可选单个目标）。
     - 目标解析：
       - 单目标：`1/2/3/7/8/K/U/M` 或方括号特殊目标 `[Ch2A]` / `[Ch2B]` / `[Ch3A]` / `[Ch3B]` / `[Ch3C]`。
       - 多目标（仅从者技能支持）：`(...)` 内串联多个单目标与特殊目标，例如 `a(1[Ch2A])`、`d(23)`、`g([Ch3B]1)`。
       - 未闭合的 `[`、未闭合的 `(`、空 `[]`、未知特殊目标、未知字符均必须抛出 `PlanParseError`。
     - 换人：`x<start 1-3><sub 1-3>` → `OrderChangeAction(starting, sub)`（缺参数或越界抛 `PlanParseError`）。
     - 选敌：`t<1-3>` → `TargetEnemyAction(enemy)`（缺参数或越界抛 `PlanParseError`）。
     - 宝具与前置平 A：`4/5/6` → `AttackAction(nps=(1/2/3,))`；`n<0-2>` → `AttackAction(cards_before_np=0/1/2)`；**相邻的 `AttackAction` 必须按 FGA 规则合并为同一个 `AttackAction`**（例如 `n145` → `AttackAction(nps=(1, 2), cards_before_np=1)`，`54` → `AttackAction(nps=(2, 1), cards_before_np=0)`）。
     - 空操作：`0` → `NoOpAction()`；空回合（如 `,#,4` 中第 1 面空串）生成 `TurnPlan(actions=())`。
2. `import_fga_config(data: Mapping[str, Any]) -> BattlePlan`
   - 兼容 FGA `BattleConfigCore.export()` JSON 字典：
     - `autoskill_name` → `name`（缺省 `"unnamed"`）
     - `autoskill_notes` → `notes`（缺省 `""`）
     - `autoskill_cmd` → 通过 `parse_fga_command` 解析为 `waves`
     - `party` → FGA 中 `-1` 表示不切队（映射为 `None`），`0..14`（0-based）映射为 `1..15`；若传入非法值抛 `PlanParseError`。
     - `card_priority` → FGA 中按 `\n` 分隔每波次优先级字符串（如 `"WB, WA, ...\nWA, WB, ..."`）：每行解析为对应波次的 `CardPriorityRule`；若只有 1 行且无波次覆盖，将其设为 `default_card_priority`；多余波次行自动补齐或覆盖到对应 `WavePlan`。
     - 未知键不报错（保持 FGA 前后兼容原则），可忽略或保留。
3. `load_fga_json_file(path: Path) -> BattlePlan`
   - 读取 `.fga` / `.json` 文件（UTF-8）并调用 `import_fga_config`；JSON 语法错误或非 dict 顶层抛 `PlanParseError`。

### 4.3 `src/fgo_maa/importers/yaml_loader.py`
提供以下公开函数：
1. `load_plan_yaml(path: Path) -> BattlePlan`
   - 读取 YAML 文件（`yaml.safe_load`）；支持两种便捷写法：
     - 标准结构化 `waves`（列表/TurnPlan/Action 字典），以及
     - 快捷字段 `fga_command: str`（当提供 `fga_command` 且未显式提供 `waves` 时，自动调用 `parse_fga_command` 生成 `waves`；两者同时提供时抛 `PlanParseError`）。
   - 支持 `default_card_priority` 写为 FGA 紧凑串（如 `"WB, WA, WQ, B, A, Q, RB, RA, RQ"`）或结构化对象；每个 wave 的 `card_priority` 同样支持紧凑串。
   - 任何格式/校验错误统一包装为 `PlanParseError`。
2. `dump_plan_yaml(plan: BattlePlan) -> str` & `save_plan_yaml(plan: BattlePlan, path: Path) -> None`
   - 将 `BattlePlan` 序列化为人类可读 YAML（`sort_keys=False`, `allow_unicode=True`），且保证 `load_plan_yaml(save_plan_yaml(plan)) == plan` 无损往返！

### 4.4 包导出（`__init__.py`）
- `src/fgo_maa/domain/__init__.py` 导出 `plan.py` 中全部公开类型、枚举、常量与异常。
- `src/fgo_maa/importers/__init__.py` 导出 `parse_fga_command`, `import_fga_config`, `load_fga_json_file`, `load_plan_yaml`, `dump_plan_yaml`, `save_plan_yaml`。

## 5. 必须覆盖的边界测试清单（`tests/unit/test_battle_plan_and_importers.py`）
1. 典型 3T 周回 FGA 剧本解析（含从者技能单目标、无目标、御主技能、换人 `x21`、选敌 `t2`、连续宝具合并 `n154`、`0` 空操作、空回合）。
2. 特殊目标与多目标：`7/8`、`K/U`、`M`、`[Ch2A/B]`、`[Ch3A/B/C]`、多目标 `a(1[Ch2A])` / `d(23)`。
3. 错误输入全部抛出 `PlanParseError`：未闭合 `[` / `(`、空 `[]`、未知特殊目标 `[Foo]`、未知指令字符、越界 `x41`/`t0`/`n3`、非 9 项或重复项的 `CardPriority`。
4. `.fga` JSON 导出导入：含 `party=-1` / `party=0` / `party=14`、多行 `card_priority`、多余未知键忽略、损坏 JSON 文件报错。
5. YAML 读写无损往返（`dump` → `save` → `load` 严格相等）、`fga_command` 快捷字段、紧凑 `card_priority` 字符串、`extensions` 透传、同时提供 `waves` 和 `fga_command` 报错。
6. `BattlePlan.actions_for` 越界安全返回 `()`，`card_priority_for` 正确回退 `default_card_priority`。

## 6. 验收命令（Codex 交回前必须运行并全部通过）
```bash
.venv/bin/pytest tests/unit/test_battle_plan_and_importers.py
.venv/bin/ruff check src/fgo_maa/domain src/fgo_maa/importers tests/unit/test_battle_plan_and_importers.py
```
