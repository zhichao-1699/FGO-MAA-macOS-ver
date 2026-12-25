import {
  BookOpen,
  CheckCircle2,
  Cpu,
  FolderOpen,
  Lock,
  Monitor,
  ShieldAlert,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { StorageInfo } from '../types';

export function GuideTab() {
  const [storage, setStorage] = useState<StorageInfo | null>(null);

  useEffect(() => {
    api
      .getStorageInfo()
      .then((info) => setStorage(info))
      .catch(() => {});
  }, []);

  return (
    <div className="mx-auto max-w-4xl space-y-5 pb-10">
      {/* Header */}
      <div className="panel-card rounded-2xl p-5">
        <div className="flex items-center gap-2.5">
          <BookOpen className="h-5 w-5 text-sky-400" />
          <h2 className="text-lg font-bold tracking-tight text-[var(--text-primary)]">
            使用须知与运行前提
          </h2>
        </div>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
          本页仅列出启动与分享前必须核对的系统环境、macOS 权限、游戏版本与数据隔离规则，不展开具体界面操作说明。
        </p>
      </div>

      {/* 1. 硬件、模拟器与 FGO 版本要求 */}
      <section className="panel-card rounded-2xl p-5 space-y-3.5">
        <div className="flex items-center gap-2 text-base font-bold text-amber-300">
          <Cpu className="h-4.5 w-4.5" />
          <span>1. 环境与游戏版本要求（硬前提）</span>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="panel-subtle rounded-xl p-3.5 space-y-1.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-sky-300">
              设备与系统
            </div>
            <div className="text-sm font-medium text-[var(--text-primary)]">
              Apple Silicon Mac（M1 / M2 / M3 / M4，arm64）
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              独立打包版内置 Python 3.12、MaaFramework 与预编译 Apple Vision OCR，无需安装 Python、Node 或 Xcode 命令行工具。
            </p>
          </div>

          <div className="panel-subtle rounded-xl p-3.5 space-y-1.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-sky-300">
              FGO 区服与包名
            </div>
            <div className="text-sm font-medium text-[var(--text-primary)]">
              国服（Bilibili 服 · <code className="text-amber-300">com.bilibili.fatego</code>）
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              当前内置界面模板、OCR 关键词与离线总库均面向国服制作；日服 / 美服暂未适配。
            </p>
          </div>

          <div className="panel-subtle rounded-xl p-3.5 space-y-1.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-sky-300">
              PlayCover 版本
            </div>
            <div className="text-sm font-medium text-[var(--text-primary)]">
              PlayCover <code className="text-amber-300">4.0.0.maa</code>（开启 PlayTools / MaaTools）
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              默认使用 <code className="text-sky-300">hybrid</code> 混合通道：ScreenCaptureKit 截屏 + MaaTools 后台触控（不抢鼠标）。若修改 PlayCover 设置重签后启动报 <code className="text-rose-300">-54</code> 权限错误，将容器内 <code className="text-[var(--text-primary)]">com.bilibili.fatego.app/Info.plist</code> 覆盖同步到 <code className="text-[var(--text-primary)]">~/Applications/PlayCover/命运-冠位指定.app/Info.plist</code> 即可。
            </p>
          </div>

          <div className="panel-subtle rounded-xl p-3.5 space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-rose-300">
              <Monitor className="h-3.5 w-3.5" />
              <span>画面分辨率（必须严格满足）</span>
            </div>
            <div className="text-sm font-medium text-[var(--text-primary)]">
              16:9 比例（推荐 <code className="text-amber-300">1280×720</code> 或 2× <code className="text-amber-300">2560×1440</code>）
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              请在 PlayCover 中为 FGO 指定标准 16:9 分辨率。非 16:9 画面产生的蓝边或超宽屏缩放会导致坐标点击与助战/技能识别全部偏移。
            </p>
          </div>
        </div>
      </section>

      {/* 2. macOS 必须授予的权限与首次打开 */}
      <section className="panel-card rounded-2xl p-5 space-y-3.5">
        <div className="flex items-center gap-2 text-base font-bold text-rose-300">
          <ShieldAlert className="h-4.5 w-4.5" />
          <span>2. macOS 必需权限与首次启动（必看）</span>
        </div>

        <div className="space-y-2.5">
          <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-3.5">
            <div className="flex items-center gap-2 text-sm font-bold text-rose-200">
              <Lock className="h-4 w-4 shrink-0" />
              <span>① 屏幕录制权限（Screen Recording）— 必须开启</span>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-secondary)]">
              前往 <strong className="text-[var(--text-primary)]">系统设置 → 隐私与安全性 → 录屏与系统录音</strong>，勾选允许{' '}
              <strong className="text-amber-300">FGO-MAA</strong>（若通过终端源码启动，则需勾选对应终端应用）。开启或重新勾选后需重启一次 App 才会生效；未授权会导致截屏黑屏或报错。
            </p>
          </div>

          <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 p-3.5">
            <div className="flex items-center gap-2 text-sm font-bold text-amber-200">
              <Terminal className="h-4 w-4 shrink-0" />
              <span>② 首次打开提示“已损坏 / 无法验证开发者”（Gatekeeper 拦截）</span>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-secondary)]">
              本工具未购买 Apple 付费开发者公证证书，通过网络下载或他人分享获得的{' '}
              <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
              首次双击会被 macOS 拦截。只需执行一次以下任一操作，之后即可永久正常双击启动：
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-[var(--text-secondary)]">
              <li>
                双击分享压缩包内附带的 <code className="text-amber-300">首次使用-解除macOS隔离.command</code>；
              </li>
              <li>
                或在终端中对 App 执行：
                <code className="ml-1 rounded bg-black/40 px-1.5 py-0.5 text-sky-300">
                  xattr -dr com.apple.quarantine FGO-MAA.app
                </code>
              </li>
            </ul>
          </div>

          <div className="panel-subtle rounded-xl p-3.5">
            <div className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>③ 仅本机运行，不上传任何隐私数据</span>
            </div>
            <p className="mt-1 text-xs leading-relaxed text-[var(--text-secondary)]">
              Web 控制台严格仅监听本机环回地址（<code className="text-sky-300">127.0.0.1</code> /{' '}
              <code className="text-sky-300">::1</code>），局域网与外网无法访问；抓包导入与仓库数据均仅存储在本地。
            </p>
          </div>
        </div>
      </section>

      {/* 3. 数据隔离、升级与安全保护 */}
      <div className="grid gap-5 md:grid-cols-2">
        <section className="panel-card rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-base font-bold text-sky-300">
            <FolderOpen className="h-4.5 w-4.5" />
            <span>3. 数据隔离、升级与退出</span>
          </div>
          <ul className="space-y-2 text-xs leading-relaxed text-[var(--text-secondary)]">
            <li>
              <strong className="text-[var(--text-primary)]">公开总库内置免联网：</strong>
              451 名国服从者（含社区昵称与 0→15 羁绊表）、2546 张礼装与 23 张常用助战礼装识别模板均已内置在 App 内，首次打开即用。
            </li>
            <li>
              <strong className="text-[var(--text-primary)]">个人数据同级存放：</strong>
              仓库、编队预设、刷本配置与自建模板独立保存在 <code className="text-amber-300">FGO-MAA.app</code> 同目录下的{' '}
              <code className="text-amber-300">user_data/</code> 中。
            </li>
            <li>
              <strong className="text-[var(--text-primary)]">无痛升级与分享：</strong>
              升级新版直接覆盖替换 <code className="text-[var(--text-primary)]">FGO-MAA.app</code> 即可，个人数据不会丢失；分享给他人时只发{' '}
              <code className="text-[var(--text-primary)]">FGO-MAA.app</code>，切勿打包你的 <code className="text-rose-300">user_data/</code>。
            </li>
            <li>
              <strong className="text-[var(--text-primary)]">关闭浏览器自动退出：</strong>
              独立版无菜单栏常驻图标；刷新页面不会断开，关闭全部控制台标签页约 4 秒后后台自动停止并退出进程。
            </li>
          </ul>
        </section>

        <section className="panel-card rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-base font-bold text-emerald-300">
            <ShieldCheck className="h-4.5 w-4.5" />
            <span>4. 内置安全护栏</span>
          </div>
          <ul className="space-y-2 text-xs leading-relaxed text-[var(--text-secondary)]">
            <li>
              <strong className="text-[var(--text-primary)]">圣晶石硬锁：</strong>
              自动补充体力仅支持金 / 银 / 青 / 铜苹果，底层彻底禁止消耗圣晶石。
            </li>
            <li>
              <strong className="text-[var(--text-primary)]">禁止盲选助战：</strong>
              已永久移除“找不到就盲选第一位”策略，未命中目标时仅支持等待手动接管或安全中止。
            </li>
            <li>
              <strong className="text-[var(--text-primary)]">战斗期配置锁定与即时急停：</strong>
              自动刷本期间会弹出独立控制窗并锁定主面板配置防误改，点击急停后毫秒级中断。
            </li>
            <li>
              <strong className="text-[var(--text-primary)]">全局异常自动停机：</strong>
              遇到日替刷新、维护、持续断网、闪退或黑屏时自动截图留证（可在「调试与记录」查看）并立即停机。
            </li>
          </ul>
        </section>
      </div>

      {/* Live Storage Paths */}
      {storage && (
        <section className="panel-card rounded-2xl p-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
            当前实例数据路径校验
          </div>
          <div className="mt-2 grid gap-2 text-xs md:grid-cols-2">
            <div className="panel-subtle rounded-lg px-3 py-2">
              <div className="text-[var(--text-muted)]">公开离线总库（只读）</div>
              <div className="mt-0.5 break-all font-mono text-[11px] text-sky-300">
                {storage.master_db_dir}
              </div>
            </div>
            <div className="panel-subtle rounded-lg px-3 py-2">
              <div className="text-[var(--text-muted)]">个人专属数据目录（可备份）</div>
              <div className="mt-0.5 break-all font-mono text-[11px] text-amber-300">
                {storage.user_data_dir}
              </div>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
