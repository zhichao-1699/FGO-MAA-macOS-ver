<div align="center">

# FGO-MAA

**面向 Apple Silicon macOS（PlayCover）的《Fate/Grand Order》国服自动化与配队工具**

[![Platform](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-0071e3?style=flat-square)](#运行环境与配置教程)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square)](#步骤-3启动使用与数据存放)
[![Core](https://img.shields.io/badge/Core-MaaFramework%205.x-2ea44f?style=flat-square)](https://github.com/MaaXYZ/MaaFramework)
[![Server](https://img.shields.io/badge/Server-FGO%20CN%20(Bilibili)-fb7299?style=flat-square)](#步骤-1运行环境与-playcover--fgo-配置)
[![License: GPL v3](https://img.shields.io/badge/License-GPL--3.0-blue?style=flat-square)](./LICENSE)

[项目背景](#项目背景) · [主要功能](#主要功能) · [配置与使用教程](#运行环境与配置教程) · [参考项目](#参考项目与致谢) · [常见问题](#常见问题faq) · [开源协议](#开源协议与免责声明)

</div>

> [!CAUTION]
> **测试与学习用途声明（使用前请务必阅读）**
>
> 本项目仅作为 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 自动化框架、图像识别与本地 Web 开发的**学习与测试研究**项目开源，与《Fate/Grand Order》官方（TYPE-MOON / Lasengle / Aniplex / Bilibili）无任何关联。
> - 本项目**不提供、不分发**任何游戏 `.ipa` 安装包或游戏受版权保护的资源。
> - 使用自动化脚本可能违反游戏服务条款，由此产生的一切账号或设备风险均由使用者自行承担。
> - 严禁用于任何商业用途、代肝盈利或违规行为。

---

## 项目背景

FGO 社区在 Android 端已有 [FGA](https://github.com/Fate-Grand-Automata/FGA)，在 Windows 端也有 [BBchannel](https://github.com/xiaoruanmm/FGOautomation-BBchannel-) 等成熟工具；但在 Apple Silicon（M 系列芯片）Mac 上，通过 PlayCover 运行国服 FGO 时一直缺少一套原生适配的自动化与配队工具。

本项目基于 **MaaFramework** 与 PlayCover 的 **MaaTools** 接口，以本地 Web 控制台的形式实现刷本自动化、羁绊配队计算与从者仓库管理，并支持打包为独立 `FGO-MAA.app`。

---

## 主要功能

| 模块 | 简介 |
| :--- | :--- |
| **自动化战斗与智能助战** | 支持普通本 / 冠位战 / 冠位柱子战的编队管理、作业导入、条件助战筛选与自动周回 |
| **羁绊配队计算** | 基于国服羁绊加成公式与个人仓库自动求解最优羁绊阵容，并汇总等价替补方案 |
| **从者仓库管理** | 内置国服离线图鉴，支持抓包响应与 Chaldea 数据自动识别导入，刷本结算自动回写羁绊 |

<details>
<summary><strong>点击展开查看各模块功能细节</strong></summary>

1. **自动化战斗与智能助战**
   - **三模式支持**：覆盖普通关卡、冠位战与冠位柱子战；编队预设与刷本局数/体力道具设置解耦保存。
   - **多格式作业导入**：支持直接导入 Chaldea / Laplace 链接、FGA 指令串与 YAML 剧本，也可在网页内可视化编排技能、换人、目标指定、宝具顺序、发牌条件技能与暴击选卡策略。
   - **智能助战筛选**：支持普通单礼装与冠位战 4+4 双礼装备选（通常位与奖励位同时命中），支持满破识别、主被动技能、宝具名、多形态灵基与星盘筛选；内置 23 张常用助战礼装模板，支持输入礼装名自动拉取或截图框选扩展。
   - **刷本统筹与安全保护**：支持苹果补体力（代码层硬锁禁用圣晶石）、茶壶/风暴罐双态识别与配额归零关闭、满绊/满 9 绊停机、毫秒级急停、异常画面留证停机与防卡死看门狗。
2. **羁绊配队计算**
   - 覆盖普通本 / 冠位战 / 冠位柱子战，采用 FGO 两步向下取整公式，精准处理冠位奖励位 `0 Cost`、冠位柱子战玛修 5★（`16 Cost`）、Extra I / Extra II 冠位分组与助战礼装自动选优。
   - 自动归并总羁绊相同的等价解，并按「助战等价礼装 → 前后台可互换 → 等价从者 → 自出礼装平替」分类展示。
3. **从者仓库管理**
   - 内置 452 名国服从者（含社区常用昵称、0→15 绊成长表）与 2546 张礼装离线数据，支持联网一键同步 Atlas CN 新实装从者。
   - 统一「导入游戏数据」入口自动识别 **FGO 登录抓包响应**（解析精确羁绊点数、上限与戴冠状态）和 **Chaldea 导出 JSON**；结算页自动识别羁绊等级与升级所需经验并回写仓库。

</details>

---

## 运行环境与配置教程

按以下 3 个步骤依次完成配置即可开始使用。

### 步骤 1：运行环境与 PlayCover / FGO 配置

1. **设备与系统**
   - `macOS`（基于 arm 架构开发），**仅适用于 Apple Silicon（M 系列芯片）Mac**，测试开发环境为 `macOS 27.3.1`。
2. **安装 Forked PlayCover（MAA 适配版）**
   - 安装支持 MaaTools 的 PlayCover：[hguandl/PlayCover](https://github.com/hguandl/PlayCover)（或官方 PlayCover 4+ 搭配插件 [baislsl/maa-playcover-plugin](https://github.com/baislsl/maa-playcover-plugin)）。
3. **配置 FGO 国服（Bilibili 服）**
   1. **安装砸壳版 `.ipa`**：自行准备砸壳版 FGO 国服 `.ipa` 文件并导入 PlayCover 安装（IPA 仓库请自行搜索，本项目不提供来源推荐）。
   2. **图像设置（必须严格为 16:9 分辨率）**：在 PlayCover 中右键 FGO → **应用设置 → 图像**，选择标准 **16:9 比例**分辨率（推荐 `1280×720` 或 2× `2560×1440`），避免产生蓝边、黑边或非 16:9 拉伸，否则点击坐标与助战/技能识别都会偏移失效。
   3. **「绕过（Bypasses）」勾选项**：在 **应用设置 → 绕过** 中开启以下 4 项：
      `PlayChain`、`越狱检测绕过`、`插入内省库`、`MaaTools`。
   4. **MaaTools 端口设置**：默认端口为 `1717`；若同时运行明日方舟 MAA 等其他应用造成端口冲突，可修改为 `1718` 等空闲端口（本工具默认自动读取 FGO 窗口标题栏中的端口，也可在左侧栏「启动游戏」下方手动填写）。
   5. **「插入内省库」导致应用无法打开（`-54` 报错）**：开启「插入内省库」重签后会更新容器内本体的 `Info.plist`，但 PlayCover 外壳替身的 `Info.plist` 仍是旧副本，导致签名校验不一致而无法打开。在「终端」中执行一次以下命令同步 `Info.plist` 即可修复：
      ```bash
      cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist
      ```

---

### 步骤 2：macOS 必需权限与首次启动（必看）

#### 1. 屏幕录制权限（必须开启）
- 前往 **系统设置 → 隐私与安全性 → 录屏与系统录音**，勾选允许 **FGO-MAA**（若通过终端从源码运行，则勾选对应终端应用）。开启或修改权限后需**重启一次 App** 才会生效；未授权会导致截屏黑屏或报错。

> [!IMPORTANT]
> **锁屏注意事项**：macOS 锁屏或息屏时系统会暂停窗口画面采集，导致无法正常截图。挂机刷本期间请保持亮屏并关闭自动锁屏（可将屏幕亮度调至最低）。

- **覆盖更新新版后需重新授权**：对外分享版使用临时签名（ad-hoc），macOS 会把录屏权限绑定在每次构建的文件哈希上。替换新版 `FGO-MAA.app` 后若无法截屏，请先在「录屏与系统录音」列表中点减号 `-` 移除旧条目，再重新添加勾选并重启 App。

<details>
<summary><strong>免重复授权教程（非必须，点击展开完整步骤）</strong></summary>

如果希望以后覆盖升级新版 `FGO-MAA.app` 时无需反复重新勾选录屏权限，可以在本机「钥匙串访问」中创建一个永久自签证书（前 4 步仅需做一次）：

1. 打开 macOS 自带的 **钥匙串访问（Keychain Access）**；
2. 顶部菜单栏点击 **钥匙串访问 → 证书助理 → 创建证书...**；
3. 名称自定义（例如 `My-FGO-MAA-Sign`），身份类型选 **自签名根证书**，证书类型选 **代码签名**，点击「创建」完成；
4. 在左侧「登录」→ 顶部「我的证书」中双击刚创建的证书，展开 **信任**，将 **代码签名** 改为 **始终信任** 并输入开机密码确认；
5. 以后每次拿到新版 `FGO-MAA.app`，在「终端」中输入以下命令（注意末尾保留一个空格，证书名按你上面填的修改），把 `FGO-MAA.app` 拖入终端窗口后按回车：
   ```bash
   codesign --force --deep --sign "My-FGO-MAA-Sign" /path/to/FGO-MAA.app
   ```
   首次签完重授一次录屏权限，后续升级新版照此签一下即可自动保留权限。

</details>

#### 2. 首次打开提示“已损坏 / 无法验证开发者”（Gatekeeper 拦截）
本工具仅为测试与学习使用，未包含 Apple 开发者付费证书，首次打开被 macOS 拦截属于正常情况。执行以下任一操作解除隔离属性后即可永久正常双击启动：

- **方式一（一键脚本）**：若下载的是分享压缩包（`FGO-MAA-macOS-arm64.zip`），解压后直接双击附带的 `首次使用-解除macOS隔离.command` 即可自动解除隔离并启动。
- **方式二（手动终端命令）**：
  1. 按 `Command + 空格` 打开聚焦搜索，输入「终端」并回车打开；
  2. 在终端中输入以下命令（注意最后保留一个空格，先不要按回车）：
     ```bash
     xattr -dr com.apple.quarantine 
     ```
  3. 从访达中直接把 `FGO-MAA.app` 拖拽进终端窗口，终端会自动补全完整路径；
  4. 按回车执行（无报错输出即表示成功），回到访达双击 `FGO-MAA.app` 即可打开。

#### 3. 本地 Web 控制台与自动退出机制
- 服务仅监听本机回环地址（`127.0.0.1` / `::1`），不可远程访问；抓包导入与仓库数据均仅存储在本地，不上传任何数据。
- 刷新页面不会断开，关闭全部控制台标签页约 4 秒后后台将自动停止并优雅退出进程。

---

### 步骤 3：启动使用与数据存放

#### 方式一：使用独立打包版 `FGO-MAA.app`（推荐）
1. 将 `FGO-MAA.app` 放到任意固定目录，按步骤 2 解除首次隔离并授予屏幕录制权限；
2. 双击 `FGO-MAA.app`，浏览器会自动打开本地控制台；
3. **首次启动选择个人数据位置**：程序会弹窗询问个人数据（`user_data/`，存放从者仓库、编队预设、刷本配置、运行记录与自建礼装模板）的保存路径，默认放在 `FGO-MAA.app` 同级目录，也可以点击「在访达中选择文件夹...」自行指定其他路径（如文稿或云盘同步目录）。
4. **后续迁移、升级与分享**：
   - 随时可在控制台「使用须知」最底部的「当前实例数据路径校验」中点击 **「迁移个人数据位置」**，自动安全拷贝并热切换（原目录文件会完整保留作为备份，不会静默删除）；
   - 升级新版直接覆盖替换 `FGO-MAA.app` 即可，个人数据不会丢失；
   - 分享给他人时只发 `FGO-MAA.app`，**切勿打包自己的 `user_data/`**。

#### 方式二：从源码运行与自行打包（开发者向）

<details>
<summary><strong>点击展开：源码运行、前端开发、测试与打包命令</strong></summary>

> 本仓库已随源码附带预编译好的前端静态资源（`src/fgo_maa/web/static/`），仅运行后端与 Web 控制台**无需安装 Node.js**。

**1. 克隆仓库并启动（推荐 `uv`，需 Python 3.12+）**
```bash
git clone https://github.com/zhichao-1699/FGO-automation-from-MAA-framework.git
cd FGO-automation-from-MAA-framework

uv sync
uv run fgo-maa web
```
启动后在浏览器打开 `http://127.0.0.1:8765`。

**2. 前端二次开发（仅修改 `web/` 时需要 Node.js 20+）**
```bash
cd web
npm ci
npm run dev       # 本地热更新调试
npm run build     # 重新编译输出至 src/fgo_maa/web/static/
```

**3. 自行打包独立 `FGO-MAA.app`**
```bash
# 默认生成临时签名（ad-hoc）独立 App
uv run --group dev python scripts/build_app.py

# 使用本机自建代码签名证书打包（升级重打包免重复授录屏权限）
uv run --group dev python scripts/build_app.py --sign-identity "My-FGO-MAA-Sign"

# 生成对外分享压缩包（自动使用临时签名并附带解除隔离脚本）
uv run --group dev python scripts/build_app.py --sign-identity - --zip
```

**4. 运行代码检查与单元测试**
```bash
uv run --group dev ruff check src tests scripts/build_app.py
uv run --group dev pytest
```

**5. 仓库目录结构**
```text
.
├── assets/                   # 720p 游戏界面模板与 MaaFramework Pipeline 资源
├── database/master/          # 公开离线基础库（452 国服从者、2546 礼装、23 助战礼装模板）
├── scripts/                  # 打包脚本（build_app.py）与示例 YAML 剧本
├── src/fgo_maa/
│   ├── agent/                # MaaFramework 自定义动作（战斗、助战、回体）
│   ├── controllers/          # PlayCover / ScreenCaptureKit / MaaTools 通道与启动器
│   ├── domain/               # 纯业务逻辑（剧本 IR、选卡、助战、仓库、羁绊配队）
│   ├── engine/               # 运行器与本地统计库
│   ├── hooks/                # 异常守卫、茶壶/风暴罐、羁绊监控与事件总线
│   ├── importers/            # Chaldea Laplace / FGA / YAML 剧本导入器
│   ├── vision/               # Apple Vision 离线 OCR、指令卡解析、助战扫描
│   └── web/                  # FastAPI 后端、桌面生命周期、存储管理与静态前端
├── tests/                    # 单元测试
├── web/                      # React + TypeScript + Vite + Tailwind CSS 前端源码
├── LICENSE                   # GNU GPL-3.0
└── pyproject.toml
```

</details>

---

## 参考项目与致谢

本项目在底层框架、协议适配、业务逻辑与游戏数据方面参考或使用了以下开源项目与社区资源：

| 项目 | 说明 |
| :--- | :--- |
| [MaaXYZ/MaaFramework](https://github.com/MaaXYZ/MaaFramework) | 核心图像识别与自动化执行框架 |
| [hguandl/PlayCover](https://github.com/hguandl/PlayCover) | 面向 Apple Silicon Mac 的 MAA 适配版 PlayCover |
| [baislsl/maa-playcover-plugin](https://github.com/baislsl/maa-playcover-plugin) | 官方 PlayCover 4+ 的 MaaTools 插件 |
| [Fate-Grand-Automata/FGA](https://github.com/Fate-Grand-Automata/FGA) | Android 端开源 FGO 自动化项目，参考了剧本指令格式与战斗流设计 |
| [xiaoruanmm/FGOautomation-BBchannel-](https://github.com/xiaoruanmm/FGOautomation-BBchannel-) | Windows 端开源 FGO 自动化项目，参考了进阶选卡策略与国服从者别名体系 |
| [chaldea-center/chaldea](https://github.com/chaldea-center/chaldea) | FGO 规划工具与 Laplace 模拟器，兼容其仓库数据与作业链接导入 |
| [Atlas Academy](https://apps.atlasacademy.io/db/) ([fgo-game-data-api](https://github.com/atlasacademy/fgo-game-data-api)) | 提供国服从者、礼装、御主礼装、指令纹章及羁绊成长表等开源数据 |

---

## 常见问题（FAQ）

<details>
<summary><strong>1. 运行时截屏黑屏、报错，或挂机一段时间后停机？</strong></summary>

- 先检查 **系统设置 → 隐私与安全性 → 录屏与系统录音** 是否已勾选 `FGO-MAA`（覆盖更新新版后需先点 `-` 移除旧条目再重新添加并重启 App）。
- 检查是否触发了 **macOS 自动锁屏或息屏**——锁屏状态下系统无法采集窗口画面，挂机期间请保持亮屏。
</details>

<details>
<summary><strong>2. 点击位置偏移，或者识别不到助战和指令卡？</strong></summary>

请确认 PlayCover 中 FGO 的图像分辨率严格为 **16:9 比例**（推荐 `1280×720` 或 `2560×1440`），且画面两侧无蓝边/黑边。冷门或新活动助战礼装请在助战设置中通过礼装名一键拉取或截图框选生成模板。
</details>

<details>
<summary><strong>3. 开启「插入内省库」后 FGO 打不开（报 -54 错误）？</strong></summary>

因重签更新了容器内本体 `Info.plist` 而外壳替身未同步，在终端执行一次：
```bash
cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist
```
</details>

<details>
<summary><strong>4. 同时运行其他 MAA 应用导致端口冲突怎么办？</strong></summary>

在 PlayCover → FGO 应用设置中将 `MaaTools` 端口改为 `1718` 等空闲端口；程序默认自动读取窗口标题栏端口，也可在左侧栏「启动游戏」下方手动填写。
</details>

<details>
<summary><strong>5. 国服实装新从者后，抓包导入没显示？</strong></summary>

先在「从者仓库」页签点击「同步 Atlas CN 从者数据」拉取最新图鉴，再重新导入抓包文件即可。
</details>

---

## 开源协议与免责声明

- 本项目基于 **[GNU General Public License v3.0 (GPL-3.0)](./LICENSE)** 开源发布。
- 本仓库代码、文档与脚本均按“现状（AS IS）”提供，仅用于技术学习与自动化测试研究，不附带任何明示或暗示担保；项目中涉及的游戏名称、从者与礼装名称等相关数据归属原版权方所有。
