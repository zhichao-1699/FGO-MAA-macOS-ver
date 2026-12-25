import {
  Activity,
  ExternalLink,
  Lock,
  Maximize2,
  Minimize2,
  ShieldAlert,
  Square,
  StopCircle,
  Swords,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { PresetConfig, RunSettings, RunStateSnapshot, WebEventMessage } from '../types';

interface Props {
  run: RunStateSnapshot;
  events: WebEventMessage[];
  preset: PresetConfig;
  runSettings: RunSettings;
  minimized: boolean;
  onToggleMinimize: (minimized: boolean) => void;
  onStop: (mode: 'soft' | 'hard') => void;
  onOpenDebug: () => void;
}

function formatElapsed(startedAt: string, nowMs: number): string {
  if (!startedAt) return '00:00';
  const startMs = Date.parse(startedAt);
  if (Number.isNaN(startMs)) return '00:00';
  const totalSec = Math.max(0, Math.floor((nowMs - startMs) / 1000));
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const pad = (n: number) => String(n).padStart(2, '0');
  return hrs > 0 ? `${pad(hrs)}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

function formatEventTime(ts: number): string {
  try {
    const d = new Date(ts * 1000);
    return d.toTimeString().slice(0, 8);
  } catch {
    return '--:--:--';
  }
}

export function RunControlModal({
  run,
  events,
  preset,
  runSettings,
  minimized,
  onToggleMinimize,
  onStop,
  onOpenDebug,
}: Props) {
  const [nowMs, setNowMs] = useState(() => Date.now());
  const logEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const recentEvents = useMemo(
    () => events.filter((e) => e.kind !== 'state').slice(-10),
    [events]
  );

  useEffect(() => {
    if (!minimized) {
      logEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [recentEvents.length, minimized]);

  const elapsed = formatElapsed(run.started_at, nowMs);
  const isStoppingSoft = run.state === 'stopping_soft';
  const isStoppingHard = run.state === 'stopping_hard';

  const statusMeta = isStoppingHard
    ? {
        label: '正在急停中断...',
        cls: 'border-rose-400/55 bg-rose-500/20 text-rose-200 animate-pulse',
      }
    : isStoppingSoft
      ? {
          label: '本局结束后停机',
          cls: 'border-amber-400/55 bg-amber-500/20 text-amber-200',
        }
      : {
          label: '自动战斗运行中',
          cls: 'border-emerald-400/55 bg-emerald-500/20 text-emerald-200',
        };

  const modeLabel =
    preset.battle_mode === 'grand_single'
      ? `冠位战${preset.grand_class ? ` · ${preset.grand_class}` : ''}`
      : preset.battle_mode === 'grand_pillar'
        ? '冠位柱子战'
        : '普通战斗';

  if (minimized) {
    return (
      <div className="fixed right-5 bottom-5 z-50 flex items-center gap-2.5 rounded-2xl border border-sky-400/45 bg-slate-950/95 px-3.5 py-2.5 shadow-2xl shadow-black/70 backdrop-blur-md">
        <span className="inline-flex h-2.5 w-2.5 shrink-0 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]" />
        <div className="min-w-0 pr-1">
          <div className="flex items-center gap-2 text-xs font-bold text-slate-100">
            <span className="max-w-[140px] truncate">{run.preset_name || preset.name}</span>
            <span className="font-mono text-sky-300">
              {run.completed_runs}/{run.max_runs}
            </span>
            <span className="font-mono text-[11px] text-slate-400">{elapsed}</span>
          </div>
          <div className="text-[10px] text-slate-400">{statusMeta.label}</div>
        </div>
        <button
          type="button"
          disabled={isStoppingSoft || isStoppingHard}
          onClick={() => onStop('soft')}
          className="inline-flex items-center gap-1 rounded-lg border border-amber-400/45 bg-amber-500/15 px-2.5 py-1.5 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/30 disabled:opacity-40"
        >
          <StopCircle className="h-3.5 w-3.5" />
          完停
        </button>
        <button
          type="button"
          disabled={isStoppingHard}
          onClick={() => onStop('hard')}
          className="inline-flex items-center gap-1 rounded-lg border border-rose-400/55 bg-rose-500/25 px-2.5 py-1.5 text-xs font-bold text-rose-100 transition hover:bg-rose-500/40 disabled:opacity-40"
        >
          <Square className="h-3 w-3 fill-current" />
          急停
        </button>
        <button
          type="button"
          onClick={() => onToggleMinimize(false)}
          title="展开战斗控制台"
          className="rounded-lg border border-slate-700 bg-slate-800/80 p-1.5 text-slate-300 transition hover:border-sky-400/50 hover:text-sky-200"
        >
          <Maximize2 className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 p-4 backdrop-blur-sm">
      <div className="panel-card w-full max-w-xl overflow-hidden rounded-2xl border border-sky-400/45 bg-slate-950/96 shadow-2xl shadow-black/80">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[var(--border-hairline)] bg-slate-900/75 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-sky-400/40 bg-sky-500/15 text-sky-300">
              <Swords className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">自动战斗控制台</h2>
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${statusMeta.cls}`}
                >
                  <Activity className="h-3 w-3" />
                  {statusMeta.label}
                </span>
              </div>
              <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-400">
                <span className="max-w-[260px] truncate font-medium text-slate-200">
                  {run.preset_name || preset.name}
                </span>
                <span>·</span>
                <span>{modeLabel}</span>
                {runSettings.drain_remaining_ap && (
                  <>
                    <span>·</span>
                    <span className="text-amber-300">耗尽剩余体力</span>
                  </>
                )}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => onToggleMinimize(true)}
            title="收起为右下角迷你浮条（配置区仍保持锁定）"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-800/70 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-sky-400/50 hover:text-sky-200"
          >
            <Minimize2 className="h-3.5 w-3.5" />
            收起
          </button>
        </div>

        {/* Body */}
        <div className="space-y-4 p-5">
          {/* Metrics */}
          <div className="grid grid-cols-3 gap-3">
            <div className="panel-subtle rounded-xl p-3 text-center">
              <div className="text-[11px] font-medium text-slate-400">已完成局数</div>
              <div className="mt-1 font-mono text-2xl font-bold text-sky-300">
                {run.completed_runs}
                <span className="text-sm font-normal text-slate-500"> / {run.max_runs}</span>
              </div>
            </div>
            <div className="panel-subtle rounded-xl p-3 text-center">
              <div className="text-[11px] font-medium text-slate-400">累计回合</div>
              <div className="mt-1 font-mono text-2xl font-bold text-emerald-300">
                {run.turns_played}
              </div>
            </div>
            <div className="panel-subtle rounded-xl p-3 text-center">
              <div className="text-[11px] font-medium text-slate-400">运行耗时</div>
              <div className="mt-1 font-mono text-2xl font-bold text-amber-300">{elapsed}</div>
            </div>
          </div>

          {/* Primary Stop Controls */}
          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              disabled={isStoppingSoft || isStoppingHard}
              onClick={() => onStop('soft')}
              className="flex flex-col items-center justify-center gap-1 rounded-xl border border-amber-400/50 bg-amber-500/15 px-4 py-3.5 text-amber-200 transition hover:bg-amber-500/25 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <span className="inline-flex items-center gap-1.5 text-sm font-bold">
                <StopCircle className="h-4 w-4" />
                {isStoppingSoft ? '等待本局结束后停机...' : '本局结束后停止'}
              </span>
              <span className="text-[11px] text-amber-200/75">打完当前这局并安全退出</span>
            </button>

            <button
              type="button"
              disabled={isStoppingHard}
              onClick={() => onStop('hard')}
              className="flex flex-col items-center justify-center gap-1 rounded-xl border border-rose-400/65 bg-rose-500/25 px-4 py-3.5 text-rose-100 shadow-lg shadow-rose-950/40 transition hover:bg-rose-500/40 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <span className="inline-flex items-center gap-1.5 text-sm font-bold">
                <Square className="h-3.5 w-3.5 fill-current" />
                {isStoppingHard ? '正在中断当前动作...' : '立即急停'}
              </span>
              <span className="text-[11px] text-rose-200/80">立刻中断点击、技能等待与助战刷新</span>
            </button>
          </div>

          {/* Anomaly warning if any */}
          {run.last_anomaly && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-400/45 bg-rose-500/15 px-3 py-2 text-xs text-rose-200">
              <ShieldAlert className="h-4 w-4 shrink-0 text-rose-400" />
              <span className="truncate">
                异常保护触发：{String(run.last_anomaly.message || run.last_anomaly.anomaly_kind)}
              </span>
            </div>
          )}

          {/* Live Event Feed */}
          <div className="panel-subtle rounded-xl p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-300">实时运行动态</span>
              <button
                type="button"
                onClick={onOpenDebug}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-sky-300 hover:text-sky-200"
              >
                完整日志与留证
                <ExternalLink className="h-3 w-3" />
              </button>
            </div>
            <div className="max-h-36 space-y-1 overflow-y-auto pr-1 font-mono text-[11px]">
              {recentEvents.length === 0 ? (
                <div className="py-4 text-center text-slate-500">等待任务事件回传...</div>
              ) : (
                recentEvents.map((ev) => (
                  <div
                    key={ev.seq}
                    className="flex items-start gap-2 rounded bg-slate-900/60 px-2 py-1 text-slate-300"
                  >
                    <span className="shrink-0 text-slate-500">{formatEventTime(ev.timestamp)}</span>
                    <span
                      className={`shrink-0 rounded px-1 text-[10px] font-semibold ${
                        ev.level === 'error' || ev.kind === 'anomaly'
                          ? 'bg-rose-500/20 text-rose-300'
                          : ev.kind === 'hook'
                            ? 'bg-sky-500/20 text-sky-300'
                            : 'bg-slate-700/70 text-slate-300'
                      }`}
                    >
                      {ev.kind}
                    </span>
                    <span className="min-w-0 flex-1 break-all">{ev.message}</span>
                  </div>
                ))
              )}
              <div ref={logEndRef} />
            </div>
          </div>

          {/* Lock notice */}
          <div className="flex items-center justify-center gap-1.5 text-[11px] text-slate-400">
            <Lock className="h-3.5 w-3.5 text-amber-400/80" />
            自动战斗执行期间，右侧编队与操作配置区已自动屏蔽锁定
          </div>
        </div>
      </div>
    </div>
  );
}
