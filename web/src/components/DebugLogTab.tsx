import {
  AlertTriangle,
  Bug,
  Image as ImageIcon,
  RefreshCw,
  ShieldAlert,
  Terminal,
  Trash2,
  Wifi,
  WifiOff,
  Wrench,
} from 'lucide-react';
import { useState } from 'react';
import type {
  AnomalyFileInfo,
  DeviceStatus,
  RunStateSnapshot,
  SessionRecord,
  TaskPluginInfo,
  WebEventMessage,
} from '../types';

interface Props {
  run: RunStateSnapshot;
  device: DeviceStatus;
  sessions: SessionRecord[];
  tasks: TaskPluginInfo[];
  events: WebEventMessage[];
  anomalies: AnomalyFileInfo[];
  wsOnline: boolean;
  onRefresh: () => void;
  onClearEvents: () => void;
}

export function DebugLogTab({
  run,
  device,
  sessions,
  tasks,
  events,
  anomalies,
  wsOnline,
  onRefresh,
  onClearEvents,
}: Props) {
  const [previewImg, setPreviewImg] = useState<string | null>(null);
  const [kindFilter, setKindFilter] = useState<'all' | 'hook' | 'anomaly' | 'error'>('all');

  const filteredEvents = events.filter((ev) => {
    if (kindFilter === 'all') return true;
    return ev.kind === kindFilter || (kindFilter === 'error' && ev.level === 'error');
  });

  return (
    <div className="space-y-5">
      {/* Compact Debug & Connection Bar (NO KPI stats) */}
      <div className="panel-card flex flex-wrap items-center justify-between gap-3 rounded-xl p-4 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-sm font-semibold">
            <Bug className="h-4 w-4 text-sky-400" />
            调试与运行记录
          </span>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
              device.connected
                ? 'bg-emerald-500/15 text-emerald-300'
                : 'bg-amber-500/15 text-amber-300'
            }`}
          >
            {device.connected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
            PlayCover：{device.connected ? device.window_title || device.playtools_address : '未连接'}
          </span>
          <span className="panel-subtle rounded-md px-2 py-0.5 font-mono text-[11px] text-[var(--text-secondary)]">
            State: {run.state}
            {run.stop_reason ? ` · Reason: ${run.stop_reason}` : ''}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
              wsOnline ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${wsOnline ? 'bg-emerald-400' : 'bg-amber-400'}`}
            />
            {wsOnline ? 'WS 已连接' : '重连中'}
          </span>
          <button
            type="button"
            onClick={onRefresh}
            className="panel-subtle inline-flex items-center gap-1 rounded-md px-2.5 py-1 hover:border-sky-400/50"
          >
            <RefreshCw className="h-3 w-3" />
            刷新状态
          </button>
        </div>
      </div>

      {/* Anomaly Banner if triggered */}
      {run.last_anomaly && (
        <div className="panel-card flex flex-wrap items-center justify-between gap-3 rounded-xl border-rose-500/40 bg-rose-950/30 p-4">
          <div className="flex items-start gap-3">
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
            <div>
              <div className="text-sm font-semibold text-rose-200">
                最近异常停机：{String(run.last_anomaly.anomaly_kind ?? 'anomaly')}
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

      {/* Full-width Live Event & Log Stream */}
      <div className="panel-card rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-semibold">实时事件与日志流（Debug Console）</h2>
          </div>
          <div className="flex items-center gap-1.5 text-xs">
            {(
              [
                ['all', '全部'],
                ['hook', 'Hook'],
                ['anomaly', '异常'],
                ['error', '错误'],
              ] as const
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                onClick={() => setKindFilter(val)}
                className={`rounded-md border px-2 py-0.5 text-[11px] ${
                  kindFilter === val
                    ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                    : 'border-[var(--border-hairline)] text-[var(--text-muted)]'
                }`}
              >
                {lbl}
              </button>
            ))}
            <button
              type="button"
              onClick={onClearEvents}
              className="ml-1 inline-flex items-center gap-1 rounded-md border border-[var(--border-hairline)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:text-rose-300"
            >
              <Trash2 className="h-3 w-3" />
              清空
            </button>
          </div>
        </div>

        <div className="mt-3 h-72 overflow-y-auto rounded-lg bg-slate-950/80 p-3 font-mono text-xs leading-relaxed">
          {filteredEvents.length === 0 ? (
            <div className="flex h-full items-center justify-center text-slate-500">
              暂无日志事件；在「编队与执行」页启动任务后此处实时记录执行过程与异常状态
            </div>
          ) : (
            filteredEvents.map((ev) => {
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

      {/* Bottom Split: Session Records + Anomaly Evidence + Registered Utilities */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="panel-card rounded-xl p-5 lg:col-span-7">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">历史运行记录</h3>
            <span className="text-xs text-[var(--text-muted)]">最近 {sessions.length} 条</span>
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border-hairline)] text-[var(--text-muted)]">
                  <th className="py-2 pr-3">ID</th>
                  <th className="py-2 pr-3">剧本</th>
                  <th className="py-2 pr-3">状态</th>
                  <th className="py-2">开始时间</th>
                </tr>
              </thead>
              <tbody>
                {sessions.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="py-6 text-center text-[var(--text-muted)]">
                      暂无运行记录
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

        <div className="space-y-5 lg:col-span-5">
          <div className="panel-card rounded-xl p-5">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-400" />
              <h3 className="text-sm font-semibold">异常保护诊断截图（REQ-13）</h3>
            </div>
            <div className="mt-3 space-y-2">
              {anomalies.length === 0 ? (
                <div className="rounded-lg border border-dashed border-[var(--border-hairline)] p-5 text-center text-xs text-[var(--text-muted)]">
                  暂无异常诊断截图
                </div>
              ) : (
                anomalies.slice(0, 8).map((item) => (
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

          <div className="panel-card rounded-xl p-5">
            <div className="flex items-center gap-2">
              <Wrench className="h-4 w-4 text-sky-400" />
              <h3 className="text-sm font-semibold">已注册内置任务插件（TaskRegistry）</h3>
            </div>
            <div className="mt-3 space-y-1.5">
              {tasks.map((t) => (
                <div
                  key={t.name}
                  className="panel-subtle flex items-center justify-between rounded-lg px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-mono font-semibold text-sky-300">{t.name}</span>
                    <span className="ml-2 text-[11px] text-[var(--text-secondary)]">
                      {t.description}
                    </span>
                  </div>
                  <span className="rounded bg-slate-700/60 px-1.5 py-0.5 text-[10px] text-slate-300">
                    {t.kind}
                  </span>
                </div>
              ))}
            </div>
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
