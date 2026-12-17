# Spec M3-02: 进阶出卡策略（从者优先/色链/EX链/尾卡重排/洗牌）与动态从者追踪

## 1. 目标与非目标
- **目标**：实现 Milestone 3 进阶战斗核心的三个零 `maa` 依赖模块及完备单元测试：
  1. `src/fgo_maa/domain/card_planner.py`（向后兼容拓展）：在完全保留既有 M2 函数签名与默认行为的基础上，新增从者优先（Servant Priority）、色链（Buster/Arts/Quick Chain）、Mighty Chain、Brave Chain（EX 链 `with_np`/`always`/`avoid`）、尾卡重排（Rearrange Cards）及洗牌判定（Shuffle）；
  2. `src/fgo_maa/domain/servant_state.py`：前排 3 人 + 后排替补队列状态机、换人（Order Change）、减员（1/2 人在场时技能目标坐标自适应）、变身形态与限时宝具变色状态机；
  3. `src/fgo_maa/vision/servant_tracker.py`：面向国服 `1280×720` 的动态从者追踪器（在场判定、前排头像变化检测、助战徽章识别、详情页 1:1 头像登记与指令卡归属分配）。
- **非目标**：
  - 不接触 `maa`（`MaaFramework`）、控制器点击、`agent/battle_actions.py` 或 Pipeline JSON（由主控后续桥接）。

## 2. 允许创建/修改的文件白名单（严禁改动白名单外任何文件）
- `src/fgo_maa/domain/__init__.py`（仅追加导出新增公开符号，保留全部既有导出）
- `src/fgo_maa/domain/card_planner.py`
- `src/fgo_maa/domain/servant_state.py`
- `src/fgo_maa/vision/__init__.py`（仅追加导出新增公开符号，保留全部既有导出）
- `src/fgo_maa/vision/servant_tracker.py`
- `tests/unit/test_advanced_card_planner.py`
- `tests/unit/test_servant_tracker.py`

## 3. 架构约束
- `src/fgo_maa/domain/` **严禁** `import maa`、`import cv2` 或 `import numpy`。
- `src/fgo_maa/vision/` 仅允许使用 Python 标准库、`numpy`、`cv2` 及 `fgo_maa.domain`，**严禁** `import maa`。
- **绝对向后兼容**：既有测试 `tests/unit/test_card_planner_and_state.py` 必须零改动全通过；`rank_command_cards(cards, priority)` 与 `plan_command_cards(cards, priority, attack)` 在不传新关键字参数时行为必须与 M2 完全一致。
- 必须通过 `ruff check`（行宽 ≤ 100，规则 `E, F, I, B, UP`）与全部目标 `pytest`。

## 4. 精确接口与数据契约

### 4.1 `src/fgo_maa/domain/card_planner.py`（拓展既有文件）

1. **新增枚举（`StrEnum`）与常量**：
   - `BraveChainMode`: `NONE = "none"`, `WITH_NP = "with_np"`, `AVOID = "avoid"`, `ALWAYS = "always"`
   - `ChainType`: `MIGHTY = "mighty"`, `BUSTER = "buster"`, `ARTS = "arts"`, `QUICK = "quick"`, `AVOID = "avoid"`
   - `ShuffleMode`: `NONE = "none"`, `NO_EFFECTIVE = "no_effective"`, `NO_NP_MATCHING = "no_np_matching"`
   - `DEFAULT_CHAIN_PRIORITY: tuple[ChainType, ...] = (ChainType.MIGHTY, ChainType.ARTS, ChainType.BUSTER, ChainType.QUICK)`

2. **新增不可变配置模型 `AdvancedCardOptions(BaseModel, frozen=True)`**：
   - `use_servant_priority: bool = False`
   - `servant_priority: tuple[int, ...] = (1, 2, 3)`（校验：元素均在 `1..3` 且无重复；可少于 3 个，未列出的槽位自动排在已列出槽位之后）
   - `brave_chain: BraveChainMode = BraveChainMode.NONE`
   - `use_chain_priority: bool = False`
   - `chain_priority: tuple[ChainType, ...] = DEFAULT_CHAIN_PRIORITY`
   - `rearrange_cards: bool = False`
   - `np_card_types: dict[int, CardType] = Field(default_factory=dict)`（前排槽位 `1..3 -> CardType`，校验键在 `1..3`）
   - `shuffle_mode: ShuffleMode = ShuffleMode.NONE`

3. **新增洗牌判定函数**：
   - `should_shuffle_cards(cards: Sequence[CommandCardSlot], mode: ShuffleMode, attack: AttackAction | None = None) -> bool`：
     - 校验 `cards` 必须是合法的 5 张槽位 `1..5`（与 `rank_command_cards` 一致，非法抛 `ValueError`）；
     - `ShuffleMode.NONE` → `False`；
     - `ShuffleMode.NO_EFFECTIVE` → 当且仅当 5 张卡中没有任何一张 `not card.stunned and card.affinity is CardAffinity.WEAK` 时返回 `True`；
     - `ShuffleMode.NO_NP_MATCHING` → 若 `attack is None` 或 `not attack.nps` 返回 `False`；否则统计未眩晕且 `card.servant_slot in set(attack.nps)` 的卡数，为 `0` 时返回 `True`，否则 `False`。

4. **拓展 `rank_command_cards`**：
   - 签名：`rank_command_cards(cards: Sequence[CommandCardSlot], priority: CardPriorityRule, *, servant_priority: Sequence[int] | None = None) -> tuple[CommandCardSlot, ...]`
   - 当 `servant_priority is None`：与 M2 完全一致。
   - 当 `servant_priority` 非空：
     - 仍严格保持可用性分层：Tier `0`（未眩晕且 `card_type is not None`）> Tier `1`（未眩晕且 `card_type is None`）> Tier `2`（眩晕卡）；
     - 对 Tier `0`：先按 `servant_rank` 升序（`servant_slot` 在 `servant_priority` 中的索引，若 `servant_slot is None` 或不在列表中则取 `len(servant_priority)`），再按 `(affinity, card_type)` 在 `priority.items` 中的索引升序，平局按 `card.slot` 升序；
     - 对 Tier `1` 与 Tier `2`：保持在 Tier `0` 之后，按 `card.slot` 升序（或在同 Tier 内也按 `servant_rank` 再按 `slot` 升序）。

5. **拓展 `plan_command_cards`**：
   - 签名：`plan_command_cards(cards: Sequence[CommandCardSlot], priority: CardPriorityRule, attack: AttackAction | None = None, *, options: AdvancedCardOptions | None = None) -> CardSelectionPlan`
   - 当 `options is None`：与 M2 完全一致。
   - 当 `options` 非空：
     - **步骤 A（基础排序）**：
       - `base_ranked = rank_command_cards(cards, priority, servant_priority=options.servant_priority if options.use_servant_priority else None)`
       - 计算 `unique_nps`（按顺序去重 `attack.nps` 截断至最多 3 个）、`before = min(attack.cards_before_np, 3 - len(unique_nps)) if unique_nps else 0`、`face_needed = 3 - len(unique_nps)`。
       - 若 `face_needed == 0`（3 宝具），直接返回 3 宝具 `picks` 与 `backup_cards = tuple(c.slot for c in base_ranked)`。
     - **步骤 B（可用卡池与链/EX 规划）**：
       - 仅对可用卡（`playable = [c for c in base_ranked if not c.stunned]`）和可读色卡（`readable = [c for c in playable if c.card_type is not None]`）做组合，眩晕卡永远排在末尾。
       - 记每张卡的可用性等级 `usability(c)`: `0`（可读且未眩晕）、`1`（未知色但未眩晕）、`2`（眩晕）。
       - 计算目标 EX 链从者槽位 `target_brave_slot`（若 `brave_chain in (WITH_NP, ALWAYS)`）：
         - 若 `len(unique_nps) == 1` 且该宝具槽位 `np_slot` 在 `playable` 中有至少 2 张同槽位卡（共 `1 + >=2 >= 3`）：`target_brave_slot = np_slot`；
         - 否则若 `len(unique_nps) == 0` 且 `brave_chain is BraveChainMode.ALWAYS`：寻找在 `playable` 中拥有 `>= 3` 张卡的从者槽位（按 `base_ranked` 中最先出现的顺序，即最高优先级卡所属从者），作为 `target_brave_slot`；
         - （在非 `use_chain_priority` 模式下，`WITH_NP` 在有计划宝具时即使该从者只有 1 张手牌也前置该从者的未眩晕卡；若有 2+ 张则凑齐 EX 链。）
       - 若 `options.use_chain_priority`：
         - 检查当前是否所有 `unique_nps` 都在 `options.np_card_types` 中已知卡色（记为 `active_np_types = [options.np_card_types[s] for s in unique_nps]`，若缺失任一宝具卡色则无法做色链/Mighty 链，跳过链规划进入 Brave/基础回退）。
         - 按 `options.chain_priority` 依次尝试：
           - `ChainType.MIGHTY`（三色链：B + A + Q 各 1 张，含宝具）：需 `len(set(active_np_types)) == len(active_np_types)`（无同色宝具冲突），从 `readable` 中按 `base_ranked` 顺序补齐缺失颜色；若 `target_brave_slot is not None`，先尝试全从 `target_brave_slot` 中选（`ALWAYS` 强制要求同从者，`WITH_NP` 优先同从者）；若 `brave_chain is BraveChainMode.AVOID`，避免选出的 3 张卡（含宝具）全属同一从者（若能用另一从者同色卡替换则替换，无法避免且全手牌不只 1 人则放弃本链）。
           - `ChainType.BUSTER` / `ChainType.ARTS` / `ChainType.QUICK`（三同色链）：需所有 `active_np_types` 均等于该颜色，且 `readable` 中该颜色卡数 `>= face_needed`；同样结合 `target_brave_slot`（优先/强制 EX 色链）与 `AVOID`（避免全属同一从者）。
           - `ChainType.AVOID`（避开所有同色链与 Mighty 链）：从 `readable` 中选出 `face_needed` 张卡使得这 3 张（含宝具）既不是 3 同色也不是 3 异色（即恰好 2 种颜色），若同时 `brave_chain is BraveChainMode.AVOID` 也避免 3 同从者。
         - 首个成功凑出 `face_needed` 张卡的方案记为 `chosen_faces`，其余卡按 `base_ranked` 原顺序补在后面组成 `ordered_faces`。
         - 若所有链均无法凑出：若 `target_brave_slot is not None`，前置 `target_brave_slot` 的未眩晕卡（完成 EX 链）；若 `brave_chain is BraveChainMode.AVOID`，执行避 EX 链逻辑；否则保持 `base_ranked`。
       - 若 `not options.use_chain_priority`：
         - `BraveChainMode.NONE`：保持 `base_ranked`。
         - `BraveChainMode.WITH_NP`：若有计划宝具（取首宝具槽位 `unique_nps[0]`），将该槽位的未眩晕卡按原优先级前置，其余卡保持相对顺序（眩晕卡仍在最末）。
         - `BraveChainMode.ALWAYS`：若 `target_brave_slot is not None`，前置该槽位未眩晕卡；否则若有宝具，退化为 `WITH_NP` 逻辑；否则保持 `base_ranked`。
         - `BraveChainMode.AVOID`：当 `playable` 中存在 `>= 2` 位不同已知 `servant_slot` 且当前前 `face_needed` 张（结合 `unique_nps`）会构成同从者 3 卡 EX 链时，将最后一张冲突卡替换为其余未眩晕卡中优先级最高的异从者卡。
     - **步骤 C（单宝具 EX 链 `backup_cards` 保护）**：
       - 若 `len(unique_nps) == 1`、`options.brave_chain in (BraveChainMode.WITH_NP, BraveChainMode.ALWAYS)`，且 `ordered_faces[:2]` 两张均属于 `unique_nps[0]`，若 `ordered_faces[2:]` 中存在该从者的第 3 张未眩晕卡，则将该卡提升到 `ordered_faces[2]`（即 `backup_cards[0]`），确保宝具未触发时仍能补点完成 EX 链。
     - **步骤 D（尾卡重排 `options.rearrange_cards`）**：
       - 仅对主选普通卡 `selected = list(ordered_faces[:face_needed])` 操作：
         - 若 `len(unique_nps) == 0` 且 `len(selected) == 3`：尝试交换 `selected[1]` 与 `selected[2]`（使次强卡到第 3 位吃尾卡倍率）；
         - 若 `len(unique_nps) == 1` 且 `before in (0, 1)` 且 `len(selected) == 2`：尝试交换 `selected[0]` 与 `selected[1]`（使最强卡留在 NP 之后的最后位置）；
         - **可用性硬保护**：若交换后导致 `usability(a) > usability(b)` 的卡被放到了前面（例如把眩晕卡或未知色卡换到了正常可读卡前面），放弃该次交换！
     - **步骤 E（组装结果）**：
       - 按 `before` 位置插入 `unique_nps` 与 `selected` 形成长度恒为 3 的 `picks`，剩余普通卡槽位构成 `backup_cards`。

### 4.2 `src/fgo_maa/domain/servant_state.py`
复用 `fgo_maa.domain.plan` 中的 `CardType`, `SkillTarget`：

1. **枚举**：
   - `TeamSlot(StrEnum)`: `A = "A"`, `B = "B"`, `C = "C"`, `D = "D"`, `E = "E"`, `F = "F"`, `UNKNOWN = "unknown"`

2. **状态机 `ServantFieldState`**：
   - `__init__(self) -> None`：调用 `reset_for_new_run(clear_cached_types=True)`。
   - 公开属性：
     - `deployed: dict[int, TeamSlot]`（前排在场映射，键为 `1..3`）
     - `sub_queue: list[TeamSlot]`（后排替补队列，初始 `[D, E, F]`）
     - `support_team_slot: TeamSlot | None`（记录哪位 `TeamSlot` 是助战）
     - `transformed: set[TeamSlot]`（当前处于变身形态的从者）
   - 方法：
     - `reset_for_new_run(self, *, clear_cached_types: bool = False) -> None`：
       - 重置 `deployed = {1: A, 2: B, 3: C}`、`sub_queue = [D, E, F]`、`transformed.clear()`、清空限时变色；
       - 仅当 `clear_cached_types=True` 时清空已知形态宝具色缓存与 `support_team_slot = None`。
     - `present_field_slots(self) -> tuple[int, ...]`：返回当前 `sorted(self.deployed.keys())`。
     - `field_slot_of(self, team_slot: TeamSlot) -> int | None`：反查某 `TeamSlot` 当前所在前排槽位 `1..3`。
     - `support_field_slot(self) -> int | None`：若 `support_team_slot` 在场返回其前排槽位 `1..3`，否则 `None`。
     - `set_support_field_slot(self, field_slot: int) -> None`：将当前占据 `field_slot` 的 `TeamSlot` 标记为 `support_team_slot`。
     - `apply_order_change(self, starting: int, sub: int) -> tuple[TeamSlot | None, TeamSlot | None]`：
       - 校验 `starting in (1, 2, 3)` 与 `sub in (1, 2, 3)`（非法抛 `ValueError`）；
       - 若 `starting in self.deployed` 且 `sub - 1 < len(self.sub_queue)`：交换 `self.deployed[starting]` 与 `self.sub_queue[sub - 1]`，返回 `(swapped_out, swapped_in)`；否则返回 `(None, None)`。
     - `mark_absent(self, field_slot: int) -> None`：从 `self.deployed` 删除 `field_slot` 并清空 `self.sub_queue`（场上空位说明后排已无替补）。
     - `promote_next_sub(self, field_slot: int) -> TeamSlot`：从 `self.sub_queue` 弹出首位放入 `self.deployed[field_slot]`（若队空则置 `TeamSlot.UNKNOWN`），返回新槽位。
     - `set_np_card_type(self, team_slot: TeamSlot, card_type: CardType, *, transformed_form: bool = False) -> None`
     - `mark_transformed(self, field_slot: int, is_transformed: bool = True) -> None`
     - `set_temp_np_card_type(self, field_slot: int, card_type: CardType, *, duration_turns: int | None = 1) -> None`
     - `advance_turn(self) -> None`：所有带整数 `duration_turns` 的限时宝具变色剩余回合数 `-1`，`<= 0` 时移除；`duration_turns is None` 的待定项也于下一回合移除。
     - `effective_np_card_type(self, field_slot: int) -> CardType | None`：优先级 `temp_np_types` > (`transformed_np_types` 若已变身 else `form_np_types`)；未知或空位返回 `None`。
     - `effective_np_card_types(self) -> dict[int, CardType]`：返回所有当前在场且已知宝具色的 `{field_slot: CardType}`。
     - `resolve_skill_target(self, target: SkillTarget) -> SkillTarget`：
       - 处理 FGO **减员 1/2 人时技能目标选择弹窗的坐标偏移**：
         - 仅对 `target in (SkillTarget.SERVANT_1, SkillTarget.SERVANT_2, SkillTarget.SERVANT_3)` 映射，其余目标（`LEFT`, `RIGHT`, `CHOICE_*`, `TRANSFORM`）原样返回；
         - 获取 `present = self.present_field_slots()`；
         - 若 `len(present) == 3` 或 `len(present) == 0`：原样返回；
         - 令 `desired_slot = {SERVANT_1: 1, SERVANT_2: 2, SERVANT_3: 3}[target]`；若 `desired_slot not in present`：原样返回；
         - 若 `len(present) == 2`：`present[0]` 映射到 `SkillTarget.LEFT`，`present[1]` 映射到 `SkillTarget.RIGHT`；
         - 若 `len(present) == 1`：`present[0]` 映射到居中位 `SkillTarget.SERVANT_2`。

### 4.3 `src/fgo_maa/vision/servant_tracker.py`
基于国服 `1280×720` 实机夹具 `battle_idle_01.png` / `battle_idle_02.png` / `battle_cards_01.png` 实测坐标：

1. **常量类 `ServantTrackerCoords720p`**：
   - `EXIST_ROIS: dict[int, tuple[int, int, int, int]] = {1: (100, 655, 56, 30), 2: (418, 655, 56, 30), 3: (735, 655, 56, 30)}`
   - `PORTRAIT_CHECK_ROIS: dict[int, tuple[int, int, int, int]] = {1: (155, 430, 50, 50), 2: (473, 430, 50, 50), 3: (790, 430, 50, 50)}`
   - `IDLE_SUPPORT_BADGE_ROIS: dict[int, tuple[int, int, int, int]] = {1: (175, 378, 135, 50), 2: (492, 378, 135, 50), 3: (810, 378, 135, 50)}`
   - `CARD_CENTERS_X: tuple[int, ...] = (130, 385, 640, 895, 1150)`
   - `CARD_SUPPORT_BADGE_ROIS: dict[int, tuple[int, int, int, int]] = {1: (135, 400, 110, 45), 2: (390, 400, 110, 45), 3: (645, 400, 110, 45), 4: (900, 400, 110, 45), 5: (1155, 400, 110, 45)}`
   - `CARD_FACE_SEARCH_ROIS: dict[int, tuple[int, int, int, int]] = {1: (25, 360, 210, 175), 2: (280, 360, 210, 175), 3: (535, 360, 210, 175), 4: (790, 360, 210, 175), 5: (1045, 360, 210, 175)}`
   - `DETAILS_FACE_CARD_ROI: tuple[int, int, int, int] = (297, 205, 56, 32)`

2. **结果数据类 `@dataclass(frozen=True) class IdleObservation`**：
   - `present_slots: tuple[int, ...]`
   - `support_field_slot: int | None`
   - `changed_slots: tuple[int, ...]`
   - `needs_face_capture: tuple[int, ...]`（当前在场且尚未登记 `face_card` 图像模板、且非 `TeamSlot.UNKNOWN` 的前排槽位）

3. **追踪器类 `DynamicServantTracker`**：
   - `__init__(self, *, exist_template: np.ndarray | None = None, idle_support_badge_template: np.ndarray | None = None, card_support_badge_template: np.ndarray | None = None, exist_threshold: float = 0.72, portrait_same_threshold: float = 0.75, support_badge_threshold: float = 0.80, face_match_threshold: float = 0.55) -> None`
   - 公开属性：`state: ServantFieldState`
   - `@classmethod def from_battle_dir(cls, battle_dir: Path | None, **kwargs) -> DynamicServantTracker`：自动加载可选文件 `servant_exist.png`、`support_badge_idle.png`、`support_badge_card.png`。
   - `reset_for_new_run(self, *, clear_templates: bool = False) -> None`：调用 `self.state.reset_for_new_run(clear_cached_types=clear_templates)`；若 `clear_templates=True` 同时清空 `check_patches` 与 `face_patches`。
   - `observe_battle_idle(self, frame_bgr: np.ndarray) -> IdleObservation`：
     - 校验 `frame_bgr` 为非空 3 通道图像且 `h >= 700, w >= 1260`，否则抛 `ValueError`；
     - 对槽位 `1, 2, 3` 依次检查：
       1. 若 `exist_template` 非空且在 `EXIST_ROIS[slot]` 匹配分 `< exist_threshold`：`state.mark_absent(slot)`，继续下一槽位；
       2. 若 `idle_support_badge_template` 非空，检测该槽位 `IDLE_SUPPORT_BADGE_ROIS[slot]` 是否命中 `+助战` 徽章（`is_support_here`）；
       3. 截取 `PORTRAIT_CHECK_ROIS[slot]` 作为当前 `patch`；
       4. 若 `slot` 不在 `state.deployed` 或为 `TeamSlot.UNKNOWN` 则跳过头像比对；否则取 `team_slot = state.deployed[slot]`：
          - 若 `team_slot` 尚无 `check_patches`：存入 `[patch]`；若 `is_support_here` 则 `state.set_support_field_slot(slot)`；
          - 否则计算 `patch` 与已有 `check_patches[team_slot]` 的最大 `TM_CCOEFF_NORMED` 相似度，判断是否 `is_different = max_sim < portrait_same_threshold`：
            - `was_support = (state.support_team_slot == team_slot)`
            - 若 `was_support and is_support_here and is_different`（新局换了不同助战）：重置该 `team_slot` 的 `check_patches = [patch]`、清除该 `team_slot` 的 `face_patches`，记入 `changed_slots`；
            - 否则若 `is_different or (was_support != is_support_here)`（前排阵亡替补上场）：调用 `new_team = state.promote_next_sub(slot)`，记录 `changed_slots`，若 `new_team is not TeamSlot.UNKNOWN` 则为 `new_team` 初始化/更新 `check_patches`（若 `is_support_here` 则同步更新 `support_team_slot`）。
     - 计算 `needs_face_capture`：所有当前在场、非 `TeamSlot.UNKNOWN`、且尚无 `face_patches` 的前排槽位。
     - 返回 `IdleObservation`。
   - `register_face_card(self, field_slot: int, face_patch_bgr: np.ndarray, *, np_type: CardType | None = None, add_form: bool = False) -> None`：
     - 将 `face_patch_bgr` 登记到 `state.deployed[field_slot]` 的 `face_patches` 中（`add_form=False` 覆盖，`add_form=True` 追加）；若 `np_type` 非空则调用 `state.set_np_card_type(..., transformed_form=add_form)`。
   - `register_face_card_from_details(self, field_slot: int, details_frame_bgr: np.ndarray, *, np_type: CardType | None = None, add_form: bool = False) -> None`：
     - 从 `DETAILS_FACE_CARD_ROI` 裁剪头像后调用 `register_face_card`。
   - `record_transformation(self, field_slot: int, idle_frame_bgr: np.ndarray) -> bool`：
     - 从 `PORTRAIT_CHECK_ROIS[field_slot]` 裁图，与该从者已有 `check_patches[0]`（原形态）比对；
     - 若仅 1 个形态且与原形态不同（`< portrait_same_threshold`）：追加为第 2 形态并 `state.mark_transformed(field_slot, True)`，返回 `True`；
     - 若已有 2 个形态：与第 2 形态更相似则 `mark_transformed(True)`，否则 `mark_transformed(False)`，返回是否处于变身态；
     - 未发生变化返回 `False`。
   - `assign_card_owners(self, cards_frame_bgr: np.ndarray, cards: Sequence[CommandCardSlot]) -> tuple[CommandCardSlot, ...]`：
     - 校验 `cards_frame_bgr` 非空 3 通道图像且 `h >= 600, w >= 1260`，校验 `cards` 含 5 张槽位 `1..5`；
     - **第一步（助战徽章直认）**：若 `card_support_badge_template` 非空且 `state.support_field_slot()` 非空（记为 `sup_slot`），对每张卡的 `CARD_SUPPORT_BADGE_ROIS[card.slot]` 做匹配，命中 `>= support_badge_threshold` 则直接归属 `sup_slot`；
     - **第二步（头像模板匹配）**：对尚未归属的卡，在所有当前在场且已登记 `face_patches` 的候选从者中（若第一步已命中至少 1 张助战卡，排除 `sup_slot` 降低误配；若第一步一张都未命中，保留 `sup_slot` 应对满屏 Buff 遮挡助战徽章）取在 `CARD_FACE_SEARCH_ROIS[card.slot]` 上最大 `TM_CCOEFF_NORMED` 得分；若最高分 `>= face_match_threshold` 则归属该从者的前排槽位 `field_slot`，否则保留原 `card.servant_slot`；
     - 返回更新后的 5 元组 `tuple[CommandCardSlot, ...]`（保持输入顺序）。

### 4.4 包导出
- `src/fgo_maa/domain/__init__.py` 追加导出：`AdvancedCardOptions`, `BraveChainMode`, `ChainType`, `DEFAULT_CHAIN_PRIORITY`, `ServantFieldState`, `ShuffleMode`, `TeamSlot`, `should_shuffle_cards`。
- `src/fgo_maa/vision/__init__.py` 追加导出：`DynamicServantTracker`, `IdleObservation`, `ServantTrackerCoords720p`。

## 5. 必须覆盖的测试清单
1. `tests/unit/test_advanced_card_planner.py`：
   - **向后兼容**：`options=None` 与未传 `servant_priority` 行为与 M2 完全一致；
   - **从者优先**：`servant_priority=(3, 1, 2)` 下 3 号位普通蓝卡排在 1 号位克制红卡之前，但 3 号位眩晕卡绝不排在正常卡之前；
   - **色链（Buster/Arts/Quick）**：无宝具 3 蓝链、带 1 蓝宝具凑 3 蓝链、带 1 红宝具无法凑 3 蓝链自动跳过；
   - **Mighty Chain**：无宝具凑 B+A+Q、带 1 红宝具凑 A+Q 完成 Mighty、带 2 同色宝具跳过 Mighty；
   - **Brave Chain（EX 链）**：
     - `WITH_NP`：1 宝具 + 该从者 2 张手牌优先前置；单宝具 EX 链时第 3 张同从者卡提升至 `backup_cards[0]`；
     - `ALWAYS`：无宝具时选有 3 张卡的从者凑 EX 链；结合 `use_chain_priority` 时优先凑 Brave Mighty/Color Chain；
     - `AVOID`：3 张同从者高优卡时主动插进其他从者卡避免 EX 链；全手牌只剩 1 名从者时安全回退；
   - **尾卡重排（Rearrange Cards）**：
     - 无宝具 `[C1, C2, C3]` → `[C1, C3, C2]`；
     - 1 宝具 `before=0` → `[NP, C2, C1]`；
     - 1 宝具 `before=1` → `[C2, NP, C1]`；
     - 可用性硬保护：若重排会把眩晕卡或未知卡色卡提到可读卡之前，拒绝交换；
   - **洗牌判定**：`NONE`、`NO_EFFECTIVE`（全普通/仅眩晕克制触发洗牌 vs 有正常克制不洗牌）、`NO_NP_MATCHING`（无宝具不洗牌、宝具从者 0 张手牌触发洗牌、有 1 张手牌不洗牌）。
2. `tests/unit/test_servant_tracker.py`：
   - `ServantFieldState`：换人 `apply_order_change`、替补 `promote_next_sub`、减员清空后排 `mark_absent`、**减员 1/2 人 `resolve_skill_target` 坐标映射**（3 人原样、2 人 `{1,3}` 映 `1->LEFT, 3->RIGHT`、2 人 `{2,3}` 映 `2->LEFT, 3->RIGHT`、1 人 `{3}` 映 `3->SERVANT_2`）、变身双形态宝具色切换、限时变色宝具经 `advance_turn()` 自动失效回退；
   - `DynamicServantTracker` 合成图测试：在场/减员检测、前排头像变化触发替补、换新助战清空旧头像缓存、变身双形态记录、`assign_card_owners` 结合助战徽章与登记头像准确归属 5 张卡；
   - **实机夹具测试**（若 `tests/fixtures/battle_idle/battle_idle_01.png`、`battle_cards/battle_cards_01.png` 与 `assets/resource/server/cn/image/battle/` 存在则运行，否则 `pytest.skip`）：
     - 验证 `observe_battle_idle(battle_idle_01)` 识别 3 名从者全部在场（`present_slots == (1, 2, 3)`）且准确识别 3 号位为助战（`support_field_slot == 3`）；
     - 验证 `assign_card_owners(battle_cards_01, cards)` 准确通过 `+助战` 徽章将 4 号指令卡归属至 `servant_slot == 3`，其余 4 张卡不误归属为助战。

## 6. 验收命令（Codex 交回前必须运行并全部通过）
```bash
PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest tests/unit/test_card_planner_and_state.py tests/unit/test_advanced_card_planner.py tests/unit/test_servant_tracker.py
/Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/ruff check src/fgo_maa/domain src/fgo_maa/vision tests/unit/test_advanced_card_planner.py tests/unit/test_servant_tracker.py
```
