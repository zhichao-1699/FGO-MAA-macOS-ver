# FGO-MAA

> 面向 **Apple Silicon（M 系列芯片）macOS + PlayCover** 的《Fate/Grand Order》（国服）自动化与配队工具，基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 与本地 Web 控制台构建。

![Platform](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-0071e3?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square)
![Core](https://img.shields.io/badge/Core-MaaFramework%205.x-2ea44f?style=flat-square)
![Server](https://img.shields.io/badge/Server-FGO%20CN%20(Bilibili)-fb7299?style=flat-square)

> [!CAUTION]
> **测试与学习用途声明（使用前请务必阅读）**
>
> 本项目仅作为自动化框架（MaaFramework）、桌面端计算机视觉、本地 OCR 与全栈 Web 工程的**学习、测试与技术研究**开源仓库，不构成任何商业软件或外挂服务，亦与《Fate/Grand Order》官方（TYPE-MOON / Lasengle / Aniplex / Bilibili）无任何关联。
> - 本项目**不提供、不分发**任何游戏安装包（`.ipa`）、解密工具或游戏本体受版权保护的资源。
> - 使用自动化工具可能违反部分游戏的用户服务协议，请自行评估风险并合理使用；因使用本项目产生的任何账号异常、数据损失或设备问题均由使用者自行承担。
> - 严禁将本项目用于任何商业售卖、代肝盈利或恶意用途。

---

## 目录

- [项目背景](#项目背景)
- [主要功能](#主要功能)
- [运行环境与使用须知](#运行环境与使用须知)
- [快速开始](#快速开始)
- [项目结构与三层数据隔离](#项目结构与三层数据隔离)
- [参考项目与致谢](#参考项目与致谢)
- [常见问题（FAQ）](#常见问题faq)
- [免责声明](#免责声明)

---

## 项目背景

在 FGO 社区的开源自动化生态中，Android 端已有成熟的 [Fate-Grand-Automata (FGA)](https://github.com/Fate-Grand-Automata/FGA)，Windows 模拟器/桌面端也有 [BBchannel](https://github.com/xiaoruanmm/FGOautomation-BBchannel-) 等优秀方案；而在 **Apple Silicon（M1 / M2 / M3 / M4）macOS** 平台上，虽然借助 PlayCover 已经能够流畅运行 iOS 版 FGO，但此前一直缺乏一套原生适配 macOS 窗口渲染机制、支持后台无抢占触控、且兼顾日常配队管理与刷本统筹的完整工具。

本项目基于下一代图像识别自动化框架 **MaaFramework**，结合 macOS 原生能力探索了一套稳定的混合控制方案（`hybrid` 通道）：
- **画面采集**：通过 macOS 原生 `ScreenCaptureKit` 采集游戏窗口并精准裁切标题栏，输出标准 16:9 画面；
- **触控注入**：通过 PlayCover 适配版的 `MaaTools` 通道进行后台触控，运行期间不抢占系统鼠标指针；
- **离线识别**：内置预编译的 macOS `Apple Vision` 原生离线中英 OCR 与 OpenCV 模板/色环识别，零重型深度学习依赖；
- **交互体验**：采用 FastAPI + React 本地 Web 控制台，并支持打包为开箱即用的便携独立应用 `FGO-MAA.app`。

---

## 主要功能

### 1. 可视化编队与剧本工坊
- **三模式全覆盖**：支持**普通关卡**、**冠位战**与**冠位柱子战**三套战斗模式。
- **编队预设与运行参数解耦**：编队预设仅保存阵容、助战条件与战斗操作序列；局数、苹果、茶壶、风暴罐与停机策略独立持久化，避免切换预设时误消耗体力道具。
- **多格式作业导入**：支持直接导入 **Chaldea / Laplace 链接**、**FGA 指令串**与 **YAML 剧本**，并可在网页中可视化微调每回合技能、换人、目标指定、宝具顺序、发牌条件技能、逐槽暴击选卡策略、波次补刀与令咒操作。
- **毫秒级急停与运行锁**：点击启动后自动弹出独立控制浮窗并锁定主界面配置；支持「本局结束安全停机（软停）」与「毫秒级立即中止（急停）」。

### 2. 智能助战筛选（支持冠位双礼装槽）
- **常规 & 冠位 4+4 双槽严匹配**：冠位战支持在编队助战槽内分别配置最多 4 个通常礼装与 4 个奖励礼装备选，**双槽均命中**后按优先级择优选择。
- **精细筛选维度**：支持满破星标识别（BGRA Alpha 透明掩码）、主被动 3+5 技能等级、宝具名、多形态灵基区分（内置 33 组多形态从者自动分类，兼容同名不同灵基技能组如 U-奥尔加玛丽）、职阶/冠位星盘等级筛选。
- **礼装模板双路径扩展**：内置 23 张常用助战礼装 720p 模板；遇到冷门或新活动礼装时，既可输入礼装名自动从 Atlas CN 拉取并裁切 720p 模板，也可直接截屏或上传图片手动框选创建。

### 3. 无人值守刷本统筹与安全保护
- **多苹果双向循环补体力**：支持金 / 银 / 青 / 铜苹果自定义优先级顺序，勾选多种苹果后按序上下滚轮循环消耗（关卡或任务掉落新苹果时也会自动回补，直至全部不满足条件）；代码层硬锁禁止消耗圣晶石。
- **茶壶与风暴罐联合识别**：双图标 + 开关状态联合识别，支持普通编队与连续出击弹窗双场景，配额归零时自动关闭开关避免误耗。
- **羁绊停机与结算精确回写**：支持「满绊停机」「满 9 绊提前停机（可设距下一级经验阈值）」；每局结算页自动识别羁绊等级与 `NEXT` 经验值，精确回写本地从者仓库（若仓库数据过期也会主动纠正等级与经验）。
- **全局异常守卫**：内置卡死看门狗与异常画面拦截（如断线重连、维护、未知弹窗等），触发停机时自动保存现场截图供「调试与记录」页复盘。

### 4. 从者仓库与双源自动导入
- **开箱即用离线图鉴**：内置 **452 名国服从者**（含社区常用昵称、0→15 级完整羁绊成长表）与 **2546 张礼装**索引，支持国服实装新从者后在页面内一键联网同步 Atlas CN 并持久化保存。
- **双格式自动识别导入**：统一「导入游戏数据」入口，自动识别：
  1. **FGO 登录抓包响应文件**（如 `stream-response.txt`）：可解析精确羁绊点数、羁绊上限、主被动技能、芙芙与戴冠状态；
  2. **Chaldea 导出 JSON 数据**：无缝衔接 Chaldea 练度记录。
- **羁绊详情面板**：点击从者卡片上的羁绊徽章即可查看当前羁绊点数、距下一级所需经验以及直至 15 绊的逐级里程碑。

### 5. 羁绊最大化配队求解器
- 覆盖普通本 / 冠位战 / 冠位柱子战，采用 FGO 严格两步向下取整羁绊公式与分支定界搜索算法。
- 内置 17 张国服羁绊加成礼装库，精准处理冠位奖励位 `0 Cost`、冠位柱子战玛修固定 5★ 圣骑士（`16 Cost`）、Extra I（盾/裁/仇/月）与 Extra II（丑/降/伪/兽）官方冠位分组、条件灵基/灵衣特性以及助战礼装自动选优。
- **等价方案自动合并展示**：自动归并总羁绊完全一致的等价解，并按「助战等价礼装 → 前后台可互换 → 等价从者 → 自出礼装平替」分层对齐展示（同时具备最优性校验，不会把降星腾出 Cost 后可配更高礼装的方案误标为等价替补）。

### 6. 一键启动游戏 & 实用小工具
- 侧边栏左下角集成 PlayCover 连接状态检测、自定义 `MaaTools` 端口输入与「一键启动游戏」（自动绕过 PlayCover 替身启动游戏，并自动点击跳过标题页与游戏公告进入主界面）。
- 预置无限池抽箱、礼物盒清理、技能批量升级等实用规划模块。

---

## 运行环境与使用须知

### 1. 硬件与软件要求
- **设备与系统**：`macOS`（基于 arm 架构开发），**仅适用于 Apple Silicon（M 系列芯片）Mac**，测试开发环境为 `macOS 27.3.1`。
- **Forked PlayCover（MAA 适配版）**：
  - 需安装支持 MaaTools 的 PlayCover：[hguandl/PlayCover](https://github.com/hguandl/PlayCover)（或官方 PlayCover 4+ 配合插件 [baislsl/maa-playcover-plugin](https://github.com/baislsl/maa-playcover-plugin)）。
- **FGO 国服（Bilibili 服）配置步骤**：
  1. **安装砸壳版 `.ipa`**：自行准备砸壳版 FGO 国服 `.ipa` 文件并导入 PlayCover 安装（IPA 仓库请自行搜索，本项目不提供来源推荐）。
  2. **图像设置（必须严格为 16:9）**：在 PlayCover 中右键 FGO → **应用设置 → 图像**，选择标准 **16:9 比例**分辨率（推荐 `1280×720` 或 2× `2560×1440`），避免产生蓝边、黑边或非 16:9 拉伸，否则坐标点击与助战/技能识别都会偏移失效。
  3. **「绕过（Bypasses）」勾选项**：在 **应用设置 → 绕过** 中开启 `PlayChain`、`越狱检测绕过`、`插入内省库`、`MaaTools`。
  4. **MaaTools 端口**：默认端口 `1717`；若同时运行明日方舟 MAA 等应用发生端口冲突，可修改为 `1718` 等空闲端口（程序默认自动读取 FGO 窗口标题栏中的端口，也可在左侧「启动游戏」下方手动填写）。
  5. **「插入内省库」导致应用替身无法打开（`-54` 报错）**：
     - **最省心方式**：直接点击本工具左下角「启动游戏」按钮（或从 PlayCover 主界面启动），程序会自动绕过损坏替身并进入主界面；
     - **修复替身图标**：如希望继续从启动台或访达图标打开，在终端执行一次以下命令同步 `Info.plist` 即可：
       ```bash
       cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist
       ```

### 2. macOS 必需权限与首次启动（必看）
- **屏幕录制权限（必须开启）**：
  - 前往 **系统设置 → 隐私与安全性 → 录屏与系统录音**，勾选允许 **FGO-MAA**（若通过终端源码启动，则勾选对应终端应用），修改后需重启一次 App 生效；未授权会导致截屏黑屏或报错。
  - **覆盖更新新版后需重新授权**：对外分享版使用临时签名（ad-hoc），macOS 会将录屏权限绑定在构建产物哈希上。替换新版 `FGO-MAA.app` 后若无法截屏，请在「录屏与系统录音」中点减号移除旧条目，再重新添加并重启 App。
  - **免重复授权教程（非必须）**：如果希望以后升级新版 `FGO-MAA.app` 时不再反复重新勾选录屏权限，可在系统「钥匙串访问」中自建一个本机代码签名证书并设为「始终信任」，之后每次拿到新版 App 在终端执行一次重签即可长期保留权限（详细图文步骤见 Web 控制台内「使用须知」页签）。
- **首次打开提示“已损坏 / 无法验证开发者”（Gatekeeper 拦截）**：
  - 本工具仅为测试与学习使用，未包含 Apple 开发者付费证书，首次打开被 macOS 拦截属于正常情况。执行以下任一操作解除隔离属性即可永久正常打开：
    - 若使用压缩分发包，解压后双击附带的 `首次使用-解除macOS隔离.command`；
    - 或在「终端」中输入以下命令（末尾留一个空格），将 `FGO-MAA.app` 拖入终端窗口后按回车：
      ```bash
      xattr -dr com.apple.quarantine /path/to/FGO-MAA.app
      ```
- **本地安全与自动退出机制**：
  - 服务仅监听本机回环地址（`127.0.0.1` / `::1`），不可远程访问，抓包导入与仓库数据均仅存储在本地，不上传任何隐私数据。
  - 独立打包版基于 Web 控制台运行：刷新页面不会断开，关闭全部控制台标签页约 4 秒后后台将自动停止并优雅退出进程。

---

## 快速开始

### 方式一：直接使用独立打包版 `FGO-MAA.app`（推荐普通用户）
1. 将打包好的 `FGO-MAA.app` 放到任意固定目录（如 `/Applications` 或自定义文件夹），按上方指引解除首次隔离并授予屏幕录制权限；
2. 双击运行，浏览器将自动打开本地控制台；
3. **首次启动**会弹出「选择个人数据存放位置」窗口，默认保存在 `FGO-MAA.app` 同级 `user_data/` 目录，也可通过访达选择自定义目录（如云盘或外接硬盘）；后续随时可在「使用须知」底部一键热迁移并自动更新链接，无需重启。

### 方式二：从源码本地运行（适合开发者与测试）

> 本仓库已随源码附带预编译好的前端静态资源（`src/fgo_maa/web/static/`），仅运行后端与 Web 控制台**无需安装 Node.js**。

#### 1. 克隆仓库并安装 Python 依赖（推荐 `uv`）
```bash
git clone https://github.com/zhichao-1699/FGO-automation-from-MAA-framework.git
cd FGO-automation-from-MAA-framework

# 使用 uv 安装依赖（Python >= 3.12）
uv sync

# 启动本地 Web 控制台（默认监听 127.0.0.1:8765）
uv run fgo-maa web
```
启动后在浏览器访问 `http://127.0.0.1:8765` 即可。

#### 2. 前端二次开发（仅修改 `web/` 时需要 Node.js 20+）
```bash
cd web
npm ci
npm run dev       # 本地热更新调试
npm run build     # 重新编译输出至 src/fgo_maa/web/static/
```

#### 3. 自行打包独立 `FGO-MAA.app`
```bash
# 默认生成临时签名（ad-hoc）独立 App（需安装 dev 依赖中的 pyinstaller）
uv run --group dev python scripts/build_app.py

# 使用本机自建代码签名证书打包（升级重打包免重复授录屏权限）
uv run --group dev python scripts/build_app.py --sign-identity "Your-Local-Cert-Name"

# 生成可分享给他人的一键解压压缩包（自动使用 ad-hoc 签名并附带解除隔离脚本）
uv run --group dev python scripts/build_app.py --sign-identity - --zip
```

#### 4. 运行单元测试与代码检查
```bash
uv run --group dev ruff check src tests scripts/build_app.py
uv run --group dev pytest
```

---

## 项目结构与三层数据隔离

本项目采用严格的「框架代码 / 公开离线总库 / 个人专属数据」三层隔离设计：

```text
.
├── assets/                   # 720p 游戏界面识别模板与 MaaFramework Pipeline 资源
├── database/master/          # 公开离线基础库（452 国服从者、2546 礼装、23 常用助战礼装模板）
├── scripts/
│   ├── build_app.py          # macOS arm64 独立 FGO-MAA.app 打包脚本
│   ├── example_3t.yaml       # 3T 战斗剧本示例
│   └── example_daily_queue.yaml
├── src/fgo_maa/
│   ├── agent/                # MaaFramework 自定义动作（战斗、助战、回体）
│   ├── controllers/          # PlayCover / ScreenCaptureKit / MaaTools 通道与游戏启动器
│   ├── domain/               # 纯业务逻辑层（剧本 IR、选卡、助战、回体、仓库、羁绊配队求解器）
│   ├── engine/               # 主循环运行器与本地统计库
│   ├── hooks/                # 异常守卫、茶壶/风暴罐、羁绊监控与事件总线
│   ├── importers/            # Chaldea Laplace / FGA / YAML 剧本导入器
│   ├── tasks/                # 抽箱、礼物盒、技能升级、每日队列规划器
│   ├── vision/               # Apple Vision 离线 OCR、指令卡解析、助战扫描与界面差分
│   └── web/                  # FastAPI 后端、桌面生命周期、三层存储管理与内置静态前端
├── tests/                    # 单元测试与领域纯度守卫测试
├── web/                      # React + TypeScript + Vite + Tailwind CSS 前端源码
└── pyproject.toml
```

- **基础总库与更新**：App 内置 `database/master/`，联网同步 Atlas CN 新从者时增量更新层写入个人目录下的 `user_data/master_cache/`（不破坏 `.app` 签名），升级新版 App 后按时间戳自动择新。
- **个人数据安全**：你的从者仓库（`roster.db`）、编队预设（`presets.json`）、刷本配置（`run_settings.json`）、运行记录（`telemetry.db`）与自建礼装模板均保存在独立的 `user_data/` 中。
  - **升级新版**：直接覆盖替换 `FGO-MAA.app` 即可，个人数据不会丢失；
  - **分享给他人**：只发 `FGO-MAA.app`，**切勿打包自己的 `user_data/`**。

---

## 参考项目与致谢

本项目在底层框架、协议适配、业务逻辑与游戏数据方面受益于以下优秀的开源项目与社区资料，特此致谢：

| 项目 | 说明 |
| :--- | :--- |
| [MaaXYZ/MaaFramework](https://github.com/MaaXYZ/MaaFramework) | 核心图像识别与黑盒自动化执行框架 |
| [hguandl/PlayCover](https://github.com/hguandl/PlayCover) | 面向 Apple Silicon Mac 的 MAA 适配版 PlayCover |
| [baislsl/maa-playcover-plugin](https://github.com/baislsl/maa-playcover-plugin) | 官方 PlayCover 4+ 的 MaaTools 插件支持 |
| [Fate-Grand-Automata/FGA](https://github.com/Fate-Grand-Automata/FGA) | Android 端开源 FGO 自动化项目，参考了战斗脚本指令格式与刷本流程设计 |
| [xiaoruanmm/FGOautomation-BBchannel-](https://github.com/xiaoruanmm/FGOautomation-BBchannel-) | Windows 端开源 FGO 自动化项目，参考了进阶选卡策略与国服社区从者别名体系 |
| [chaldea-center/chaldea](https://github.com/chaldea-center/chaldea) | FGO 综合规划工具与 Laplace 战斗模拟器，兼容其仓库数据与作业链接导入 |
| [Atlas Academy](https://apps.atlasacademy.io/db/) ([fgo-game-data-api](https://github.com/atlasacademy/fgo-game-data-api)) | 提供国服从者、概念礼装、御主礼装、指令纹章及羁绊成长表等开源游戏数据 |

---

## 常见问题（FAQ）

<details>
<summary><strong>1. 运行时截屏黑屏，或提示无法截取游戏画面？</strong></summary>

请检查 **系统设置 → 隐私与安全性 → 录屏与系统录音** 中是否已勾选 `FGO-MAA`（源码运行则勾选对应终端）。如果你刚覆盖升级了新版 `FGO-MAA.app`，请先点列表左下角 `-` 号移除旧条目，再重新添加勾选并重启 App。
</details>

<details>
<summary><strong>2. 自动点击位置偏移，或者完全识别不到助战和指令卡？</strong></summary>

请确认 PlayCover 中 FGO 的图像分辨率已严格设为 **16:9 比例**（推荐 `1280×720` 或 `2560×1440`），且画面两侧无蓝边/黑边。如果筛选的是冷门活动助战礼装，请先在「助战设置」中通过礼装名一键拉取或截图框选生成该礼装模板。
</details>

<details>
<summary><strong>3. 同时运行明日方舟 MAA 等其他 PlayCover 应用时端口冲突怎么办？</strong></summary>

在 PlayCover → FGO 的应用设置中将 `MaaTools` 端口改为 `1718` 等空闲端口；程序默认会自动读取窗口标题栏中的端口号，也可以在 Web 控制台左侧「启动游戏」按钮下方手动输入端口号。
</details>

<details>
<summary><strong>4. 国服更新了新从者，抓包导入后仓库里没显示？</strong></summary>

请先进入「从者仓库」页签点击「同步 Atlas CN 从者数据」拉取最新国服图鉴，同步完成后再重新导入抓包文件即可。
</details>

<details>
<summary><strong>5. 如何更换或备份个人数据目录（user_data）？</strong></summary>

在「使用须知」页签最底部的「当前实例数据路径校验」中点击 **「迁移个人数据位置」**，即可选择新文件夹自动拷贝并热切换（原目录文件会完整保留作为备份，不会静默删除）。
</details>

---

## 免责声明

1. 本仓库代码、文档与打包脚本均按“现状（AS IS）”提供，不附带任何明示或暗示的担保（包括但不限于稳定性、适用性及不侵权保证）。
2. 本项目仅用于技术学习与自动化测试研究，请严格遵守所在地区法律法规及目标软件的相关服务条款。
3. 本项目中涉及的游戏名称、从者名称、礼装名称及相关数据归属原版权方所有。
