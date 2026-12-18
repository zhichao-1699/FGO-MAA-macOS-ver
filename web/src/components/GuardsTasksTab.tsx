import {
  Apple,
  Coffee,
  Heart,
  Shield,
  Sliders,
  Wrench,
} from 'lucide-react';
import type { AppleKind, PresetConfig, TaskPluginInfo, ToggleMode } from '../types';

interface Props {
  preset: PresetConfig;
  tasks: TaskPluginInfo[];
  onChange: (next: PresetConfig) => void;
}

const APPLES: [AppleKind, string, string][] = [
  ['bronze', '铜苹果', 'border-amber-600/40 text-amber-300'],
  ['silver', '银苹果', 'border-slate-400/40 text-slate-200'],
  ['gold', '金苹果', 'border-amber-400/50 text-amber-200'],
  ['cobalt', '青铜树苗', 'border-sky-400/50 text-sky-300'],
  ['saint_quartz', '圣晶石', 'border-rose-500/50 text-rose-300'],
];

export function GuardsTasksTab({ preset, tasks, onChange }: Props) {
  const toggleApple = (kind: AppleKind) => {
    const cur = preset.refill.allowed_apples;
    const next = cur.includes(kind) ? cur.filter((k) => k !== kind) : [...cur, kind];
    onChange({
      ...preset,
      refill: {
        ...preset.refill,
        allowed_apples: next,
        allow_saint_quartz: kind === 'saint_quartz' && !next.includes('saint_quartz')
          ? false
          : preset.refill.allow_saint_quartz,
      },
    });
  };

  const toggleIgnoreSlot = (slot: number) => {
    const cur = preset.ignore_bond_slots;
    const next = cur.includes(slot) ? cur.filter((s) => s !== slot) : [...cur, slot].sort();
    onChange({ ...preset, ignore_bond_slots: next });
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* AP Refill & Run Quota */}
        <div className="panel-card space-y-4 rounded-xl p-5">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Apple className="h-4 w-4 text-rose-400" />
            局数与体力回复策略
          </h3>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-[var(--text-secondary)]">最大刷本次数（0 = 无限）</label>
              <input
                type="number"
                min={0}
                max={999}
                value={preset.max_runs}
                onChange={(e) => onChange({ ...preset, max_runs: Math.max(0, Number(e.target.value) || 0) })}
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
            <div>
              <label className="text-xs text-[var(--text-secondary)]">最大吃苹果数（0 = 不限）</label>
              <input
                type="number"
                min={0}
                max={999}
                value={preset.refill.max_apples}
                onChange={(e) =>
                  onChange({
                    ...preset,
                    refill: { ...preset.refill, max_apples: Math.max(0, Number(e.target.value) || 0) },
                  })
                }
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
          </div>

          <div>
            <div className="text-xs text-[var(--text-secondary)]">
              允许顺延消耗顺序（点击按顺序启用；空列表表示 AP 不足时安全停机）
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {APPLES.map(([kind, label, accent]) => {
                const idx = preset.refill.allowed_apples.indexOf(kind);
                const selected = idx >= 0;
                return (
                  <button
                    key={kind}
                    type="button"
                    onClick={() => toggleApple(kind)}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                      selected
                        ? `${accent} bg-white/10`
                        : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                    }`}
                  >
                    {selected ? `${idx + 1}. ` : ''}
                    {label}
                  </button>
                );
              })}
            </div>
          </div>

          {preset.refill.allowed_apples.includes('saint_quartz') && (
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-200">
              <input
                type="checkbox"
                checked={preset.refill.allow_saint_quartz}
                onChange={(e) =>
                  onChange({
                    ...preset,
                    refill: { ...preset.refill, allow_saint_quartz: e.target.checked },
                  })
                }
                className="accent-rose-500"
              />
              圣晶石安全硬锁：我确认允许在本任务中消耗圣晶石回复体力
            </label>
          )}
        </div>

        {/* Teapot & Storm Pod */}
        <div className="panel-card space-y-4 rounded-xl p-5">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Coffee className="h-4 w-4 text-sky-400" />
            星见茶壶 & 风暴罐（星光之砂）双开关
          </h3>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <ToggleQuotaBox
              title="星见茶壶（牵绊 2 倍）"
              mode={preset.teapot_mode}
              quota={preset.max_teapots}
              onMode={(m) => onChange({ ...preset, teapot_mode: m })}
              onQuota={(q) => onChange({ ...preset, max_teapots: q })}
            />
            <ToggleQuotaBox
              title="风暴罐（星光之砂）"
              mode={preset.storm_pod_mode}
              quota={preset.max_storm_pods}
              onMode={(m) => onChange({ ...preset, storm_pod_mode: m })}
              onQuota={(q) => onChange({ ...preset, max_storm_pods: q })}
            />
          </div>
          <p className="text-[11px] text-[var(--text-muted)]">
            自动识别编队页底部「道具自动使用设定」双开关弹窗与连续出击弹窗，配额耗尽后自动关回。
          </p>
        </div>

        {/* Bond Guard */}
        <div className="panel-card space-y-4 rounded-xl p-5">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Heart className="h-4 w-4 text-pink-400" />
            羁绊守卫（满绊 / 满 9 绊停机）
          </h3>

          <div className="flex flex-wrap gap-4 text-xs">
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={preset.stop_on_max_bond}
                onChange={(e) => onChange({ ...preset, stop_on_max_bond: e.target.checked })}
                className="accent-pink-400"
              />
              任意未忽略槽位满绊（MAX）停机
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={preset.stop_on_bond_9}
                onChange={(e) => onChange({ ...preset, stop_on_bond_9: e.target.checked })}
                className="accent-pink-400"
              />
              满 9 绊（9→10）自动停机
            </label>
          </div>

          <div>
            <div className="text-xs text-[var(--text-secondary)]">
              忽略槽位（例如 1 号位满绊摩根不触发停机）
            </div>
            <div className="mt-2 flex gap-2">
              {[1, 2, 3, 4, 5, 6].map((slot) => {
                const ignored = preset.ignore_bond_slots.includes(slot);
                return (
                  <button
                    key={slot}
                    type="button"
                    onClick={() => toggleIgnoreSlot(slot)}
                    className={`h-8 w-10 rounded-lg border text-xs font-semibold transition ${
                      ignored
                        ? 'border-pink-400/60 bg-pink-500/20 text-pink-200'
                        : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                    }`}
                  >
                    #{slot}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Anomaly Protection & Battle UX */}
        <div className="panel-card space-y-3 rounded-xl p-5">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Shield className="h-4 w-4 text-emerald-400" />
            全局异常保护与战中防卡死
          </h3>

          <div className="grid grid-cols-1 gap-2.5 text-xs sm:grid-cols-2">
            <CheckRow
              label="全局异常保护（日替/友情点/闪退即停）"
              checked={preset.anomaly_guard_enabled}
              onChange={(v) => onChange({ ...preset, anomaly_guard_enabled: v })}
            />
            <CheckRow
              label="遇技能确认弹窗自动进战斗菜单关闭"
              checked={preset.auto_disable_skill_confirm}
              onChange={(v) => onChange({ ...preset, auto_disable_skill_confirm: v })}
            />
            <CheckRow
              label="结束时点击关闭退回选关页"
              checked={preset.close_repeat_on_stop}
              onChange={(v) => onChange({ ...preset, close_repeat_on_stop: v })}
            />
            <CheckRow
              label="选关页自动点击顶部「上次执行」"
              checked={preset.auto_enter_last_quest}
              onChange={(v) => onChange({ ...preset, auto_enter_last_quest: v })}
            />
          </div>

          <div className="grid grid-cols-3 gap-3 pt-1">
            <div>
              <label className="flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <Sliders className="h-3 w-3" />
                卡死超时 (秒)
              </label>
              <input
                type="number"
                min={0}
                max={300}
                value={preset.stuck_timeout_sec}
                onChange={(e) =>
                  onChange({ ...preset, stuck_timeout_sec: Math.max(0, Number(e.target.value) || 0) })
                }
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">点击抖动 (px)</label>
              <input
                type="number"
                min={0}
                max={20}
                value={preset.jitter_px}
                onChange={(e) =>
                  onChange({ ...preset, jitter_px: Math.max(0, Math.min(20, Number(e.target.value) || 0)) })
                }
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">随机延迟 (秒)</label>
              <input
                type="number"
                step="0.05"
                min={0}
                max={2}
                value={preset.jitter_sec}
                onChange={(e) =>
                  onChange({ ...preset, jitter_sec: Math.max(0, Math.min(2, Number(e.target.value) || 0)) })
                }
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
          </div>
        </div>
      </div>

      {/* TaskRegistry Toolbox */}
      <div className="panel-card rounded-xl p-5">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <Wrench className="h-4 w-4 text-amber-400" />
          已注册自动化工具箱（TaskRegistry）
        </h3>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {tasks.map((t) => (
            <div key={t.name} className="panel-subtle rounded-lg p-3.5">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold text-sky-300">{t.name}</span>
                <span className="rounded bg-slate-500/20 px-1.5 py-0.5 text-[10px] text-[var(--text-muted)]">
                  {t.kind}
                </span>
              </div>
              <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{t.description}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ToggleQuotaBox({
  title,
  mode,
  quota,
  onMode,
  onQuota,
}: {
  title: string;
  mode: ToggleMode;
  quota: number;
  onMode: (m: ToggleMode) => void;
  onQuota: (q: number) => void;
}) {
  return (
    <div className="panel-subtle rounded-lg p-3">
      <div className="text-xs font-medium">{title}</div>
      <div className="mt-2 grid grid-cols-3 gap-1">
        {(
          [
            ['ignore', '忽略'],
            ['on', '开启'],
            ['off', '关闭'],
          ] as [ToggleMode, string][]
        ).map(([val, lbl]) => (
          <button
            key={val}
            type="button"
            onClick={() => onMode(val)}
            className={`rounded py-1 text-[11px] font-medium transition ${
              mode === val
                ? val === 'on'
                  ? 'bg-amber-400 text-slate-950 font-semibold'
                  : 'bg-sky-500 text-slate-950 font-semibold'
                : 'bg-slate-800/50 text-[var(--text-secondary)]'
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>
      <div className="mt-2 flex items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
        <span>限额 (0=不限)</span>
        <input
          type="number"
          min={0}
          max={999}
          value={quota}
          onChange={(e) => onQuota(Math.max(0, Number(e.target.value) || 0))}
          className="chaldea-input w-20 py-1 text-center text-xs"
        />
      </div>
    </div>
  );
}

function CheckRow({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="panel-subtle flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="accent-sky-400"
      />
      <span>{label}</span>
    </label>
  );
}
