# 会话交接记录（2026-12-18）

> 供新会话主控 Agent 无缝接续，无需重扫历史对话。开工前请先读本项目 `AGENTS.md` 与本文件。

## 1. 当前基线快照
- **Git 状态**：`main` 分支干净，无残留 `git worktree`（已完成 M0 ~ M4.6 全链路开发、实机回归与提交；未 `git push`，按需由用户指示推送）。
- **全量验证状态**：`.venv/bin/pytest` **722 passed (0 failed, 0 skipped)**，`.venv/bin/ruff check src tests` **All checks passed!**；前端 `web/` `tsc -b && vite build` 零错通过；架构边界干净（`domain/` 零 `maa/cv2/numpy`，`vision/` 零 `maa`）。
- **已完成里程碑总览**：
  - **M0 ~ M1**：`uv` + Python 3.12 + `maafw==6.0.0` 就绪；PlayCover `4.0.0.maa` + macOS 27.3 锁定默认 **`hybrid`** 通道（ScreenCaptureKit 裁 28pt 标题栏输出 `1280×720` + MaaTools v4 6 字节 `TUCH` 后台触控）；国服 720p 基础外循环与 `capture`/`crop`/`run` CLI 通关。
  - **M2 ~ M3**：`BattlePlan` IR + YAML/FGA 导入器 + 选卡引擎（从者优先/色链/Mighty/EX/洗牌/动态从者追踪减员偏移）+ 无 OCR 切面检测 + 智能助战状态机与 720p 行扫描器。
  - **M4 ~ M4.5**：`HookBus` 生命周期事件总线 + SQLite WAL 遥测/JSONL 导出 + 4 套任务规划器（抽箱/礼物盒/技能升级/每日队列）+ 发牌条件技能/逐槽多档暴击选卡/波次补刀/令咒回血 + 可控吃苹果顺延（含圣晶石硬锁）+ 满羁绊/掉落停机/防卡死看门狗 + BBchannel 从者/御主别名元数据（`GameDataCatalog`）。
  - **M4.6（实机问题全修 + 实战需求增强，已通过 3 轮实机回归）**：
    - `BUG-01~08` 全部修复并实机验证（首通退回、满破星标抗闪烁、连续出击茶壶/风暴罐双开关、多计局数修复、Telemetry `waves=3` 回填、`hooks/engine` 延迟导入解耦、全外循环 Watchdog、编队底部道具轮播防误判）。
    - `REQ-01~10` 全部落地，除 `REQ-02`（冷启动自动进主界面，已过单测）外全部实机跑通：
      - **Chaldea Laplace 分享链接直导**（`--chaldea-url`，联动 `GameDataCatalog` 自动剔除非单体技能多余目标）；
      - **Apple Vision 离线 OCR 智能助战**：纯 OCR 提取从者名、等级（含 `120/120` 容错与合并框剥离）、宝具等级、星盘分值（`+62`）、5 附加技能与三态满破；290px 安全滑距不漏行；关闭强制好友限制（好友软优先）；**已彻底移除 `fallback=first`**（`SupportFallbackMode` 仅保留 `manual` / `abort`，默认单轮 25 次下滑、5 次刷新，新增 `--support-max-updates`）；
      - **满 9 绊停机**（`--stop-on-bond-9`，第 9 颗宝石右半 HSV 视觉 + `NEXT` OCR 双保险）；
      - **编队页双开关弹窗**（「道具自动使用设定」同时设置风暴罐 + 星见茶壶）与连续出击双开关；
      - **自动退回选关 & 续刷「上次执行」**（`--close-repeat-on-stop` + `QuestList_ClickLastPlayed`）；
      - **战斗内自动关闭「技能使用确认」**（`--auto-disable-skill-confirm`，已按真实国服 720p 战斗菜单标定：入口 `(1192, 205)` → `技能使用确认` 单圆开关 `(899, 383)` → 关闭 `✕ (1176, 114)`，实机主动开启后成功触发自动关闭并完成 3T）。
  - **M4.7-Grand（冠位战助战/编队 + 多形态筛选，实机通过）**：
    - 裁入 3 张国服 720p 冠位模板（`grand_indicator.png`、圆形掩码 `grand_bond_np.png`、前景掩码 `grand_bond_default.png`），精确重标 3 礼装槽位坐标，区分普通本冠位蓝框（`is_grand=False`）与冠位战 3 礼装行（`is_grand=True`）；
    - 新增双星盘 `+62/+16`（`class_score` + `grand_score` / `--support-min-grand-score`）、宝具名提取与组合筛选（`--support-np-name`，含单字 OCR 滑窗容错）、同模组异名灵基自动展开（`expand_servant_display_names` / `--exact-support-name`，含妖兰/托勒密多模组按宝具名精确分流）、以及滑出冠位区提前刷新（`no_more_grand`）；
    - 实机核验冠位编队页 `Party_StartQuest`（`1.000`）与底部风暴罐/茶壶双开关弹窗完全兼容，并完成「冠位助战筛选 → 进入冠位编队页停机（未进战）」实机验证；
    - 完成 `REQ-11` 主被动技能识别与「技能显示切换」`(847, 130)` 联动：在冠位战与「术之修炼场 初级」双场景实采核验，实现标题黄/青标零 OCR 模式识别、单槽暗锁判 `0` + `skill_ten.png` 极速判 `10` + 内缩黑边白字过滤单次批量 OCR 读 `1..9`（含 `6,10,6,6,10` 实测全对）、主被动双筛懒切换按行合并与 `--support-min-skill`；
    - 完成 `REQ-13` 全局异常保护机制（`hooks/anomaly.py` + `FgoRunner` 外循环协同，CLI 默认开启）：覆盖日替刷新、登录助战友情点汇总、登录奖励、异常退标题、维护/持续断网、连续黑屏闪退与 PlayTools 断连/锁屏截屏失败，触发即留证并 `post_stop()`；全部 29 张国服 720p 实图 OCR 审计 **0 误报**。
  - **M5.2 ~ M5.3（本地 Web 控制台重构 + `REQ-14` 从者仓库 + `REQ-15` 羁绊最大化配队器全量落地）**：
    - `specs/M5.2-01-roster-and-bond-optimizer.md`（Codex 实现 + 主控审阅加固合入）：`domain/roster.py`（从者练度模型、22 张内置国服羁绊/特性+20% 礼装表、Atlas 特性汉化、Chaldea 账户 JSON 导入）、`domain/bond_optimizer.py`（普通战斗 / 冠位战 / 冠位柱子战三模式等价类压缩 + 分支定界求解器，400 从者 + 20 礼装 0.16s）、`web/roster_store.py`（SQLite `data/roster.db` 持久化 + 按需 Atlas CN 图鉴同步）+ 55 项单测；
    - Web 后端扩展（`schemas/coordinator/app.py` + `test_m52_web_api.py`）：加载 `master_info.json` 暴露 `/api/catalog/master-equips`、Chaldea 链接解析同步提取编队从者与御主礼装、`RunCoordinator` 监听羁绊升级事件自动回写仓库、完整 `/api/roster/*` 与 `/api/optimizer/bond` REST 接口；
    - 前端全面重构（6 页顺序）：`编队与执行`（默认首页：普通/冠位战/冠位柱子战 6 位编队 + 冠位 3 槽礼装 + 仿游戏内操作逐波可视化点选技能/换人联动前排/目标/宝具/出卡 + 刷本次数/苹果/茶壶/风暴罐/羁绊守卫一体化统筹）→ `剧本工坊`（转换后自动同步剧本与编队至执行页）→ `智能助战` → `从者仓库`（Chaldea 导入/Atlas 同步/点亮编辑）→ `羁绊配队`（三模式穷举 + 一键应用至执行页）→ `调试与记录`（末位纯日志/历史记录/异常留证页，移除 KPI 统计）。

## 2. 本机实机环境与关键备忘
1. **当前 PlayCover FGO 实机状态**（2026-12-18 04:02 测试收尾后）：
   - 停留在国服 **每日任务列表页**（顶部「上次执行」为 `每日替换 搜集种火<剑·骑篇> 初级`，AP `123/150`）；
   - 游戏内 **技能使用确认 = 关**，**星见茶壶 = 关**，**风暴罐 = 关**；
   - 测试 3T 阵容：1 号位摩根（`SN 704000`）+ 2 号位助战公主（`SN 2300500`，1/3 破显示 `Archetype: Earth`，2 破显示 `爱尔奎特·布伦史塔德`）+ 3 号位奥伯龙（`SN 2800100`）；实测可用 Chaldea Laplace 分享链接记录在会话及单测中。
2. **沙盒与实机执行规则**：
   - 离线单测与 lint 在标准沙盒内运行：`.venv/bin/pytest`、`.venv/bin/ruff check src tests`；
   - 实机 `fgo-maa probe/capture/run`、**Apple Vision OCR**（沙盒拦截 IOSurface 会报 `Failed to create CVPixelBuffer`）、`codex exec`、`git push` 须用 `BypassSandbox: true`（首次调用自动编译并缓存二进制到 `/tmp/fgo-maa-vision-ocr-<hash>`，后续单帧 ~0.3s）。
3. **本机未提交复用目录（均在 `.gitignore`）**：
   - `refs/`：上游只读浅克隆（`MaaFramework`、`FGA`、`MaaAssistantArknights`、`BBC/BBchannel`）；
   - `tests/fixtures/`：720p 国服实采夹具（含最新 `battle_settings/{battle_menu_01,battle_menu_on_01}.png`、`battle_idle/skill_confirm_dialog_01.png`、`party/party_item_dialog_01.png`、`repeat/`、`support/`、`ap_refill/`）；
   - `assets/support_templates/`：个人助战头像/礼装模板（不提交）。
4. **PlayCover 偶发 `-54` 权限修复**：本体在 `~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app`，同步 `Info.plist` 至 `~/Applications/PlayCover/命运-冠位指定.app/Info.plist` 即可。

## 3. 多 Agent（Antigravity ↔ Codex）标准派单配方
仅把**接口定死、与页面无关的独立后端/算法模块**交给 Codex，固定流程：
1. 主控写 `specs/<ID>.md`（白名单、签名、边界单测、验收命令）并提交到 `main`。
2. 手动建独立 worktree：
   `git -C /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa worktree add -b codex/<id> <scratch_dir>/wt-<id> main`
3. 固定档位派单（严禁擅自升降档，不要加 `--worktree`）：
   `/opt/homebrew/bin/codex exec --ephemeral --approve-for-me -m gpt-6-astra -c model_reasoning_effort=medium -C <scratch_dir>/wt-<id> "Read specs/<ID>.md as your sole specification..."`
   *(提醒 Codex 跑测透传 `PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest ...`)*
4. 交回必验：检查白名单 → 通读 `git diff` → 亲跑 `pytest` + `ruff` → fast-forward 合入 `main` → 清理 worktree/分支。

## 4. 下次会话直接接续入口
1. **入口 A（当前主线）——对齐并启动 Milestone 5（本地 Web 控制台）**：
   - 核心后端基础设施（M0 ~ M4.7，`REQ-01~13` 与 `BUG-01~08`）已全部收口并 637 项单测全绿；
   - 按 Web UI 设计方案评审确认技术栈与分期范围后启动实施（M5.1 核心控制台与实时运行 → M5.2 剧本工坊/多模组助战/模板裁切 → M5.3 个人从者仓库 `REQ-14` 与羁绊最大化配队器 `REQ-15`）；
   - 分工建议：FastAPI 后端、RunCoordinator、从者仓库存储与羁绊配队求解算法写 spec 交 Codex，前端页面与联调由主控主导。
2. **入口 B（按需补充）——实机联调抽检**：
   - 待 Mac 解锁后可在「术之修炼场 初级」补跑一次 `REQ-11` 主被动联动进编队页抽检，及 `REQ-02` 冷启动过更新实机抽检。
