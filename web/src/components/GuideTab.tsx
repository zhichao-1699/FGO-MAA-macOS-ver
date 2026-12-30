import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  Cpu,
  ExternalLink,
  FolderInput,
  FolderOpen,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { StorageInfo, StorageMigrateResponse } from '../types';
import { StorageSetupModal } from './StorageSetupModal';

const PROJECT_GITHUB_URL = 'https://github.com/zhichao-1699/FGO-MAA-macOS-ver';
const PLAYCOVER_MAA_URL = 'https://github.com/hguandl/PlayCover';
const PLAYCOVER_PLUGIN_URL = 'https://github.com/baislsl/maa-playcover-plugin';

const CMD_FIX_ALIAS =
  'cp ~/Library/Containers/io.playcover.PlayCover/Applications/com.bilibili.fatego.app/Info.plist ~/Applications/PlayCover/命运-冠位指定.app/Info.plist';
const CMD_QUARANTINE = 'xattr -dr com.apple.quarantine ';
const AI_PROMPT_SELF_SIGN =
  '我正在 Apple Silicon macOS 上使用通过 PyInstaller 打包的开源应用 FGO-MAA.app。每次更新临时签名（ad-hoc）的新版 App 后，系统设置里的「录屏与系统录音」权限都会失效，需要移除旧条目重新授权。请告诉我如何在 macOS 钥匙串中自建受信任的代码签名证书，并通过本机重打包或自动化脚本一劳永逸地保留录屏权限，给出详细步骤。';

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

  const copyText = async (key: string, text: string, label = '已复制到剪贴板') => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((cur) => (cur === key ? '' : cur));
      }, 2000);
      onNotify?.(label);
    } catch {
      onNotify?.('复制失败，请手动选中文本复制', true);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 pb-10">
      {/* Header */}
      <div className="panel-card rounded-2xl px-6 py-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <BookOpen className="h-5 w-5 text-sky-400" />
            <h2 className="text-xl font-bold tracking-tight text-[var(--text-primary)]">
              使用须知 · FGO-MAA (macOS ver)
            </h2>
          </div>
          <span className="rounded-full border border-sky-400/35 bg-sky-500/10 px-2.5 py-0.5 text-xs font-medium text-sky-300">
            GPL-3.0 · 测试学习用
          </span>
        </div>
        <p className="mt-2.5 flex flex-wrap items-center gap-1.5 text-sm text-[var(--text-secondary)]">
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
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-500/35 bg-amber-950/25 px-3.5 py-2.5 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            作者随缘更新，欢迎自行 Fork 后结合 AI 按需定制功能。
            <strong className="ml-1 text-rose-300">「小工具」页面尚未经过实机测试，请勿使用。</strong>
          </span>
        </div>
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
                💻 设备与系统 · macOS（基于 arm 架构开发）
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
                🎮 软件需求 · Forked PlayCover（MAA 适配版）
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
                📱 软件需求 · FGO 国服（Bilibili 服）
              </div>
              <ol className="mt-3 list-decimal space-y-3.5 pl-5 text-sm leading-relaxed text-[var(--text-secondary)]">
                <li>
                  <strong className="text-[var(--text-primary)]">安装砸壳版 FGO 的 IPA：</strong>
                  自行搜索并准备砸壳版 FGO 国服 <code className="text-sky-300">.ipa</code>{' '}
                  导入 PlayCover 安装（本工具不提供渠道推荐）。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">
                    图像设置（必须严格为 16:9 分辨率）：
                  </strong>
                  右键 FGO → <strong className="text-[var(--text-primary)]">应用设置 → 图像</strong>
                  ，设为标准 <strong className="text-rose-300">16:9 比例</strong>（推荐{' '}
                  <code className="text-amber-300">1280×720</code> 或 2×{' '}
                  <code className="text-amber-300">2560×1440</code>
                  ），避免蓝边、黑边或拉伸偏移导致点击与识别失效。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">「绕过」勾选项：</strong>
                  右键 FGO → <strong className="text-[var(--text-primary)]">应用设置 → 绕过</strong>
                  ，勾选 <code className="text-sky-300">PlayChain</code>、
                  <code className="text-sky-300">越狱检测绕过</code>、
                  <code className="text-sky-300">插入内省库</code>、
                  <code className="text-amber-300">MaaTools</code>。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">MaaTools 端口设置：</strong>
                  默认端口 <code className="text-amber-300">1717</code>；与其他 MAA 应用冲突时可改为{' '}
                  <code className="text-amber-300">1718</code>{' '}
                  等空闲端口（程序默认自动读取标题栏端口，也可在左侧「启动游戏」下方填写）。
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">
                    「插入内省库」导致应用无法打开（-54 报错）：
                  </strong>
                  重签会更新容器内本体 <code className="text-sky-300">Info.plist</code>
                  ，但外壳替身的 <code className="text-sky-300">Info.plist</code>{' '}
                  仍是旧副本导致校验失败。在「终端」执行一次下方命令即可修复：
                  <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-white/10 bg-black/35 px-3 py-2">
                    <code className="min-w-0 flex-1 break-all font-mono text-xs text-sky-300">
                      {CMD_FIX_ALIAS}
                    </code>
                    <button
                      type="button"
                      onClick={() => void copyText('fix_alias', CMD_FIX_ALIAS, '已复制修复命令')}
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
            <div className="border-l-2 border-rose-400/80 pl-3.5 space-y-3">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                🔐 屏幕录制权限 — 必须开启
              </div>
              <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
                前往 <strong className="text-[var(--text-primary)]">系统设置 → 隐私与安全性 → 录屏与系统录音</strong>
                ，勾选允许 <strong className="text-amber-300">FGO-MAA</strong>
                （若通过终端源码启动，则勾选对应终端应用）。开启或重新勾选后需重启一次 App 才会生效；未授权会导致截屏黑屏或报错。
              </p>

              <div className="rounded-lg border border-amber-400/35 bg-amber-950/25 px-3.5 py-2 text-sm text-amber-200">
                ⚠️ <strong>锁屏提醒：</strong>macOS 锁屏或息屏时无法正常截取窗口画面，挂机刷本期间请保持亮屏并关闭自动锁屏（可将屏幕亮度调低）。
              </div>

              <ul className="list-disc space-y-3 pl-5 text-sm leading-relaxed text-[var(--text-secondary)]">
                <li>
                  <strong className="text-[var(--text-primary)]">覆盖更新新版后需重新授权：</strong>
                  分享版使用临时签名（ad-hoc），替换新版{' '}
                  <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                  后打开时大概率会再次弹出截屏权限请求；请先在「录屏与系统录音」中点减号移除旧条目，再重新添加勾选并重启 App。
                </li>
                <li>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-sky-200">
                      <Sparkles className="h-3.5 w-3.5 text-sky-400" />
                      想一劳永逸免重复授权？把下方提示词发给 AI 助手获取配置步骤：
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        void copyText('ai_prompt', AI_PROMPT_SELF_SIGN, '已复制 AI 提问提示词')
                      }
                      className="inline-flex shrink-0 items-center gap-1 rounded-md border border-sky-400/40 bg-sky-500/15 px-2.5 py-1 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25"
                    >
                      {copiedKey === 'ai_prompt' ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-emerald-300" />
                          已复制提示词
                        </>
                      ) : (
                        <>
                          <Copy className="h-3.5 w-3.5" />
                          复制提示词
                        </>
                      )}
                    </button>
                  </div>
                  <div className="mt-2 rounded-lg border border-white/10 bg-black/30 px-3 py-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                    {AI_PROMPT_SELF_SIGN}
                  </div>
                </li>
              </ul>
            </div>
          </div>

          {/* 首次打开 Gatekeeper 拦截 */}
          <div className="py-4">
            <div className="border-l-2 border-amber-400/80 pl-3.5 space-y-2.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                🛡️ 首次打开提示“已损坏 / 无法验证开发者”（Gatekeeper 拦截）
              </div>
              <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
                本工具仅为测试使用，未包含 Apple 开发者证书，故首次打开可能会被 macOS
                拦截，属于正常情况。只需执行一次以下任一操作，之后即可永久正常双击启动：
              </p>
              <ul className="list-disc space-y-4 pl-5 text-sm leading-relaxed text-[var(--text-secondary)]">
                <li>
                  <strong className="text-[var(--text-primary)]">方式一（一键脚本）：</strong>
                  解压分享压缩包（<code className="text-sky-300">FGO-MAA-macOS-arm64.zip</code>
                  ）后，直接双击附带的{' '}
                  <code className="text-amber-300">首次使用-解除macOS隔离.command</code>；
                </li>
                <li>
                  <strong className="text-[var(--text-primary)]">方式二（手动终端命令）：</strong>
                  <ol className="mt-1.5 list-decimal space-y-1.5 pl-5">
                    <li>
                      按 <code className="text-amber-300">Command + 空格</code> 打开聚焦搜索，输入「终端」并回车打开；
                    </li>
                    <li>
                      在终端粘贴以下命令（注意最后保留一个空格，先不要按回车）：
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-white/10 bg-black/35 px-3 py-2">
                        <code className="min-w-0 flex-1 break-all font-mono text-xs text-sky-300">
                          {CMD_QUARANTINE}
                        </code>
                        <button
                          type="button"
                          onClick={() => void copyText('quarantine', CMD_QUARANTINE, '已复制命令')}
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
                      从访达把 <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                      拖进终端窗口，自动补全路径；
                    </li>
                    <li>
                      按回车执行（无报错即成功），回到访达正常双击{' '}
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
                🌐 本 App 基于 Web 控制台使用，关闭浏览器自动退出
              </div>
              <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
                仅监听本机回环地址（<code className="text-sky-300">127.0.0.1</code> /{' '}
                <code className="text-sky-300">::1</code>
                ），不可远程访问；数据均仅存本地。刷新页面不会断开，关闭全部控制台标签页约 4 秒后后台自动退出。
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
                📚 内置基础数据 · {servantCount} 名国服从者 · {equipCount} 张礼装
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                含社区昵称、0→15 羁绊成长表与 23 张常用助战礼装模板，开箱即用；国服实装新从者后可在「从者仓库」联网一键更新并持久化。
              </p>
            </div>
          </div>

          <div className="py-4">
            <div className="border-l-2 border-amber-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                💾 个人数据存放 · 默认 App 同目录 <code className="font-mono text-amber-300">user_data/</code>
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                仓库、编队预设、刷本配置、运行记录与自建模板均独立保存；首次启动可自选位置，后续随时可在下方一键热迁移（原目录自动保留备份）。
              </p>
            </div>
          </div>

          <div className="py-4 last:pb-0">
            <div className="border-l-2 border-emerald-400/80 pl-3.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                🔄 升级与分享方式 · 直接覆盖替换 <code className="font-mono text-sky-300">FGO-MAA.app</code>
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                升级新版直接覆盖替换 <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                即可，个人数据不会丢失（覆盖更新后记得按步骤 2 重新更新录屏截屏权限）；分享给他人时只发{' '}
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
