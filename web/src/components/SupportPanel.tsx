import {
  ChevronDown,
  ChevronUp,
  Crop,
  Crown,
  Download,
  Lock,
  Sparkles,
  Star,
  Unlock,
  Users,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import type {
  CeCatalogEntry,
  CeTemplateItem,
  GrandBondCeEffect,
  MlbFilterMode,
  PresetConfig,
  ServantCatalogItem,
  ServantFormInfo,
  SupportClass,
  SupportPolicy,
} from '../types';
import { CeTemplateModal } from './CeTemplateModal';
import { formCategoryBadge } from './ServantPickerModal';

interface Props {
  preset: PresetConfig;
  expanded: boolean;
  ceTemplates?: CeTemplateItem[];
  onCeTemplatesChange?: (next: CeTemplateItem[]) => void;
  onToggleExpanded: () => void;
  onChange: (next: PresetConfig) => void;
  onNotify?: (msg: string, isError?: boolean) => void;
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

const CLASS_LABEL: Record<SupportClass, string> = Object.fromEntries(CLASSES) as Record<
  SupportClass,
  string
>;

const MLB_LABEL: Record<MlbFilterMode, string> = {
  any: '任意破数',
  mlb_only: '仅满破',
  non_mlb_only: '未满破',
};

function normKey(value: string): string {
  return value
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, '');
}

export function dedupeNormalized(values: string[]): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const raw of values) {
    const cleaned = raw.trim();
    const key = normKey(cleaned);
    if (!cleaned || !key || seen.has(key)) continue;
    seen.add(key);
    out.push(cleaned);
  }
  return out;
}

export function collectCandidateNames(item: ServantCatalogItem): string[] {
  const fromForms = item.forms.flatMap((f) => f.display_names);
  return dedupeNormalized(fromForms.length > 0 ? fromForms : [item.name]);
}

export function collectCandidateNps(item: ServantCatalogItem): string[] {
  const fromForms = item.forms.flatMap((f) => f.np_names);
  return dedupeNormalized([...(item.np_names ?? []), ...fromForms]);
}

export function computeAutoFormSelection(
  item: ServantCatalogItem,
  form?: ServantFormInfo
): { servant_names: string[]; np_names: string[] } {
  const allNames = collectCandidateNames(item);
  const allNps = collectCandidateNps(item);
  if (!item.has_distinct_kits || item.forms.length === 0) {
    return {
      servant_names: allNames,
      np_names: allNps,
    };
  }
  const target = form ?? item.forms[0];
  const formNames = dedupeNormalized(target.display_names);
  const formNps = dedupeNormalized(target.np_names);
  return {
    servant_names: formNames.length > 0 ? formNames : allNames,
    np_names: formNps.length > 0 ? formNps : allNps,
  };
}

function sameNormSet(a: string[], b: string[]): boolean {
  const sa = new Set(a.map(normKey).filter(Boolean));
  const sb = new Set(b.map(normKey).filter(Boolean));
  if (sa.size !== sb.size) return false;
  for (const k of sa) {
    if (!sb.has(k)) return false;
  }
  return true;
}

export function SupportPanel({
  preset,
  expanded,
  ceTemplates: externalCeTemplates,
  onCeTemplatesChange,
  onToggleExpanded,
  onChange,
  onNotify,
}: Props) {
  const s = preset.support;
  const [selectedServant, setSelectedServant] = useState<ServantCatalogItem | null>(null);
  const [manualCheckMode, setManualCheckMode] = useState(false);
  const [internalCeTemplates, setInternalCeTemplates] = useState<CeTemplateItem[]>([]);
  const [showCeModal, setShowCeModal] = useState(false);
  const [ceAutoQuery, setCeAutoQuery] = useState('');
  const [ceSuggestions, setCeSuggestions] = useState<CeCatalogEntry[]>([]);
  const [fetchingCe, setFetchingCe] = useState(false);

  const ceTemplates = externalCeTemplates ?? internalCeTemplates;
  const setCeTemplates = (updater: (prev: CeTemplateItem[]) => CeTemplateItem[]) => {
    if (onCeTemplatesChange) {
      onCeTemplatesChange(updater(ceTemplates));
    } else {
      setInternalCeTemplates(updater);
    }
  };

  const isGrandMode = preset.battle_mode !== 'normal' || s.grand_servant;
  const supportSlot = preset.team_slots.find((slot) => slot.is_support);
  const supportSn = supportSlot?.sn ?? '';
  const supportSlotName = supportSlot?.name ?? '';

  const grandNormalList = useMemo(() => {
    const raw = (s.grand_normal_ces ?? []).filter(Boolean);
    if (raw.length > 0) return raw;
    const primary = (supportSlot?.ce_name ?? '').trim();
    return primary && !primary.includes('活动') ? [primary] : [];
  }, [s.grand_normal_ces, supportSlot?.ce_name]);

  const grandRewardList = useMemo(() => {
    const raw = (s.grand_reward_ces ?? []).filter(Boolean);
    if (raw.length > 0) return raw;
    const reward = (supportSlot?.reward_ce_name ?? '').trim();
    return reward && !reward.includes('活动') ? [reward] : [];
  }, [s.grand_reward_ces, supportSlot?.reward_ce_name]);

  useEffect(() => {
    if (externalCeTemplates !== undefined) return;
    api
      .listCeTemplates()
      .then((list) => setInternalCeTemplates(list))
      .catch(() => {});
  }, [externalCeTemplates]);

  // Debounced autocomplete for Item #12 (auto-prepare CE template by name)
  useEffect(() => {
    const q = ceAutoQuery.trim();
    if (!q) {
      setCeSuggestions([]);
      return;
    }
    let alive = true;
    const timer = window.setTimeout(() => {
      api
        .searchCeCatalog(q, 8)
        .then((list) => {
          if (alive) setCeSuggestions(list);
        })
        .catch(() => {
          if (alive) setCeSuggestions([]);
        });
    }, 120);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [ceAutoQuery]);

  const handleAutoFetchCe = async (name: string, atlasId?: number) => {
    const targetName = name.trim();
    if (!targetName || fetchingCe) return;
    setFetchingCe(true);
    try {
      const created = await api.autoFetchCeTemplate({ name: targetName, atlas_id: atlasId });
      setCeTemplates((prev) => [created, ...prev.filter((t) => t.name !== created.name)]);
      if (!isGrandMode && !s.craft_essences.includes(created.name)) {
        updateNormalCraftEssences([...s.craft_essences, created.name]);
      }
      setCeAutoQuery('');
      setCeSuggestions([]);
      onNotify?.(
        isGrandMode
          ? `已生成礼装模板「${created.name}」，可直接在上方冠位助战备选中选用`
          : `已自动从图鉴生成并启用礼装模板「${created.name}」`
      );
    } catch (err) {
      onNotify?.(`自动生成礼装模板失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setFetchingCe(false);
    }
  };

  const updateNormalCraftEssences = (nextList: string[]) => {
    const cleaned = Array.from(new Set(nextList.map((x) => x.trim()).filter(Boolean)));
    const nextSlots = preset.team_slots.map((slot) =>
      slot.is_support
        ? {
            ...slot,
            ce_name: cleaned[0] ?? '',
            ce_candidates: cleaned,
          }
        : slot
    );
    onChange({
      ...preset,
      team_slots: nextSlots,
      support: {
        ...s,
        mode: 'preferred',
        craft_essences: cleaned,
        grand_normal_ces: cleaned,
      },
    });
  };

  const updateGrandCeLists = (nextNormalRaw: string[], nextRewardRaw: string[]) => {
    const nextNormal = Array.from(new Set(nextNormalRaw.map((x) => x.trim()).filter(Boolean)));
    const nextReward = Array.from(new Set(nextRewardRaw.map((x) => x.trim()).filter(Boolean)));
    const merged = Array.from(new Set([...nextNormal, ...nextReward]));
    const nextSlots = preset.team_slots.map((slot) =>
      slot.is_support
        ? {
            ...slot,
            ce_name: nextNormal[0] ?? '',
            ce_candidates: nextNormal,
            reward_ce_name: nextReward[0] ?? '',
            reward_ce_candidates: nextReward,
          }
        : slot
    );
    onChange({
      ...preset,
      team_slots: nextSlots,
      support: {
        ...s,
        mode: 'preferred',
        grand_normal_ces: nextNormal,
        grand_reward_ces: nextReward,
        craft_essences: merged,
      },
    });
  };

  // Instant sync metadata whenever the +助战 slot changes in the Party Board above
  useEffect(() => {
    setManualCheckMode(false);
    if (!supportSn && !supportSlotName) {
      setSelectedServant(null);
      return;
    }
    if (selectedServant && supportSn && selectedServant.sn === supportSn) return;
    let alive = true;
    const req = supportSn
      ? api.getServantBySn(supportSn)
      : api.searchServants(supportSlotName, 5);
    req
      .then((list) => {
        if (!alive) return;
        const matched =
          (supportSn ? list.find((item) => item.sn === supportSn) : undefined) ?? list[0] ?? null;
        setSelectedServant(matched);
      })
      .catch(() => {
        if (alive) setSelectedServant(null);
      });
    return () => {
      alive = false;
    };
  }, [supportSn, supportSlotName]);

  const patchSupport = (patch: Partial<SupportPolicy>) => {
    onChange({
      ...preset,
      support: { ...s, ...patch },
    });
  };

  const candidateNames = useMemo(() => {
    const base = selectedServant ? collectCandidateNames(selectedServant) : [];
    return dedupeNormalized([...base, ...s.servant_names]);
  }, [selectedServant, s.servant_names]);

  const candidateNps = useMemo(() => {
    const base = selectedServant ? collectCandidateNps(selectedServant) : [];
    return dedupeNormalized([...base, ...s.np_names]);
  }, [selectedServant, s.np_names]);

  const activeFormIndex = useMemo(() => {
    if (!selectedServant || !selectedServant.has_distinct_kits || selectedServant.forms.length === 0) {
      return 0;
    }
    const idx = selectedServant.forms.findIndex((form) => {
      const expected = computeAutoFormSelection(selectedServant, form);
      return (
        sameNormSet(s.servant_names, expected.servant_names) &&
        (expected.np_names.length === 0 || sameNormSet(s.np_names, expected.np_names))
      );
    });
    return idx >= 0 ? idx : 0;
  }, [selectedServant, s.servant_names, s.np_names]);

  const applyForm = (form?: ServantFormInfo) => {
    if (!selectedServant) return;
    const auto = computeAutoFormSelection(selectedServant, form);
    patchSupport({
      mode: 'preferred',
      servant_names: auto.servant_names,
      np_names: auto.np_names,
    });
  };

  const handleToggleManualMode = (manual: boolean) => {
    setManualCheckMode(manual);
    if (!manual && selectedServant) {
      const activeForm = selectedServant.has_distinct_kits
        ? selectedServant.forms[activeFormIndex]
        : undefined;
      applyForm(activeForm);
    }
  };

  const isNameChecked = (name: string) => {
    const k = normKey(name);
    return s.servant_names.some((n) => normKey(n) === k);
  };

  const isNpChecked = (np: string) => {
    const k = normKey(np);
    return s.np_names.some((n) => normKey(n) === k);
  };

  const toggleServantName = (name: string) => {
    if (!manualCheckMode) return;
    const k = normKey(name);
    const exists = s.servant_names.some((n) => normKey(n) === k);
    const next = exists
      ? s.servant_names.filter((n) => normKey(n) !== k)
      : [...s.servant_names, name];
    patchSupport({ mode: 'preferred', servant_names: next });
  };

  const toggleNpName = (np: string) => {
    if (!manualCheckMode) return;
    const k = normKey(np);
    const exists = s.np_names.some((n) => normKey(n) === k);
    const next = exists ? s.np_names.filter((n) => normKey(n) !== k) : [...s.np_names, np];
    patchSupport({ mode: 'preferred', np_names: next });
  };

  const ceTemplateMap = useMemo(() => {
    const m: Record<string, CeTemplateItem> = {};
    for (const item of ceTemplates) m[item.name] = item;
    return m;
  }, [ceTemplates]);

  const toggleCeTemplate = (name: string) => {
    const exists = s.craft_essences.includes(name);
    const next = exists
      ? s.craft_essences.filter((c) => c !== name)
      : [...s.craft_essences, name];
    updateNormalCraftEssences(next);
  };

  const missingSyncedCes = useMemo(() => {
    const wanted = [
      ...(isGrandMode ? grandNormalList : []),
      ...(isGrandMode ? grandRewardList : []),
      supportSlot?.ce_name,
      preset.battle_mode !== 'normal' && supportSlot?.is_grand ? supportSlot?.reward_ce_name : '',
    ]
      .map((x) => (x ?? '').trim())
      .filter((x) => x && !x.includes('活动') && !ceTemplateMap[x]);
    return Array.from(new Set(wanted));
  }, [
    isGrandMode,
    grandNormalList,
    grandRewardList,
    supportSlot?.ce_name,
    supportSlot?.reward_ce_name,
    supportSlot?.is_grand,
    preset.battle_mode,
    ceTemplateMap,
  ]);

  const activeSkillSummary = s.min_skill_levels.some((v) => v > 0)
    ? `技 ${s.min_skill_levels.join('/')}`
    : '';
  const appendSkillSummary = s.min_append_levels.some((v) => v > 0)
    ? `被 ${s.min_append_levels.join('/')}`
    : '';
  const formBadge = selectedServant ? formCategoryBadge(selectedServant.form_category) : null;

  return (
    <div className="panel-card rounded-xl">
      {/* Compact Inline Summary Header (Item #11: enlarged & bold key pre-battle checks) */}
      <button
        type="button"
        onClick={onToggleExpanded}
        className="flex w-full flex-wrap items-center justify-between gap-2 px-4 py-3 text-left transition hover:bg-white/[0.02]"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-sm font-bold text-emerald-300">
            <Users className="h-4 w-4" />
            智能助战
          </span>
          <span className="rounded-md bg-emerald-500/20 px-2.5 py-0.5 text-sm font-bold text-emerald-100">
            {s.servant_names.length > 0 ? s.servant_names.join(' / ') : '未限定从者'}
          </span>
          {s.np_names.length > 0 && (
            <span className="rounded-md bg-amber-500/18 px-2 py-0.5 text-xs font-semibold text-amber-200">
              宝具：{s.np_names.join(' / ')}
            </span>
          )}
          {formBadge && (
            <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${formBadge.cls}`}>
              {formBadge.label}
            </span>
          )}

          {/* Prominent pre-battle check stats */}
          <div className="flex flex-wrap items-center gap-1.5 text-[13px] font-bold">
            <span className="rounded bg-slate-800/80 px-2 py-0.5 text-slate-200">
              {CLASS_LABEL[s.support_class] || s.support_class}
            </span>
            {s.min_servant_level > 1 && (
              <span className="rounded bg-amber-500/20 px-2 py-0.5 text-amber-200">
                Lv≥{s.min_servant_level}
              </span>
            )}
            {s.min_np_level > 1 && (
              <span className="rounded bg-rose-500/20 px-2 py-0.5 text-rose-200">
                宝≥{s.min_np_level}
              </span>
            )}
            {s.min_class_score > 0 && (
              <span className="rounded bg-violet-500/20 px-2 py-0.5 text-violet-200">
                星盘+{s.min_class_score}
              </span>
            )}
            {s.grand_servant && s.min_grand_score > 0 && (
              <span className="rounded bg-cyan-500/20 px-2 py-0.5 text-cyan-200">
                冠+{s.min_grand_score}
              </span>
            )}
            {activeSkillSummary && (
              <span className="rounded bg-sky-500/18 px-2 py-0.5 text-sky-200">
                {activeSkillSummary}
              </span>
            )}
            {appendSkillSummary && (
              <span className="rounded bg-indigo-500/20 px-2 py-0.5 text-indigo-200">
                {appendSkillSummary}
              </span>
            )}
            <span className="rounded bg-slate-800/80 px-2 py-0.5 text-xs font-semibold text-amber-300">
              {MLB_LABEL[s.mlb_mode]}
            </span>
          </div>
        </div>

        <span className="inline-flex items-center gap-1 text-xs font-semibold text-sky-400">
          {expanded ? '收起' : '展开筛选'}
          {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </span>
      </button>

      {/* Expanded Two-Column Support Filter Panel */}
      {expanded && (
        <div className="border-t border-[var(--border-hairline)] p-4">
          <div className="grid grid-cols-12 gap-6">
            {/* LEFT COLUMN: Servant Identity, Form Selection & Checkboxes */}
            <div className="col-span-6 space-y-3.5">
              {/* Synced Support Servant Header + Auto/Manual Switch */}
              <div className="flex items-center justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2.5">
                  {supportSlot?.avatar_url || selectedServant?.avatar_url ? (
                    <img
                      src={supportSlot?.avatar_url || selectedServant?.avatar_url}
                      alt={supportSlotName}
                      className="h-9 w-9 shrink-0 rounded-lg border border-emerald-400/40 object-cover"
                    />
                  ) : null}
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-[var(--text-primary)]">
                        {supportSlotName || '未指定助战从者'}
                      </span>
                      {formBadge && (
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${formBadge.cls}`}
                        >
                          {formBadge.label}
                        </span>
                      )}
                    </div>
                    {!supportSlotName && (
                      <div className="text-xs text-[var(--text-muted)]">
                        请先在上方编队「助战」位选择从者
                      </div>
                    )}
                  </div>
                </div>

                {/* Auto / Manual Matching Mode Switch */}
                <div className="flex shrink-0 items-center rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => handleToggleManualMode(false)}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-semibold transition ${
                      !manualCheckMode
                        ? 'bg-sky-500/25 text-sky-200'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <Lock className="h-3 w-3" />
                    自动匹配
                  </button>
                  <button
                    type="button"
                    onClick={() => handleToggleManualMode(true)}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-semibold transition ${
                      manualCheckMode
                        ? 'bg-amber-500/25 text-amber-200'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <Unlock className="h-3 w-3" />
                    手动勾选
                  </button>
                </div>
              </div>

              {/* Ascension / Form Selector */}
              {selectedServant && (
                <div>
                  <div className="mb-1.5 text-xs font-bold text-[var(--text-secondary)]">
                    目标灵基形态
                  </div>
                  {selectedServant.has_distinct_kits && selectedServant.forms.length > 0 ? (
                    <div className="grid grid-cols-2 gap-2">
                      {selectedServant.forms.map((form, idx) => {
                        const active = !manualCheckMode && activeFormIndex === idx;
                        return (
                          <button
                            key={form.form_label}
                            type="button"
                            onClick={() => {
                              setManualCheckMode(false);
                              applyForm(form);
                            }}
                            className={`rounded-lg border px-3 py-2 text-left transition ${
                              active
                                ? 'border-amber-400 bg-amber-400/15'
                                : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] hover:border-amber-400/50'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-1 text-xs font-bold text-[var(--text-primary)]">
                              <span>{form.form_label}</span>
                              {form.distinguish_by === 'name' && (
                                <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-rose-200">
                                  按名区分
                                </span>
                              )}
                              {form.distinguish_by === 'np' && (
                                <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                                  按宝具区分
                                </span>
                              )}
                            </div>
                            {form.kit_summary && (
                              <div className="mt-1 text-[11px] text-[var(--text-secondary)]">
                                {form.kit_summary}
                              </div>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="inline-flex items-center gap-1.5 rounded-lg border border-sky-400/50 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-200">
                      <Sparkles className="h-3.5 w-3.5" />
                      全灵基（技能/宝具模组一致）
                    </div>
                  )}
                </div>
              )}

              {/* Candidate Servant Name Checkboxes */}
              <div className="panel-subtle rounded-lg p-3">
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs font-bold text-[var(--text-primary)]">匹配从者名</span>
                  <span className="text-[11px] text-[var(--text-muted)]">
                    {manualCheckMode ? '可自由勾选' : '随形态自动勾选'}
                  </span>
                </div>
                {candidateNames.length === 0 ? (
                  <div className="text-xs text-[var(--text-muted)]">暂无候选从者名</div>
                ) : (
                  <div className="flex flex-wrap gap-x-4 gap-y-2">
                    {candidateNames.map((name) => {
                      const checked = isNameChecked(name);
                      return (
                        <label
                          key={name}
                          className={`inline-flex items-center gap-2 text-[13px] ${
                            manualCheckMode ? 'cursor-pointer' : 'cursor-default'
                          } ${
                            checked
                              ? 'font-semibold text-[var(--text-primary)]'
                              : 'text-[var(--text-muted)]'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={!manualCheckMode}
                            onChange={() => toggleServantName(name)}
                            className="h-4 w-4 accent-emerald-400 disabled:opacity-80"
                          />
                          {name}
                        </label>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Candidate Noble Phantasm Name Checkboxes */}
              <div className="panel-subtle rounded-lg p-3">
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs font-bold text-[var(--text-primary)]">匹配宝具名</span>
                  <span className="text-[11px] text-[var(--text-muted)]">
                    {manualCheckMode ? '不勾选则忽略宝具名' : '随形态自动勾选'}
                  </span>
                </div>
                {candidateNps.length === 0 ? (
                  <div className="text-xs text-[var(--text-muted)]">暂无候选宝具名</div>
                ) : (
                  <div className="flex flex-wrap gap-x-4 gap-y-2">
                    {candidateNps.map((np) => {
                      const checked = isNpChecked(np);
                      return (
                        <label
                          key={np}
                          className={`inline-flex items-center gap-2 text-[13px] ${
                            manualCheckMode ? 'cursor-pointer' : 'cursor-default'
                          } ${
                            checked
                              ? 'font-semibold text-amber-200'
                              : 'text-[var(--text-muted)]'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={!manualCheckMode}
                            onChange={() => toggleNpName(np)}
                            className="h-4 w-4 accent-amber-400 disabled:opacity-80"
                          />
                          {np}
                        </label>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Support CE Image Recognition Templates moved to balanced position below */}
              {/* Support Class Tabs */}
              <div>
                <div className="mb-1.5 text-xs font-bold text-[var(--text-secondary)]">
                  助战职阶页签
                </div>
                <div className="flex flex-wrap gap-1">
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
            </div>

            {/* RIGHT COLUMN: Servant Build / Training Requirements + CE Image Recognition (balanced heights) */}
            <div className="col-span-6 space-y-3.5 border-l border-[var(--border-hairline)] pl-6">
              <div className="text-sm font-bold text-[var(--text-primary)]">从者练度与礼装要求</div>

              {/* Numeric Thresholds */}
              <div className="grid grid-cols-4 gap-2.5">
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
                  label="职阶星盘 +"
                  value={s.min_class_score}
                  min={0}
                  max={999}
                  onChange={(v) => patchSupport({ min_class_score: v })}
                />
                <NumField
                  label={s.grand_servant ? '冠位星图 +' : '刷新上限'}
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

              {/* Active 3 (default 10/10/10) + Append 5 (default 0/0/0/0/0) Skill Matrix */}
              <div className="grid grid-cols-2 gap-3">
                <div className="panel-subtle rounded-lg p-3">
                  <div className="text-xs font-bold text-amber-300">主动技能最低等级（1–3）</div>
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
                        className="chaldea-input px-2 py-1.5 text-center text-sm font-semibold"
                      />
                    ))}
                  </div>
                </div>

                <div className="panel-subtle rounded-lg p-3">
                  <div className="text-xs font-bold text-sky-300">被动技能最低等级（1–5）</div>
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
                        className="chaldea-input px-1 py-1.5 text-center text-sm font-semibold"
                      />
                    ))}
                  </div>
                </div>
              </div>

              {/* MLB + Grand Bond CE Effect / Fallback */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="flex items-center gap-1 text-xs font-bold text-[var(--text-secondary)]">
                    <Star className="h-3.5 w-3.5 text-amber-400" />
                    礼装满破
                  </label>
                  <div className="mt-1.5 grid grid-cols-3 gap-1">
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
                    <label className="flex items-center gap-1 text-xs font-bold text-cyan-300">
                      <Crown className="h-3.5 w-3.5" />
                      冠位羁绊礼装
                    </label>
                    <div className="mt-1.5 grid grid-cols-3 gap-1">
                      {(
                        [
                          ['ignore', '无'],
                          ['np_50', 'NP50%'],
                          ['default', '羁绊效果'],
                        ] as [GrandBondCeEffect, string][]
                      ).map(([val, lbl]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => patchSupport({ grand_bond_ce_effect: val })}
                          className={`rounded-md border py-1.5 text-xs ${
                            s.grand_bond_ce_effect === val
                              ? 'border-cyan-400 bg-cyan-500/20 font-semibold text-cyan-200'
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
                    <label className="text-xs font-bold text-[var(--text-secondary)]">
                      刷新耗尽后
                    </label>
                    <div className="mt-1.5 grid grid-cols-2 gap-1">
                      {(
                        [
                          ['manual', '停机手选'],
                          ['abort', '中止任务'],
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

              {/* Compact CE template preparation tool in Grand mode (actual 4+4 slots live in Formation board above!) */}
              {isGrandMode && (
                <div className="panel-subtle rounded-lg p-3">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-cyan-200">
                      助战礼装模板补充（备选顺序已在上方编队卡中配置）
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowCeModal(true)}
                      className="inline-flex items-center gap-1 rounded-md border border-amber-400/45 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25"
                    >
                      <Crop className="h-3 w-3" />
                      截图自建模板
                    </button>
                  </div>

                  {missingSyncedCes.length > 0 && (
                    <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[11px] text-amber-200">
                      <span>以下礼装暂无识别模板：</span>
                      {missingSyncedCes.map((nm) => (
                        <button
                          key={nm}
                          type="button"
                          disabled={fetchingCe}
                          onClick={() => handleAutoFetchCe(nm)}
                          className="inline-flex items-center gap-1 rounded border border-amber-400/50 bg-amber-500/15 px-1.5 py-0.5 font-semibold hover:bg-amber-500/25"
                        >
                          <Download className="h-3 w-3" />
                          自动生成「{nm}」
                        </button>
                      ))}
                    </div>
                  )}

                  <div className="relative flex gap-1.5">
                    <input
                      value={ceAutoQuery}
                      onChange={(e) => setCeAutoQuery(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          void handleAutoFetchCe(ceAutoQuery);
                        }
                      }}
                      placeholder="输入礼装名自动从图鉴建模板（如黑杯/幻想公主）..."
                      className="chaldea-input min-w-0 flex-1 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      disabled={fetchingCe || !ceAutoQuery.trim()}
                      onClick={() => void handleAutoFetchCe(ceAutoQuery)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-sky-500/25 px-3 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-500/35 disabled:opacity-40"
                    >
                      <Download className="h-3.5 w-3.5" />
                      {fetchingCe ? '生成中' : '自动准备'}
                    </button>
                    {ceSuggestions.length > 0 && (
                      <div className="panel-card absolute top-full right-0 left-0 z-30 mt-1 max-h-48 overflow-y-auto rounded-lg p-1 shadow-xl">
                        {ceSuggestions.map((entry) => (
                          <button
                            key={entry.id}
                            type="button"
                            onClick={() => void handleAutoFetchCe(entry.name, entry.id)}
                            className="flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-xs hover:bg-sky-500/20"
                          >
                            <span className="truncate font-medium text-[var(--text-primary)]">
                              {entry.name}
                            </span>
                            <span className="ml-2 shrink-0 text-[10px] text-amber-300">
                              ★{entry.rarity} · C{entry.cost}
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* In Normal mode, keep compact CE recognition inside right column */}
              {!isGrandMode && (
                <div className="panel-subtle rounded-lg p-3">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-[var(--text-primary)]">
                      助战礼装图像识别（与上方助战槽实时同步）
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowCeModal(true)}
                      className="inline-flex items-center gap-1 rounded-md border border-amber-400/45 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25"
                    >
                      <Crop className="h-3 w-3" />
                      截图自建模板
                    </button>
                  </div>

                  {s.craft_essences.length > 0 && (
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {s.craft_essences.map((name, idx) => {
                        const tpl = ceTemplateMap[name];
                        return (
                          <span
                            key={name}
                            className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-semibold ${
                              tpl
                                ? 'border-sky-400/50 bg-sky-500/15 text-sky-100'
                                : 'border-amber-400/50 bg-amber-500/15 text-amber-100'
                            }`}
                          >
                            <span className="rounded bg-black/30 px-1 text-[10px] text-sky-300">
                              #{idx + 1}
                            </span>
                            {tpl ? (
                              <img
                                src={tpl.image_url}
                                alt={name}
                                className="h-5 w-12 rounded object-cover"
                              />
                            ) : (
                              <button
                                type="button"
                                disabled={fetchingCe}
                                onClick={() => handleAutoFetchCe(name)}
                                className="rounded bg-amber-400/25 px-1 py-0.5 text-[10px] text-amber-200 hover:bg-amber-400/40"
                                title="暂无本地模板，点击从图鉴自动生成"
                              >
                                生成模板
                              </button>
                            )}
                            <span>{name}</span>
                            <button
                              type="button"
                              onClick={() => toggleCeTemplate(name)}
                              className="rounded p-0.5 text-sky-200/75 hover:bg-rose-500/30 hover:text-rose-200"
                            >
                              <X className="h-3 w-3" />
                            </button>
                          </span>
                        );
                      })}
                    </div>
                  )}

                  {missingSyncedCes.length > 0 && (
                    <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[11px] text-amber-200">
                      <span>编队所选礼装暂无模板：</span>
                      {missingSyncedCes.map((nm) => (
                        <button
                          key={nm}
                          type="button"
                          disabled={fetchingCe}
                          onClick={() => handleAutoFetchCe(nm)}
                          className="inline-flex items-center gap-1 rounded border border-amber-400/50 bg-amber-500/15 px-1.5 py-0.5 font-semibold hover:bg-amber-500/25"
                        >
                          <Download className="h-3 w-3" />
                          自动生成「{nm}」
                        </button>
                      ))}
                    </div>
                  )}

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <select
                      value=""
                      onChange={(e) => {
                        if (e.target.value) toggleCeTemplate(e.target.value);
                      }}
                      className="chaldea-input w-full py-1.5 text-xs"
                    >
                      <option value="">
                        {s.craft_essences.length > 0
                          ? '+ 继续添加备选礼装（按序匹配）...'
                          : '+ 选择已有识别礼装...'}
                      </option>
                      {ceTemplates.some((t) => t.source === 'custom') && (
                        <optgroup label="自定义 / 图鉴自动生成模板">
                          {ceTemplates
                            .filter((t) => t.source === 'custom' && !s.craft_essences.includes(t.name))
                            .map((t) => (
                              <option key={t.name} value={t.name}>
                                [自建] {t.name}
                              </option>
                            ))}
                        </optgroup>
                      )}
                      <optgroup label="内置羁绊加成礼装">
                        {ceTemplates
                          .filter((t) => t.category === 'bond' && !s.craft_essences.includes(t.name))
                          .map((t) => (
                            <option key={t.name} value={t.name}>
                              {t.name}
                            </option>
                          ))}
                      </optgroup>
                      <optgroup label="内置战斗 / QP 礼装">
                        {ceTemplates
                          .filter(
                            (t) =>
                              (t.category === 'combat' || t.category === 'qp') &&
                              !s.craft_essences.includes(t.name)
                          )
                          .map((t) => (
                            <option key={t.name} value={t.name}>
                              {t.name}
                            </option>
                          ))}
                      </optgroup>
                    </select>

                    <div className="relative flex gap-1">
                      <input
                        value={ceAutoQuery}
                        onChange={(e) => setCeAutoQuery(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            void handleAutoFetchCe(ceAutoQuery);
                          }
                        }}
                        placeholder="输入礼装名自动建模板（如黑杯/幻想公主）"
                        className="chaldea-input min-w-0 flex-1 py-1.5 text-xs"
                      />
                      <button
                        type="button"
                        disabled={fetchingCe || !ceAutoQuery.trim()}
                        onClick={() => void handleAutoFetchCe(ceAutoQuery)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-sky-500/25 px-2.5 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-500/35 disabled:opacity-40"
                      >
                        <Download className="h-3.5 w-3.5" />
                        {fetchingCe ? '生成中' : '自动准备'}
                      </button>

                      {ceSuggestions.length > 0 && (
                        <div className="panel-card absolute top-full right-0 left-0 z-30 mt-1 max-h-48 overflow-y-auto rounded-lg p-1 shadow-xl">
                          {ceSuggestions.map((entry) => (
                            <button
                              key={entry.id}
                              type="button"
                              onClick={() => void handleAutoFetchCe(entry.name, entry.id)}
                              className="flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-xs hover:bg-sky-500/20"
                            >
                              <span className="truncate font-medium text-[var(--text-primary)]">
                                {entry.name}
                              </span>
                              <span className="ml-2 shrink-0 text-[10px] text-amber-300">
                                ★{entry.rarity} · C{entry.cost}
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
      {showCeModal && (
        <CeTemplateModal
          customTemplates={ceTemplates.filter((t) => t.source === 'custom')}
          onSaved={(created) => {
            setCeTemplates((prev) => [created, ...prev.filter((t) => t.name !== created.name)]);
            if (isGrandMode) {
              if (!grandNormalList.includes(created.name)) {
                updateGrandCeLists([...grandNormalList, created.name], grandRewardList);
              }
            } else if (!s.craft_essences.includes(created.name)) {
              updateNormalCraftEssences([...s.craft_essences, created.name]);
            }
          }}
          onDeleted={(name) => {
            setCeTemplates((prev) => prev.filter((t) => !(t.source === 'custom' && t.name === name)));
            if (isGrandMode) {
              updateGrandCeLists(
                grandNormalList.filter((c) => c !== name),
                grandRewardList.filter((c) => c !== name)
              );
            } else if (s.craft_essences.includes(name)) {
              updateNormalCraftEssences(s.craft_essences.filter((c) => c !== name));
            }
          }}
          onClose={() => setShowCeModal(false)}
          onNotify={onNotify}
        />
      )}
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
      <label className="block text-xs font-semibold text-[var(--text-secondary)]">{label}</label>
      <input
        type="number"
        min={min}
        max={max}
        value={value}
        onChange={(e) => onChange(Math.max(min, Math.min(max, Number(e.target.value) || min)))}
        className="chaldea-input mt-1 w-full px-2 py-1.5 text-center text-sm font-semibold"
      />
    </div>
  );
}
