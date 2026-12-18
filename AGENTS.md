# fgo-maa

- **状态**：active（M0 ~ M5.3 全部落地并已推送 GitHub，**722 项单测全绿**；本地 Web 控制台已内置 Atlas CN 451 从者/26 御主礼装/212 指令纹章与 20 张国服真实羁绊礼装库，可一键启动 `fgo-maa web` 于 `http://127.0.0.1:8765`）
- **目标**：基于 MaaFramework 面向 Apple Silicon Mac (`macOS 27.3`) + PlayCover 国服 FGO，原生重构 FGA 核心逻辑，构建支持双层扩展与本地 Web 控制台的 FGO 自动化工具，并实践规范驱动的 Antigravity + Codex 多 Agent 联合开发。

## 主控 Agent（Antigravity）工作准则（本子项目全局硬规则）
- **端到端负责与主动纠偏**：用户定目标和方向，主控负责落到实处——想全、做全、做准并核实。项目的代码、数据、状态和以往决定主控比用户清楚，目标需要但用户未提的要主动补全；若请求里的做法绕远，直接换成更好的方案并用一句话说明原因。
- **严格分工边界**：只把**接口已定死、与页面无关的独立成块模块**（后端、算法、数据处理、性能优化）交给本机 Codex 写，由主控定接口与验收标准，并严格使用用户指定的**固定档位**（见下）。修改、修审查发现、几十行的小改动、需与页面来回对接口的功能、前端、视觉、拆解与验收**全部由主控自己做**。
- **任务最小可见面**：给 Codex 派单时只让它看到任务书（`specs/<ID>.md`）和独立 Git 工作树（手动 `git worktree add` + `codex exec --ephemeral --approve-for-me`），它只负责成块代码部分；接口契约、验收标准以及需要一起改的同类位置必须一次性写进任务书。
- **交回必验**：Codex 交回后，主控必须亲自**通读 `git diff` 并自己跑测试验证**，核实无误后才合入。

## 本机工具链与环境
- 目标平台：`arm64` macOS 27.3 + `/Applications/PlayCover.app`（`4.0.0.maa`）+ 国服 FGO（`com.bilibili.fatego`，`1280×720` 16:9 / 2x Retina `2560×1440`，`PlayTools v4`，28pt 标题栏）
- 本机 Codex：`/opt/homebrew/bin/codex`（`0.154.0`），采用**手动 `git worktree add` 独立分支 + `codex exec --ephemeral --approve-for-me`** 派单（`--worktree` 与 `--ephemeral` 互斥，手动 worktree 兼得隔离与零污染 Codex App 历史）
- **Codex 固定档位**：`-m gpt-6-astra -c model_reasoning_effort=medium`（实测可用，严禁擅自升降档）
- Git 仓库：独立仓库，远程 `origin` 为 `git@github.com:zhichao-1699/FGO-automation-from-MAA-framework.git`
- Python 环境：`uv`（`0.13.17`）+ Python 3.12.16 + `maafw==6.0.0`（`.venv` 已建）
- 运行 Web 控制台：`/Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/fgo-maa web --project-root /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa --port 8765`
- 运行 CLI 刷本：`.venv/bin/fgo-maa run --plan scripts/example_3t.yaml --max-runs 3 --save-draw`（支持 `--chaldea-url` / `--plan` / `--fga-cmd` / `validate-plan`）
- 测试与检查：`.venv/bin/pytest` && `.venv/bin/ruff check src tests`

## 架构硬约束
- **控制层三通道**：实测 macOS 27.3 默认锁定 **`hybrid`**（ScreenCaptureKit 截屏按 `RECT` 裁 28pt 标题栏 + MaaTools v4 6 字节 `TUCH` 后台触控，主线程须先调 `CGMainDisplayID()`）；保留 `playcover` 与 `macos` 可随时切换。
- **严格分层**：声明式 Pipeline V2（含 `[JumpBack]`）管页面流转；`src/fgo_maa/domain/` **零 `maa` 依赖**、100% 离线可测；`agent/` 做薄桥接；剧本统一走 `BattlePlan` IR + 可插拔导入器（YAML / FGA / Chaldea）。
- **双层扩展**：独立功能放 `tasks/`；战斗横切逻辑（茶壶、掉落耗时统计、通知）放 `hooks/`，禁止侵入核心战斗循环。
- **离线 TDD 优先**：新界面先采 720p PNG 夹具进 `tests/fixtures/`，先离线回归再连实机。

## Codex Worker 约束（派单时生效）
- 仅以指定 `specs/<ID>.md` 为唯一事实来源，仅改动任务书白名单文件与对应单测；不擅改接口签名、不跑无关全量套件。

## 当前进度
- [x] 子项目建档、三仓库浅克隆（`refs/`）、底层管线探测与 `/grill-me` 架构定稿
- [x] 安装并冒烟验证本机 `/opt/homebrew/bin/codex`（`0.154.0`，固定档位 `gpt-6-astra` + `medium`）
- [x] 完成本地 Git 初始化、`.gitignore` 与 GitHub 远程仓库联通
- [x] **Milestone 0 完成**：`uv` + Python 3.12 + `maafw 6.0.0` 就绪，实机跑通 `HybridPlayCoverController` 截屏（`1280×720`）与后台触控
- [x] **Milestone 1 完成**：`capture`/`crop`/`run` CLI + `assets/` 国服 720p 模板（130/130 离线矩阵全绿）+ 实机 2 把连刷外循环一次通关（`1m43s`, `4 turns`）
- [x] **Milestone 2 完成（多 Agent 协同首战告捷）**：Codex（`gpt-6-astra medium`）完成 `M2-01`（`BattlePlan` IR + YAML/FGA 导入器）与 `M2-02`（选卡引擎 + 状态机 + 无 OCR 切面检测）；主控完成审阅合入、`vision/card_parser.py`（HSV 色环 + `weak.png`）、`agent/battle_actions.py` 3T 桥接与 `--plan`/`validate-plan` CLI（181 项测试全绿，待实机剧本验证）
- [x] **Milestone 3 完成（多 Agent 协同再捷）**：Codex（`gpt-6-astra medium`）完成 `M3-01`（助战策略状态机 + 720p 行扫描器）与 `M3-02`（进阶出卡：从者优先/色链/Mighty/EX 链/尾卡重排/洗牌 + 动态从者追踪与减员坐标偏移）；主控完成 720p 实机模板标定（含 BGRA 透明掩码满破星标与 10 级技能）、审阅加固合入、`agent/support_actions.py`、`battle_actions.py` / `runner.py` / `fga_importer.py` / CLI 全链路集成（321 项测试全绿）
- [x] **Milestone 4 完成（扩展生态与效率工具）**：Codex（`gpt-6-astra medium`）并行完成 `M4-01`（`hooks/` 生命周期事件总线 + 线程安全 SQLite `TelemetryStore` + JSONL 导出）与 `M4-02`（`chaldea_importer.py` + `tasks/` 注册表与抽箱/礼物盒 OCR 筛选/普通+附加技能升级/每日队列 4 套状态机）；主控完成实机星见茶壶模板（`teapot_off.png`）与 `TeapotHook`（含配额用尽自动关回）、Runner 事件总线整合与 `stats`/`task` CLI（484 项测试全绿）
- [x] **Milestone 4.5 完成（BBchannel 对标核心增强）**：Codex（`gpt-6-astra medium`）并行完成 `M4.5-01`（发牌条件技能 + 逐槽多档/暴击选卡 + 补刀策略 + 令咒回血 + 助战宝具/附加技能/冠位双礼装筛选）与 `M4.5-02`（可控吃苹果顺延/圣晶石安全锁 + 满羁绊/掉落达标停机/防卡死留证 + 从者/御主别名元数据检索）；主控完成 720p `bond_max` / `refill` 实机模板裁剪、`agent/refill_actions.py`、`battle_actions.py` / `runner.py` / `cli.py`（`--refill`/`--stop-on-max-bond`/`--drop-stop`/`lookup`）全链路集成（566 项测试全绿）
- [x] **Milestone 4.6 ~ 4.7 完成（实机收口 + 冠位/主被动/异常保护全通）**：修复 `BUG-01~08` 并落地 `REQ-01~13`——Apple Vision 离线 OCR、Chaldea Laplace 分享链接直导、纯 OCR 助战筛选（290px 滑距、移除 `fallback=first`、同模组异名灵基自动展开、从者名+宝具名多形态筛选、冠位战 3 礼装+双星盘 `+62/+16` + 羁绊礼装 `NP50%/默认` + `no_more_grand` 提前刷新、双场景「技能显示切换」主被动 3+5 技能逐槽读数与懒切换合并）、冠位编队双开关弹窗、满 9 绊停机、首通退回与续刷「上次执行」、战斗菜单自动关「技能使用确认」、以及全局异常保护（日替/友情点/维护/断网/黑屏闪退/断连留证即停，29 实图 0 误报）（637 项测试全绿）
- [x] **Milestone 5.1 完成（本地 Web 控制台 MVP 初版）**：Codex（`gpt-6-astra medium`）完成 `M5.1-01` FastAPI 仅本机环回后端（`src/fgo_maa/web/`：`RunCoordinator`、`PresetStore`、`WebSocket` 实时推送、Chaldea/FGA/YAML 导入、多模组从者目录、遥测/异常留证与 27 项单测）；主控完成审阅加固（补齐 IPv6 `::1` 环回）、`fgo-maa web` CLI 与 React + Vite + Tailwind v4 + TypeScript 迦勒底暗色终端前端（总览监控 / 剧本工坊 / 多模组智能助战 / 护肝与工具箱 / 暗亮切换 + M5.3 仓库与羁绊配队器预览）（665 项测试全绿）
- [x] **Milestone 5.2 ~ 5.3 完成（编队执行首页重构 + Atlas CN 本地建库 + `REQ-14` 从者仓库 + `REQ-15` 羁绊配队器全量落地）**：Codex（`gpt-6-astra medium`）完成 `M5.2-01`（`domain/roster.py`、`domain/bond_optimizer.py`、`web/roster_store.py` + 55 项单测，400 从者 + 20 礼装求解 0.16s）；主控完成审阅加固、拉取并落盘 Atlas Academy CN 静态库（`data/atlas_cn/`：451 可出战从者头像/特性/技能图标/精确单体目标、26 御主礼装图标、212 指令纹章、20 张国服真实羁绊/特性+20% 礼装）、6 敌目标与 BBC 式暴击/纹章/宝具混排出卡策略，并将前端打磨为「编队与执行（默认首页：普通/冠位战/冠位柱子战 6 槽拖拽换位 + 真实头像/技能图标 + 冠位羁绊礼装三选一小方框 + 分组全显礼装下拉 + 左右分栏可视化操作台与模态选人弹窗 + 紧凑刷本统筹栏且移除圣晶石）→ 剧本工坊（自动输出至执行页）→ 智能助战 → 从者仓库 → 羁绊配队（6 槽编队式所见即所得锁定 + 真实国服礼装库 + 一键应用）→ 调试与记录（末位纯日志与异常留证页）」（**722 项测试全绿**）

## 延伸记录（按需查阅）
- `notes/handoff.md`：**跨会话无缝交接快照**（M4.6 实机验收后完整基线、本机环境备忘、Codex 派单配方与下阶段接续入口）
- `notes/live_test_log.md`：M2–M4.6 实机测试与 3 轮回归全记录及待规划池（`REQ-11~15`）
- `notes/plan.md`：定稿架构蓝图、三仓库探测细节、M0~M5 路线图与多 Agent 协作 SOP
- `notes/decisions.md`：架构决策与实机排坑账本（D-001 ~ D-017）
