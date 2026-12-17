# 会话交接记录（2026-12-17）

> 供新会话主控 Agent 快速接续，无需重扫历史对话。开工前请先读本项目 `AGENTS.md` 与本文件。

## 1. 当前基线快照
- **Git 状态**：`main` 分支干净，已同步远端 `git@github.com:zhichao-1699/FGO-automation-from-MAA-framework.git`（基线提交 `0802ccb` 之后补入本交接文档），无残留 `git worktree`。
- **已完成里程碑**：
  - **M0**：`uv 0.13.17` + Python 3.12.16 + `maafw==6.0.0`（Apple Silicon `arm64`）环境就绪；实机测通 macOS 27.3 下 PlayCover `4.0.0.maa` 三通道，锁定默认通道 **`hybrid`**（ScreenCaptureKit 截屏按 MaaTools `RECT` 裁 28pt 标题栏输出纯 `1280×720` + MaaTools v4 6 字节 `TUCH` 后台触控）。
  - **M1**：`FgoRunner`、`capture`/`crop`/`run` CLI、`assets/interface.json` + `outer_loop.json` + 10 个国服 720p 按钮模板（130/130 跨页识别全绿）；实机 2 把连刷外循环一次通关（`1m43s`, `4 turns`, 零 `ERR`）。
  - **M2（代码与离线全量通过，待实机剧本验收）**：
    - `specs/M2-01-battle-plan-and-importers.md`（Codex 实现、主控审阅微调并合入）：`domain/plan.py` + `importers/fga_importer.py` + `importers/yaml_loader.py`
    - `specs/M2-02-card-planner-and-stage-diff.md`（Codex 实现、主控审阅并合入）：`domain/card_planner.py` + `domain/battle_state.py` + `vision/stage_diff.py`
    - 主控实现视觉与桥接：`vision/card_parser.py`（HSV 色环 + `assets/resource/server/cn/image/battle/weak.png`）、`agent/battle_actions.py`（3T 回合执行 + 宝具未满 `backup_cards` 兜底）、`engine/runner.py`、`cli.py`（`--plan` / `--fga-cmd` / `validate-plan`）与示例剧本 `scripts/example_3t.yaml`。
- **全量验证状态**：`.venv/bin/pytest` **181 passed (0 skipped)**，`.venv/bin/ruff check src tests` **All checks passed!**。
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
1. **入口 A（推荐先做，约 5 分钟）——M2 实机剧本验收**：
   - 让用户提供一套当前队伍可跑的 2T/3T FGA 剧本串（并确认游戏内是否开启「技能确认」弹窗），执行：
     `.venv/bin/fgo-maa run --fga-cmd "<剧本串>" --max-runs 2 --save-draw`（开启技能确认则加 `--skill-confirm`），核验技能、切面、宝具与克制选卡实机表现，如坐标/延迟需微调由主控直接校准。
   - 如顺手遇到**被克（`resist`）**、**技能确认弹窗（`skill_use`）**或**通信重试（`retry`）**画面，可用 `fgo-maa capture` 补齐夹具与模板。
2. **入口 B——正式启动 Milestone 3（智能助战 + 进阶战斗）**：
   - **Codex 块级任务 `M3-01`（智能助战策略与行扫描器）**：`domain/support_policy.py` + `vision/support_scanner.py`（行锚定、裁左 15px 避好友锁、从者/礼装/满破星标匹配、滚动条触底判定与 10s 刷新冷却状态机）+ 单元测试；
   - **Codex 块级任务 `M3-02`（进阶出卡策略与动态从者追踪）**：`domain/card_planner.py` 拓展（从者优先、色链/Mighty/EX 链、尾红重排、洗牌判定）+ `vision/servant_tracker.py`（动态头像条/技能图标/指令卡归属匹配）；
   - **主控负责**：采集助战/从者/满破礼装模板与夹具、审阅合入 `M3-01/M3-02`、`agent/` 桥接与实机验收。
