# fgo-maa

> 面向 Apple Silicon Mac (`macOS 27.3`) + PlayCover 国服 FGO (`1280×720`) 的 MaaFramework 自动化工具与本地 Web 控制台。
> 状态：`active`（核心自动化与本地 Web 控制台已完备；验证基线：`741 passed`，`ruff` 0 错，`web/` 构建通过）。

## 1. 主控 Agent 与 Codex 协作硬规则
- **端到端负责**：用户定目标，主控负责完整落地与主动纠偏；目标隐含但未明说的同类位置需一并补齐。
- **分工边界**：仅把**接口定死、与页面无关的独立成块模块**（后端/算法/数据处理）派给本机 Codex；前端、UX、小修小补、审阅与验收全部由主控亲自完成。
- **Codex 派单方式**：在 `specs/<ID>.md` 写死白名单与契约，手动 `git worktree add` 隔离分支，执行 `/opt/homebrew/bin/codex exec --ephemeral --approve-for-me -m gpt-6-astra -c model_reasoning_effort=medium`（**严禁擅自升降档**，且不要加 `--worktree`）。
- **交回必验**：Codex 交回后须核查白名单、通读 `git diff` 并亲跑 `pytest` + `ruff` 后再合入。
- **Codex Worker 约束**：仅以指定 `specs/<ID>.md` 为唯一事实来源，不擅改接口签名，不跑无关全量测试。

## 2. 环境与常用命令
- 运行目标：`arm64` macOS 27.3 + PlayCover `4.0.0.maa` + 国服 FGO (`com.bilibili.fatego`，`1280×720` 16:9，28pt 标题栏)。
- Python / 前端：`uv` + Python 3.12（`.venv` 已建，`maafw==6.0.0`）；前端在 `web/`（React + Vite + Tailwind v4 + TS，产出至 `src/fgo_maa/web/static/`）。
- 启动 Web 控制台：`.venv/bin/fgo-maa web --project-root /Volumes/Zhichao_Bak/codex/1-Tests/projects/202612-fgo-maa --port 8765`
- CLI 刷本：`.venv/bin/fgo-maa run --plan scripts/example_3t.yaml --max-runs 3`（支持 `--chaldea-url` / `--fga-cmd` / `validate-plan` / `stats` / `task` / `lookup`）
- 校验命令：`.venv/bin/pytest` && `.venv/bin/ruff check src tests` && `(cd web && npm run build)`
- **沙盒注意**：离线单测与 lint 在默认沙盒跑；实机 `probe/capture/run`、**Apple Vision OCR**（沙盒拦截 IOSurface）、`codex exec`、`git push` 需 `BypassSandbox: true`。

## 3. 架构与领域硬约束（不可违背）
- **控制层默认 `hybrid`**：ScreenCaptureKit 裁 28pt 标题栏得 `1280×720` + MaaTools v4 6 字节 `TUCH` 后台触控（主线程须先调 `CGMainDisplayID()`）；保留 `playcover`/`macos` 可切。
- **严格分层与纯度**：`domain/` 禁止引入 `maa/cv2/numpy/sqlite3/fastapi/urllib/httpx`（由 `test_domain_purity` 强制守护）；`vision/` 零 `maa`；`agent/` 薄桥接；横切逻辑放 `hooks/`，独立任务放 `tasks/`。
- **三层存储隔离**：运行框架（代码 + `assets/`） / 离线可分享总库（`database/master/`，可设 `FGO_MAA_MASTER_DB_DIR`） / 个人库（`user_data/`，可设 `FGO_MAA_USER_DATA_DIR`），严禁混存。
- **预设与统筹解耦**：编队预设仅保存阵容、助战筛选与战斗剧本；局数/苹果/茶壶/风暴罐/停机阈值独立存于 `run_settings.json`。
- **关键 FGO 业务铁律**：
  - 羁绊公式为严格两步向下取整：`stage = floor(base*(1+前排20%+助战前排4%))` → `gain = floor(stage*(1+礼装%+满15绊25%*n+玛修二部20%))+固定值`；满绊从者（10..15，除非预览解锁）自身收益记 0。
  - 冠位槽**奖励礼装位 = 0 Cost**（仅通常礼装位计入 Cost）；**冠位柱子战玛修固定 5★ 圣骑士（16 Cost）**；冠位 Extra 职阶分两组：**Extra I（盾/裁/仇/月）**、**Extra II（丑/降/伪/兽）**，每组最多 1 名冠位。
  - 助战已永久移除 `fallback=first`（仅 `manual`/`abort`）与 `friends_only`；冠位双礼装（4+4 备选）要求**通常位与奖励位同时命中**再按序择优；`U-奥尔加玛丽` 属于**仅按从者名区分模组**（`distinct_kit_by_name`）。
  - 急停必须走线程安全 `FgoRunner.stop_event` 毫秒中断，禁止新增不可中断的长 `time.sleep`。

## 4. 按需查阅索引（Progressive Disclosure）
开工前无需一次性加载全部历史文档，按任务类型按需读取：

| 文档 | 何时读取 | 内容概要 |
| :--- | :--- | :--- |
| `notes/handoff.md` | **新会话接续开发、改动前后端或存储结构时必读** | 当前全模块代码地图、三层数据规格、WebUI 6 页与交互约定、导入/羁绊/助战细节、实机备忘与待办 |
| `notes/decisions.md` | **修改核心机制、排查实机坑点或质疑既有设计时必读** | 架构决策与实机排坑账本（`D-001 ~ D-027`），防止跨会话反复踩坑与翻案 |
| `notes/archive/` | 仅追溯早期 M0–M4.7 实机日志或初代蓝图时查阅 | 已归档的 `plan.md` 与 `live_test_log.md`（默认忽略） |
| `specs/` | 仅参考历史 Codex 任务书模板或某个子模块原始契约时查阅 | `M2-01` ~ `M5.2-01` 历史派单规格（默认忽略） |
