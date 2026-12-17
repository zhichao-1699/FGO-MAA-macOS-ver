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
| 2026-12-17 | D-011 | 助战满破星标与 10 级技能走 BGRA 透明掩码匹配 | `assets/resource/server/cn/image/support/limit_broken.png` 与 `skill_ten.png` 存为带 Alpha 通道的 BGRA PNG，`support_scanner.py` 自动提取 alpha 掩码调 `TM_CCOEFF_NORMED(..., mask=mask)` | 实机 `support_01.png` 实测：不同礼装/技能底色会导致普通 RGB 模板匹配跌至 `0.51`；改用前景 Alpha 掩码后满破星标跨不同礼装得分升至 `0.9765`（负样本 `0.2555`），6 个 10 级技能全部 `0.82~1.00` |
| 2026-12-17 | D-012 | 动态从者追踪采用“在场标 + 助战徽章直认 + 按需详情页采样” | 常规固定 3T（未开从者优先/色链/EX 链/NP 洗牌）零弹窗开销；开启进阶选卡时在场用 `battle/servant_exist.png`（`宝具`，0.97~1.00）检测减员、助战卡由 `+助战` 徽章直认（1.00 vs 0.11~0.22），自队头像按需从详情页 INFO 采集并跨局缓存 | 实测直接用战斗 idle 大立绘缩放匹配指令卡仅 3/5 命中（受战场红底与卡片字遮挡）；详情页 1:1 同源小图 + 跨局缓存 + 助战徽章直认兼顾精度与速度 |
| 2026-12-17 | D-013 | 星见茶壶开关采用“蓝圈关态模板 + HSV 双重检测 + 配额归零自动关闭” | 编队页 `Party_StartQuest` 前由 `TeapotHook` 在 `(848, 644, 72, 68)` 检测 `outer/teapot_off.png`（实测 `1.000` vs `0.325`，无模板回退 HSV 蓝环占比），开启时仅在「关」态点 `(883, 678)`，配额耗尽时若游戏记住「开」态则自动点回「关」 | 实机 `party_01.png` 确认国服茶壶自动使用为带记忆状态的开关按钮，直接盲点会误关或多烧茶壶；检测态 + 配额保护彻底避免误操作 |
| 2026-12-17 | D-014 | SQLite Telemetry 强制线程安全 + 异常隔离事件总线 | `TelemetryStore` 启用 `check_same_thread=False` + `threading.RLock()` + WAL 模式；`HookBus.emit` 默认捕获单个 Hook 异常不阻断主战斗循环 | MaaFramework `CustomAction` 在 C++ 工作线程回调 Python，若不放开 `check_same_thread` 会在实机落盘时触发 `sqlite3.ProgrammingError`；`HookBus` 容错保证任意扩展插件故障不影响核心刷本 |
| 2026-12-17 | D-015 | M4.5 吸收 BBchannel 核心实战能力并保留分层 IR | 将发牌条件技能、逐槽多档暴击选卡、补刀策略、令咒回血、冠位/宝具/8 技能助战、苹果顺延与圣晶石安全锁、满羁绊/掉落达标停机、防卡死留证及从者别名检索底座全部以零 `maa` 依赖的纯 IR/Hook 形式并入 | 既补齐高难/90++ 暴击队与长线刷本护肝短板，又避免 BBchannel 式的硬编码数字脚本耦合，为后续 M5 Web 控制台直显中文技能名与可视化策略编排奠定基础 |
| 2026-12-17 | D-016 | 采用 macOS 原生 Apple Vision 作为离线中英 OCR 后端 | 在 `src/fgo_maa/vision/ocr.py` 定义 controller-independent `OcrEngine` 协议，macOS 默认懒编译调用系统 `Vision.framework`（`VNRecognizeTextRequest`，`zh-Hans` + `en-US`），单次全图 OCR 覆盖助战从者名/等级/宝具/星盘分值、满 9 绊 `NEXT` 校验、启动更新弹窗与战斗设置文字定位 | 零额外 Python/深度学习依赖包，支持中英文混合且实测对国服助战 100% 命中，非 macOS 或测试环境可无缝注入 mock 与优雅降级，严格维持 `vision/` 零 `maa` 依赖 |
| 2026-12-17 | D-017 | 编队页轮播槽与连续出击弹窗双道具（茶壶/风暴罐）图标+状态联合识别 | 放弃仅靠按钮是否为蓝色的单一判断，改为先在对应区域定位 `teapot_icon.png` / `storm_pod_icon.png`，再匹配右侧 `toggle_on.png` / `teapot_off.png`；编队页未轮播到目标道具时短等切换，连续出击弹窗则同时精准控制左右两个独立开关 | 彻底根治实机验证暴露的 `BUG-03`（连续出击跳过编队页）与 `BUG-08`（编队页轮播风暴罐被误判成茶壶已开） |
