# Spec M2-02: 指令卡决策引擎、战斗状态机与无 OCR 波次切面检测

## 1. 目标与非目标
- **目标**：实现 3T 周回战斗核心的三个纯算法/状态模块及完备单元测试：
  1. `domain/card_planner.py`：指令卡（红/蓝/绿 × 克制/普通/被克 × 眩晕）排序与宝具插槽编排引擎；
  2. `domain/battle_state.py`：单局战斗波次/回合状态机（衔接 `BattlePlan`）；
  3. `vision/stage_diff.py`：复刻 FGA 思路的无 OCR 白像素二值化波次切面检测器（纯 `numpy` + `cv2`）。
- **非目标**：
  - 不接触 `maa`（`MaaFramework`）、控制器点击、Pipeline JSON 或从者头像追踪（M3）。

## 2. 允许创建/修改的文件白名单（严禁改动白名单外任何文件）
- `src/fgo_maa/domain/__init__.py`（仅追加导出新增公开符号，保留既有 `plan.py` 导出）
- `src/fgo_maa/domain/card_planner.py`
- `src/fgo_maa/domain/battle_state.py`
- `src/fgo_maa/vision/__init__.py`
- `src/fgo_maa/vision/stage_diff.py`
- `tests/unit/test_card_planner_and_state.py`
- `tests/unit/test_stage_diff.py`

## 3. 架构约束
- `src/fgo_maa/domain/` **严禁** `import maa`、`import cv2` 或 `import numpy`。
- `src/fgo_maa/vision/` 仅允许使用 Python 标准库、`numpy`、`cv2`，**严禁** `import maa`。
- 必须通过 `ruff check`（行宽 ≤ 100，规则 `E, F, I, B, UP`）与全部 `pytest`。

## 4. 精确接口与数据契约

### 4.1 `src/fgo_maa/domain/card_planner.py`
复用 `fgo_maa.domain.plan` 中的 `AttackAction`, `CardAffinity`, `CardPriorityRule`, `CardType`：

1. **模型（Pydantic v2 `ConfigDict(frozen=True)`）**：
   - `CommandCardSlot(BaseModel)`:
     - `slot: int = Field(ge=1, le=5)`（1-based，对应左起第 1~5 张指令卡）
     - `card_type: CardType | None = None`（识别失败/未知时为 `None`）
     - `affinity: CardAffinity = CardAffinity.NORMAL`
     - `stunned: bool = False`
     - `servant_slot: int | None = Field(default=None, ge=1, le=3)`（预留给 M3 从者优先）
   - `PlannedPick(BaseModel)`:
     - `kind: Literal["np", "card"]`
     - `slot: int`（`kind == "np"` 时校验 `1..3`；`kind == "card"` 时校验 `1..5`）
   - `CardSelectionPlan(BaseModel)`:
     - `picks: tuple[PlannedPick, ...]`（主选 3 张卡的精确点击顺序，长度恒为 `3`）
     - `backup_cards: tuple[int, ...]`（未入选主选的其余普通指令卡槽位 `1..5`，按优先级从高到低排列，用于宝具未就绪时的兜底补点）

2. **核心纯函数**：
   - `rank_command_cards(cards: Sequence[CommandCardSlot], priority: CardPriorityRule) -> tuple[CommandCardSlot, ...]`
     - 校验：`len(cards) == 5` 且 `slot` 集合必须恰好为 `{1, 2, 3, 4, 5}`，否则抛 `ValueError`。
     - 排序键（从小到大越优，完全确定性）：
       1. 可用性分层（复刻 FGA 防呆保护）：
          - Tier `0`：可出卡（`not card.stunned and card.card_type is not None`）
          - Tier `1`：卡色未知但未眩晕（`not card.stunned and card.card_type is None`）
          - Tier `2`：眩晕卡（`card.stunned is True`，无论卡色如何绝不排在可出卡/未知卡之前）
       2. 对 Tier `0`，按 `(card.affinity, card.card_type)` 在 `priority.items` 中的索引（`0..8`）升序；对 Tier `1`/`2` 取 `9`。
       3. 平局按 `card.slot` 升序。
   - `plan_command_cards(cards: Sequence[CommandCardSlot], priority: CardPriorityRule, attack: AttackAction | None = None) -> CardSelectionPlan`
     - 先调用 `rank_command_cards(cards, priority)` 得到排好序的 5 张普通卡。
     - 提取宝具序列：若 `attack` 非空，按顺序去重 `attack.nps` 并截断至最多 3 个（`unique_nps`）。
     - 计算前置平 A 数：`before = 0`（无宝具时为 0），若有宝具则 `before = min(attack.cards_before_np, max(0, 3 - len(unique_nps)))`（保证所有计划宝具都能放进 3 张卡内）。
     - 组装主选 3 张 `picks`：
       1. 前 `before` 张最优普通卡；
       2. `unique_nps` 对应的全部 `PlannedPick(kind="np", slot=np_slot)`；
       3. 剩余 `3 - before - len(unique_nps)` 张顺位普通卡。
     - `backup_cards`：5 张排序普通卡中未被选入 `picks` 的剩余卡槽号（按排序先后，长度应为 `5 - (3 - len(unique_nps))`）。

### 4.2 `src/fgo_maa/domain/battle_state.py`
复用 `fgo_maa.domain.plan` 中的 `BattlePlan`, `CardPriorityRule`, `TurnAction`：

1. `TurnContext(BaseModel, frozen=True)`:
   - `wave_index: int`（0-based）
   - `turn_in_wave: int`（0-based）
   - `total_turn: int`（1-based，单局第几回合）
   - `actions: tuple[TurnAction, ...]`
   - `card_priority: CardPriorityRule`

2. `BattleState`:
   - `__init__(self, plan: BattlePlan) -> None`
   - 属性：`plan: BattlePlan`、`wave_index: int`（初始 `-1`）、`turn_in_wave: int`（初始 `-1`）、`total_turn: int`（初始 `0`）、`skill_confirmation: bool | None`（初始 `None`，用于运行期缓存游戏内是否开启技能确认弹窗）。
   - `begin_turn(self, *, stage_changed: bool) -> TurnContext`：
     - 若 `self.wave_index < 0` 或 `stage_changed` 为 `True`：`wave_index += 1`，`turn_in_wave = 0`；
     - 否则：`turn_in_wave += 1`；
     - 总是 `total_turn += 1`；
     - 返回 `TurnContext`，从 `plan.actions_for(wave_index, turn_in_wave)` 和 `plan.card_priority_for(wave_index)` 取值。
   - `reset(self, *, reset_skill_confirmation: bool = False) -> None`：将 `wave_index = -1`、`turn_in_wave = -1`、`total_turn = 0`；仅当 `reset_skill_confirmation=True` 时将 `skill_confirmation` 置回 `None`。

### 4.3 `src/fgo_maa/vision/stage_diff.py`
基于 M0/M1 国服 720p 实机截图实测结果（`battle_idle_01.png` `1/2` vs `battle_idle_02.png` `2/2`）：
- 常量：
  - `DEFAULT_WAVE_ROI: tuple[int, int, int, int] = (875, 10, 36, 30)`（`x, y, w, h`，聚焦右上角波次分子区，兼顾 1~2 位数波次）
  - `DEFAULT_WHITE_THRESHOLD: float = 0.67`
  - `DEFAULT_MATCH_THRESHOLD: float = 0.82`
- 数据类 `@dataclass(frozen=True) class StageCheckResult`：
  - `changed: bool`
  - `similarity: float`
  - `white_ratio: float`（ROI 内白像素占比 `0.0..1.0`）
- 函数 `binarize_wave_region(frame_bgr: np.ndarray, roi: tuple[int, int, int, int] = DEFAULT_WAVE_ROI, white_threshold: float = DEFAULT_WHITE_THRESHOLD) -> np.ndarray`：
  - 校验 `frame_bgr` 为非空 2D/3D 图像且 `roi`（`x, y, w, h`）合法不越界，否则抛 `ValueError`；`white_threshold` 需在 `(0.0, 1.0)` 内，否则抛 `ValueError`。
  - 截取 ROI，若为 3 通道则 `cv2.cvtColor(..., cv2.COLOR_BGR2GRAY)`，按阈值 `int(round(255 * white_threshold))` 做 `cv2.THRESH_BINARY` 返回 `uint8`（`0` 或 `255`）二维数组。
- 函数 `binary_similarity(mask_a: np.ndarray, mask_b: np.ndarray) -> float`：
  - 形状不同抛 `ValueError`。
  - 处理退化常值掩码（全黑或全白，标准差为 0 时 `TM_CCOEFF_NORMED` 可能返回 `0` 或 `NaN`）：若两张掩码完全相等返回 `1.0`，若一方为常值而另一方非完全相等返回 `0.0`。
  - 否则计算 `cv2.matchTemplate(mask_a, mask_b, cv2.TM_CCOEFF_NORMED)` 的最大标量并 clamp 至 `[-1.0, 1.0]` 返回 `float`。
- 类 `StageChangeDetector`：
  - `__init__(self, roi: tuple[int, int, int, int] = DEFAULT_WAVE_ROI, white_threshold: float = DEFAULT_WHITE_THRESHOLD, match_threshold: float = DEFAULT_MATCH_THRESHOLD) -> None`
  - `reset(self) -> None`：清空历史快照。
  - `check_and_update(self, frame_bgr: np.ndarray) -> StageCheckResult`：
    - 首次调用（无历史快照）：保存当前二值快照，返回 `StageCheckResult(changed=True, similarity=0.0, white_ratio=...)`。
    - 后续调用：与历史快照计算 `sim = binary_similarity(prev, curr)`；若 `sim < self.match_threshold` 则更新历史快照并返回 `changed=True`，否则保留原快照并返回 `changed=False`。

### 4.4 包导出
- `src/fgo_maa/domain/__init__.py` 追加导出 `BattleState`, `CardSelectionPlan`, `CommandCardSlot`, `PlannedPick`, `TurnContext`, `plan_command_cards`, `rank_command_cards`。
- `src/fgo_maa/vision/__init__.py` 导出 `DEFAULT_MATCH_THRESHOLD`, `DEFAULT_WAVE_ROI`, `DEFAULT_WHITE_THRESHOLD`, `StageChangeDetector`, `StageCheckResult`, `binary_similarity`, `binarize_wave_region`。

## 5. 必须覆盖的测试清单
1. `tests/unit/test_card_planner_and_state.py`：
   - 5 张普通卡按默认优先级与自定义优先级（如蓝卡优先）排序及平局按槽位号稳定排序；
   - 眩晕卡与未知卡分层保护（眩晕红克制绝不排在正常绿卡或未知卡之前）；
   - 宝具编排：无宝具、1 宝具 + `cards_before_np=0/1/2`、2 宝具 + `cards_before_np=0/1/2`（验证 `before` 自动夹紧至 `1` 保住两发宝具）、3 宝具、重复宝具去重、`backup_cards` 数量与顺序；
   - 非法卡槽（缺槽/重槽/4 张卡）抛 `ValueError`；`PlannedPick` 越界校验；
   - `BattleState`：首回合自动进入 `wave=0, turn=0, total=1`、同波次回合递增、切面重置 `turn_in_wave=0`、越界波次/回合安全返回 `()`、`reset()` 保留/清空 `skill_confirmation`。
2. `tests/unit/test_stage_diff.py`：
   - 合成图测试：首帧返回 `changed=True`、相同帧返回 `changed=False`（`similarity == 1.0`）、数字变化帧返回 `changed=True`、背景亮度扰动（低于白阈值）不误判切面、全黑退化掩码不产生 `NaN`、`reset()` 后重新视为首帧、越界 ROI 报错；
   - 实机夹具测试（若 `tests/fixtures/battle_idle/battle_idle_01.png` 与 `battle_idle_02.png` 存在则运行，不存在则 `pytest.skip`）：验证 `battle_idle_01` → `battle_idle_01` 返回 `changed=False`，`battle_idle_01` → `battle_idle_02` 返回 `changed=True`（且 `similarity < 0.82`）。

## 6. 验收命令（Codex 交回前必须运行并全部通过）
```bash
PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest tests/unit/test_card_planner_and_state.py tests/unit/test_stage_diff.py
/Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/ruff check src/fgo_maa/domain src/fgo_maa/vision tests/unit/test_card_planner_and_state.py tests/unit/test_stage_diff.py
```
