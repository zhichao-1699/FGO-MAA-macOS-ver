import {
  BookOpen,
  Check,
  Copy,
  Cpu,
  ExternalLink,
  FolderInput,
  FolderOpen,
  ShieldAlert,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { StorageInfo, StorageMigrateResponse } from '../types';
import { StorageSetupModal } from './StorageSetupModal';

const PROJECT_GITHUB_URL = 'https://github.com/zhichao-1699/FGO-automation-from-MAA-framework';
const PLAYCOVER_MAA_URL = 'https://github.com/hguandl/PlayCover';
const PLAYCOVER_PLUGIN_URL = 'https://github.com/baislsl/maa-playcover-plugin';

const CMD_FIX_ALIAS =
  'cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist';
const CMD_QUARANTINE = 'xattr -dr com.apple.quarantine ';
const CMD_RESIGN_APP = 'codesign --force --deep --sign "My-FGO-MAA-Sign" ';

interface Props {
  storage?: StorageInfo | null;
  isRunBusy?: boolean;
  onStorageMigrated?: (res: StorageMigrateResponse) => void;
  onNotify?: (msg: string, isError?: boolean) => void;
}

export function GuideTab({
  storage: propStorage = null,
  isRunBusy = false,
  onStorageMigrated,
  onNotify,
}: Props) {
  const [localStorageInfo, setLocalStorageInfo] = useState<StorageInfo | null>(propStorage);
  const [copiedKey, setCopiedKey] = useState<string>('');
  const [migrateOpen, setMigrateOpen] = useState(false);

  const storage = propStorage ?? localStorageInfo;

  useEffect(() => {
    if (propStorage) {
      setLocalStorageInfo(propStorage);
      return;
    }
    api
      .getStorageInfo()
      .then((info) => setLocalStorageInfo(info))
      .catch(() => {});
  }, [propStorage]);

  const servantCount = storage?.master_meta?.servant_count ?? 452;
  const equipCount = storage?.master_meta?.equip_count ?? 2546;

  const copyCommand = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((cur) => (cur === key ? '' : cur));
      }, 2000);
      onNotify?.('已复制命令到剪贴板');
    } catch {
      onNotify?.('复制失败，请手动选中命令复制', true);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 pb-10">
      {/* Header */}
      <div className="panel-card rounded-2xl px-6 py-5">
        <div className="flex items-center gap-2.5">
          <BookOpen className="h-5 w-5 text-sky-400" />
          <h2 className="text-xl font-bold tracking-tight text-[var(--text-primary)]">使用须知</h2>
        </div>
        <p className="mt-2 flex flex-wrap items-center gap-1.5 text-sm text-[var(--text-secondary)]">
          <span>GitHub 仓库：</span>
          <a
            href={PROJECT_GITHUB_URL}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 font-mono text-sky-300 underline decoration-sky-400/50 underline-offset-2 hover:text-sky-200"
          >
            {PROJECT_GITHUB_URL}
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </p>
      </div>

      {/* 1. 运行环境与软件需求 */}
      <section className="panel-card rounded-2xl p-6">
        <div className="flex items-center gap-2 text-base font-bold text-amber-300">
          <Cpu className="h-4.5 w-4.5" />
          <span>1. 运行环境与软件需求</span>
        </div>

        <div className="mt-4 divide-y divide-white/10">
          {/* 设备与系统 */}
          <div className="py-4 first:pt-0">
            <div className="border-l-2 border-sky-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                设备与系统 · macOS（基于 arm 架构开发）
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                仅适用于 M 系列芯片 Mac，测试开发环境为{' '}
                <code className="font-mono text-amber-300">macOS 27.3.1</code>。
              </p>
            </div>
          </div>

          {/* 软件需求 · Forked PlayCover */}
          <div className="py-4">
            <div className="border-l-2 border-sky-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                软件需求 · Forked PlayCover（MAA 适配版）
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                需安装 MAA 适配版 PlayCover：
                <a
                  href={PLAYCOVER_MAA_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="mx-1 inline-flex items-center gap-0.5 text-sky-300 underline decoration-sky-400/50 underline-offset-2 hover:text-sky-200"
                >
                  hguandl/PlayCover
                  <ExternalLink className="h-3 w-3" />
                </a>
                （或官方 PlayCover 4+ 配合插件{' '}
                <a
                  href={PLAYCOVER_PLUGIN_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-0.5 text-sky-300 underline decoration-sky-400/50 underline-offset-2 hover:text-sky-200"
                >
                  maa-playcover-plugin
                  <ExternalLink className="h-3 w-3" />
                </a>
                ）。
              </p>
            </div>
          </div>

          {/* 软件需求 · FGO 国服 */}
          <div className="py-4 last:pb-0">
            <div className="border-l-2 border-amber-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                软件需求 · FGO 国服（Bilibili 服）
              </div>
              <ol className="mt-2.5 list-decimal space-y-3 pl-5 text-sm leading-relaxed text-[var(--text-secondary)]">
                <li>
                  <strong className="text-[var(--text-primary)]">安装砸壳版 FGO 的 IPA：</strong>
                  请自行准备砸壳版 FGO 国服 <code className="text-sky-300">.ipa</code>{' '}
                  文件并导入 PlayCover 安装（IPA 仓库请自行搜索，本工具不提供来源推荐）。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">
                    图像设置（必须严格为 16:9 分辨率）：
                  </strong>
                  安装完成后在 PlayCover 中右键 FGO →{' '}
                  <strong className="text-[var(--text-primary)]">应用设置 → 图像</strong>
                  ，选择标准 <strong className="text-rose-300">16:9 比例</strong>分辨率（推荐{' '}
                  <code className="text-amber-300">1280×720</code> 或 2×{' '}
                  <code className="text-amber-300">2560×1440</code>
                  ），并避免启用会产生蓝边、黑边或拉伸偏移的非 16:9 自定义比例，否则坐标点击与助战/技能识别都会偏移失效。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">「绕过」勾选项：</strong>
                  在 <strong className="text-[var(--text-primary)]">应用设置 → 绕过</strong>{' '}
                  中开启以下选项：<code className="text-sky-300">PlayChain</code>、
                  <code className="text-sky-300">越狱检测绕过</code>、
                  <code className="text-sky-300">插入内省库</code>、
                  <code className="text-amber-300">MaaTools</code>。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">MaaTools 端口设置：</strong>
                  默认端口为 <code className="text-amber-300">1717</code>
                  ；若同时运行明日方舟 MAA 等其他应用产生端口冲突，可在上述设置中修改为{' '}
                  <code className="text-amber-300">1718</code>{' '}
                  等空闲端口。本工具默认自动识别 FGO 窗口标题栏中的端口，也可在左侧「启动游戏」下方手动填写。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">
                    「插入内省库」导致应用替身无法打开（-54 报错）：
                  </strong>
                  开启「插入内省库」重签后，PlayCover 默认注入到启动台 / 应用程序的替身图标可能因{' '}
                  <code className="text-sky-300">Info.plist</code> 权限失效无法打开。可任选以下简单方式解决：
                  <ul className="mt-1.5 list-disc space-y-1.5 pl-5">
                    <li>
                      <strong className="text-emerald-300">最省心方式：</strong>
                      直接使用本工具左下角 <strong className="text-[var(--text-primary)]">「启动游戏」</strong>{' '}
                      按钮（或从 PlayCover 主界面点击启动），会自动绕过损坏替身并一路点进主界面；
                    </li>
                    <li>
                      <strong className="text-[var(--text-primary)]">一键修复替身图标：</strong>
                      若仍习惯从启动台或访达图标启动，点击下方复制命令并在「终端」中粘贴回车执行一次即可修复：
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-white/10 bg-black/35 px-3 py-2">
                        <code className="min-w-0 flex-1 break-all font-mono text-xs text-sky-300">
                          {CMD_FIX_ALIAS}
                        </code>
                        <button
                          type="button"
                          onClick={() => void copyCommand('fix_alias', CMD_FIX_ALIAS)}
                          className="inline-flex shrink-0 items-center gap-1 rounded-md border border-sky-400/40 bg-sky-500/15 px-2.5 py-1 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25"
                        >
                          {copiedKey === 'fix_alias' ? (
                            <>
                              <Check className="h-3.5 w-3.5 text-emerald-300" />
                              已复制
                            </>
                          ) : (
                            <>
                              <Copy className="h-3.5 w-3.5" />
                              复制命令
                            </>
                          )}
                        </button>
                      </div>
                    </li>
                  </ul>
                </li>
              </ol>
            </div>
          </div>
        </div>
      </section>

      {/* 2. macOS 必需权限与首次启动 */}
      <section className="panel-card rounded-2xl p-6">
        <div className="flex items-center gap-2 text-base font-bold text-rose-300">
          <ShieldAlert className="h-4.5 w-4.5" />
          <span>2. macOS 必需权限与首次启动（必看）</span>
        </div>

        <div className="mt-4 divide-y divide-white/10">
          {/* 屏幕录制权限 */}
          <div className="py-4 first:pt-0">
            <div className="border-l-2 border-rose-400/80 pl-3.5 space-y-2.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                屏幕录制权限 — 必须开启
              </div>
              <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
                前往 <strong className="text-[var(--text-primary)]">系统设置 → 隐私与安全性 → 录屏与系统录音</strong>
                ，勾选允许 <strong className="text-amber-300">FGO-MAA</strong>
                （若通过终端源码启动，则勾选对应终端应用）。开启或重新勾选后需重启一次 App 才会生效；未授权会导致截屏黑屏或报错。
              </p>

              <ul className="list-disc space-y-3 pl-5 text-sm leading-relaxed text-[var(--text-secondary)]">
                <li>
                  <strong className="text-[var(--text-primary)]">覆盖更新新版后需重新授权：</strong>
                  分享版使用临时签名（ad-hoc），macOS 会把录屏权限绑定在每次构建的文件哈希上。替换新版{' '}
                  <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                  后若无法截屏，请先在「录屏与系统录音」列表中点减号移除旧条目，再重新添加勾选并重启 App。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">免重复授权教程（非必须）：</strong>
                  若希望以后每次覆盖更新新版 App 后无需反复重新勾选录屏权限，可在「钥匙串访问」中创建一个本机永久自签证书（仅需建一次）：
                  <ol className="mt-2 list-decimal space-y-1.5 pl-5">
                    <li>
                      打开 macOS 自带的 <strong className="text-[var(--text-primary)]">钥匙串访问（Keychain Access）</strong>；
                    </li>
                    <li>
                      顶部菜单栏点击{' '}
                      <strong className="text-[var(--text-primary)]">钥匙串访问 → 证书助理 → 创建证书...</strong>；
                    </li>
                    <li>
                      名称自定义（例如 <code className="text-amber-300">My-FGO-MAA-Sign</code>
                      ），身份类型选 <strong className="text-[var(--text-primary)]">自签名根证书</strong>
                      ，证书类型选 <strong className="text-[var(--text-primary)]">代码签名</strong>
                      ，点击「创建」完成；
                    </li>
                    <li>
                      在左侧「登录」→ 顶部「我的证书」中双击刚创建的证书，展开{' '}
                      <strong className="text-[var(--text-primary)]">信任</strong>，将{' '}
                      <strong className="text-[var(--text-primary)]">代码签名</strong> 改为{' '}
                      <strong className="text-[var(--text-primary)]">始终信任</strong> 并输入开机密码确认。
                    </li>
                  </ol>
                  <div className="mt-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                    建好证书后，每次拿到新版 <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                    只需在终端执行一次重签（命令末尾留空格后把 App 拖入终端再回车，证书名按你上面填的修改）；首次签完重授一次权限，后续升级都会自动保留：
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-white/10 bg-black/35 px-3 py-2">
                      <code className="min-w-0 flex-1 break-all font-mono text-xs text-sky-300">
                        {CMD_RESIGN_APP}
                      </code>
                      <button
                        type="button"
                        onClick={() => void copyCommand('resign_app', CMD_RESIGN_APP)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-md border border-sky-400/40 bg-sky-500/15 px-2.5 py-1 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25"
                      >
                        {copiedKey === 'resign_app' ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-emerald-300" />
                            已复制
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" />
                            复制命令
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                </li>
              </ul>
            </div>
          </div>

          {/* 首次打开 Gatekeeper 拦截 */}
          <div className="py-4">
            <div className="border-l-2 border-amber-400/80 pl-3.5 space-y-2.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                首次打开提示“已损坏 / 无法验证开发者”（Gatekeeper 拦截）
              </div>
              <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
                本工具仅为测试使用，未包含 Apple 开发者证书，故首次打开可能会被 macOS
                拦截，属于正常情况。只需执行一次以下任一操作，之后即可永久正常双击启动：
              </p>
              <ul className="list-disc space-y-2.5 pl-5 text-sm leading-relaxed text-[var(--text-secondary)]">
                <li>
                  <strong className="text-[var(--text-primary)]">方式一（一键脚本）：</strong>
                  若你下载的是分享压缩包（<code className="text-sky-300">FGO-MAA-macOS-arm64.zip</code>
                  ），解压后直接双击附带的{' '}
                  <code className="text-amber-300">首次使用-解除macOS隔离.command</code>{' '}
                  即可自动解除隔离并启动；
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">方式二（手动终端命令，推荐）：</strong>
                  <ol className="mt-1.5 list-decimal space-y-1.5 pl-5">
                    <li>
                      按 <code className="text-amber-300">Command + 空格</code> 打开聚焦搜索，输入「终端」并回车打开；
                    </li>
                    <li>
                      在终端中粘贴以下命令（注意最后保留一个空格，先不要按回车）：
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-white/10 bg-black/35 px-3 py-2">
                        <code className="min-w-0 flex-1 break-all font-mono text-xs text-sky-300">
                          {CMD_QUARANTINE}
                        </code>
                        <button
                          type="button"
                          onClick={() => void copyCommand('quarantine', CMD_QUARANTINE)}
                          className="inline-flex shrink-0 items-center gap-1 rounded-md border border-sky-400/40 bg-sky-500/15 px-2.5 py-1 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25"
                        >
                          {copiedKey === 'quarantine' ? (
                            <>
                              <Check className="h-3.5 w-3.5 text-emerald-300" />
                              已复制
                            </>
                          ) : (
                            <>
                              <Copy className="h-3.5 w-3.5" />
                              复制命令
                            </>
                          )}
                        </button>
                      </div>
                    </li>
                    <li>
                      从访达中直接把 <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                      拖拽进终端窗口，终端会自动补全完整路径；
                    </li>
                    <li>
                      按下回车键执行（无报错输出即表示成功），回到访达正常双击{' '}
                      <code className="text-[var(--text-primary)]">FGO-MAA.app</code> 即可。
                    </li>
                  </ol>
                </li>
              </ul>
            </div>
          </div>

          {/* Web 控制台与自动退出 */}
          <div className="py-4 last:pb-0">
            <div className="border-l-2 border-emerald-400/80 pl-3.5 space-y-1.5">
              <div className="text-[15px] font-semibold text-emerald-300">
                本 App 基于 Web 控制台使用，关闭浏览器自动退出
              </div>
              <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
                仅支持本机回环地址（<code className="text-sky-300">127.0.0.1</code> /{' '}
                <code className="text-sky-300">::1</code>
                ），不可远程访问；抓包导入与仓库数据均仅存储在本地，不上传任何隐私数据。刷新页面不会断开，关闭全部控制台标签页约
                4 秒后后台将自动停止并退出进程。
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 3. 数据保存与 App 升级 */}
      <section className="panel-card rounded-2xl p-6">
        <div className="flex items-center gap-2 text-base font-bold text-sky-300">
          <FolderOpen className="h-4.5 w-4.5" />
          <span>3. 数据保存与 App 升级</span>
        </div>

        <div className="mt-4 divide-y divide-white/10">
          <div className="py-4 first:pt-0">
            <div className="border-l-2 border-sky-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                内置基础数据 · {servantCount} 名国服从者 · {equipCount} 张礼装
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                内置国服从者图鉴（含社区昵称与 0→15 羁绊成长表）、礼装图鉴与 23 张常用助战礼装识别模板，首次打开即用；国服实装新从者后可在「从者仓库」联网一键更新并自动持久化。
              </p>
            </div>
          </div>

          <div className="py-4">
            <div className="border-l-2 border-amber-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                个人数据存放 · 默认 App 同目录 <code className="font-mono text-amber-300">user_data/</code>（支持自定义与一键迁移）
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                从者仓库、编队预设、刷本配置、运行记录与自建助战礼装模板均独立保存在个人数据目录中。首次启动时可选择默认保存在{' '}
                <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                同级目录或自行指定其他路径；后续随时可在下方「当前实例数据路径校验」中一键迁移并自动更新链接，无需重启。
              </p>
            </div>
          </div>

          <div className="py-4 last:pb-0">
            <div className="border-l-2 border-emerald-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                升级与分享方式 · 直接覆盖替换 <code className="font-mono text-sky-300">FGO-MAA.app</code>
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                升级新版直接覆盖替换 <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                即可，个人数据不会丢失；分享给他人时只发{' '}
                <code className="text-[var(--text-primary)]">FGO-MAA.app</code>，切勿打包你的{' '}
                <code className="text-rose-300">user_data/</code>。
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Live Storage Paths & Migration */}
      {storage && (
        <section className="panel-card rounded-2xl p-5">
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
            当前实例数据路径校验
          </div>
          <div className="mt-2.5 grid gap-3 text-xs md:grid-cols-2">
            <div className="panel-subtle rounded-xl px-3.5 py-3">
              <div className="text-[var(--text-muted)]">基础数据目录</div>
              <div className="mt-1 break-all font-mono text-xs text-sky-300">
                {storage.master_db_dir}
              </div>
            </div>
            <div className="panel-subtle flex flex-col justify-between gap-2.5 rounded-xl px-3.5 py-3">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-muted)]">个人专属数据目录（可备份）</span>
                  <button
                    type="button"
                    disabled={isRunBusy}
                    onClick={() => setMigrateOpen(true)}
                    title={isRunBusy ? '自动刷本运行中，停机后可迁移数据目录' : '迁移或更改个人数据目录位置'}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-amber-400/50 bg-amber-500/15 px-2.5 py-1 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-40"
                  >
                    <FolderInput className="h-3.5 w-3.5" />
                    迁移个人数据位置
                  </button>
                </div>
                <div className="mt-1 break-all font-mono text-xs text-amber-300">
                  {storage.user_data_dir}
                </div>
              </div>
            </div>
          </div>
        </section>
      )}

      {storage && (
        <StorageSetupModal
          open={migrateOpen}
          mode="migrate"
          storage={storage}
          isRunBusy={isRunBusy}
          onClose={() => setMigrateOpen(false)}
          onCompleted={(res) => {
            setLocalStorageInfo(res.storage);
            setMigrateOpen(false);
            onStorageMigrated?.(res);
          }}
          onNotify={(msg, isError) => onNotify?.(msg, isError)}
        />
      )}
    </div>
  );
}
