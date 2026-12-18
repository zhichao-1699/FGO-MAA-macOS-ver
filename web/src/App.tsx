import {
  Bug,
  Calculator,
  Database,
  Moon,
  Plus,
  Save,
  Sun,
  Swords,
  Trash2,
  Users,
  Wand2,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api, connectEventsWs } from './api';
import { BondOptimizerTab } from './components/BondOptimizerTab';
import { DebugLogTab } from './components/DebugLogTab';
import { FormationExecTab } from './components/FormationExecTab';
import { PlanStudioTab } from './components/PlanStudioTab';
import { RosterTab } from './components/RosterTab';
import { SupportBuilderTab } from './components/SupportBuilderTab';
import {
  createDefaultPreset,
  normalizePreset,
  type AnomalyFileInfo,
  type CommandCodeCatalogItem,
  type DeviceStatus,
  type MasterEquipCatalogItem,
  type PresetConfig,
  type RunStateSnapshot,
  type SessionRecord,
  type TaskPluginInfo,
  type WebEventMessage,
} from './types';

type TabKey = 'formation' | 'plan' | 'support' | 'roster' | 'optimizer' | 'debug';

const NAV_ITEMS: { key: TabKey; label: string; icon: typeof Swords }[] = [
  { key: 'formation', label: '编队与执行', icon: Swords },
  { key: 'plan', label: '剧本工坊', icon: Wand2 },
  { key: 'support', label: '智能助战', icon: Users },
  { key: 'roster', label: '从者仓库', icon: Database },
  { key: 'optimizer', label: '羁绊配队', icon: Calculator },
  { key: 'debug', label: '调试与记录', icon: Bug },
];

const EMPTY_RUN: RunStateSnapshot = {
  state: 'idle',
  run_id: '',
  preset_name: '',
  plan_name: '',
  completed_runs: 0,
  max_runs: 0,
  turns_played: 0,
  stop_reason: '',
  started_at: '',
  last_error: '',
  last_anomaly: null,
};

const EMPTY_DEVICE: DeviceStatus = {
  connected: false,
  window_title: '',
  playtools_address: '',
  error: '',
};

export default function App() {
  const [tab, setTab] = useState<TabKey>('formation');
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [presets, setPresets] = useState<PresetConfig[]>([]);
  const [activePreset, setActivePreset] = useState<PresetConfig>(createDefaultPreset);
  const [masterEquips, setMasterEquips] = useState<MasterEquipCatalogItem[]>([]);
  const [commandCodes, setCommandCodes] = useState<CommandCodeCatalogItem[]>([]);
  const [run, setRun] = useState<RunStateSnapshot>(EMPTY_RUN);
  const [device, setDevice] = useState<DeviceStatus>(EMPTY_DEVICE);
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [tasks, setTasks] = useState<TaskPluginInfo[]>([]);
  const [anomalies, setAnomalies] = useState<AnomalyFileInfo[]>([]);
  const [events, setEvents] = useState<WebEventMessage[]>([]);
  const [wsOnline, setWsOnline] = useState(false);
  const [toast, setToast] = useState<{ text: string; isError?: boolean } | null>(null);

  const notify = useCallback((text: string, isError = false) => {
    setToast({ text, isError });
    window.setTimeout(() => {
      setToast((cur) => (cur?.text === text ? null : cur));
    }, 3600);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  const refreshAll = useCallback(async () => {
    try {
      const [status, presetList, sessionList, taskList, anomalyList, equips, ccs] =
        await Promise.all([
          api.getStatus(),
          api.listPresets(),
          api.listSessions(20),
          api.listTasks(),
          api.listAnomalies(),
          api.listMasterEquips(),
          api.listCommandCodes('', 250),
        ]);
      setRun(status.run);
      setDevice(status.device);
      const normalizedPresets = presetList.map(normalizePreset);
      setPresets(normalizedPresets);
      setSessions(sessionList);
      setTasks(taskList);
      setAnomalies(anomalyList);
      setMasterEquips(equips);
      setCommandCodes(ccs);
      if (normalizedPresets.length > 0) {
        setActivePreset((prev) => (prev.updated_at ? prev : normalizedPresets[0]));
      }
    } catch (err) {
      notify(`加载后端状态失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  }, [notify]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    const close = connectEventsWs(
      (initState, initEvents) => {
        setRun(initState);
        setEvents(initEvents);
      },
      (ev) => {
        setEvents((prev) => [...prev.slice(-299), ev]);
        if (ev.kind === 'state' && ev.data && typeof ev.data.state === 'string') {
          setRun(ev.data as unknown as RunStateSnapshot);
        }
        if (ev.kind === 'anomaly') {
          notify(`异常保护已停机：${ev.message}`, true);
          api.listAnomalies().then(setAnomalies).catch(() => {});
        }
      },
      setWsOnline
    );
    return close;
  }, [notify]);

  const handleSavePreset = async () => {
    try {
      const saved = normalizePreset(await api.savePreset(activePreset));
      setActivePreset(saved);
      const list = (await api.listPresets()).map(normalizePreset);
      setPresets(list);
      notify(`已保存预设「${saved.name}」`);
    } catch (err) {
      notify(`保存失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleNewPreset = () => {
    const fresh = createDefaultPreset();
    fresh.id = `preset-${Date.now().toString(36)}`;
    fresh.name = `新编队预设 ${presets.length + 1}`;
    setActivePreset(fresh);
    setTab('formation');
    notify('已创建新编队草稿，编辑后点击「保存预设」持久化');
  };

  const handleDeletePreset = async () => {
    if (!presets.some((p) => p.id === activePreset.id)) {
      notify('当前草稿尚未保存，无需删除');
      return;
    }
    try {
      await api.deletePreset(activePreset.id);
      const list = (await api.listPresets()).map(normalizePreset);
      setPresets(list);
      setActivePreset(list[0] ?? createDefaultPreset());
      notify('预设已删除');
    } catch (err) {
      notify(`删除失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleStartRun = async () => {
    try {
      const snap = await api.startRun({ config: activePreset });
      setRun(snap);
      notify(`任务已启动：${activePreset.name}`);
    } catch (err) {
      notify(`启动失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleStopRun = async (mode: 'soft' | 'hard') => {
    try {
      const snap = await api.stopRun(mode);
      setRun(snap);
      notify(mode === 'soft' ? '已请求本局结束后安全停机' : '已发送立即中止指令');
    } catch (err) {
      notify(`停止失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleApplyAndGoHome = (next: PresetConfig) => {
    setActivePreset(normalizePreset(next));
    setTab('formation');
  };

  return (
    <div className="chaldea-bg flex h-full w-full overflow-hidden">
      {/* Sidebar */}
      <aside className="panel-card flex w-56 shrink-0 flex-col justify-between border-r p-4">
        <div>
          <div className="flex items-center justify-between px-1 pb-4">
            <div>
              <div className="text-[10px] font-bold tracking-[0.22em] text-sky-400 uppercase">
                CHALDEA TERMINAL
              </div>
              <div className="text-lg font-bold tracking-tight">FGO-MAA</div>
            </div>
            <button
              type="button"
              onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              title="切换深色/浅色主题"
              className="panel-subtle rounded-lg p-2 text-[var(--text-secondary)] hover:text-amber-400"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>

          <nav className="mt-1 space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = tab === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setTab(item.key)}
                  className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                    active
                      ? 'border border-sky-400/40 bg-sky-500/15 text-sky-300 shadow-sm'
                      : 'border border-transparent text-[var(--text-secondary)] hover:bg-white/5 hover:text-[var(--text-primary)]'
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </span>
                  {item.key === 'debug' && anomalies.length > 0 && (
                    <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300">
                      {anomalies.length}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Bottom PlayCover Status Card */}
        <div className="panel-subtle rounded-xl p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-semibold">PlayCover</span>
            {device.connected ? (
              <span className="inline-flex items-center gap-1 text-emerald-400">
                <Wifi className="h-3.5 w-3.5" />
                就绪
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-amber-400">
                <WifiOff className="h-3.5 w-3.5" />
                未连接
              </span>
            )}
          </div>
          <div className="mt-1 truncate text-[11px] text-[var(--text-secondary)]">
            {device.connected
              ? device.window_title || device.playtools_address
              : device.error || '未检测到运行中的国服 FGO 窗口'}
          </div>
          <div className="mt-1.5 text-[10px] text-[var(--text-muted)]">仅限本机 127.0.0.1</div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Bar: Active Preset Selector */}
        <header className="panel-card flex flex-wrap items-center justify-between gap-3 border-b px-5 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-[var(--text-muted)]">编队预设</span>
            <select
              value={presets.some((p) => p.id === activePreset.id) ? activePreset.id : '__draft__'}
              onChange={(e) => {
                const picked = presets.find((p) => p.id === e.target.value);
                if (picked) setActivePreset(picked);
              }}
              className="chaldea-input min-w-44 py-1 text-xs font-medium"
            >
              {!presets.some((p) => p.id === activePreset.id) && (
                <option value="__draft__">{activePreset.name}（未保存）</option>
              )}
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <input
              value={activePreset.name}
              onChange={(e) => setActivePreset({ ...activePreset, name: e.target.value })}
              className="chaldea-input w-48 py-1 text-xs"
              placeholder="预设名称"
            />
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleNewPreset}
              className="panel-subtle inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs hover:border-sky-400/50"
            >
              <Plus className="h-3.5 w-3.5" />
              新建
            </button>
            <button
              type="button"
              onClick={handleSavePreset}
              className="inline-flex items-center gap-1 rounded-lg border border-sky-400/50 bg-sky-500/20 px-3 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-500/30"
            >
              <Save className="h-3.5 w-3.5" />
              保存预设
            </button>
            <button
              type="button"
              onClick={handleDeletePreset}
              title="删除当前预设"
              className="panel-subtle rounded-lg p-1.5 text-[var(--text-muted)] hover:border-rose-400/50 hover:text-rose-300"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-5">
          <div className="mx-auto max-w-7xl">
            {tab === 'formation' && (
              <FormationExecTab
                preset={activePreset}
                run={run}
                events={events}
                masterEquips={masterEquips}
                commandCodes={commandCodes}
                onChange={setActivePreset}
                onStart={handleStartRun}
                onStop={handleStopRun}
                onJumpTab={setTab}
                onNotify={notify}
              />
            )}
            {tab === 'plan' && (
              <PlanStudioTab
                preset={activePreset}
                onChange={setActivePreset}
                onApplyAndGoHome={handleApplyAndGoHome}
                onNotify={notify}
              />
            )}
            {tab === 'support' && (
              <SupportBuilderTab preset={activePreset} onChange={setActivePreset} />
            )}
            {tab === 'roster' && <RosterTab onNotify={notify} />}
            {tab === 'optimizer' && (
              <BondOptimizerTab
                preset={activePreset}
                onApplyTeamToHome={handleApplyAndGoHome}
                onNotify={notify}
              />
            )}
            {tab === 'debug' && (
              <DebugLogTab
                run={run}
                device={device}
                sessions={sessions}
                tasks={tasks}
                events={events}
                anomalies={anomalies}
                wsOnline={wsOnline}
                onRefresh={refreshAll}
                onClearEvents={() => setEvents([])}
              />
            )}
          </div>
        </main>
      </div>

      {/* Toast */}
      {toast && (
        <div
          className={`fixed right-5 bottom-5 z-50 rounded-xl border px-4 py-2.5 text-xs font-medium shadow-xl ${
            toast.isError
              ? 'border-rose-400/50 bg-rose-950/95 text-rose-200'
              : 'border-sky-400/50 bg-slate-900/95 text-sky-200'
          }`}
        >
          {toast.text}
        </div>
      )}
    </div>
  );
}
