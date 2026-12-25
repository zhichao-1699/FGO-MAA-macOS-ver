# fgo-maa 架构与排坑决策账本（Decision Ledger）

> 记录已拍板的架构选择、实机踩坑与用户纠偏的业务规则，防止跨会话重复犯错或翻案。

| 日期 | 编号 | 决策主题 | 最终结论 | 原因 / 事实依据 |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-17 | D-001 | 区服与资源分层 | 国服（CN）为主，保留 `base/ + server/<cn\|jp\|en>/` 叠加 | 降低首期模板维护成本，后续扩服零侵入 |
| 2026-12-17 | D-002 | 画面分辨率基准 | 统一 PlayCover 16:9（`1280×720` 逻辑基准） | 规避非 16:9 蓝边与超宽屏布局偏移 |
| 2026-12-17 | D-003 | macOS 27.3 控制层策略 | 保留 `hybrid`/`playcover`/`macos` 三通道，默认锁定 **`hybrid`** | 见 D-008：ScreenCaptureKit 裁 28pt 标题栏 + MaaTools TCP 后台触控兼顾稳帧与不抢鼠标 |
| 2026-12-17 | D-004 | 剧本格式与外部兼容 | 统一内部 `BattlePlan` IR（YAML）+ 可插拔 `importers/`（YAML/FGA/Chaldea） | 既可读易扩展，又兼容社区 FGA 与 Chaldea/Laplace 作业 |
| 2026-12-17 | D-005 | Codex 固定档位与隔离派单 | 固定 `-m gpt-6-astra -c model_reasoning_effort=medium`；手动 `git worktree add` + `codex exec --ephemeral --approve-for-me` 并透传 `PYTHONPATH=src` | `codex 0.154.0` 无 `mcp-server`，`--worktree` 与 `--ephemeral` 互斥、`--sandbox` 与 `--approve-for-me` 互斥；手动 worktree 兼得隔离与零污染 Codex App 历史（详见原 D-009） |
| 2026-12-17 | D-006 | 前后端与双层扩展 | 核壳分离（CLI + 本地 Web 控制台）；独立功能放 `tasks/`，横切逻辑放 `hooks/` | 防止茶壶/统计/异常守卫等需求侵入核心战斗循环 |
| 2026-12-17 | D-007 | PlayCover `-54` 权限排坑 | 重签本体后同步 `Info.plist` 至 `~/Applications/PlayCover/命运-冠位指定.app/Info.plist` | 外壳 `_CodeSignature` 软链到本体但 `Info.plist` 为旧副本，哈希失步触发 LaunchServices `-54` |
| 2026-12-17 | D-008 | M0 实机定案 `hybrid` 通道 | ScreenCaptureKit 裁 28pt 标题栏得纯 `1280×720` + MaaTools v4 6 字节 `TUCH`；主线程须先调 `CGMainDisplayID()` | macOS 27.3 下 `PlayCoverController` 截屏出灰帧（`std=2.8`），纯 `MacOSController` 含标题栏变形为 `1232×720`；未初始化 CGS 会报 `CGS_REQUIRE_INIT` |
| 2026-12-17 | D-009 | *(已合并至 D-005)* | 手动 worktree 派单范式归并至 D-005 | 避免重复记录 |
| 2026-12-17 | D-010 | 指令卡颜色与克制混合识别 | 红/蓝/绿卡色走 `y=510..610` HSV 色环分类；克制/被克走角落模板（`battle/weak.png`） | 实测色环区分度 14~44× 且跨服免模板；立绘边角颜色会干扰颜色判定，故克制必须模板匹配 |
| 2026-12-17 | D-011 | 助战满破星标与 10 级技能走 BGRA 透明掩码 | `limit_broken.png` 与 `skill_ten.png` 存 BGRA PNG，按 Alpha 掩码调用 `TM_CCOEFF_NORMED` | 普通 RGB 模板受不同礼装/技能底色影响跌至 `0.51`；透明掩码跨礼装达 `0.9765`（负样本 `0.2555`） |
| 2026-12-17 | D-012 | 动态从者追踪策略 | 常规 3T 零弹窗；进阶选卡用 `servant_exist.png` 检减员、`+助战` 徽章直认助战卡、详情页 INFO 按需采自队小图并跨局缓存 | 战斗大立绘直接缩放匹配仅 3/5 命中；详情页 1:1 小图 + 缓存兼顾速度与精度 |
| 2026-12-17 | D-013 | 茶壶/风暴罐双态联合识别与配额保护 | 先定位 `teapot_icon.png`/`storm_pod_icon.png`，再判右侧 `toggle_on.png`/`teapot_off.png`；编队轮播未到目标则短等，连续出击弹窗同步控双开关，配额归零自动关回 | 彻底根治 `BUG-03`（连续出击跳编队页）与 `BUG-08`（轮播风暴罐误判为茶壶已开）（合并原 D-017） |
| 2026-12-17 | D-014 | 线程安全 SQLite 与异常隔离事件总线 | `TelemetryStore` 启用 `check_same_thread=False` + `RLock` + WAL；`HookBus.emit` 捕获单 Hook 异常 | MaaFramework `CustomAction` 在 C++ 线程回调 Python，不放开线程限制会抛 `ProgrammingError` |
| 2026-12-17 | D-015 | 吸收 BBchannel 实战能力入分层 IR | 发牌条件技能、逐槽暴击选卡、补刀、令咒回血、苹果顺延/圣晶石锁、满绊/掉落停机等均以零 `maa` 依赖的纯 IR/Hook 落地 | 避免硬编码脚本耦合，支撑 Web 控制台可视化编排 |
| 2026-12-17 | D-016 | macOS 原生 Apple Vision 离线中英 OCR | `vision/ocr.py` 懒编译系统 `Vision.framework`（`zh-Hans` + `en-US`）缓存至 `/tmp/`，单帧 ~0.3s | 零重型深度学习依赖，支持中英混排；注意沙盒拦截 IOSurface，实测需 `BypassSandbox: true` |
| 2026-12-17 | D-017 | *(已合并至 D-013)* | 编队轮播与连续出击双道具联合识别归并至 D-013 | 避免重复记录 |
| 2026-12-18 | D-018 | 三层存储隔离架构 | 严格拆分框架代码 / 离线可分享总库 `database/master/` / 个人库 `user_data/`，均支持环境变量覆盖 | 方便将框架与离线总库打包分享给他人免联网更新，同时他人可独立维护自己的仓库、预设与自定义模板 |
| 2026-12-18 | D-019 | 编队预设与运行统筹严格解耦 + 暗色单主题 + 状态持久化 | 预设只保存阵容/助战/战斗剧本（`to_formation_dict()`）；局数/苹果/茶壶/停机独立存 `run_settings.json`；移除日间模式；`utils/persist.ts` 持久化页签与配队参数 | 避免预设夹带临时局数误烧苹果；暗色单主题消除对比度维护负担；切换页签/重启 Web 不丢现场 |
| 2026-12-19 | D-020 | 智能助战内嵌编队页 + 冠位 4+4 双槽严匹配 | 移除独立助战页改为内嵌实时同步的 `SupportPanel`；永久移除 `fallback=first` 与 `friends_only`；冠位助战通常/奖励各 4 备选位直接放在编队槽内，须**双槽均命中各自备选**后按序择优 | 智能助战必然随编队共调；冠位双槽只命中一槽就误选会破坏刷本收益；盲选首位风险过高 |
| 2026-12-19 | D-021 | 多形态从者三分类与 U-奥尔加玛丽特例 | 离线总库自动归类 `same_kit_multi_name` / `distinct_kit_by_np` / `distinct_kit_by_name`（U-奥尔加玛丽不同灵基技能不同但宝具同名，仅能按从者名区分）；UI 提供自动联动与纯手动勾选切换 | 防止同宝具异模组从者被误合并，同时避免用户手填逗号表达式记错冲突 |
| 2026-12-19 | D-022 | 助战礼装图像识别双路径 | 内置 23 张常用 720p 模板 + 离线 2546 礼装索引支持输入礼装名自动从 Atlas CN 下载并裁切 720p 模板，同时保留截屏/上传手动框选建模板 | FGO 助战栏礼装不显示文字，必须走图像匹配；双路径兼顾开箱即用与冷门活动礼装扩展 |
| 2026-12-20 | D-023 | 急停毫秒级中断与战斗期配置锁定 | `FgoRunner` 持线程安全 `stop_event` + `request_stop()` 替换所有长 `time.sleep`（校验 `getattr(tasker, "stopping", False) is True` 防 `MagicMock` 假真）；启动后自动弹出 `RunControlModal` 并遮罩锁定主界面配置 | 修复原急停需等 10~20 秒才生效的问题，并防止自动战斗期间误改右侧编队与策略 |
| 2026-12-20 | D-024 | 选卡防卡顿节拍与漏卡兜底 | 透传仿真点击抖动，选卡独立设置 `card_click_delay_sec=0.45s`，并对全场景选卡加入漏卡重试兜底 | 防止画面卡顿几帧导致连续选 3 张卡漏掉 1 张卡死或错链 |
| 2026-12-23 | D-025 | FGO 羁绊两步乘区与冠位业务铁律（用户纠偏定案） | ① 严格两步向下取整公式；② 冠位**奖励礼装位 = 0 Cost**（仅通常位计 Cost）；③ **冠位柱子战玛修固定 5★ 圣骑士（16 Cost）**；④ Extra 分 **Extra I（盾/裁/仇/月）** 与 **Extra II（丑/降/伪/兽）**；⑤ 剔除 12C 2.5% 礼装；⑥ 全队礼装按 `atk_max` 从左到右规范排序；⑦ 支持助战礼装自动选优与满绊预览解锁 | 对照社区权威计算器逐项核验并按用户纠偏修正：此前曾误算冠位双 5★ 计双倍 Cost、误让柱子战玛修 0 Cost 及未锁全队礼装排序导致对比不直观 |
| 2026-12-25 | D-026 | 仓库双源导入（Chaldea v4 + FGO 抓包直读）与 `domain/` 纯度守卫 | 新增 `POST /api/roster/import-capture` 直读 FGO `toplogin` 响应（纯 `re` 百分号解码，不引入 `urllib`），导入 `bond_points`/`bond_limit` 与 451 名从者 `bond_growth`，兼容 21 张英灵极点与 10 张英灵肖像 ID；仓库列表保持简洁，升级详情放二级弹窗 `BondDetailModal` | 解决 Chaldea 导出缺少当前羁绊经验值与下一级差值的问题；纯正则解码同时满足 `test_domain_purity` 约束 |
| 2026-12-25 | D-027 | 羁绊配队等价平替统合 | Top-K 合并「同总羁绊 + 同礼装」以及「同从者集合（保留最优灵基）」的重复解，并在结果卡底部标注槽位等价从者（允许外池从者跨槽出现）、等价助战双礼装对（ID/名双去重）与等价自队礼装替换 | 防止等价从者排列组合占满 Top-5，并帮助用户快速在好友列表匹配多种可行助战组合 |
