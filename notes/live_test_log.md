# M2–M4.5 实机验证记录与待修订池

> 创建日期：2026-12-17  
> 原则：按 Stage 0 → Stage 5 逐步验证；非阻塞问题与新增需求统一沉淀于本文件，待系统测试完成后统一修订。

---

## 一、待补充需求与调整池（Backlog）

| ID | 来源阶段 | 描述 | 优先级 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| REQ-01 | Stage 0 | 支持直接导入/解析 Chaldea Laplace 分享链接（`https://link.chaldea.center/laplace/share?data=...`，`G` 前缀 + URL-safe Base64 + Gzip JSON），并适配其真实 `actions` 结构（`type: "skill"/"attack"`, 0-indexed `svt`/`skill`/`playerTarget`, `attacks[].isTD`）；同时借助 `GameDataCatalog` 判断技能是否需选人（因为 Laplace 对群体/自身技能也会写入默认 `playerTarget`）。 | 高 | 已修订（待回归） |
| REQ-02 | Stage 0 | 可选自动启动 FGO（PlayCover）并自动点击过场/更新确认弹窗（如加载资源包提示），直到进入游戏主界面。 | 中 | 已修订（待回归） |
| REQ-03 | Stage 0 | 战斗中若检测到「技能使用确认」弹窗，可自动进入设置将其关闭（替代纯依赖 `--skill-confirm`）。 | 中 | 已修订（待回归） |
| REQ-04 | Stage 2 / 4 | 助战从者筛选升级：支持「按从者名 OCR + 可选指定具体灵基头像」双维度筛选——不指定灵基时优先按从者名 OCR 或该从者全部灵基模板集合匹配；指定灵基时区分同名不同灵基（靠头像区分）与异名灵基（可兼作名称附加条件，如部分灵基/职阶名不同）。 | 高 | 已修订（待回归） |
| REQ-05 | Stage 4 | 助战视觉识别补齐：接通 5 个附加（被动）技能等级识别、从者等级 OCR 识别（领域策略 `min_servant_level`/`min_append_levels` 已在 M4.5 就绪，缺视觉提取），并新增「职阶星盘/天赋树分值（图中 `分值 +62`）」筛选条件与视觉 OCR 提取。 | 高 | 已修订（待回归） |
| REQ-06 | Stage 4 | 助战礼装满破策略从二态（`mlb_only: bool`）升级为三态（任意 / 仅满破 / 仅未满破），并与 `BUG-02` 一起加固礼装右下角菱形宝石满破标记的抗闪烁识别。 | 中 | 已修订（待回归） |
| REQ-07 | Stage 4 | 羁绊守卫新增「满 9 绊停机」选项（除满绊 MAX 外）：结合羁绊宝石第 9 颗填充态视觉判断 + `NEXT` 升级所需羁绊值 OCR 校验（利用 8→9 临近升级数值小、刚满 9 进 9→10 数值陡增的特征防误判）。 | 中 | 已修订（待回归） |
| REQ-08 | Stage 3 | 运行结束停在「连续出击」弹窗时，可选自动点击「关闭」退回关卡选择界面；且在关卡选择界面再次启动任务时，自动识别并点击顶部标注「上次执行」的第一行关卡进入助战选择页。 | 高 | 已修订（待回归） |
| REQ-09 | Stage 3 | 除星见茶壶（`牵绊获得量2倍化`）外，同步支持风暴罐 / 星光之砂（`获得星光之砂`）在编队页与「连续出击」弹窗的自动开启/关闭与配额控制。 | 高 | 已修订（待回归） |

---

## 二、实机验证发现的问题（Issues）

| ID | 阶段 | 现象 / 证据 | 是否阻塞 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| BUG-01 | Stage 1 | 首次通关关卡（如未首通的每日种火初级）在 `Result_DropsNext` 点击「下一步」后不会弹出「连续出击」对话框，而是直接退回选关列表，导致 `Result_DropsNext` 超时退出（`ok=False, completed_runs=0`）。后续需在 `Result_DropsNext` 的 `next` 中补齐选关菜单/首通结算识别以正确计入 `completed_runs` 并干净收尾。 | 否（已通关本会正常弹连续出击） | 已修订（待回归） |
| BUG-02 | Stage 2 | `support_arcueid_01.png` 中 Row 0 礼装虽为满破，但 `limit_broken.png` 匹配分仅 `0.3196`（Row 1 为 `0.9399`），疑似礼装星标亮白闪烁帧或浅色背景导致模板得分骤降。后续需结合多帧/星标亮金颜色特征加固满破判定。 | 否 | 已修订（待回归） |
| BUG-03 | Stage 2/3 | 实机截图（`tests/fixtures/repeat_quest/repeat_quest_teapot_01.png`）发现「连续出击」弹窗上自带「牵绊获得量2倍化（星见茶壶）」开关，且点连续出击后会跳过编队页直接进战斗。目前 `TeapotHook` 仅在编队页（`Party_StartQuest`）切换茶壶，后续需同步支持在「连续出击」弹窗上按配额开关茶壶。 | 否 | 已修订（待回归） |
| BUG-04 | Stage 2 | 若从「连续出击」弹窗直接启动任务，`Result_RepeatQuest` 在 `turns_played == 0` 时就会递增 `completed_runs`，导致 `--max-runs 1` 直接停机。后续应仅在经历过战斗（或 `turns_played > 0`）后才计入已完成局数。 | 否 | 已修订（待回归） |
| BUG-05 | Stage 3 | `TelemetryStore` 导出的单局记录中 `turns=3`、`duration_sec=145.9s` 准确，但 `waves` 字段未从 `BattleState` 回填，当前恒为 `0`。 | 否 | 已修订（待回归） |
| BUG-06 | Stage 4 | `fgo_maa.hooks` 与 `fgo_maa.engine` 存在导入顺序敏感的循环依赖（若外部代码先导入 `fgo_maa.hooks.guards` 而不是先导入 `fgo_maa.engine` 会触发 `ImportError`；CLI 路径因先导入 `engine` 不受影响）。后续需将 `DropItemRecord` 或 `hooks/__init__.py` 拆清解耦。 | 否 | 已修订（待回归） |
| BUG-07 | Stage 4 | `StuckWatchdog` 当前仅挂载在战斗内 `_wait_for_battle_idle()` 等待技能动画的环节，尚未覆盖外循环（助战/编队/结算/断网等 Pipeline 节点级卡死）。后续需在 `FgoRunner` 外层同步接入全流程卡死看门狗。 | 否 | 已修订（待回归） |
| BUG-08 | Stage 3 | 编队确认页底部 `(750..920, 640..715)` 道具槽会在「风暴罐（星光之砂）」与「星见茶壶」之间**轮播显示**。当前 `TeapotHook` 仅检查开关区域是否为蓝色「关」，导致当槽位正轮播到「风暴罐（开）」时被误判为茶壶已开，既未开启茶壶又在遥测中误记 `teapots=1`（实际持有量仍为 33）。后续需联合 `BUG-03` & `REQ-09`：同时识别左侧道具图标（茶壶 vs 风暴罐）与右侧开/关态，未轮播到目标道具时等待切换，并在连续出击弹窗同步控制两个独立开关。 | 否 | 已修订（待回归） |
| NOTE-01 | Stage 1 | 顺带确认 `battle/resist.png`（「抵抗」）与 `battle/stun.png`（「无法行动」）在国服 720p 下的真实位置与样式（详见 `debug/maa_logs/vision/`），后续可补采无损 PNG 模板。 | 否 | 已记录 |

---

## 三、分阶段验证进度

- [x] **Stage 0**：离线自检 & PlayCover 连接探针 & Chaldea 链接解码验证（全部通过）
- [x] **Stage 1**：M2 核心战斗链路单把实测（**通过**：`ok=True | completed_runs=1 | turns=3 | reason=Reached max_runs (1/1)`，摩根+公主+奥伯龙 3T 及连续出击停机完整闭环）
- [x] **Stage 2**：M3 智能助战 + 高级选卡 & 动态从者追踪（**全部通过**：职阶切换 `extra` + 助战自动下滑翻页查找 + 多灵基 `arcueid_s2`/`arcueid_s3` + 好友/满破/3技能10筛选 + 首次进战自动打开从者详情缓存头像 + `brave_chain` / `use_chain_priority` 全通）
- [x] **Stage 3**：M4 钩子、茶壶与 SQLite 遥测（**SQLite 遥测 & JSONL 导出通过**；星见茶壶实测挖出关键视觉/交互细节 `BUG-03` & `BUG-08`：编队页与风暴罐轮播 + 连续出击弹窗独立双开关）
- [x] **Stage 4**：M4.5 增强能力专项（**4A 满绊停机+忽略槽位通过**；**4B 掉落停机通过**；**4C 默认停机/圣晶石安全锁/真吃 1 铜苹果全链路通过**；**4D 条件技能回退链 + 波次补刀通过**；**4E 拟人抖动通过**；**4F 看门狗排查完成并记 `BUG-07`**）
- [x] **Stage 5**：全流程实机回归验证完成（累计实机运行 9 场、完成 11 次运行记录，补齐 `bronze_apple.png` & `cobalt_apple.png` 模板，待统一修订 `BUG-01~08` & `REQ-01~09`）
