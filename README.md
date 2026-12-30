<div align="center">

# FGO-MAA (macOS ver)

**面向 Apple Silicon macOS（PlayCover）的《Fate/Grand Order》国服自动化与配队工具**

<br/>

[![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon-0071e3?style=flat-square&logo=apple&logoColor=white)](#运行环境与配置教程)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square&logo=python&logoColor=white)](#步骤-3启动使用与数据存放)
[![Core](https://img.shields.io/badge/Core-MaaFramework%205.x-2ea44f?style=flat-square)](#参考项目与致谢)
[![Server](https://img.shields.io/badge/Server-FGO%20国服-fb7299?style=flat-square)](#步骤-1运行环境与-playcover--fgo-配置)
[![License: GPL v3](https://img.shields.io/badge/License-GPL--3.0-blue?style=flat-square)](./LICENSE)

<br/>

[📌 项目背景](#项目背景) &nbsp;|&nbsp;
[✨ 主要功能](#主要功能) &nbsp;|&nbsp;
[🛠️ 配置与使用教程](#运行环境与配置教程) &nbsp;|&nbsp;
[🤝 参考项目](#参考项目与致谢) &nbsp;|&nbsp;
[❓ 常见问题](#常见问题faq) &nbsp;|&nbsp;
[📄 开源协议](#开源协议与免责声明)

</div>

<br/>

> [!CAUTION]
> **声明（使用前请阅读）**
> - 本项目仅用于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 自动化框架、图像识别与本地 Web 开发的**测试与学习研究**，与《Fate/Grand Order》官方无任何关联。
> - 使用自动化工具可能违反游戏服务条款，相关账号或设备风险请自行评估并承担；严禁用于商业用途。
> - 作者**随缘更新**，欢迎自行 **Fork** 后借助 AI 按个人需求定制或添加新功能。

> [!WARNING]
> **「小工具」页面目前尚未经过实机测试，请勿使用。**

---

## 📌 项目背景

FGO 社区在 Android 端已有 [FGA](https://github.com/Fate-Grand-Automata/FGA)，在 Windows 端也有 [BBchannel](https://github.com/xiaoruanmm/FGOautomation-BBchannel-) 等成熟工具；但在 Apple Silicon（M 系列芯片）Mac 上通过 PlayCover 运行国服 FGO 时，此前缺少原生适配的自动化与配队工具。

本项目基于 **MaaFramework** 与 PlayCover 的 **MaaTools** 接口，以本地 Web 控制台的形式提供自动刷本、羁绊配队计算与从者仓库管理，并支持打包为独立 `FGO-MAA.app`。

---

## ✨ 主要功能

| 模块 | 一句话说明 |
| :--- | :--- |
| ⚔️ **自动化战斗与智能助战** | 普通本 / 冠位战 / 冠位柱子战编队管理、作业导入、条件助战筛选与自动周回 |
| 🧮 **羁绊配队计算** | 结合国服羁绊加成公式与个人仓库自动计算最优羁绊阵容，并整理等价替补方案 |
| 🗂️ **从者仓库管理** | 内置国服离线图鉴，支持抓包响应与 Chaldea 数据自动导入，刷本结算自动回写羁绊 |

<blockquote>
<details>
<summary>点击展开查看功能细节</summary>

<br/>

- **⚔️ 自动化战斗与智能助战**
  - 支持普通关卡、冠位战、冠位柱子战三模式；编队预设与刷本局数/体力设置分开保存。
  - 支持导入 **Chaldea / Laplace 链接**、**FGA 指令串** 与 **YAML 剧本**，并可在网页内可视化编辑技能、换人、目标、宝具顺序与选卡策略。
  - 智能助战支持普通单礼装与冠位 4+4 双礼装备选、满破识别、主被动技能、宝具名、多形态灵基与星盘筛选；内置 23 张常用助战礼装模板，支持输入礼装名自动拉取或截图框选新增。
  - 内置苹果补体力（硬锁禁用圣晶石）、茶壶/风暴罐双态识别、满绊/满 9 绊停机、毫秒级急停与异常画面留证停机。

- **🧮 羁绊配队计算**
  - 采用 FGO 两步向下取整公式，支持冠位奖励位 `0 Cost`、冠位柱子战玛修 5★（`16 Cost`）、Extra I / Extra II 冠位分组与助战礼装自动选优。
  - 自动合并总羁绊相同的等价方案，按「助战可换 → 前后台可互换 → 从者可换 → 礼装可换」分组展示。

- **🗂️ 从者仓库管理**
  - 内置 452 名国服从者（含社区常用昵称、0→15 绊成长表）与 2546 张礼装离线库，支持联网一键同步 Atlas CN 新实装从者。
  - 统一「导入游戏数据」自动识别 **FGO 登录抓包响应**（含精确羁绊点数、上限与戴冠状态）与 **Chaldea JSON**；每局结算页自动识别并回写羁绊等级与升级所需经验。

</details>
</blockquote>

---

## 🛠️ 运行环境与配置教程

按以下 **3 个步骤** 依次完成即可使用。

### 步骤 1：💻 运行环境与 PlayCover / FGO 配置

#### 🔹 设备与系统
- **macOS（基于 arm 架构开发）**：仅适用于 **Apple Silicon（M 系列芯片）Mac**
- 测试开发环境：`macOS 27.3.1`

#### 🔹 安装 Forked PlayCover（MAA 适配版）
- 安装支持 MaaTools 的 PlayCover：[hguandl/PlayCover](https://github.com/hguandl/PlayCover)
- 或使用官方 PlayCover 4+ 搭配插件：[baislsl/maa-playcover-plugin](https://github.com/baislsl/maa-playcover-plugin)

#### 🔹 配置 FGO 国服（Bilibili 服）

1. **安装砸壳版 `.ipa`**
   - 请自行搜索并准备砸壳版 FGO 国服 `.ipa` 导入 PlayCover 安装（本仓库不提供 IPA 渠道推荐）。

2. **图像设置（必须严格为 16:9）**
   - 右键 FGO → **应用设置 → 图像**
   - 分辨率选择标准 **16:9 比例**（推荐 `1280×720` 或 2× `2560×1440`）
   - 避免出现蓝边、黑边或非 16:9 拉伸，否则点击坐标与助战/技能识别都会偏移失效。

3. **「绕过（Bypasses）」勾选项**
   - 右键 FGO → **应用设置 → 绕过**，勾选以下 4 项：
     - `PlayChain`
     - `越狱检测绕过`
     - `插入内省库`
     - `MaaTools`

4. **MaaTools 端口设置**
   - 默认端口为 `1717`。
   - 若同时运行明日方舟 MAA 等其他应用产生冲突，可改为 `1718` 等空闲端口（程序默认自动读取 FGO 窗口标题栏端口，也可在左侧「启动游戏」下方手动填写）。

5. **「插入内省库」导致应用无法打开（`-54` 报错）**
   - 开启「插入内省库」重签后会更新容器内本体的 `Info.plist`，但 PlayCover 外壳替身的 `Info.plist` 仍是旧副本，导致签名校验不一致而打不开。
   - 在「终端」执行一次以下命令同步 `Info.plist` 即可修复：
     ```bash
     cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist
     ```

---

### 步骤 2：🔐 macOS 必需权限与首次启动（必看）

#### 1️⃣ 屏幕录制权限（必须开启）
- 前往 **系统设置 → 隐私与安全性 → 录屏与系统录音**
- 勾选允许 **FGO-MAA**（若通过终端从源码启动，则勾选对应终端应用）
- 修改后需 **重启一次 App** 才会生效，否则截屏会黑屏或报错。

> [!IMPORTANT]
> **锁屏无法截图**：macOS 锁屏或息屏时系统会暂停窗口画面采集，导致无法正常截图。挂机刷本期间请保持亮屏并关闭自动锁屏（可将屏幕亮度调至最低）。

- **覆盖更新新版后需重新授权**：
  - 分享版使用临时签名（ad-hoc），macOS 会将录屏权限绑定在每次构建的文件哈希上。
  - 替换新版 `FGO-MAA.app` 后打开时大概率会再次弹出截屏权限请求，请先在「录屏与系统录音」列表中点 `-` 移除旧条目，再重新添加勾选并重启 App。

> [!TIP]
> **想一劳永逸免重复授权？** 可以直接复制下方提示词发给任意 AI 助手，按指引自行配置本机自签证书：
> ```text
> 我正在 Apple Silicon macOS 上使用通过 PyInstaller 打包的开源应用 FGO-MAA.app。每次更新临时签名（ad-hoc）的新版 App 后，系统设置里的「录屏与系统录音」权限都会失效，需要移除旧条目重新授权。请告诉我如何在 macOS 钥匙串中自建受信任的代码签名证书，并通过本机重打包或自动化脚本一劳永逸地保留录屏权限，给出详细步骤。
> ```

---

#### 2️⃣ 首次打开提示“已损坏 / 无法验证开发者”（Gatekeeper 拦截）
本工具仅为测试与学习使用，未包含 Apple 开发者付费证书，首次打开被 macOS 拦截属于正常情况。执行一次以下任一操作即可永久正常双击启动：

- **方式一（一键脚本）**：解压发布压缩包 `FGO-MAA-macOS-arm64.zip` 后，直接双击附带的 `首次使用-解除macOS隔离.command` 即可。

<br/>

- **方式二（手动终端命令）**：
  1. 按 `Command + 空格` 打开聚焦搜索，输入「终端」并回车打开；
  2. 粘贴以下命令（注意最后**保留一个空格**，先不要按回车）：
     ```bash
     xattr -dr com.apple.quarantine 
     ```
  3. 从访达中直接把 `FGO-MAA.app` 拖拽进终端窗口，终端会自动补全路径；
  4. 按回车执行（无报错输出即表示成功），回到访达双击 `FGO-MAA.app` 即可。

---

#### 3️⃣ 本地 Web 控制台说明
- 服务仅监听本机回环地址（`127.0.0.1` / `::1`），不可远程访问；个人数据均仅保存在本地。
- 刷新页面不会断开，关闭全部控制台标签页约 **4 秒** 后后台将自动停止并退出进程。

---

### 步骤 3：🚀 启动使用与数据存放

#### 📦 方式一：使用独立打包版 `FGO-MAA.app`（推荐）
1. 前往本仓库右侧 **Releases** 下载 `FGO-MAA-macOS-arm64.zip` 并解压到任意固定目录；
2. 完成 **步骤 2** 解除首次隔离并授予屏幕录制权限；
3. 双击 `FGO-MAA.app`，浏览器会自动打开本地控制台；
4. **选择个人数据保存位置**：首次启动会弹窗让你选择 `user_data/` 的位置（默认放在 App 同级目录，也可自定义到文稿或云盘）；后续随时可在「使用须知」页面底部点击 **「迁移个人数据位置」** 一键热迁移（原目录自动保留作备份）；
5. **升级与分享**：
   - 升级新版直接覆盖替换 `FGO-MAA.app`，个人数据不会丢失（覆盖更新后记得按步骤 2 重新更新录屏截屏权限）；
   - 分享给他人时只发 `FGO-MAA.app`，**切勿打包你的 `user_data/`**。

#### 🧑‍💻 方式二：从源码运行与自行打包

<blockquote>
<details>
<summary>点击展开：源码启动、前端开发、打包与测试命令</summary>

<br/>

> 仓库已附带编译好的前端静态文件（`src/fgo_maa/web/static/`），仅运行后端与 Web 控制台**无需安装 Node.js**。

**1. 克隆并启动（推荐 `uv`，需 Python 3.12+）**
```bash
git clone https://github.com/zhichao-1699/FGO-MAA-macOS-ver.git
cd FGO-MAA-macOS-ver

uv sync
uv run fgo-maa web
```
启动后访问 `http://127.0.0.1:8765`。

**2. 前端二次开发（仅改 `web/` 时需要 Node.js 20+）**
```bash
cd web
npm ci
npm run dev       # 本地热更新
npm run build     # 编译输出至 src/fgo_maa/web/static/
```

**3. 自行打包独立 `FGO-MAA.app`**
```bash
# 默认临时签名（ad-hoc）
uv run --group dev python scripts/build_app.py

# 指定本机自建代码签名证书
uv run --group dev python scripts/build_app.py --sign-identity "My-FGO-MAA-Sign"

# 生成分享压缩包（自动临时签名 + 附带解除隔离脚本）
uv run --group dev python scripts/build_app.py --sign-identity - --zip
```

**4. 运行检查与单元测试**
```bash
uv run --group dev ruff check src tests scripts/build_app.py
uv run --group dev pytest
```

**5. 目录结构**
```text
.
├── assets/                   # 720p 识别模板与 MaaFramework Pipeline 资源
├── database/master/          # 公开离线基础库（452 国服从者、2546 礼装、23 助战礼装模板）
├── scripts/                  # 打包脚本（build_app.py）与示例 YAML 剧本
├── src/fgo_maa/              # Python 后端、控制器、视觉识别、领域算法与静态前端
├── tests/                    # 单元测试
├── web/                      # React + TypeScript + Vite 前端源码
├── LICENSE                   # GNU GPL-3.0
└── pyproject.toml
```

</details>
</blockquote>

---

## 🤝 参考项目与致谢

| 项目 | 说明 |
| :--- | :--- |
| [MaaXYZ/MaaFramework](https://github.com/MaaXYZ/MaaFramework) | 核心图像识别与自动化执行框架 |
| [hguandl/PlayCover](https://github.com/hguandl/PlayCover) | Apple Silicon Mac 的 MAA 适配版 PlayCover |
| [baislsl/maa-playcover-plugin](https://github.com/baislsl/maa-playcover-plugin) | 官方 PlayCover 4+ 的 MaaTools 插件 |
| [Fate-Grand-Automata/FGA](https://github.com/Fate-Grand-Automata/FGA) | Android 端开源 FGO 自动化项目，参考了剧本指令格式与战斗流 |
| [xiaoruanmm/FGOautomation-BBchannel-](https://github.com/xiaoruanmm/FGOautomation-BBchannel-) | Windows 端开源 FGO 自动化项目，参考了进阶选卡策略与国服从者别名 |
| [chaldea-center/chaldea](https://github.com/chaldea-center/chaldea) | FGO 规划工具与 Laplace 模拟器，兼容其仓库数据与作业链接导入 |
| [Atlas Academy](https://apps.atlasacademy.io/db/) ([fgo-game-data-api](https://github.com/atlasacademy/fgo-game-data-api)) | 国服从者、礼装、御主礼装、指令纹章及羁绊成长表等开源数据 |

---

## ❓ 常见问题（FAQ）

<details>
<summary><strong>1. 运行时截屏黑屏、报错，或挂机一段时间后停机？</strong></summary>

- 检查 **系统设置 → 隐私与安全性 → 录屏与系统录音** 是否已勾选 `FGO-MAA`（覆盖更新新版后需先点 `-` 移除旧条目再重新勾选并重启）。
- 检查是否触发了 **macOS 自动锁屏或息屏**——锁屏时无法采集窗口画面，挂机期间请保持亮屏。
</details>

<details>
<summary><strong>2. 点击偏移或识别不到助战 / 指令卡？</strong></summary>

请确认 PlayCover 中 FGO 的分辨率严格设为 **16:9 比例**（推荐 `1280×720` 或 `2560×1440`），且画面两侧无蓝边/黑边。冷门或新活动助战礼装请在助战设置中按礼装名自动拉取或截图框选新增模板。
</details>

<details>
<summary><strong>3. 开启「插入内省库」后 FGO 打不开（报 -54 错误）？</strong></summary>

容器内 `Info.plist` 重签更新但外壳替身未同步，在终端执行一次：
```bash
cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist
```
</details>

<details>
<summary><strong>4. 同时运行其他 MAA 应用出现端口冲突？</strong></summary>

在 PlayCover → FGO 设置中把 `MaaTools` 端口改为 `1718` 等空闲端口；程序默认自动读窗口标题栏端口，也可在左侧「启动游戏」下方手动填写。
</details>

<details>
<summary><strong>5. 国服实装新从者后，抓包导入没显示？</strong></summary>

先在「从者仓库」页签点击「同步 Atlas CN 从者数据」更新图鉴，再重新导入抓包文件即可。
</details>

---

## 📄 开源协议与免责声明

- 本项目基于 **[GNU General Public License v3.0 (GPL-3.0)](./LICENSE)** 开源发布。
- 本仓库代码、文档与打包脚本均按“现状（AS IS）”提供，仅用于技术学习与自动化测试研究，不附带任何明示或暗示担保；项目中涉及的游戏名称、从者与礼装名称等相关数据归属原版权方所有。
