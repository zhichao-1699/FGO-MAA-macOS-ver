import {
  Activity,
  AlertTriangle,
  Clock,
  Coffee,
  Image as ImageIcon,
  Layers,
  Play,
  RefreshCw,
  ShieldAlert,
  Square,
  StopCircle,
  Terminal,
  Trash2,
} from 'lucide-react';
import { useState } from 'react';
import type {
  AnomalyFileInfo,
  GlobalStats,
  PresetConfig,
  RunStateSnapshot,
  SessionRecord,
  WebEventMessage,
} from '../types';

interface Props {
  run: RunStateSnapshot;
  telemetry: GlobalStats;
  sessions: SessionRecord[];
  events: WebEventMessage[];
  anomalies: AnomalyFileInfo[];
  preset: PresetConfig;
  wsOnline: boolean;
  onStart: () => void;
  onStop: (mode: 'soft' | 'hard') => void;
  onRefresh: () => void;
  onClearEvents: () => void;
}

const STATE_BADGE: Record<RunStateSnapshot['state'], { label: string; cls: string }> = {
  idle: { label: '待机 IDLE', cls: 'bg-slate-500/20 text-slate-300 border-slate-500/30' },
  running: {
    label: '运行中 RUNNING',
    cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-400/40 animate-pulse',
  },
  stopping_soft: {
    label: '本局完停 SOFT STOP',
    cls: 'bg-amber-500/20 text-amber-300 border-amber-400/40',
  },
  stopping_hard: {
    label: '急停中 HARD STOP',
    cls: 'bg-rose-500/20 text-rose-300 border-rose-400/40',
  },
  error: { label: '异常停机 ERROR', cls: 'bg-rose-500/20 text-rose-300 border-rose-400/40' },
};

export function DashboardTab({
  run,
  telemetry,
  sessions,
  events,
  anomalies,
  preset,
  wsOnline,
  onStart,
  onStop,
  onRefresh,
  onClearEvents,
}: Props) {
  const [previewImg, setPreviewImg] = useState<string | null>(null);
  const isBusy = run.state === 'running' || run.state === 'stopping_soft' || run.state === 'stopping_hard';
  const badge = STATE_BADGE[run.state] ?? STATE_BADGE.idle;
  const pct =
    run.max_runs > 0 ? Math.min(100, Math.round((run.completed_runs / run.max_runs) * 100)) : 0;

  return (
    <div className="space-y-5">
      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <KpiCard
          icon={<Layers className="h-4 w-4 text-sky-400" />}
          label="累计完成局数"
          value={String(telemetry.total_completed_runs)}
          sub={`共 ${telemetry.total_sessions} 次会话`}
        />
        <KpiCard
          icon={<Clock className="h-4 w-4 text-amber-400" />}
          label="平均单局耗时"
          value={
            telemetry.avg_run_duration_sec > 0
              ? `${telemetry.avg_run_duration_sec.toFixed(1)}s`
              : '--'
          }
          sub="SQLite WAL 实时统计"
        />
        <KpiCard
          icon={<Activity className="h-4 w-4 text-emerald-400" />}
          label="累计战斗回合"
          value={String(telemetry.total_turns)}
          sub={
            telemetry.total_completed_runs > 0
              ? `均值 ${(telemetry.total_turns / telemetry.total_completed_runs).toFixed(2)} T/局`
              : '等待首次记录'
          }
        />
        <KpiCard
          icon={<Coffee className="h-4 w-4 text-violet-400" />}
          label="累计消耗茶壶"
          value={String(telemetry.total_teapots_used)}
          sub={`异常留证 ${anomalies.length} 份`}
        />
      </div>

      {/* Anomaly Banner if triggered */}
      {run.last_anomaly && (
        <div className="panel-card flex flex-wrap items-center justify-between gap-3 rounded-xl border-rose-500/40 bg-rose-950/30 p-4">
          <div className="flex items-start gap-3">
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
            <div>
              <div className="text-sm font-semibold text-rose-200">
                全局异常保护已触发：{String(run.last_anomaly.anomaly_kind ?? 'anomaly')}
              </div>
              <div className="mt-0.5 text-xs text-rose-300/80">
                {String(run.last_anomaly.message ?? run.stop_reason)}
              </div>
            </div>
          </div>
          {typeof run.last_anomaly.screenshot_path === 'string' &&
            run.last_anomaly.screenshot_path && (
              <button
                type="button"
                onClick={() => {
                  const base = String(run.last_anomaly?.screenshot_path).split('/').pop();
                  if (base) setPreviewImg(`/api/anomalies/${encodeURIComponent(base)}`);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-400/40 bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/30"
              >
                <ImageIcon className="h-3.5 w-3.5" />
                查看诊断截图
              </button>
            )}
        </div>
      )}

      {/* Main Split: Run Control + Live Event Stream */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Active Run Control Hero */}
        <div className="panel-card flex flex-col justify-between rounded-xl p-5 lg:col-span-5">
          <div>
            <div className="flex items-center justify-between">
              <div className="text-xs font-medium tracking-wider text-sky-400 uppercase">
                Active Task Controller
              </div>
              <span className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${badge.cls}`}>
                {badge.label}
              </span>
            </div>

            <h2 className="mt-2 text-lg font-semibold">{run.preset_name || preset.name}</h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              当前剧本：{run.plan_name || preset.plan?.name || preset.plan_source || '未配置'}
            </p>

            {/* Progress Bar */}
            <div className="mt-5">
              <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
                <span>
                  进度：{run.completed_runs} / {run.max_runs || preset.max_runs || '∞'} 局
                </span>
                <span>回合数：{run.turns_played} T</span>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-800/80">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-sky-400 to-amber-400 transition-all duration-300"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            {/* Active Config Pills */}
            <div className="mt-4 flex flex-wrap gap-1.5 text-[11px]">
              <span className="panel-subtle rounded-md px-2 py-1 text-[var(--text-secondary)]">
                助战：{preset.support.grand_servant ? '冠位战' : '普通本'} /{' '}
                {preset.support.servant_names.join(' · ') || '默认首位'}
              </span>
              <span className="panel-subtle rounded-md px-2 py-1 text-[var(--text-secondary)]">
                茶壶：{preset.teapot_mode.toUpperCase()} · 风暴罐：
                {preset.storm_pod_mode.toUpperCase()}
              </span>
              <span className="panel-subtle rounded-md px-2 py-1 text-[var(--text-secondary)]">
                异常保护：{preset.anomaly_guard_enabled ? '开启' : '关闭'}
              </span>
            </div>

            {run.stop_reason && (
              <div className="mt-3 rounded-lg border border-sky-400/20 bg-sky-500/10 px-3 py-2 text-xs text-sky-200">
                上次停机原因：{run.stop_reason}
              </div>
            )}
            {run.last_error && (
              <div className="mt-3 rounded-lg border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                错误：{run.last_error}
              </div>
            )}
          </div>

          <div className="mt-6 flex flex-wrap gap-2.5">
            <button
              type="button"
              disabled={isBusy}
              onClick={onStart}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 shadow-lg shadow-sky-500/20 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Play className="h-4 w-4 fill-current" />
              启动任务
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('soft')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-500/15 px-3.5 py-2.5 text-sm font-medium text-amber-300 transition hover:bg-amber-500/25 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <StopCircle className="h-4 w-4" />
              本局完停
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('hard')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-400/40 bg-rose-500/15 px-3.5 py-2.5 text-sm font-medium text-rose-300 transition hover:bg-rose-500/25 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Square className="h-4 w-4 fill-current" />
              急停
            </button>
          </div>
        </div>

        {/* Live WebSocket Event Log Console */}
        <div className="panel-card flex flex-col rounded-xl p-5 lg:col-span-7">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Terminal className="h-4 w-4 text-sky-400" />
              <span className="text-sm font-semibold">实时事件与日志流</span>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  wsOnline
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-amber-500/15 text-amber-300'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${wsOnline ? 'bg-emerald-400' : 'bg-amber-400'}`}
                />
                {wsOnline ? 'WS 已连接' : '重连中'}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onRefresh}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border-hairline)] px-2 py-1 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                <RefreshCw className="h-3 w-3" />
                刷新
              </button>
              <button
                type="button"
                onClick={onClearEvents}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border-hairline)] px-2 py-1 text-xs text-[var(--text-secondary)] hover:text-rose-300"
              >
                <Trash2 className="h-3 w-3" />
                清空
              </button>
            </div>
          </div>

          <div className="mt-3 h-64 overflow-y-auto rounded-lg bg-slate-950/75 p-3 font-mono text-xs leading-relaxed">
            {events.length === 0 ? (
              <div className="flex h-full items-center justify-center text-slate-500">
                等待任务事件推送... 点击「启动任务」后此处实时输出波次、回合、掉落与异常状态
              </div>
            ) : (
              events.map((ev) => {
                const time = new Date(ev.timestamp * 1000).toLocaleTimeString('zh-CN', {
                  hour12: false,
                });
                const color =
                  ev.level === 'error' || ev.kind === 'anomaly'
                    ? 'text-rose-300'
                    : ev.level === 'warn'
                      ? 'text-amber-300'
                      : ev.kind === 'hook'
                        ? 'text-sky-300'
                        : 'text-slate-300';
                return (
                  <div key={ev.seq} className={`flex gap-2 py-0.5 ${color}`}>
                    <span className="shrink-0 text-slate-500">[{time}]</span>
                    <span className="shrink-0 uppercase text-slate-400">[{ev.kind}]</span>
                    <span className="break-all">{ev.message || JSON.stringify(ev.data)}</span>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>

      {/* Bottom Split: Recent Sessions + Anomaly Evidence */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="panel-card rounded-xl p-5 lg:col-span-8">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">最近刷本会话记录（TelemetryStore）</h3>
            <span className="text-xs text-[var(--text-muted)]">最近 {sessions.length} 条</span>
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border-hairline)] text-[var(--text-muted)]">
                  <th className="py-2 pr-3">Session ID</th>
                  <th className="py-2 pr-3">剧本名称</th>
                  <th className="py-2 pr-3">状态</th>
                  <th className="py-2">开始时间</th>
                </tr>
              </thead>
              <tbody>
                {sessions.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="py-6 text-center text-[var(--text-muted)]">
                      暂无 SQLite 遥测记录
                    </td>
                  </tr>
                ) : (
                  sessions.map((s) => (
                    <tr
                      key={s.session_id}
                      className="border-b border-[var(--border-hairline)]/50 hover:bg-sky-500/5"
                    >
                      <td className="py-2 pr-3 font-mono text-[11px] text-sky-400">
                        {s.session_id.slice(0, 12)}
                      </td>
                      <td className="py-2 pr-3 font-medium">{s.plan_name}</td>
                      <td className="py-2 pr-3">
                        <span className="rounded bg-slate-500/20 px-1.5 py-0.5 text-[11px]">
                          {s.status}
                        </span>
                      </td>
                      <td className="py-2 text-[var(--text-secondary)]">
                        {s.started_at?.replace('T', ' ').slice(0, 19)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="panel-card rounded-xl p-5 lg:col-span-4">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-400" />
            <h3 className="text-sm font-semibold">异常保护留证（REQ-13）</h3>
          </div>
          <div className="mt-3 space-y-2">
            {anomalies.length === 0 ? (
              <div className="rounded-lg border border-dashed border-[var(--border-hairline)] p-6 text-center text-xs text-[var(--text-muted)]">
                暂无异常留证截图，运行状态良好
              </div>
            ) : (
              anomalies.slice(0, 6).map((item) => (
                <button
                  key={item.name}
                  type="button"
                  onClick={() => setPreviewImg(item.url)}
                  className="panel-subtle flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs hover:border-sky-400/50"
                >
                  <span className="truncate font-mono">{item.name}</span>
                  <span className="ml-2 shrink-0 text-[10px] text-sky-400">查看</span>
                </button>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Diagnostic Screenshot Modal */}
      {previewImg && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6"
          onClick={() => setPreviewImg(null)}
        >
          <div
            className="panel-card max-w-4xl rounded-xl p-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>异常诊断留证截图</span>
              <button
                type="button"
                onClick={() => setPreviewImg(null)}
                className="rounded px-2 py-1 hover:bg-slate-700"
              >
                关闭
              </button>
            </div>
            <img src={previewImg} alt="Anomaly Evidence" className="max-h-[75vh] rounded-lg" />
          </div>
        </div>
      )}
    </div>
  );
}

function KpiCard({
  icon,
  label,
  value,
  sub,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  sub: string;
}) {
  return (
    <div className="panel-card rounded-xl p-4">
      <div className="flex items-center justify-between">
        <span className="text-xs text-[var(--text-secondary)]">{label}</span>
        {icon}
      </div>
      <div className="mt-2 text-2xl font-bold tracking-tight">{value}</div>
      <div className="mt-1 text-[11px] text-[var(--text-muted)]">{sub}</div>
    </div>
  );
}
