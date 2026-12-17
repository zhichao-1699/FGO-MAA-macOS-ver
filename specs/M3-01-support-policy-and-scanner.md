# Spec M3-01: 智能助战筛选策略状态机与 720p 行扫描器

## 1. 目标与非目标
- **目标**：实现 Milestone 3 智能助战筛选的两个独立、零 `maa` 依赖模块及完备单元测试：
  1. `src/fgo_maa/domain/support_policy.py`：助战筛选策略模型、单行匹配规则与选人/下滑/切 All 职阶/触底提前刷新/10s 冷却节流/回退状态机；
  2. `src/fgo_maa/vision/support_scanner.py`：面向国服 `1280×720` 的助战行锚定扫描器（基于「助战编队确认」按钮定位每行、支持裁左避好友锁、支持 BGRA 透明掩码模板匹配满破星标与 10 级技能、好友握手图标判定、右侧滚动条顶/中/底/无状态判定）。
- **非目标**：
  - 不接触 `maa`（`MaaFramework`）、控制器点击/滑动、Pipeline JSON 或 `agent/` 桥接（由主控后续接入）。

## 2. 允许创建/修改的文件白名单（严禁改动白名单外任何文件）
- `src/fgo_maa/domain/__init__.py`（仅追加导出新增公开符号，保留全部既有导出）
- `src/fgo_maa/domain/support_policy.py`
- `src/fgo_maa/vision/__init__.py`（仅追加导出新增公开符号，保留全部既有导出）
- `src/fgo_maa/vision/support_scanner.py`
- `tests/unit/test_support_policy.py`
- `tests/unit/test_support_scanner.py`

## 3. 架构约束
- `src/fgo_maa/domain/` **严禁** `import maa`、`import cv2` 或 `import numpy`。
- `src/fgo_maa/vision/` 仅允许使用 Python 标准库、`numpy`、`cv2` 及 `fgo_maa.domain`，**严禁** `import maa`。
- 必须通过 `ruff check`（行宽 ≤ 100，规则 `E, F, I, B, UP`）与全部目标 `pytest`。

## 4. 精确接口与数据契约

### 4.1 `src/fgo_maa/domain/support_policy.py`

1. **枚举（均为 `StrEnum`）**：
   - `SupportSelectionMode`: `FIRST = "first"`, `PREFERRED = "preferred"`, `MANUAL = "manual"`
   - `SupportFallbackMode`: `FIRST = "first"`, `MANUAL = "manual"`, `ABORT = "abort"`
   - `SupportClass`: `NONE = "none"`, `ALL = "all"`, `SABER = "saber"`, `ARCHER = "archer"`, `LANCER = "lancer"`, `RIDER = "rider"`, `CASTER = "caster"`, `ASSASSIN = "assassin"`, `BERSERKER = "berserker"`, `EXTRA = "extra"`, `MIX = "mix"`
   - `ScrollbarState`: `TOP = "top"`, `MOVED = "moved"`, `BOTTOM = "bottom"`, `ABSENT = "absent"`
   - `SupportActionKind`: `SELECT_ROW = "select_row"`, `SCROLL_DOWN = "scroll_down"`, `SWITCH_CLASS = "switch_class"`, `REFRESH = "refresh"`, `FALLBACK_FIRST = "fallback_first"`, `WAIT_MANUAL = "wait_manual"`, `ABORT = "abort"`

2. **不可变模型（Pydantic v2 `ConfigDict(frozen=True)`）**：
   - `SupportPolicy(BaseModel)`:
     - `mode: SupportSelectionMode = SupportSelectionMode.FIRST`
     - `support_class: SupportClass = SupportClass.NONE`
     - `also_check_all: bool = False`
     - `servants: tuple[str, ...] = ()`（期望从者名称/模板名列表，空表示不限从者）
     - `craft_essences: tuple[str, ...] = ()`（期望礼装名称/模板名列表，空表示不限礼装）
     - `mlb_only: bool = False`（是否要求满破礼装）
     - `friends_only: bool = False`（是否仅选好友）
     - `skill_max: tuple[bool, bool, bool] = (False, False, False)`（是否要求 1/2/3 技能为 10 级）
     - `swipes_per_update: int = Field(default=6, ge=0, le=30)`
     - `max_updates: int = Field(default=3, ge=0, le=30)`
     - `refresh_cooldown_sec: float = Field(default=10.0, ge=0.0, le=60.0)`
     - `fallback: SupportFallbackMode = SupportFallbackMode.FIRST`
   - `SupportRowCandidate(BaseModel)`:
     - `row_index: int = Field(ge=0)`（0-based，按屏幕由上至下排列）
     - `click_point: tuple[int, int]`
     - `row_box: tuple[int, int, int, int]`（`x, y, w, h`）
     - `matched_servant: str | None = None`
     - `servant_score: float = 0.0`
     - `matched_ce: str | None = None`
     - `ce_score: float = 0.0`
     - `is_mlb: bool = False`
     - `is_friend: bool = False`
     - `skills_maxed: tuple[bool, bool, bool] = (False, False, False)`
   - `SupportScreenSnapshot(BaseModel)`:
     - `rows: tuple[SupportRowCandidate, ...] = ()`
     - `scrollbar: ScrollbarState = ScrollbarState.TOP`
     - `no_supports_found: bool = False`
   - `SupportDecision(BaseModel)`:
     - `kind: SupportActionKind`
     - `row: SupportRowCandidate | None = None`
     - `target_class: SupportClass | None = None`
     - `wait_seconds: float = 0.0`
     - `reason: str = ""`

3. **核心纯函数**：
   - `matches_support_policy(row: SupportRowCandidate, policy: SupportPolicy) -> bool`：
     - 若 `policy.friends_only and not row.is_friend` → `False`
     - 若 `policy.servants and row.matched_servant is None` → `False`
     - 若 `policy.craft_essences and row.matched_ce is None` → `False`
     - 若 `policy.mlb_only and not row.is_mlb` → `False`
     - 若对任意 `i in (0, 1, 2)` 存在 `policy.skill_max[i] and not row.skills_maxed[i]` → `False`
     - 其余情况返回 `True`。

4. **状态机 `SupportSelectionStateMachine`**：
   - `__init__(self, policy: SupportPolicy) -> None`
   - 公开属性：
     - `policy: SupportPolicy`
     - `swipes_in_current_pass: int`（初始 `0`）
     - `updates_performed: int`（初始 `0`）
     - `on_all_tab: bool`（初始 `False`）
     - `last_refresh_time: float | None`（初始 `None`）
   - `reset(self, *, reset_cooldown: bool = False) -> None`：
     - 重置 `swipes_in_current_pass = 0`、`updates_performed = 0`、`on_all_tab = False`；仅当 `reset_cooldown=True` 时清空 `last_refresh_time = None`（因为游戏内 10s 刷新冷却在单次进出选人页期间仍然有效）。
   - `refresh_wait_seconds(self, now: float) -> float`：
     - 若 `self.last_refresh_time is None` 返回 `0.0`；
     - 否则返回 `max(0.0, self.policy.refresh_cooldown_sec - max(0.0, now - self.last_refresh_time))`。
   - `record_refresh(self, now: float) -> None`：
     - 更新 `self.last_refresh_time = now`，`self.updates_performed += 1`，`self.swipes_in_current_pass = 0`，`self.on_all_tab = False`。
   - `decide(self, snapshot: SupportScreenSnapshot, *, now: float) -> SupportDecision`：
     - `mode == SupportSelectionMode.MANUAL`：返回 `SupportDecision(kind=SupportActionKind.WAIT_MANUAL, reason="manual_mode")`。
     - `mode == SupportSelectionMode.FIRST`：
       - 若 `snapshot.rows` 非空：返回 `SELECT_ROW` 指向 `snapshot.rows[0]`；
       - 否则返回 `FALLBACK_FIRST`。
     - `mode == SupportSelectionMode.PREFERRED`：
       1. 若 `snapshot.no_supports_found`：直接进入“切 All / 刷新 / 回退”分支（不尝试匹配或下滑）。
       2. 若 `policy.friends_only` 且 `snapshot.rows` 非空且整屏没有任何好友（`not any(r.is_friend for r in snapshot.rows)`）：由于 FGO 好友总是排在陌生人之前，整屏无好友时继续下滑无意义，直接进入“切 All / 刷新 / 回退”分支。
       3. 否则按 `snapshot.rows` 顺序查找首个满足 `matches_support_policy(row, policy)` 的行；命中则立即返回 `SELECT_ROW(row=matched)`。
       4. 若本屏无匹配：
          - 当 `snapshot.scrollbar in (ScrollbarState.TOP, ScrollbarState.MOVED)` 且 `self.swipes_in_current_pass < policy.swipes_per_update` 且 `not snapshot.no_supports_found` 且非“friends_only 全屏无好友”时：
            - `self.swipes_in_current_pass += 1`
            - 返回 `SupportDecision(kind=SupportActionKind.SCROLL_DOWN, reason="scroll_for_more")`
          - 否则（已触底 `BOTTOM` / 无滚动条 `ABSENT` 触发提前刷新 / 达到 `swipes_per_update` / `no_supports_found` / 无更多好友）：
            - 若 `policy.also_check_all` 且 `not self.on_all_tab` 且 `policy.support_class not in (SupportClass.ALL, SupportClass.NONE)`：
              - `self.on_all_tab = True`
              - `self.swipes_in_current_pass = 0`
              - 返回 `SupportDecision(kind=SupportActionKind.SWITCH_CLASS, target_class=SupportClass.ALL, reason="also_check_all")`
            - 否则若 `self.updates_performed < policy.max_updates`：
              - 返回 `SupportDecision(kind=SupportActionKind.REFRESH, wait_seconds=self.refresh_wait_seconds(now), reason="early_refresh" if snapshot.scrollbar in (ScrollbarState.BOTTOM, ScrollbarState.ABSENT) else "refresh_list")`
              - *(注意：`decide()` 不自动递增 `updates_performed`，待调用方完成刷新后调用 `record_refresh(now)`。)*
            - 否则按 `policy.fallback` 返回：`FIRST -> FALLBACK_FIRST`、`MANUAL -> WAIT_MANUAL`、`ABORT -> ABORT`。

### 4.2 `src/fgo_maa/vision/support_scanner.py`
基于国服 `1280×720` 实机夹具 `tests/fixtures/support/support_01.png` 实测坐标：

1. **常量类 `SupportLayout720p`**：
   - `CONFIRM_SEARCH_ROI: tuple[int, int, int, int] = (1070, 160, 140, 540)`（`x, y, w, h`）
   - `ROW_X: int = 48`
   - `ROW_WIDTH: int = 1145`
   - `ROW_TOP_OFFSET: int = -17`（相对 `confirm_y`）
   - `ROW_HEIGHT: int = 185`
   - `CLICK_X: int = 510`
   - `CLICK_DY: int = 75`（相对 `confirm_y`）
   - `SERVANT_BOX_X: int = 50`, `SERVANT_BOX_W: int = 162`, `SERVANT_DY_START: int = -8`, `SERVANT_DY_END: int = 115`
   - `CE_BOX_X: int = 50`, `CE_BOX_W: int = 162`, `CE_DY_START: int = 110`, `CE_DY_END: int = 168`
   - `MLB_STAR_X: int = 174`, `MLB_STAR_W: int = 40`, `MLB_DY_START: int = 130`, `MLB_DY_END: int = 168`
   - `FRIEND_ICON_X: int = 1110`, `FRIEND_ICON_W: int = 72`, `FRIEND_DY_START: int = 96`, `FRIEND_DY_END: int = 158`
   - `SKILL_TEN_XS: tuple[int, int, int] = (826, 871, 916)`
   - `SKILL_TEN_W: int = 35`
   - `SKILL_TEN_DY_START: int = 128`, `SKILL_TEN_DY_END: int = 158`
   - `SCROLLBAR_X: int = 1236`, `SCROLLBAR_W: int = 38`, `SCROLLBAR_TOP_Y: int = 172`, `SCROLLBAR_TOP_H: int = 72`, `SCROLLBAR_BOTTOM_Y: int = 636`, `SCROLLBAR_BOTTOM_H: int = 76`
   - `DEFAULT_FRIEND_LOCK_CROP_LEFT: int = 8`（720p 下等价于 FGA 1440p 裁左 15px 避好友锁）

2. **数据结构**：
   - `@dataclass(frozen=True) class TemplateWithMask`:
     - `image: np.ndarray`（3 通道 BGR `uint8`）
     - `mask: np.ndarray | None = None`（单通道 `uint8`，`0` 或 `255`，与 `image` 高宽一致）
   - `@dataclass(frozen=True) class SupportRowAnchor`:
     - `x: int`
     - `y: int`
     - `score: float`

3. **辅助函数**：
   - `load_template_with_mask(path: Path | None) -> TemplateWithMask | None`：
     - `path is None` 或不存在返回 `None`；
     - 用 `cv2.imread(str(path), cv2.IMREAD_UNCHANGED)` 加载；
     - 若为 4 通道 BGRA：`image = raw[:, :, :3].copy()`，`alpha = raw[:, :, 3]`，若 alpha 同时包含透明与不透明像素则 `mask = ((alpha > 127).astype(np.uint8) * 255)`，否则 `mask = None`；
     - 若为 3 通道 BGR：`image = raw.copy()`，`mask = None`；
     - 若为灰度 2D：转为 3 通道 BGR，`mask = None`。
   - `crop_friend_lock(template_bgr: np.ndarray, crop_left: int = SupportLayout720p.DEFAULT_FRIEND_LOCK_CROP_LEFT) -> np.ndarray`：
     - 校验 `crop_left >= 0`（负数抛 `ValueError`）；
     - 若 `crop_left == 0` 或 `template_bgr.shape[1] <= crop_left + 8`，返回 `template_bgr.copy()`；
     - 否则裁掉左侧 `crop_left` 像素返回 `template_bgr[:, crop_left:].copy()`。
   - `match_template_score(region_bgr: np.ndarray, template: TemplateWithMask | np.ndarray | None) -> float`：
     - 模板为 `None`、区域为空、或区域高/宽小于模板高/宽时返回 `0.0`；
     - 支持 `TemplateWithMask`（带 `mask` 时传给 `cv2.matchTemplate(..., cv2.TM_CCOEFF_NORMED, mask=mask)`）或裸 `np.ndarray`；
     - 对结果过滤非有限值（`np.isfinite`），若无有限值返回 `0.0`，否则取最大有限值 clamp 到 `[0.0, 1.0]` 返回 `float`。
   - `find_row_anchors(frame_bgr: np.ndarray, confirm_template: TemplateWithMask | np.ndarray, *, search_roi: tuple[int, int, int, int] = SupportLayout720p.CONFIRM_SEARCH_ROI, threshold: float = 0.80, min_y_gap: int = 120) -> tuple[SupportRowAnchor, ...]`：
     - 校验 `frame_bgr` 为非空 3 通道图像，否则抛 `ValueError`；
     - 在 `search_roi` 内做 `TM_CCOEFF_NORMED` 匹配，使用贪心 NMS（每次取最高分峰值，只要 `>= threshold` 就记录并抑制 `|y - peak_y| < min_y_gap` 的行区间），最终按全局 `y` 升序返回 `tuple[SupportRowAnchor, ...]`。
   - `detect_scrollbar_state(frame_bgr: np.ndarray, *, top_template: TemplateWithMask | None = None, top_threshold: float = 0.80) -> ScrollbarState`：
     - 若 `top_template` 非空且在 `(SCROLLBAR_X, SCROLLBAR_TOP_Y, SCROLLBAR_W, SCROLLBAR_TOP_H)` 匹配分 `>= top_threshold`，返回 `ScrollbarState.TOP`；
     - 否则分析滚动条轨道区域 `x in [1242, 1268), y in [172, 712)`：将低饱和度高亮度像素 `(V > 205) & (S < 60)` 视为白色滑块像素，统计顶区（`y < 245`）、中区（`245 <= y < 636`）、底区（`y >= 636`）的滑块像素数：
       - 若总滑块像素 `< 150` → `ScrollbarState.ABSENT`
       - 若顶区像素 `>= 150` 且 `>= 底区像素` → `ScrollbarState.TOP`
       - 若底区像素 `>= 150` → `ScrollbarState.BOTTOM`
       - 否则 → `ScrollbarState.MOVED`。

4. **主扫描器 `SupportScreenScanner`**：
   - `__init__(self, *, confirm_template: TemplateWithMask | None = None, friend_template: TemplateWithMask | None = None, mlb_template: TemplateWithMask | None = None, skill_ten_template: TemplateWithMask | None = None, scrollbar_top_template: TemplateWithMask | None = None, confirm_threshold: float = 0.80, servant_threshold: float = 0.78, ce_threshold: float = 0.78, mlb_threshold: float = 0.75, friend_threshold: float = 0.80, skill_ten_threshold: float = 0.75, friend_lock_crop_left: int = SupportLayout720p.DEFAULT_FRIEND_LOCK_CROP_LEFT) -> None`
   - `@classmethod def from_support_dir(cls, support_dir: Path | None, **kwargs) -> SupportScreenScanner`：自动从 `support_dir` 加载可选文件 `confirm_setup.png`、`friend_icon.png`、`limit_broken.png`、`skill_ten.png`、`scrollbar_top.png`。
   - `scan(self, frame_bgr: np.ndarray, *, servant_templates: Mapping[str, TemplateWithMask | np.ndarray] | None = None, ce_templates: Mapping[str, TemplateWithMask | np.ndarray] | None = None, no_supports_found: bool = False) -> SupportScreenSnapshot`：
     - 校验 `frame_bgr` 为非空 3 通道图像且尺寸 `>= 720x1280`（宽 `>= 1260` 高 `>= 700`），否则抛 `ValueError`；
     - 若 `confirm_template` 为空，返回空 `rows` 与检测到的 `scrollbar`；
     - 调用 `find_row_anchors` 找出全部行；对每一行按 `anchor.y` 安全裁剪到图像边界内（底部截断的半行，例如第 3 行只露出上半截时，不越界报错，未完全露出的区域分数自然为 `0.0` / `False`）：
       - **从者匹配**：若 `servant_templates` 非空，对每个模板先经 `crop_friend_lock(..., self.friend_lock_crop_left)`（若是 `TemplateWithMask` 且有 `mask` 同步裁左），在从者区域取最高分，若 `>= servant_threshold` 记录 `(matched_servant, servant_score)`；
       - **礼装匹配**：若 `ce_templates` 非空，在礼装区域取最高分，若 `>= ce_threshold` 记录 `(matched_ce, ce_score)`；
       - **满破星标**：在满破星标区匹配 `mlb_template`（`>= mlb_threshold`）；
       - **好友图标**：在好友图标区匹配 `friend_template`（`>= friend_threshold`）；
       - **3 技能 10 级**：依次在 3 个技能区域匹配 `skill_ten_template`（`>= skill_ten_threshold`）生成 3 元组 `skills_maxed`；
       - **行框与点击点**：`row_box` 安全夹紧至画面内，`click_point = (SupportLayout720p.CLICK_X, min(img_h - 10, max(10, anchor.y + SupportLayout720p.CLICK_DY)))`。
     - 返回 `SupportScreenSnapshot(rows=tuple(candidates), scrollbar=scrollbar, no_supports_found=no_supports_found)`。

### 4.3 包导出
- `src/fgo_maa/domain/__init__.py` 追加导出：`ScrollbarState`, `SupportActionKind`, `SupportClass`, `SupportDecision`, `SupportFallbackMode`, `SupportPolicy`, `SupportRowCandidate`, `SupportScreenSnapshot`, `SupportSelectionMode`, `SupportSelectionStateMachine`, `matches_support_policy`。
- `src/fgo_maa/vision/__init__.py` 追加导出：`SupportLayout720p`, `SupportRowAnchor`, `SupportScreenScanner`, `TemplateWithMask`, `crop_friend_lock`, `detect_scrollbar_state`, `find_row_anchors`, `load_template_with_mask`, `match_template_score`。

## 5. 必须覆盖的测试清单
1. `tests/unit/test_support_policy.py`：
   - `matches_support_policy`：空条件全匹配、好友过滤、从者过滤、礼装+满破过滤、仅要求满破任意礼装、技能 `skill_max=(True, False, True)` 部分要求与全 310 要求；
   - `SupportSelectionStateMachine`：
     - `FIRST` / `MANUAL` 模式行为；
     - `PREFERRED` 模式：首屏命中立即 `SELECT_ROW`；未命中且 `TOP`/`MOVED` 时 `SCROLL_DOWN` 直至达到 `swipes_per_update`；
     - 触底 `BOTTOM` / 无滚动条 `ABSENT` 触发提前 `REFRESH`（即使 `swipes_in_current_pass == 0`）；
     - `friends_only=True` 且全屏无好友时跳过下滑直接换 All 或刷新；
     - `also_check_all=True` 时先切 `SWITCH_CLASS(ALL)` 重置 swipe 计数，All 列表查完仍无匹配才触发 `REFRESH`；
     - 10s 冷却节流：`record_refresh(100.0)` 后在 `now=103.5` 决策 `REFRESH` 时 `wait_seconds == pytest.approx(6.5)`；在 `now=112.0` 时 `wait_seconds == 0.0`；`reset()` 默认保留冷却计时，`reset(reset_cooldown=True)` 清空冷却；
     - 超过 `max_updates` 后按 `fallback` 正确返回 `FALLBACK_FIRST` / `WAIT_MANUAL` / `ABORT`。
2. `tests/unit/test_support_scanner.py`：
   - `crop_friend_lock`：正常裁左、窄图安全不越界、负值报 `ValueError`；
   - 合成图多行扫描：构造 1280×720 合成图含 2 行助战，其中第 1 行从者左侧人为涂黑模拟好友锁（验证裁左后仍能高分命中！），测试从者/礼装/满破/好友/技能 10/滚动条 4 种状态（`TOP`/`MOVED`/`BOTTOM`/`ABSENT`）；
   - **实机夹具验证**（若 `tests/fixtures/support/support_01.png` 与 `assets/resource/server/cn/image/support/` 存在则运行，不存在则 `pytest.skip`）：
     - 验证 `SupportScreenScanner.from_support_dir(...)` 扫描 `support_01.png`：
       - 锚定全部 3 行（`len(snap.rows) == 3`，`y` 严格递增）；
       - `snap.scrollbar is ScrollbarState.TOP`；
       - 前 2 行完整行均为好友（`is_friend is True`）、均满破（`is_mlb is True`）、均 10/10/10（`skills_maxed == (True, True, True)`）；
       - 从第 1 行裁出从者模板并给其左边缘涂上模拟好友锁噪点，再扫描验证第 1 行命中该从者且第 2 行不误命中。

## 6. 验收命令（Codex 交回前必须运行并全部通过）
```bash
PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest tests/unit/test_support_policy.py tests/unit/test_support_scanner.py
/Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/ruff check src/fgo_maa/domain src/fgo_maa/vision tests/unit/test_support_policy.py tests/unit/test_support_scanner.py
```
