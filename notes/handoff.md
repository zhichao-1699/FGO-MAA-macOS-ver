# fgo-maa 活架构与交接手册（2026-12-25）

> 面向新会话主控 Agent 的现役系统全貌（仅保留当前真实代码与运行状态，已移除 M0–M4 过程流水账；历史日志见 `notes/archive/`）。

## 1. 当前基线
- **Git 仓库**：独立仓库 `git@github.com:zhichao-1699/FGO-automation-from-MAA-framework.git`（分支 `main`，干净基线）。
- **验证状态**：`.venv/bin/pytest` **741 passed**，`.venv/bin/ruff check src tests` 0 错误，`cd web && npm run build`（`tsc -b && vite build`）通过。
- **架构纯度**：`test_domain_purity` 强制保证 `domain/` 不依赖 `maa/cv2/numpy/sqlite3/fastapi/urllib/httpx`；`vision/` 零 `maa`。

## 2. 三层存储隔离架构（`src/fgo_maa/web/storage.py`）
通过 `resolve_storage_layout()` 严格隔离，支持分享框架+总库而互不污染个人数据：

| 层级 | 默认路径 | 环境变量覆盖 | 内容与分享策略 |
| :--- | :--- | :--- | :--- |
| **1. 运行框架** | 项目根（`src/`、`assets/`、`web/`） | — | 代码、720p 国服基础模板、编译后前端静态页（提交 Git） |
| **2. 离线总库** | `database/master/` | `FGO_MAA_MASTER_DB_DIR` | 100% 独立离线分享（已合入全部社区简称/别名，彻底解耦 `refs/BBC`）：`servants.json`（451 从者，含 `collection_no`、`trait_variants`、全量 `bond_growth` 0→15 经验表与 384+ 社区昵称）、`equips.json`（2546 礼装含真实 `atk_max`）、`master_equips.json`（26 御主礼装）、`command_codes.json`（212 纹章）、`multi_form_servants.json`（33 多形态自动分类）、`ce_templates/`（23 内置 720p 助战礼装识别模板） |
| **3. 个人库** | `user_data/` | `FGO_MAA_USER_DATA_DIR` | 严禁随框架分享：`roster.db`（个人从者/礼装仓库 SQLite）、`presets.json`（编队预设）、`run_settings.json`（独立刷本统筹参数）、`telemetry.db`（WAL 刷本遥测）、`logs/`、`support_templates/ces/`（用户自建助战礼装模板） |

## 3. 后端代码地图（`src/fgo_maa/`）
- **`controllers/`**：`factory.py`（三通道工厂，默认 `hybrid`）、`playtools.py`（ScreenCaptureKit 裁 28pt 标题栏 + MaaTools v4 6 字节 `TUCH`）、`launcher.py`（PlayCover 一键启动游戏到主界面）、`models.py`（仿真抖动 `jitter_px`/`jitter_sec` 与点击节拍配置）。
- **`domain/`（纯逻辑，零外部 IO/框架依赖）**：
  - `plan.py`：`BattlePlan` IR（含 3/6 敌方目标、`CardSlotRule.command_codes`、发牌条件技能、逐槽多档暴击/宝具选卡、波次补刀、令咒回血）。
  - `battle_state.py` / `card_planner.py` / `servant_state.py`：战斗状态机、进阶选卡引擎（从者优先/色链/Mighty/EX/尾卡重排/洗牌/减员坐标偏移）。
  - `support_policy.py`：助战筛选状态机；支持普通/冠位双礼装（4+4 有序备选，须通常位与奖励位**同时命中**后按前到后优先级择优）、双星盘（`class_score`/`grand_score`）、主被动 3+5 技能、宝具名、多形态灵基、`no_more_grand` 提前刷新；`SupportFallbackMode` 仅保留 `manual` / `abort`。
  - `game_data.py`：BBchannel 别名库 + 多形态分类器（`distinct_kit_by_name` 如 U-奥尔加玛丽、`distinct_kit_by_np` 如妖兰/托勒密、`same_kit_multi_name` 共 33 组）。
  - `refill_policy.py`：苹果顺延（金/银/青/铜顺序，硬锁不含圣晶石）与 `drain_remaining_ap`（跑完消耗剩余体力）。
  - `roster.py`：从者练度模型（含 `bond_points`、`bond_limit`、`bond_growth`、`compute_bond_to_next()`）、**17 张国服羁绊礼装库**（`DEFAULT_BOND_CE_CATALOG`，已剔除 12C 2.5% 低效礼装；含 21 张英灵极点 `9311310..9311510` 与 10 张英灵肖像 `9400970..9401060` 映射）、**Chaldea v4 JSON 导入**（兼容 `cur`/`collection_no`/`bondLimit`/`grandSvt`）、**FGO `toplogin` 抓包响应直读**（`decode_fgo_capture_payload()` 纯 `re` 百分号解码 + `parse_fgo_capture_response()` 解析 `userSvtCollection`/`userSvt`/`userSvtStorage`/`userSvtAppendPassiveSkill*`/`userSvtGrand`）。
  - `bond_optimizer.py`：普通 / 冠位战 / 冠位柱子战三模式分支定界求解器（336 从者约 0.3s）：
    - 严格两步向下取整羁绊公式；冠位奖励槽 **0 Cost**；**冠位柱子战玛修固定 5★ 圣骑士（16 Cost）**；Extra I（盾/裁/仇/月）与 Extra II（丑/降/伪/兽）官方冠位分组；
    - 支持 `support_ce_auto` / `support_second_ce_auto` 自动选优、`uncapped_servant_sns` 预览解锁满绊、条件灵基/灵衣特性匹配与展示、按 `atk_max` 规范化全队礼装从左到右展示顺序；
    - **等价平替统合**：合并「同总羁绊 + 同礼装组合」或「同从者集合（保留最优灵基形态）」的重复解，后处理精确枚举每槽位等价从者（允许外池从者跨槽出现）、等价助战双礼装对（按 ID 与礼装名双重去重）与等价自队礼装替换。
- **`vision/`（零 `maa`）**：`ocr.py`（Apple Vision 离线中英 OCR）、`card_parser.py`（HSV 色环 + `weak.png`）、`servant_tracker.py`（在场标 + 助战徽章 + 详情页按需采样）、`stage_diff.py`（无 OCR 切面检测）、`support_scanner.py`（290px 安全滑距、BGRA Alpha 掩码满破星标与 10 级技能、冠位 3 礼装、主被动技能切换懒合并）。
- **`engine/` & `agent/`**：`runner.py`（外循环 + 线程安全 `stop_event` 即时中断 + `request_stop()`；检查 `getattr(tasker, "stopping", False) is True`）、`telemetry.py`（线程安全 SQLite WAL）、`agent/{battle,support,refill}_actions.py`（含 `card_click_delay_sec=0.45s` 防卡顿选卡间隔与漏卡补点兜底、战内自动关技能确认、冠位/普通双开关弹窗）。
- **`hooks/` & `importers/` & `tasks/`**：`anomaly.py`（全局异常保护，29 实图 0 误报）、`teapot.py`（茶壶/风暴罐图标+态双判与配额归零自动关回）、`guards.py`（满绊/满 9 绊/掉落停机/看门狗）；YAML / FGA / Chaldea Laplace URL 导入器；抽箱/礼物盒/技能升级/每日队列 4 套任务规划器。
- **`web/`（FastAPI 仅监听本机 `127.0.0.1` / `::1`）**：
  - `app.py` / `schemas.py` / `coordinator.py` / `presets.py` / `roster_store.py` / `storage.py`。
  - 关键 API：`/api/presets/*`、`/api/run-settings`、`/api/runs/{start,stop,soft-stop}`、`/api/game/launch`、`/api/catalog/{servants,equips,master-equips,command-codes,multi-form}`（从者支持 `bond_min/bond_max/bond_capped` 与 `bond_desc/bond_asc/bond_next_asc` 排序）、`/api/support/ce-templates/{list,auto-build,crop-upload,capture-crop}`、`/api/roster/{import-chaldea,import-capture,clear,...}`、`/api/optimizer/bond`、`/ws/events`。

## 4. 前端 Web 控制台结构（`web/src/`）
- **视觉与持久化原则**：仅保留迦勒底**暗色主题**（已删日间模式）；通过 `utils/persist.ts` 自动持久化当前页签、编队状态与羁绊配队参数（切换页签或关闭重开均不丢失）；所有筛选统一采用**点击胶囊式**（含 Extra 8 职阶细分、羁绊等级筛选与 5 项排序含图鉴编号与 `距升级最近`）。
- **6 个页签（`App.tsx`）**：
  1. **`编队与执行`（`FormationExecTab.tsx` + 内嵌 `SupportPanel.tsx`）**：
     - 左侧 4 张独立浮动卡片（紧贴左缘）：① 编队预设（下拉选择 + `+` 空白草稿 + 覆盖当前 + 弱化删除，破坏操作均弹确认框）；② 刷本局数与苹果（金/银/青/铜游戏图标 + `耗尽剩余体力`）；③ 茶壶与风暴罐（默认忽略）；④ 羁绊停机与点击节拍。
     - 右侧居中限宽主体（低于下限时允许横向滚动不折乱排版），含「全部清除」、普通/冠位战/冠位柱子战切换、6 槽拖拽、冠位 4+4 助战礼装备选（直接位于编队助战槽内）、实时同步的 `SupportPanel`（复选框式多形态从者/宝具选择含自动/手动开关、右栏练度默认主动全 10 被动全 0、顶栏放大的战前核查状态、无 `friends_only`）、以及不随左侧拉长的剧本操作序列区。
  2. **`剧本工坊`（`PlanStudioTab.tsx`）**：导入 Chaldea/FGA/YAML 并推送至编队页（若目标编队未保存则弹窗确认）。
  3. **`从者仓库`（`RosterTab.tsx` + `BondDetailModal.tsx`）**：支持 **FGO 抓包文件直传** 与 **Chaldea JSON** 双 Tab 导入（弹窗选合并/覆盖）、点击 `绊X` 弹出 `BondDetailModal` 查看升下级与至 15 绊逐级经验表（含梦火/30 石里程碑）、角落独立危险区「清空仓库」带强保险确认。
  4. **`羁绊配队`（`BondOptimizerTab.tsx`）**：默认助战 3 号位、Cost 117（附日服 Lv.1–200 最低御主等级）、冠位最高级 4748 下拉推荐、冠位槽双礼装位（奖励 0C）、职阶不符头像警示、助战礼装自动选优与等价平替合并展示（主队 + 槽位从者/助战双礼装/自队礼装平替区）。
  5. **`小工具`（`ToolsTab.tsx`）**：预留无限池抽取、自动喂从者等低频工具入口 + 一键启动 PlayCover 游戏。
  6. **`调试与记录`（`DebugLogTab.tsx`）**：纯实时日志、历史会话与异常留证查看。
- **核心弹窗**：`RunControlModal.tsx`（启动刷本自动弹出独立控制浮窗并遮罩锁定主界面配置）、`ServantPickerModal.tsx`（紧凑无技能展示、分页 + Extra 8 职阶 + 羁绊筛选排序）、`CeTemplateModal.tsx`（输入礼装名自动从 Atlas CN 裁切 720p 模板或截屏/上传框选）、`BondDetailModal.tsx`。

## 5. 实机环境备忘与 Codex 派单配方
- **PlayCover `-54` 权限修复**：修改 PlayCover 设置重签后，同步 `~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist` 至 `~/Applications/PlayCover/命运-冠位指定.app/Info.plist`。
- **不入库目录（`.gitignore`）**：`refs/`（上游参考源码）、`tests/fixtures/`（720p 实采夹具）、`data/`（原始 Atlas JSON 下载缓存）、`user_data/`（个人库）。
- **Codex 标准派单步骤**：
  1. 写好 `specs/<ID>.md`（白名单、签名、单测、验收命令）；
  2. `git worktree add -b codex/<id> <scratch>/wt-<id> main`；
  3. `/opt/homebrew/bin/codex exec --ephemeral --approve-for-me -m gpt-6-astra -c model_reasoning_effort=medium -C <scratch>/wt-<id> "Read specs/<ID>.md..."`（测试透传 `PYTHONPATH=src <repo>/.venv/bin/pytest ...`）；
  4. 核对白名单 → 读 `git diff` → 亲跑 `pytest`/`ruff` → 合入 `main` → 清理 worktree 与分支。

## 6. 已知待补与演进项（按需排期）
- **实机标定项**：6 敌关卡实采截图以精标 `BattleCoords720p.ENEMY_TARGETS_6`；指令纹章识别接入 `CommandCardParser`（IR 与 WebUI 已预留 `command_codes`）；冷启动更新提示弹窗等新增识别页模板可在 `assets/resource/server/cn/` 按需补采并注册 Pipeline 节点。
- **小工具页扩展**：无限池抽箱 UI、礼物盒领取 UI、自动喂从者/升级技能 UI（后端 `tasks/planners.py` 已有 4 套状态机骨架）。
