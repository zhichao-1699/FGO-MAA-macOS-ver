# fgo-maa 项目定稿规划（已通过 /grill-me 全面对齐）

> 更新日期：2026-12-17  
> 状态：架构与协作规范定稿，**尚未开始编码**（待用户下达指令后启动 Milestone 0）  
> 目标平台：Apple Silicon Mac (`arm64`, macOS 27.3) + PlayCover (`4.0.0.maa`) 国服 FGO

---

## 一、已锁定的核心设计决策（Decision Summary）

| 维度 | 最终决策 | 关键理由 |
| :--- | :--- | :--- |
| **目标区服** | 主力 **国服（CN）**；底层预留 `base/ + server/<cn\|jp\|en>/` 分层覆盖 | 聚焦单一区服降低首期模板维护成本，OCR 选用中文 PPOCRv4，同时保留平滑扩服能力 |
| **窗口分辨率** | 按 **16:9（720p 基准坐标系）** 设计，M0 冒烟时实机核验 | 避免 FGO 非 16:9 蓝边与宽屏偏移，直接复用 MaaFramework 标准缩放 |
| **控制通道（macOS 27.3 关键决策）** | **三通道并存可切换**：`playcover`（纯 MaaTools）、`macos`（纯 ScreenCaptureKit+系统输入）、**`hybrid`（自研 `CustomController`：ScreenCaptureKit 截屏 + MaaTools TCP 触控）** | macOS 27.3 下 PlayTools 进程内截屏可能灰屏/失效；`hybrid` 复刻 MAA `MacSCK` 思路，兼顾截图稳定与后台不抢鼠标，同时保留纯 `PlayCoverController` 以便上游修复后切换 |
| **首期 MVP** | **日常 3T 固定剧本周回全闭环**（选关→吃苹果→助战→3T 技能/换人/宝具→结算→循环） | 最高频刚需；助战分两步走（M1 首位通闭环 → M2/M3 补齐指定从者+满破礼装+刷新） |
| **剧本格式** | 底层统一 **`BattlePlan` IR**（原生可读 YAML），前置可插拔导入器：**YAML + FGA（紧凑串 / `.fga` JSON）+ Chaldea/Laplace 适配接口** | 既可读可扩展，又能直接复用社区 FGA 作业与 Chaldea 模拟器导出 |
| **扩展架构** | **双层扩展**：① 独立任务插件（抽箱、礼物盒、普通/附加技能、每日队列等）；② 战斗生命周期 Hook 事件总线（茶壶、掉落与耗时统计、通知等） | 任何个人新脑洞都能以插件/Hook 形式挂载，零侵入核心战斗引擎 |
| **交互界面** | 前期 **CLI** 高效验证 + 保留标准 **`interface.json`**（兼容 `MaaDebugger` 等官方工具）；后期自研 **轻量本地 Web 控制台**（FastAPI + WebSocket + Web 前端） | 核心引擎与前端彻底解耦，同时将 Web 控制台作为前端 Vibe Coding 练手载体 |
| **Python 工具链** | **`uv` + Python 3.12**（`pyproject.toml` + `uv.lock`） | 隔离干净、依赖锁定快、与多 Agent 自动化测试命令高度契合 |
| **开发协作模式** | **规范驱动（SDD）+ 多 Agent 联合模式**：Antigravity（方案/Spec/接口/前端/CV 诊断/对抗式复核与验收）↔ Codex（按契约写块级后端与单测） | 角色隔离、文件即契约、防上下文污染，兼顾工程质量与多 Agent 学习实践 |

---

## 二、三仓库探测核心提炼（事实依据）

所有参考仓库浅克隆于 `refs/`（只读参考，不修改）：

1. **`MaaFramework`**（`refs/MaaFramework/`）
   - 官方 PyPI `maafw` 原生发布 **`py3-none-macosx_13_0_arm64`** wheel，内置动态库，免本地 C++ 编译。
   - 内置 `PlayCoverController`（`PlayToolsClient.cpp`：TCP `MAA\0/OKAY`、`VERN`/`SIZE`/`SCRN`/`TUCH` 6 字节含 `contact`、`TERM`）、`MacOSController`（`ScreenCaptureKit` + `GlobalEvent`/`PostToPid`/`Gesture`）及 **`CustomController`**（可自定义组合截屏与触控后端！）。
   - Pipeline V2 支持 `[JumpBack]`（替代已废弃的 `interrupt`）、`[Anchor]`、`And`/`Or` 复合识别、`default_pipeline.json`；Python 侧通过 `AgentServer` 注册 `CustomRecognition` / `CustomAction`。
   - Mac 端 PaddleOCR ONNX 的 CoreML EP 已废弃，默认回退 CPU 4 线程（或 WebGPU），满足 FGO 轻量 OCR。
2. **`MaaAssistantArknights`**（`refs/MaaAssistantArknights/`）
   - 本机已安装 **`PlayCover 4.0.0.maa`**；需在游戏设置 `Bypasses` 开启 `PlayChain`、`越狱检测绕过`、`插入内省库`、`MaaTools`。
   - 针对高版本 macOS 截屏失效，MAA 实现了 **`MacSCK` 混合模式**（`MacSCKHelper.mm` 用 `ScreenCaptureKit` + `sourceRect` 裁剪标题栏 + `scalesToFit` 屏蔽 Retina 缩放，触控仍走 `MaaTools` TCP）。
   - 注意 macOS 系统限制：窗口最小化、台前调度切走或移至其他桌面空间会导致截屏中断。
3. **`FGA`**（`refs/FGA/`）
   - **无 OCR 波次检测（`StageTracker`）**：右上角波次区白像素二值化（~0.67）做前后帧对比，免疫字体与 1/1~1/5 关卡差异。
   - **免图库动态从者追踪（`ServantTracker`）**：Turn 1 及换人/替补时动态截取前排头像条、技能图标与详情页指令卡头像/宝具色。
   - **行锚定助战筛选**：以行确认按钮定位 `Y` 区间，裁左 15px 避开好友锁，支持满破星标、310 技能、滚动条触底提前刷新与 10s 刷新 CD。
   - **国服与通用避坑点**：1/2 人减员时技能目标坐标偏移、变身/抉择技能导致头像与宝具色变化、技能确认弹窗自适应、同编队点击卡死、铜苹果位于列表底部、国服技能 OCR 杂字符与礼物盒 X 偏移、小图标 0.5px 滚动掉分、灰显按钮 `TM_CCOEFF_NORMED` 误匹配。

---

## 三、总体技术架构（核壳分离 + 双层扩展）

```mermaid
flowchart TB
    subgraph Frontends["交互外壳（可自由叠加）"]
        CLI["CLI: fgo-maa run / capture / validate"]
        WEB["本地 Web 控制台 (M5): FastAPI + WS + 现代前端"]
        TOOLS["官方调试器: MaaDebugger / MaaPipelineEditor (经 interface.json)"]
    end

    subgraph Core["核心编排与运行时"]
        ENG["FgoRunner Engine + Telemetry Store (SQLite/JSONL)"]
        FW["MaaFramework (Tasker + Pipeline V2 + CV/OCR)"]
        CTRL["Controller Factory: hybrid (SCK+MaaTools) / playcover / macos"]
    end

    subgraph Declarative["声明式资源层 (assets/resource/)"]
        PIPE["pipeline/*.json (页面流转 + [JumpBack] 弹窗拦截)"]
        IMG["base/ + server/cn/ 720p PNG 模板 & PPOCRv4 模型"]
    end

    subgraph PythonBackend["Python 后端 (Codex 主攻块级实现)"]
        AGENT["AgentServer Custom 桥接层 (recognitions / actions)"]
        DOMAIN["domain/ 纯领域层 (零 maa 依赖, 100% pytest 可测)"]
        IMP["importers/: YAML / FGA / Chaldea → BattlePlan IR"]
        EXT["双层扩展: tasks/ 任务插件 + hooks/ 战斗生命周期钩子"]
    end

    CLI & WEB --> ENG
    TOOLS -.-> FW
    ENG --> FW
    FW --> CTRL
    FW --> PIPE & IMG
    FW <-->|IPC| AGENT
    AGENT --> DOMAIN & EXT
    IMP --> DOMAIN
```

### 目录蓝图（开工后按阶段渐进创建）

```text
projects/202612-fgo-maa/
├── AGENTS.md                     # 精简常驻记忆 + 分角色约束（全局 / Coder / Reviewer）
├── specs/                        # 不可变任务契约（Antigravity 起草 → Codex 实现 → Antigravity 验收）
│   └── M0-01-controller-poc.md   # （示例，按里程碑逐个生成）
├── notes/
│   ├── plan.md                   # 本定稿规划
│   ├── decisions.md              # 架构与排坑决策账本（Decision Ledger，防多 Agent 反复）
│   └── reviews/                  # 对抗式 Review 报告记录
├── refs/                         # 只读参考仓库（MaaFramework / FGA / MaaAssistantArknights）
├── pyproject.toml                # uv + Python 3.12 项目配置
├── assets/
│   ├── interface.json            # ProjectInterface V2 清单
│   └── resource/
│       ├── base/                 # 通用 Pipeline V2、跨服模板、default_pipeline.json
│       └── server/cn/            # 国服专属模板、ROI 微调、中文 PPOCRv4 模型
├── src/fgo_maa/
│   ├── controllers/              # 三通道控制器工厂（hybrid / playcover / macos）
│   ├── domain/                   # 纯 Python 领域模型（零 maa 依赖：BattlePlan IR、CardPlanner、BattleState、SupportPolicy）
│   ├── importers/                # 剧本导入器（yaml_loader / fga_importer / chaldea_importer）
│   ├── vision/                   # OpenCV 辅助（二值化切面比对、动态从者头像裁剪匹配）
│   ├── hooks/                    # 生命周期事件总线与内置 Hook（teapot、drop_telemetry、notifier）
│   ├── tasks/                    # 可插拔独立任务（battle / lottery / gift_box / skill_upgrade / daily_queue）
│   ├── agent/                    # AgentServer 入口与 CustomRecognition / CustomAction 桥接
│   ├── engine/                   # 统一执行引擎、事件流、SQLite 统计存储
│   ├── cli.py                    # CLI 入口
│   └── web/                      # M5 本地 Web 控制台（FastAPI + 前端静态资源）
├── scripts/                      # 用户的周回剧本（YAML / .fga / Chaldea）
└── tests/
    ├── unit/                     # domain / importers / hooks 纯单元测试
    ├── vision/                   # 离线 720p 截图夹具 CV 回归测试
    └── fixtures/                 # 实机采集的 720p 截图夹具（不耗 AP 离线开发）
```

---

## 四、规范驱动 + 多 Agent 联合工作流（Antigravity ↔ Codex）

结合本子项目全局协作要求，确立如下 **SDD（Spec-Driven Development）+ 最小可见面工作树派单** SOP：

### 1. 明确角色分工与权限边界
| 角色 | 担当 Agent | 职责范围 | 禁止越界 |
| :--- | :--- | :--- | :--- |
| **主控（架构 / 拆解 / 前端 / 视觉 / 验收）** | **Antigravity（我）** | 1. 端到端负责：想全、做全、做准并核实；主动补齐目标必需项，绕远做法直接换更优解并一句话说明<br>2. 拆解模块、锁死接口契约与验收标准，撰写 `specs/<ID>.md`<br>3. 独立负责：前端 Web UI、Pipeline JSON、CV 视觉诊断、**几十行以内的小改动、修审查发现的问题、以及需与页面来回对接口的功能**<br>4. Codex 交回后亲自通读 `git diff` 并自己跑测试验证，维护 `AGENTS.md` 与 `notes/decisions.md` | 不把接口未定死、需和页面联调、或零碎修补交给 Codex；不未经自测直接合入 |
| **块级后端实现者** | **本机 Codex（`/opt/homebrew/bin/codex` `0.154.0`）** | 1. 仅承接**接口已定死、与页面无关的成块独立模块**（后端、算法、数据处理、性能优化）<br>2. 严格按用户指定的**固定模型档位** + `codex exec --worktree` 在独立工作树中完成实现与对应 `pytest` 单测 | **只看得到任务书和工作树**；禁止修改白名单外文件、禁止擅改接口签名、禁止跑无关全量套件 |
| **方向拍板人** | **用户** | 1. 决定目标与方向<br>2. 指定 Codex 固定档位，必要时协助实机截图与验收 | — |

### 2. 单任务 5 步标准流水线（每块 Codex 任务复用）
1. **Step 1 — 锁契约（Antigravity）**：编写 `specs/<M>-<seq>-<name>.md`，一次性写全：目标与非目标、文件白名单、精确接口签名/数据结构/异常约定、**需要一起改动的同类位置**、边界条件与精确验收测试命令。
2. **Step 2 — 隔离派单（`codex exec --worktree`）**：以用户指定的固定档位（`-m <model> -c model_reasoning_effort=<level>`）在独立 Git worktree 中调起本机 Codex，只传入任务书路径，不传杂乱聊天上下文。
3. **Step 3 — 块级实现（Codex）**：在隔离工作树中完成整块代码与单测后交回。
4. **Step 4 — 亲审与亲测（Antigravity）**：通读全部 `git diff`、亲自跑通验收测试并做对抗式边界核查；**若发现问题或需微调，由 Antigravity 直接动手修好并重测**（不再来回扯皮消耗多轮交接）。
5. **Step 5 — 沉淀账本与合入**：合入主分支，更新 `notes/decisions.md` 与 `AGENTS.md`，向用户汇报关键结论与验证结果。

> **为什么跳过 `codex mcp-server`**：实测 `codex-cli 0.154.0`（上游自 `0.149+`）已移除官方 `codex mcp-server` 子命令；且在本项目规则下，Codex 只负责单次整块独立模块、审查修复由主控完成，不需要多轮 MCP 续聊，原生 `codex exec --worktree` 更稳、更干净。

### 3. 防坑铁律（来自 2025–2026 多 Agent 工程经验）
- **文件即契约，拒绝长聊天传话**：所有交接只认 `specs/*.md`、`AGENTS.md` 和 `tests/`，绝不靠口头转述。
- **分层 `AGENTS.md` 防膨胀**：`AGENTS.md` 始终控制在 100 行以内，并显式区分 `Coder` 只跑改动模块单测，避免多 Agent 重复跑全量耗时套件。
- **决策账本（`notes/decisions.md`）**：每次重要妥协、实测阈值或被否决的方案都记一笔，防止 Codex 或新会话反复“重新发明/回滚”已定方案。
- **90% 离线 TDD**：纯逻辑跑 `pytest`，视觉算法喂 `tests/fixtures/` 720p 截图，只有最终联调才消耗 FGO 体力。

---

## 五、分阶段路线图（含多 Agent 分工标注）

### Milestone 0：环境初始化与 macOS 27.3 三通道冒烟（1~2 天）
- 安装 `uv`（`brew install uv`）并初始化 Python 3.12 + `maafw` 项目骨架（`pyproject.toml` + `git init`）。
- **核心验证**：在你的 `macOS 27.3` + `PlayCover 4.0.0.maa` 上依次实测：
  1. `PlayCoverController`（验证 `SCRN` 是否灰屏、`TUCH` 6 字节协议是否兼容）
  2. `MacOSController`（`ScreenCaptureKit` + `PostToPid`/`Gesture`）
  3. **`HybridController`（`CustomController`：ScreenCaptureKit 截屏 + MaaTools TCP 触控）**
- 确认 FGO 当前 PlayCover 分辨率并统一至 16:9，输出 M0 冒烟报告并锁定默认控制器。
- *分工*：Antigravity 主导实机联调与控制器骨架，记录实测协议与权限配置至 `notes/decisions.md`。

### Milestone 1：截图采集工具与“战斗外闭环”（3~5 天）
- 实现 `fgo-maa capture <scene>`，采集第一批国服 720p 离线测试夹具（选关、苹果弹窗、助战、编队、战斗、结算、好友申请、重复出击）。
- 用 Pipeline V2（含 `[JumpBack]` 弹窗拦截）打通“选关 → 吃苹果 → 选首位助战 → 编队 → 临时平 A → 结算 → 继续出击”。
- *分工*：Antigravity 负责 Pipeline JSON 与模板标注调优；Codex 可接手 CLI 命令与配置加载模块（`Spec M1-01`）。

### Milestone 2：3T 固定周回战斗引擎 MVP（1~2 周）
- **Codex 块级任务包**：
  - `Spec M2-01`：`domain/plan.py`（`BattlePlan` IR）+ `importers/yaml_loader.py` + `importers/fga_importer.py`（支持 FGA 紧凑串与 `.fga` JSON）+ 完备单测。
  - `Spec M2-02`：`domain/card_planner.py` + `domain/battle_state.py`（基础色卡/克制/眩晕排序与宝具编排）+ 单测。
  - `Spec M2-03`：`vision/stage_diff.py`（白像素二值化切面检测）+ 离线截图夹具测试。
- **Antigravity 任务**：撰写 Spec、实现 `agent/` 桥接与战斗 Pipeline、对 Codex 产出做两阶段 Review，并实机验收 5 把连续 3T 周回。

### Milestone 3：进阶战斗 + 智能助战筛选（1~2 周）
- **Codex 块级任务包**：
  - `Spec M3-01`：动态从者追踪算法（`vision/servant_tracker.py` + `domain/` 减员 1/2 人偏移与变身/抉择技能状态机）。
  - `Spec M3-02`：进阶出卡策略（从者优先、色链/Mighty/EX 链、尾红重排、洗牌判定、Spam/Danger）。
  - `Spec M3-03`：助战策略引擎（`domain/support_policy.py` + `vision/support_scanner.py`：行锚定、裁左 15px 避锁、指定从者 + 满破礼装判定 + 触底提前刷新 + 10s CD 节流）。
- **Antigravity 任务**：采集助战/选卡/详情页离线夹具、写 Spec 与 Review、实机联调与阈值校准。

### Milestone 4：开放扩展生态与效率工具（按需模块化迭代）
- **基础设施（Codex 块级任务）**：
  - `Spec M4-01`：`hooks/` 生命周期事件总线 + `engine/telemetry.py`（SQLite 掉落与耗时统计存储）。
  - `Spec M4-02`：`importers/chaldea_importer.py`（基于真实 Chaldea/Laplace 导出样本实现转换器）。
- **按需插拔插件**：
  - `hooks/teapot.py`（**星见茶壶自动勾选**）
  - `tasks/lottery/`（无限池抽箱 + 联动礼物盒）
  - `tasks/gift_box/`（中文 PPOCRv4 筛选狗粮堆叠数）
  - `tasks/skill_upgrade/`（普通技能 + **附加技能**升级）
  - `tasks/daily_queue/`（多关卡队列 / 每日清体编排）

### Milestone 5：本地 Web 控制台（Vibe Coding 前后端联调练手）
- **Codex 块级任务**：`src/fgo_maa/web/api.py`（FastAPI REST + WebSocket 实时事件/日志推送 + 剧本 CRUD + 掉落统计查询接口）。
- **Antigravity 主导**：前端 Web UI（剧本可视化编辑/导入 FGA & Chaldea、任务启停与茶壶/苹果开关、实时日志与识别标注图查看、掉落与耗时统计看板）。
