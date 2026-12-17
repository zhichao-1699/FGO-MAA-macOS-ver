# 会话交接记录（2026-12-17）

> 供新会话主控 Agent 快速接续，无需重扫历史对话。开工前请先读本项目 `AGENTS.md` 与本文件。

## 1. 当前基线快照
- **Git 状态**：`main` 分支干净，无残留 `git worktree`（已完成 M3 全链路开发与提交）。
- **已完成里程碑**：
  - **M0**：`uv 0.13.17` + Python 3.12.16 + `maafw==6.0.0`（Apple Silicon `arm64`）环境就绪；实机测通 macOS 27.3 下 PlayCover `4.0.0.maa` 三通道，锁定默认通道 **`hybrid`**（ScreenCaptureKit 截屏按 MaaTools `RECT` 裁 28pt 标题栏输出纯 `1280×720` + MaaTools v4 6 字节 `TUCH` 后台触控）。
  - **M1**：`FgoRunner`、`capture`/`crop`/`run` CLI、`assets/interface.json` + `outer_loop.json` + 10 个国服 720p 按钮模板（130/130 跨页识别全绿）；实机 2 把连刷外循环一次通关（`1m43s`, `4 turns`, 零 `ERR`）。
  - **M2（代码与离线全量通过）**：
    - `specs/M2-01-battle-plan-and-importers.md`（Codex 实现）：`domain/plan.py` + `importers/fga_importer.py` + `importers/yaml_loader.py`
    - `specs/M2-02-card-planner-and-stage-diff.md`（Codex 实现）：`domain/card_planner.py` + `domain/battle_state.py` + `vision/stage_diff.py`
    - 主控实现：`vision/card_parser.py`、`agent/battle_actions.py`、`engine/runner.py`、`cli.py`。
  - **M3（代码与离线全量通过，待实机联调验收）**：
    - 实机 720p 标定并入库 8 个 M3 模板：`assets/resource/server/cn/image/support/`（`confirm_setup.png`, `friend_icon.png`, BGRA 掩码 `limit_broken.png` & `skill_ten.png`, `scrollbar_top.png`）与 `battle/`（`servant_exist.png`, `support_badge_idle.png`, `support_badge_card.png`）。
    - `specs/M3-01-support-policy-and-scanner.md`（Codex 实现、主控审阅并加固 `matches_support_policy` 合入）：`domain/support_policy.py` + `vision/support_scanner.py`（含裁左避好友锁、透明掩码匹配、滚动条 4 态判定与 10s 刷新冷却状态机）。
    - `specs/M3-02-advanced-cards-and-servant-tracker.md`（Codex 实现、主控审阅并修复 2 处助战缓存边界合入）：`domain/card_planner.py`（从者优先/色链/Mighty/EX 链/尾卡重排/洗牌）+ `domain/servant_state.py`（换人/替补/1~2 人减员技能目标偏移/变身与限时变色）+ `vision/servant_tracker.py`。
    - 主控集成：`agent/support_actions.py`（`FgoM3SupportSelectAction`）、`agent/battle_actions.py`（追踪+减员适配+按需详情页采样+御主洗牌）、`engine/runner.py`、`importers/fga_importer.py`、`cli.py`（`--support-*` 参数）与 `tests/unit/test_m3_integration.py`。
  - **M4（代码与离线全量通过，待 M2~M4 联合实机验收）**：
    - `specs/M4-01-hooks-and-telemetry.md`（Codex 实现、主控审阅加固多线程锁与局末复位后合入）：`hooks/events.py`（`HookBus` 异常隔离）、`hooks/builtin.py`（`TelemetryHook` / `NotifierHook`）、`engine/telemetry.py`（SQLite WAL + JSONL 导出）。
    - `specs/M4-02-chaldea-and-task-planners.md`（Codex 实现、主控审阅合入）：`importers/chaldea_importer.py`（Chaldea/Laplace JSON 嗅探与导入）+ `tasks/base.py`（`TaskRegistry`）+ `tasks/planners.py`（抽箱 / 礼物盒国服 OCR 堆叠解析 / 普通+附加技能升级 / 每日队列 AP 预算编排）。
    - 主控集成：实机裁入 `assets/resource/server/cn/image/outer/teapot_off.png`，实现 `hooks/teapot.py`（星见茶壶自动勾选与配额耗尽关回）、`tasks/plugins.py`、`engine/runner.py`（事件总线+Telemetry+茶壶动作桥接）、`cli.py`（自动识别 Chaldea JSON、`--teapot`/`--max-teapots`/`--telemetry-db`、`stats`、`task` 子命令）、`scripts/example_daily_queue.yaml` 与 `tests/unit/test_m4_integration.py`。
  - **M4.5（BBchannel 对标核心增强，离线全量通过，待 M2~M4.5 一次性实机联调）**：
    - 实机标定并裁入 `outer/bond_max.png`（5 槽位 `1.000` vs `0.24~0.29`）与 `refill/{gold_apple,silver_apple,saint_quartz}.png`（跨两张实机图均 `1.000`）。
    - `specs/M4.5-01-combat-strategies-and-support-enhancements.md`（Codex 实现、主控审阅加固合入）：发牌条件技能块（`HandCondition` / `ConditionalSkillBlock`）、逐槽多档选卡与暴击门槛（`CardStrategy` / `select_by_card_strategies`）、波次补刀回合专属技能/选卡（`extra_actions` / `extra_card_options` / `extra_card_strategies`）、令咒回血/复活枚举、助战宝具等级/从者等级/5 附加技能与冠位三礼装槽。
    - `specs/M4.5-02-refill-guards-and-game-data.md`（Codex 实现、主控审阅并防重复计数加固合入）：`domain/refill_policy.py`（可控吃苹果顺延 + 圣晶石安全硬锁）、`hooks/guards.py`（满羁绊按槽位忽略停机 + 指定掉落达标停机 + 防卡死截图留证）、`domain/game_data.py`（兼容加载 BBchannel 12,144 行从者与御主元数据，支持别名模糊检索与技能目标类型查询）。
    - 主控集成：`agent/refill_actions.py`、`battle_actions.py`（偷看发牌执行条件技能 + 多档选卡 + 令咒回血 + 随机点击/延迟微调 + `no_speedup_tap` + Watchdog）、`engine/runner.py`（苹果/满羁绊/掉落停机节点接管）、`cli.py`（`--refill`/`--max-apples`/`--stop-on-max-bond`/`--drop-stop`/`--stuck-timeout`/`--jitter-*`/`lookup`）与 `tests/unit/test_m45_integration.py`。
- **全量验证状态**：`.venv/bin/pytest` **566 passed (0 skipped)**，`.venv/bin/ruff check src tests` **All checks passed!**。
- **本地未提交但持续复用的目录（均在 `.gitignore`）**：
  - `refs/`：上游只读浅克隆（`MaaFramework`、`FGA`、`MaaAssistantArknights`）
  - `tests/fixtures/`：本机实采的 13 张国服 `1280×720` 实机夹具（`support`、`party`、`battle_idle_01/02`、`battle_cards_01`、`result_bond`、`result_exp`、`drops`、`repeat`、`friend_request`、`ap_refill_01/02`、`terminal`）

## 2. 本机实机操作备忘（防踩坑）
1. **PlayCover 图标若偶发 `-54 没有权限打开“(null)”`**：本体在 `~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app`，同步一次 `Info.plist` 至 `~/Applications/PlayCover/命运-冠位指定.app/Info.plist` 即可恢复外壳。
2. **PlayCover FGO 当前端口**：实机默认 `localhost:1718`（`HybridPlayCoverController` 也可通过 `Toolkit.find_desktop_windows()` 自动从标题栏识别端口，无需手填）。
3. **沙盒内 vs 实机命令**：
   - 离线单测与 lint 在沙盒内秒跑：`.venv/bin/pytest`、`.venv/bin/ruff check src tests`；
   - 实机 `fgo-maa probe/capture/run`、`git push`、`codex exec` 需 `BypassSandbox: true`。

## 3. 多 Agent（Antigravity ↔ Codex）标准派单配方
以后每块**接口定死、与页面无关的独立后端/算法模块**，直接按以下固定流程执行：
1. 主控撰写 `specs/<ID>.md`（含文件白名单、精确类型签名、边界单测清单与验收命令）并提交到 `main`。
2. 主控在 scratch 目录手动建隔离工作树：
   ```bash
   git -C /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa worktree add -b codex/<id> <scratch_dir>/wt-<id> main
   ```
3. 用固定档位调本机 Codex（**不要加 `--worktree`，不要改 `~/.codex/config.toml`**）：
   ```bash
   /opt/homebrew/bin/codex exec --ephemeral --approve-for-me -m gpt-6-astra -c model_reasoning_effort=medium -C <scratch_dir>/wt-<id> "Read specs/<ID>.md as your sole specification..."
   ```
   *(提醒 Codex 跑测时透传 `PYTHONPATH=src /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa/.venv/bin/pytest ...`，避免导入主库 editable 包而非工作树代码。)*
4. Codex 交回后：主控检查 `git status --short` 白名单 → 通读全部代码/diff → 亲自运行 `pytest` + `ruff` → fast-forward 合入 `main` → `git worktree remove` + `git branch -d` → 审阅发现的小问题由主控直接修好并重测。

## 4. 下次会话直接接续入口
1. **入口 A（当前推荐）——M2 ~ M4.5 一次性实机联合验收**：
   - 在 PlayCover 国服 FGO 上一次验证 3T 剧本、智能助战、星见茶壶、满羁绊/掉落停机、吃苹果回复与 SQLite 统计入库：
     `.venv/bin/fgo-maa run --fga-cmd "<剧本串>" --support-mode preferred --support-class caster --support-friends-only --support-mlb --teapot --max-teapots 1 --stop-on-max-bond --ignore-bond-slots 1 --stuck-timeout 30 --max-runs 2 --save-draw`
   - 跑完查看统计：`.venv/bin/fgo-maa stats`，从者别名检索测试：`.venv/bin/fgo-maa lookup 学妹`。
2. **入口 B——讨论并启动 Milestone 5（本地 Web 控制台）**：
   - 实机测试稳固后，先对齐 Web UI 交互设计（充分利用 `GameDataCatalog` 实现从者中文/别名下拉选择、技能名自动带出、条件发牌与多档选卡可视化编排、助战/茶壶/苹果/护肝开关与实时统计看板），再分派 FastAPI 后端给 Codex、前端由主控主导实现。
