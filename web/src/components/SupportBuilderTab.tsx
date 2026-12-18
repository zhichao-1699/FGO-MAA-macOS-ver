import { Crown, Search, ShieldCheck, Sparkles, Star, Users } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type {
  GrandBondCeEffect,
  MlbFilterMode,
  PresetConfig,
  ServantCatalogItem,
  ServantFormInfo,
  SupportClass,
  SupportPolicy,
} from '../types';

interface Props {
  preset: PresetConfig;
  onChange: (next: PresetConfig) => void;
}

const CLASSES: [SupportClass, string][] = [
  ['none', '不切换'],
  ['all', '全职阶'],
  ['saber', '剑'],
  ['archer', '弓'],
  ['lancer', '枪'],
  ['rider', '骑'],
  ['caster', '术'],
  ['assassin', '杀'],
  ['berserker', '狂'],
  ['extra', 'Extra'],
  ['mix', '合'],
];

export function SupportBuilderTab({ preset, onChange }: Props) {
  const s = preset.support;
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<ServantCatalogItem[]>([]);
  const [selectedServant, setSelectedServant] = useState<ServantCatalogItem | null>(null);
  const [exactName, setExactName] = useState(false);

  const patchSupport = (patch: Partial<SupportPolicy>) => {
    onChange({
      ...preset,
      support: { ...s, ...patch },
    });
  };

  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(async () => {
      try {
        const list = await api.searchServants(query, 18);
        if (alive) setResults(list);
      } catch {
        // ignore transient errors while typing
      }
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  const applyServant = async (item: ServantCatalogItem) => {
    setSelectedServant(item);
    if (item.has_distinct_kits && item.forms.length > 0) {
      // Wait for user to pick a specific form card, or prefill first form immediately
      applyForm(item.forms[0]);
      return;
    }
    try {
      const res = await api.expandNames([item.name], [], exactName);
      patchSupport({
        mode: 'preferred',
        servant_names: res.expanded,
        np_names: [],
      });
    } catch {
      patchSupport({ mode: 'preferred', servant_names: [item.name], np_names: [] });
    }
  };

  const applyForm = (form: ServantFormInfo) => {
    patchSupport({
      mode: 'preferred',
      servant_names: form.display_names,
      np_names: form.np_names,
    });
  };

  return (
    <div className="space-y-5">
      {/* Mode Banner: Normal vs Grand Battle */}
      <div className="panel-card flex flex-wrap items-center justify-between gap-4 rounded-xl p-5">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <Users className="h-4 w-4 text-sky-400" />
            智能助战多维筛选（已彻底禁用盲选第一位）
          </h2>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            支持纯 Apple Vision OCR 从者名 + 宝具名区分异模组、同模组异名灵基自动展开、主动 3 + 追加 5 技能懒切换与冠位 3 礼装双星盘
          </p>
        </div>

        <div className="flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => patchSupport({ grand_servant: false, min_grand_score: 0 })}
            className={`rounded-md px-3.5 py-1.5 transition ${
              !s.grand_servant
                ? 'bg-sky-500 text-slate-950 font-semibold'
                : 'text-[var(--text-secondary)]'
            }`}
          >
            普通作战助战
          </button>
          <button
            type="button"
            onClick={() => patchSupport({ grand_servant: true, min_grand_score: s.min_grand_score || 16 })}
            className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 transition ${
              s.grand_servant
                ? 'bg-amber-400 text-slate-950 font-semibold'
                : 'text-[var(--text-secondary)]'
            }`}
          >
            <Crown className="h-3.5 w-3.5" />
            冠位战助战（3礼装+双星盘）
          </button>
        </div>
      </div>

      {/* Servant Search + Multi-Form Kit Selector (REQ-12B) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="panel-card rounded-xl p-5 lg:col-span-6">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <Search className="h-4 w-4 text-sky-400" />
              从者检索与多模组形态选择（REQ-12B）
            </h3>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={exactName}
                onChange={(e) => setExactName(e.target.checked)}
                className="accent-sky-400"
              />
              仅匹配单一灵基名
            </label>
          </div>

          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜从者名或别名：公主 / 妖兰 / 托勒密 / 希耶尔 / 摩根 / 奥伯龙..."
            className="chaldea-input mt-3 w-full"
          />

          <div className="mt-3 grid max-h-56 grid-cols-2 gap-2 overflow-y-auto pr-1">
            {results.map((item) => {
              const active = selectedServant?.sn === item.sn;
              return (
                <button
                  key={`${item.sn}-${item.name}`}
                  type="button"
                  onClick={() => applyServant(item)}
                  className={`flex flex-col rounded-lg border p-2.5 text-left transition ${
                    active
                      ? 'border-sky-400 bg-sky-500/15'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] hover:border-sky-400/40'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="truncate text-xs font-semibold">{item.name}</span>
                    {item.has_distinct_kits && (
                      <span className="shrink-0 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                        多模组
                      </span>
                    )}
                    {!item.has_distinct_kits && item.forms.length > 0 && (
                      <span className="shrink-0 rounded bg-sky-500/20 px-1.5 py-0.5 text-[10px] text-sky-300">
                        多灵基名
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[10px] text-[var(--text-muted)]">
                    <span>{item.servant_class}</span>
                    <span>★{item.rarity}</span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Multi-Form Kit Cards */}
          {selectedServant && selectedServant.forms.length > 0 && (
            <div className="mt-4 rounded-xl border border-amber-400/30 bg-amber-500/5 p-3">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                <Sparkles className="h-3.5 w-3.5" />
                {selectedServant.has_distinct_kits
                  ? `${selectedServant.name} 存在不同战斗模组，请选择目标形态：`
                  : `${selectedServant.name} 不同灵基名称不同但模组一致（已自动合并）：`}
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {selectedServant.forms.map((form) => {
                  const isSelected =
                    JSON.stringify(s.np_names) === JSON.stringify(form.np_names) &&
                    JSON.stringify(s.servant_names) === JSON.stringify(form.display_names);
                  return (
                    <button
                      key={form.form_label}
                      type="button"
                      onClick={() => applyForm(form)}
                      className={`rounded-lg border p-2.5 text-left text-xs transition ${
                        isSelected
                          ? 'border-amber-400 bg-amber-400/15'
                          : 'border-[var(--border-hairline)] bg-[var(--bg-panel)] hover:border-amber-400/50'
                      }`}
                    >
                      <div className="font-semibold text-[var(--text-primary)]">
                        {form.form_label}
                      </div>
                      <div className="mt-1 text-[11px] text-[var(--text-secondary)]">
                        名称：{form.display_names.join(' / ')}
                      </div>
                      {form.np_names.length > 0 && (
                        <div className="mt-0.5 text-[11px] text-sky-300">
                          宝具：{form.np_names.join(' / ')}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Active Matched Name & NP Inputs */}
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="text-xs text-[var(--text-secondary)]">
                匹配从者显示名（逗号分隔，OR 匹配）
              </label>
              <input
                value={s.servant_names.join(', ')}
                onChange={(e) =>
                  patchSupport({
                    servant_names: e.target.value
                      .split(/[,，]/)
                      .map((v) => v.trim())
                      .filter(Boolean),
                  })
                }
                placeholder="如：Archetype: Earth, 爱尔奎特·布伦史塔德"
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
            <div>
              <label className="text-xs text-[var(--text-secondary)]">
                匹配宝具名（与从者名 AND 组合区分模组）
              </label>
              <input
                value={s.np_names.join(', ')}
                onChange={(e) =>
                  patchSupport({
                    np_names: e.target.value
                      .split(/[,，]/)
                      .map((v) => v.trim())
                      .filter(Boolean),
                  })
                }
                placeholder="如：尚未知晓的无垢湖光"
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
          </div>
        </div>

        {/* Right Column: Class, Stats, Skills, MLB & Grand Options */}
        <div className="panel-card space-y-4 rounded-xl p-5 lg:col-span-6">
          {/* Class Tabs */}
          <div>
            <label className="text-xs font-medium text-[var(--text-secondary)]">助战职阶页签</label>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {CLASSES.map(([code, label]) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => patchSupport({ support_class: code })}
                  className={`rounded-md border px-2.5 py-1 text-xs transition ${
                    s.support_class === code
                      ? 'border-sky-400 bg-sky-500/20 font-semibold text-sky-300'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Numeric Thresholds */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <NumField
              label="最低等级"
              value={s.min_servant_level}
              min={1}
              max={120}
              onChange={(v) => patchSupport({ min_servant_level: v })}
            />
            <NumField
              label="最低宝具"
              value={s.min_np_level}
              min={1}
              max={5}
              onChange={(v) => patchSupport({ min_np_level: v })}
            />
            <NumField
              label="职阶星盘 (+)"
              value={s.min_class_score}
              min={0}
              max={999}
              onChange={(v) => patchSupport({ min_class_score: v })}
            />
            <NumField
              label={s.grand_servant ? '冠位星图 (+)' : '刷新次数上限'}
              value={s.grand_servant ? s.min_grand_score : s.max_updates}
              min={0}
              max={s.grand_servant ? 999 : 30}
              onChange={(v) =>
                s.grand_servant
                  ? patchSupport({ min_grand_score: v })
                  : patchSupport({ max_updates: v })
              }
            />
          </div>

          {/* Active 3 + Append 5 Skill Matrix (REQ-11) */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="panel-subtle rounded-lg p-3">
              <div className="text-xs font-medium text-amber-300">持有技能最低等级（1–3）</div>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {s.min_skill_levels.map((lvl, idx) => (
                  <input
                    key={idx}
                    type="number"
                    min={0}
                    max={10}
                    value={lvl}
                    onChange={(e) => {
                      const next = [...s.min_skill_levels] as [number, number, number];
                      next[idx] = Math.max(0, Math.min(10, Number(e.target.value) || 0));
                      patchSupport({ min_skill_levels: next });
                    }}
                    className="chaldea-input text-center text-xs"
                  />
                ))}
              </div>
            </div>

            <div className="panel-subtle rounded-lg p-3">
              <div className="text-xs font-medium text-sky-300">追加技能最低等级（1–5）</div>
              <div className="mt-2 grid grid-cols-5 gap-1.5">
                {s.min_append_levels.map((lvl, idx) => (
                  <input
                    key={idx}
                    type="number"
                    min={0}
                    max={10}
                    value={lvl}
                    onChange={(e) => {
                      const next = [...s.min_append_levels] as [
                        number,
                        number,
                        number,
                        number,
                        number,
                      ];
                      next[idx] = Math.max(0, Math.min(10, Number(e.target.value) || 0));
                      patchSupport({ min_append_levels: next });
                    }}
                    className="chaldea-input px-1 text-center text-xs"
                  />
                ))}
              </div>
            </div>
          </div>

          {/* MLB 3-State + Grand Bond CE Effect */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="flex items-center gap-1 text-xs text-[var(--text-secondary)]">
                <Star className="h-3.5 w-3.5 text-amber-400" />
                礼装满破筛选（三态）
              </label>
              <div className="mt-1.5 grid grid-cols-3 gap-1.5">
                {(
                  [
                    ['any', '任意'],
                    ['mlb_only', '仅满破'],
                    ['non_mlb_only', '未满破'],
                  ] as [MlbFilterMode, string][]
                ).map(([val, lbl]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => patchSupport({ mlb_mode: val, mlb_only: val === 'mlb_only' })}
                    className={`rounded-md border py-1.5 text-xs ${
                      s.mlb_mode === val
                        ? 'border-amber-400 bg-amber-400/20 font-semibold text-amber-300'
                        : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>

            {s.grand_servant ? (
              <div>
                <label className="text-xs text-[var(--text-secondary)]">冠位羁绊礼装效果</label>
                <div className="mt-1.5 grid grid-cols-3 gap-1.5">
                  {(
                    [
                      ['ignore', '不限'],
                      ['np_50', 'NP 50%'],
                      ['default', '默认效果'],
                    ] as [GrandBondCeEffect, string][]
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => patchSupport({ grand_bond_ce_effect: val })}
                      className={`rounded-md border py-1.5 text-xs ${
                        s.grand_bond_ce_effect === val
                          ? 'border-sky-400 bg-sky-500/20 font-semibold text-sky-300'
                          : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div>
                <label className="text-xs text-[var(--text-secondary)]">刷新耗尽后动作</label>
                <div className="mt-1.5 grid grid-cols-2 gap-1.5">
                  {(
                    [
                      ['manual', '停机等待手选'],
                      ['abort', '中止本次任务'],
                    ] as const
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => patchSupport({ fallback: val })}
                      className={`rounded-md border py-1.5 text-xs ${
                        s.fallback === val
                          ? 'border-sky-400 bg-sky-500/20 font-semibold text-sky-300'
                          : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Toggles */}
          <div className="flex flex-wrap gap-4 pt-1 text-xs text-[var(--text-secondary)]">
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={s.friends_only}
                onChange={(e) => patchSupport({ friends_only: e.target.checked })}
                className="accent-sky-400"
              />
              仅限好友（默认关：非好友允许，好友软优先）
            </label>
            {s.grand_servant && (
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={s.require_both_normal_and_reward_ce}
                  onChange={(e) =>
                    patchSupport({ require_both_normal_and_reward_ce: e.target.checked })
                  }
                  className="accent-amber-400"
                />
                同时校验通常礼装与报酬礼装
              </label>
            )}
          </div>

          <div className="flex items-center gap-2 rounded-lg border border-emerald-400/20 bg-emerald-500/5 px-3 py-2 text-[11px] text-emerald-300">
            <ShieldCheck className="h-4 w-4 shrink-0" />
            安全保障：找不到目标助战时绝不盲选第一位；冠位战滑出冠位区后自动提前触发列表刷新。
          </div>
        </div>
      </div>
    </div>
  );
}

function NumField({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
}) {
  return (
    <div>
      <label className="text-[11px] text-[var(--text-secondary)]">{label}</label>
      <input
        type="number"
        min={min}
        max={max}
        value={value}
        onChange={(e) => onChange(Math.max(min, Math.min(max, Number(e.target.value) || min)))}
        className="chaldea-input mt-1 w-full text-xs"
      />
    </div>
  );
}
