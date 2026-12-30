import {
  AlertTriangle,
  BookOpen,
  Bug,
  Calculator,
  Database,
  Rocket,
  Swords,
  Wand2,
  Wifi,
  WifiOff,
  Wrench,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, connectEventsWs } from './api';
import { BondOptimizerTab } from './components/BondOptimizerTab';
import { DebugLogTab } from './components/DebugLogTab';
import { FormationExecTab } from './components/FormationExecTab';
import { GuideTab } from './components/GuideTab';
import { PlanStudioTab } from './components/PlanStudioTab';
import { RosterTab } from './components/RosterTab';
import { RunControlModal } from './components/RunControlModal';
import { StorageSetupModal } from './components/StorageSetupModal';
import { ToolsTab } from './components/ToolsTab';
import { loadPersisted, savePersisted } from './utils/persist';
import {
  createBlankPreset,
  createDefaultPreset,
  createDefaultRunSettings,
  normalizePreset,
  normalizeRunSettings,
  type AnomalyFileInfo,
  type CommandCodeCatalogItem,
  type DeviceStatus,
  type GameLaunchStatus,
  type MasterEquipCatalogItem,
  type PresetConfig,
  type RunSettings,
  type RunStateSnapshot,
  type SessionRecord,
  type StorageInfo,
  type StorageMigrateResponse,
  type TaskPluginInfo,
  type WebEventMessage,
} from './types';

function presetFingerprint(p: PresetConfig): string {
  const { updated_at: _u, ...rest } = p;
  return JSON.stringify(rest);
}

function isBlankDraft(p: PresetConfig): boolean {
  const hasServant = p.team_slots.some((s) => s.sn || s.name || s.ce_name || s.reward_ce_name);
  const hasActions = (p.plan?.waves ?? []).some((w) =>
    w.turns.some((t) => t.actions.length > 0 || (t.card_strategies?.length ?? 0) > 0)
  );
  return !hasServant && !hasActions && !p.plan_source.trim();
}

type TabKey = 'formation' | 'plan' | 'roster' | 'optimizer' | 'tools' | 'debug' | 'guide';

const NAV_ITEMS: { key: TabKey; label: string; icon: typeof Swords }[] = [
  { key: 'formation', label: '编队与执行', icon: Swords },
  { key: 'plan', label: '剧本工坊', icon: Wand2 },
  { key: 'roster', label: '从者仓库', icon: Database },
  { key: 'optimizer', label: '羁绊配队', icon: Calculator },
  { key: 'tools', label: '小工具', icon: Wrench },
  { key: 'debug', label: '调试与记录', icon: Bug },
  { key: 'guide', label: '使用须知', icon: BookOpen },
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

const APP_TAB_KEY = 'fgo_maa_ui_v1_tab';
const APP_PRESET_KEY = 'fgo_maa_ui_v1_active_preset';

export default function App() {
  const [tab, setTab] = useState<TabKey>(() => {
    const saved = loadPersisted<string>(APP_TAB_KEY, 'formation');
    return NAV_ITEMS.some((i) => i.key === saved) ? (saved as TabKey) : 'formation';
  });
  const [presets, setPresets] = useState<PresetConfig[]>([]);
  const initialSavedDraftRef = useRef<PresetConfig | null>(
    (() => {
      const draft = loadPersisted<PresetConfig | null>(APP_PRESET_KEY, null);
      return draft && typeof draft === 'object' && draft.id ? normalizePreset(draft) : null;
    })()
  );
  const [activePreset, setActivePreset] = useState<PresetConfig>(
    () => initialSavedDraftRef.current ?? createDefaultPreset()
  );
  const hydratedFromServerRef = useRef(false);
  const [runSettings, setRunSettings] = useState<RunSettings>(createDefaultRunSettings);
  const [confirmDialog, setConfirmDialog] = useState<{
    title: string;
    message: string;
    confirmLabel: string;
    danger?: boolean;
    onConfirm: () => void;
  } | null>(null);
  const [masterEquips, setMasterEquips] = useState<MasterEquipCatalogItem[]>([]);
  const [commandCodes, setCommandCodes] = useState<CommandCodeCatalogItem[]>([]);
  const [run, setRun] = useState<RunStateSnapshot>(EMPTY_RUN);
  const [device, setDevice] = useState<DeviceStatus>(EMPTY_DEVICE);
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [tasks, setTasks] = useState<TaskPluginInfo[]>([]);
  const [anomalies, setAnomalies] = useState<AnomalyFileInfo[]>([]);
  const [events, setEvents] = useState<WebEventMessage[]>([]);
  const [wsOnline, setWsOnline] = useState(false);
  const [launchStatus, setLaunchStatus] = useState<GameLaunchStatus>({
    status: 'idle',
    message: '',
    entered_home: false,
    taps_sent: 0,
    confirmations_clicked: 0,
    matched_keyword: '',
  });
  const [toast, setToast] = useState<{ text: string; isError?: boolean } | null>(null);
  const [runControlMinimized, setRunControlMinimized] = useState(false);
  const [storageInfo, setStorageInfo] = useState<StorageInfo | null>(null);
  const [firstLaunchModalOpen, setFirstLaunchModalOpen] = useState(false);
  const [storageVersion, setStorageVersion] = useState(0);
  const lastRunIdRef = useRef<string>('');
  const saveRunSettingsTimer = useRef<number | null>(null);
  const pendingRunSettingsRef = useRef<RunSettings | null>(null);
  const savingRunSettingsRef = useRef<Promise<void> | null>(null);

  const notify = useCallback((text: string, isError = false) => {
    setToast({ text, isError });
    window.setTimeout(() => {
      setToast((cur) => (cur?.text === text ? null : cur));
    }, 3600);
  }, []);

  useEffect(() => {
    savePersisted(APP_TAB_KEY, tab);
  }, [tab]);

  useEffect(() => {
    // Do not persist the synthetic default draft before initial server preset hydration.
    if (!hydratedFromServerRef.current && initialSavedDraftRef.current === null) {
      return;
    }
    savePersisted(APP_PRESET_KEY, activePreset);
  }, [activePreset]);

  const isRunBusy =
    run.state === 'running' || run.state === 'stopping_soft' || run.state === 'stopping_hard';

  useEffect(() => {
    if (isRunBusy && run.run_id && run.run_id !== lastRunIdRef.current) {
      lastRunIdRef.current = run.run_id;
      setRunControlMinimized(false);
    } else if (!isRunBusy) {
      lastRunIdRef.current = '';
      setRunControlMinimized(false);
    }
  }, [isRunBusy, run.run_id]);

  const isCurrentPresetSavedUnchanged = useMemo(() => {
    const matched = presets.find((p) => p.id === activePreset.id);
    if (!matched) return isBlankDraft(activePreset);
    return presetFingerprint(matched) === presetFingerprint(activePreset);
  }, [presets, activePreset]);

  const refreshAll = useCallback(async () => {
    try {
      const [
        status,
        presetList,
        savedRunSettings,
        sessionList,
        taskList,
        anomalyList,
        equips,
        ccs,
        storage,
      ] = await Promise.all([
        api.getStatus(),
        api.listPresets(),
        api.getRunSettings(),
        api.listSessions(20),
        api.listTasks(),
        api.listAnomalies(),
        api.listMasterEquips(),
        api.listCommandCodes('', 250),
        api.getStorageInfo(),
      ]);
      setRun(status.run);
      setDevice(status.device);
      const normalizedPresets = presetList.map(normalizePreset);
      setPresets(normalizedPresets);
      setRunSettings(normalizeRunSettings(savedRunSettings));
      setSessions(sessionList);
      setTasks(taskList);
      setAnomalies(anomalyList);
      setMasterEquips(equips);
      setCommandCodes(ccs);
      setStorageInfo(storage);
      if (storage.needs_storage_setup) {
        setFirstLaunchModalOpen(true);
      }
      if (!hydratedFromServerRef.current && normalizedPresets.length > 0) {
        hydratedFromServerRef.current = true;
        setActivePreset((prev) => {
          if (initialSavedDraftRef.current) {
            return initialSavedDraftRef.current;
          }
          const matched = normalizedPresets.find((p) => p.id === prev.id);
          return matched ?? (prev.updated_at ? prev : normalizedPresets[0]);
        });
      }
    } catch (err) {
      notify(`加载后端状态失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  }, [notify]);

  const handleStorageMigrated = useCallback(
    (res: StorageMigrateResponse) => {
      setStorageInfo(res.storage);
      setFirstLaunchModalOpen(false);
      hydratedFromServerRef.current = false;
      initialSavedDraftRef.current = null;
      setStorageVersion((v) => v + 1);
      void refreshAll();
    },
    [refreshAll]
  );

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

  const flushRunSettings = useCallback(async () => {
    if (savingRunSettingsRef.current) {
      await savingRunSettingsRef.current;
      return;
    }
    const runner = (async () => {
      while (pendingRunSettingsRef.current) {
        const snapshot = pendingRunSettingsRef.current;
        pendingRunSettingsRef.current = null;
        try {
          await api.saveRunSettings(snapshot);
        } catch (err) {
          notify(`刷本设置保存失败：${err instanceof Error ? err.message : String(err)}`, true);
        }
      }
    })();
    savingRunSettingsRef.current = runner;
    try {
      await runner;
    } finally {
      savingRunSettingsRef.current = null;
    }
  }, [notify]);

  const handleRunSettingsChange = (next: RunSettings) => {
    setRunSettings(next);
    pendingRunSettingsRef.current = next;
    if (saveRunSettingsTimer.current !== null) {
      window.clearTimeout(saveRunSettingsTimer.current);
    }
    saveRunSettingsTimer.current = window.setTimeout(() => {
      saveRunSettingsTimer.current = null;
      void flushRunSettings();
    }, 350);
  };

  const performSavePreset = async () => {
    try {
      const saved = normalizePreset(await api.savePreset(activePreset));
      setActivePreset(saved);
      const list = (await api.listPresets()).map(normalizePreset);
      setPresets(list);
      notify(`已覆盖保存预设「${saved.name}」`);
    } catch (err) {
      notify(`保存失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleSavePreset = () => {
    if (isRunBusy) {
      notify('自动战斗运行中，请先停机后再修改或保存编队', true);
      return;
    }
    const exists = presets.some((p) => p.id === activePreset.id);
    if (exists) {
      setConfirmDialog({
        title: '确认覆盖当前预设',
        message: `确定要用当前页面的编队、助战与操作序列覆盖已保存的预设「${activePreset.name}」吗？`,
        confirmLabel: '确认覆盖',
        onConfirm: () => {
          setConfirmDialog(null);
          void performSavePreset();
        },
      });
      return;
    }
    void performSavePreset();
  };

  const handleSaveAsNewPreset = async () => {
    if (isRunBusy) {
      notify('自动战斗运行中，请先停机后再另存编队', true);
      return;
    }
    try {
      const existingNames = new Set(presets.map((p) => p.name));
      let nextName = activePreset.name.trim() || `新编队预设 ${presets.length + 1}`;
      if (existingNames.has(nextName)) {
        nextName = `${nextName} (${presets.length + 1})`;
      }
      const copy: PresetConfig = {
        ...activePreset,
        id: `preset-${Date.now().toString(36)}`,
        name: nextName,
        updated_at: '',
      };
      const saved = normalizePreset(await api.savePreset(copy));
      setActivePreset(saved);
      const list = (await api.listPresets()).map(normalizePreset);
      setPresets(list);
      notify(`已另存为新预设「${saved.name}」`);
    } catch (err) {
      notify(`另存失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleNewPreset = () => {
    if (isRunBusy) {
      notify('自动战斗运行中，请先停机后再新建编队', true);
      return;
    }
    const fresh = createBlankPreset(
      `preset-${Date.now().toString(36)}`,
      `新编队预设 ${presets.length + 1}`
    );
    setActivePreset(fresh);
    setTab('formation');
    notify('已新建空白编队草稿');
  };

  const performDeletePreset = async () => {
    try {
      await api.deletePreset(activePreset.id);
      const list = (await api.listPresets()).map(normalizePreset);
      setPresets(list);
      setActivePreset(
        list[0] ?? createBlankPreset(`preset-${Date.now().toString(36)}`, '新编队预设 1')
      );
      notify('编队预设已删除');
    } catch (err) {
      notify(`删除失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleDeletePreset = () => {
    if (isRunBusy) {
      notify('自动战斗运行中，请先停机后再删除编队', true);
      return;
    }
    if (!presets.some((p) => p.id === activePreset.id)) {
      notify('当前草稿尚未保存，无需删除');
      return;
    }
    setConfirmDialog({
      title: '确认删除当前预设',
      message: `确定要删除预设「${activePreset.name}」吗？删除后无法恢复。`,
      confirmLabel: '确认删除',
      danger: true,
      onConfirm: () => {
        setConfirmDialog(null);
        void performDeletePreset();
      },
    });
  };

  const handleStartRun = async () => {
    try {
      if (saveRunSettingsTimer.current !== null) {
        window.clearTimeout(saveRunSettingsTimer.current);
        saveRunSettingsTimer.current = null;
      }
      pendingRunSettingsRef.current = runSettings;
      await flushRunSettings();
      const snap = await api.startRun({ config: activePreset, run_settings: runSettings });
      setRun(snap);
      setRunControlMinimized(false);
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

  const handleLaunchGame = async () => {
    try {
      const initial = await api.launchGame();
      setLaunchStatus(initial);
      notify(initial.message || '正在启动游戏...');
      const timer = window.setInterval(async () => {
        try {
          const st = await api.getLaunchStatus();
          setLaunchStatus(st);
          if (st.status === 'entered_home' || st.status === 'error' || st.status === 'idle') {
            window.clearInterval(timer);
            if (st.status === 'entered_home') {
              notify(st.message || '已进入游戏主界面');
              api
                .getStatus()
                .then((s) => setDevice(s.device))
                .catch(() => {});
            } else if (st.status === 'error') {
              notify(`启动游戏失败：${st.message}`, true);
            }
          }
        } catch {
          window.clearInterval(timer);
        }
      }, 2000);
    } catch (err) {
      notify(`启动游戏失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleApplyAndGoHome = (next: PresetConfig) => {
    if (isRunBusy) {
      notify('自动战斗运行中，请先停机后再覆盖编队', true);
      return;
    }
    setActivePreset(normalizePreset(next));
    setTab('formation');
  };

  const handlePlanStudioOverwrite = (next: PresetConfig, jumpHome: boolean) => {
    if (isRunBusy) {
      notify('自动战斗运行中，请先停机后再覆盖编队', true);
      return;
    }
    const doApply = () => {
      setActivePreset(normalizePreset(next));
      if (jumpHome) setTab('formation');
    };
    if (isCurrentPresetSavedUnchanged) {
      doApply();
      return;
    }
    setConfirmDialog({
      title: '确认覆盖当前未保存编队',
      message: `当前编队「${activePreset.name}」有未保存的改动，从剧本工坊导入将覆盖现有编队与操作序列，确定继续吗？`,
      confirmLabel: '确认覆盖',
      onConfirm: () => {
        setConfirmDialog(null);
        doApply();
      },
    });
  };

  return (
    <div className="chaldea-bg flex h-full w-full overflow-hidden">
      {/* Sidebar */}
      <aside className="panel-card flex w-52 shrink-0 flex-col justify-between border-r p-3.5">
        <div>
          <div className="flex items-center justify-between px-1 pb-4">
            <div>
              <div className="text-[10px] font-bold tracking-[0.22em] text-sky-400 uppercase">
                CHALDEA TERMINAL
              </div>
              <div className="text-lg font-bold tracking-tight">FGO-MAA</div>
            </div>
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
          <button
            type="button"
            disabled={
              isRunBusy ||
              launchStatus.status === 'launching' ||
              launchStatus.status === 'waiting_window' ||
              launchStatus.status === 'advancing_boot'
            }
            onClick={handleLaunchGame}
            className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg border border-sky-400/50 bg-sky-500/18 py-1.5 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/30 disabled:opacity-50"
          >
            <Rocket className="h-3.5 w-3.5" />
            {launchStatus.status === 'launching' ||
            launchStatus.status === 'waiting_window' ||
            launchStatus.status === 'advancing_boot'
              ? '启动进主界面中...'
              : '启动游戏'}
          </button>
          <div className="mt-2.5 space-y-1">
            <div className="flex items-center justify-between text-[11px]">
              <label
                htmlFor="playtools-port-input"
                className="font-medium text-[var(--text-secondary)]"
              >
                MaaTools 端口
              </label>
              <span className="text-[10px] text-[var(--text-muted)]">留空自动</span>
            </div>
            <input
              id="playtools-port-input"
              type="text"
              inputMode="numeric"
              disabled={isRunBusy}
              value={runSettings.playtools_port ?? ''}
              onChange={(e) => {
                const digits = e.target.value.replace(/\D/g, '').slice(0, 5);
                if (!digits) {
                  handleRunSettingsChange({ ...runSettings, playtools_port: null });
                  return;
                }
                const num = Number(digits);
                if (Number.isInteger(num) && num >= 1 && num <= 65535) {
                  handleRunSettingsChange({ ...runSettings, playtools_port: num });
                }
              }}
              placeholder="自动识别（默认 1717）"
              title="留空自动读取 PlayCover 窗口标题栏端口；若多开冲突（如 1718）可在此手动指定"
              className="chaldea-input w-full px-2.5 py-1 text-center font-mono text-xs disabled:opacity-50"
            />
          </div>
          {launchStatus.message && launchStatus.status !== 'idle' && (
            <div
              className={`mt-1.5 text-[11px] leading-snug ${
                launchStatus.status === 'error'
                  ? 'text-rose-300'
                  : launchStatus.status === 'entered_home'
                    ? 'text-emerald-300'
                    : 'text-sky-300'
              }`}
            >
              {launchStatus.message}
            </div>
          )}
          <div className="mt-1.5 text-[10px] text-[var(--text-muted)]">仅限本机 127.0.0.1</div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-auto p-4">
          {tab === 'formation' ? (
            <FormationExecTab
              presets={presets}
              preset={activePreset}
              runSettings={runSettings}
              run={run}
              events={events}
              masterEquips={masterEquips}
              commandCodes={commandCodes}
              onSelectPreset={(picked) => {
                if (isRunBusy) {
                  notify('自动战斗运行中，请先停机后再切换编队', true);
                  return;
                }
                setActivePreset(picked);
              }}
              onNewPreset={handleNewPreset}
              onSavePreset={handleSavePreset}
              onSaveAsNewPreset={handleSaveAsNewPreset}
              onDeletePreset={handleDeletePreset}
              onChange={(next) => {
                if (!isRunBusy) setActivePreset(next);
              }}
              onRunSettingsChange={(next) => {
                if (!isRunBusy) handleRunSettingsChange(next);
              }}
              onStart={handleStartRun}
              onStop={handleStopRun}
              onOpenRunControl={() => setRunControlMinimized(false)}
              onJumpTab={setTab}
              onNotify={notify}
            />
          ) : (
            <div className="mx-auto max-w-[1440px]">
              {tab === 'plan' && (
                <PlanStudioTab
                  preset={activePreset}
                  onChange={(next) => handlePlanStudioOverwrite(next, false)}
                  onApplyAndGoHome={(next) => handlePlanStudioOverwrite(next, true)}
                  onNotify={notify}
                />
              )}
              {tab === 'roster' && <RosterTab key={storageVersion} onNotify={notify} />}
              {tab === 'optimizer' && (
                <BondOptimizerTab
                  key={storageVersion}
                  preset={activePreset}
                  onApplyTeamToHome={handleApplyAndGoHome}
                  onNotify={notify}
                />
              )}
              {tab === 'tools' && <ToolsTab key={storageVersion} tasks={tasks} onNotify={notify} />}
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
              {tab === 'guide' && (
                <GuideTab
                  storage={storageInfo}
                  isRunBusy={isRunBusy}
                  onStorageMigrated={handleStorageMigrated}
                  onNotify={notify}
                />
              )}
            </div>
          )}
        </main>
      </div>

      {/* Dedicated Running Battle Control Window */}
      {isRunBusy && (
        <RunControlModal
          run={run}
          events={events}
          preset={activePreset}
          runSettings={runSettings}
          minimized={runControlMinimized}
          onToggleMinimize={setRunControlMinimized}
          onStop={handleStopRun}
          onOpenDebug={() => {
            setRunControlMinimized(true);
            setTab('debug');
          }}
        />
      )}

      {/* First-Launch Storage Location Setup Modal */}
      {storageInfo && firstLaunchModalOpen && (
        <StorageSetupModal
          open={firstLaunchModalOpen}
          mode="first_launch"
          storage={storageInfo}
          isRunBusy={isRunBusy}
          onClose={() => setFirstLaunchModalOpen(false)}
          onCompleted={handleStorageMigrated}
          onNotify={notify}
        />
      )}

      {/* Confirmation Modal (Item #9) */}
      {confirmDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setConfirmDialog(null)}
        >
          <div
            className="panel-card w-full max-w-md rounded-2xl p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 text-base font-bold text-amber-300">
              <AlertTriangle className="h-5 w-5 shrink-0" />
              {confirmDialog.title}
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-[var(--text-secondary)]">
              {confirmDialog.message}
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmDialog(null)}
                className="panel-subtle rounded-lg px-4 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                取消
              </button>
              <button
                type="button"
                onClick={confirmDialog.onConfirm}
                className={`rounded-lg px-4 py-1.5 text-xs font-bold ${
                  confirmDialog.danger
                    ? 'bg-rose-500 text-white hover:bg-rose-400'
                    : 'bg-sky-500 text-slate-950 hover:bg-sky-400'
                }`}
              >
                {confirmDialog.confirmLabel}
              </button>
            </div>
          </div>
        </div>
      )}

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
