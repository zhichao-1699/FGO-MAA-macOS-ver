# fgo-maa 架构与排坑决策账本（Decision Ledger）

> 记录已拍板的架构选择、实机探测事实与被否决的方案，防止跨会话与多 Agent 反复翻案。

| 日期 | 编号 | 决策主题 | 最终结论 | 原因 / 事实依据 |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-17 | D-001 | 主力区服与资源分层 | 国服（CN）为主，保留 `base/ + server/<cn\|jp\|en>/` 叠加 | 降低首期模板维护成本，OCR 选用中文 PPOCRv4，后续扩服零侵入 |
| 2026-12-17 | D-002 | 画面分辨率基准 | 约定 PlayCover 16:9（720p 逻辑基准），M0 实机校验 | 规避 FGO 非 16:9 蓝边与超宽屏布局偏移 |
| 2026-12-17 | D-003 | macOS 27.3 控制层策略 | 同时保留 `hybrid` / `playcover` / `macos` 三通道 | macOS 27.3 下 PlayTools 进程内截屏可能失效；`hybrid` 用 ScreenCaptureKit 截屏（按 MaaTools `RECT` 精确裁掉窗口标题栏）+ MaaTools TCP 触控，兼顾稳帧与后台不抢鼠标 |
| 2026-12-17 | D-004 | 剧本格式与外部兼容 | 统一内部 `BattlePlan` IR（YAML）+ 可插拔 `importers/`（YAML / FGA / Chaldea） | 既可读易扩展，又兼容社区 FGA 作业与 Chaldea/Laplace 导出 |
| 2026-12-17 | D-005 | Codex 集成方式与固定档位 | 采用 `codex exec --worktree --ephemeral`，固定 `-m gpt-6-astra -c model_reasoning_effort=medium` | `codex-cli 0.154.0` 已移除上游 `codex mcp-server`；`--ephemeral` 防止污染 Codex App 历史；实测 `gpt-6-astra` 为 Plus 账号可用 slug |
| 2026-12-17 | D-006 | 前后端与扩展机制 | 前期 CLI + 保留 `interface.json`，后期本地 Web 控制台；双层扩展（`tasks/` + `hooks/`） | 核壳分离，方便拓展星见茶壶、掉落统计等个人功能并练手前端 Vibe Coding |
| 2026-12-17 | D-007 | PlayCover 启动外壳 `没有权限打开“(null)”` 排坑 | 修改 PlayCover 设置重签本体后，同步 `Info.plist` 至 `~/Applications/PlayCover/命运-冠位指定.app/Info.plist` | 外壳 `_CodeSignature` 软链到本体，但 `Info.plist` 是旧副本，哈希失步触发 LaunchServices `-54` 拦截；同步 `Info.plist` 即可恢复外壳，且直接启动容器内 `com.bilibili.fatego.app` 始终可用 |
| 2026-12-17 | D-008 | M0 实机定案：默认锁定 `hybrid` 通道 | 默认使用 `HybridPlayCoverController`（ScreenCaptureKit 裁 28pt 标题栏 + MaaTools v4 6 字节 `TUCH`） | macOS 27.3 实测：`SCRN`/`BGR`/`PlayCoverController` 均出深灰废帧（`std=2.8`）；纯 `MacOSController` 含标题栏变形为 `1232×720`；仅 `hybrid` 输出纯 `1280×720 (16:9)` 且后台点按精确命中；CLI 需在主线程先调 `CGMainDisplayID()` 防 `CGS_REQUIRE_INIT` 崩溃 |
| 2026-12-17 | D-009 | Codex 隔离派单实战范式 | 主控手动 `git worktree add` 建隔离分支，再调 `codex exec --ephemeral --approve-for-me` 并透传 `PYTHONPATH=src` 指向主库 `.venv` | `codex 0.154.0` 中 `--worktree` 与 `--ephemeral` 互斥且 `--sandbox` 与 `--approve-for-me` 互斥；手动 worktree 兼得分支隔离、零污染 Codex App 会话与测试时加载工作树代码 |
| 2026-12-17 | D-010 | 指令卡颜色与克制混合识别策略 | 红/蓝/绿卡色走 `y=510..610` HSV 饱和色环分类；克制/被克走角落 `TemplateMatch`（`battle/weak.png`） | 实机 `battle_cards_01.png` 实测色环区分度达 14~44× 且跨服免模板；角落立绘可能带蓝/红色帽子干扰，故克制徽章必须模板匹配 |
