import {
  ArrowRight,
  Calculator,
  ChevronDown,
  ChevronUp,
  Crown,
  Lock,
  Plus,
  Search,
  Sparkles,
  Swords,
  Unlock,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import type {
  BattleMode,
  BondCeCatalogItem,
  BondOptimizerRequest,
  BondTeamRecommendation,
  OwnedServantRecord,
  PresetConfig,
  TeamSlotConfig,
} from '../types';

interface Props {
  preset: PresetConfig;
  onApplyTeamToHome: (nextPreset: PresetConfig) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

interface OptimizerDraftSlot {
  slot: number; // 1..5
  sn: string;
  isGrand: boolean;
  lockedCeLabel: string;
  lockedCeCost: number; // 0 = auto assign bond CE
}

const MODES: { value: BattleMode; label: string; desc: string }[] = [
  { value: 'normal', label: '普通战斗', desc: '5 自出 + 1 助战，每人 1 礼装' },
  { value: 'grand_single', label: '冠位战', desc: '单职阶、至多 1 名冠位（享额外奖励礼装槽）' },
  { value: 'grand_pillar', label: '冠位柱子战', desc: '不限职阶、多名冠位均享额外奖励礼装槽' },
];

const ALL_CLASSES = [
  'Saber',
  'Archer',
  'Lancer',
  'Rider',
  'Caster',
  'Assassin',
  'Berserker',
  'Ruler',
  'Avenger',
  'MoonCancer',
  'AlterEgo',
  'Foreigner',
  'Pretender',
  'Beast',
  'Shielder',
];

const SUPPORT_BOND_PRESETS: {
  id: string;
  label: string;
  pct: number;
  flat: number;
  traits: string[];
}[] = [
  { id: 'teatime', label: '迦勒底午茶时光（全员 +15%）', pct: 15, flat: 0, traits: [] },
  { id: 'lunchtime', label: '迦勒底午餐时光（全员 +10%）', pct: 10, flat: 0, traits: [] },
  { id: 'nff_love', label: '来自ＮＦＦ的爱（兽科 +20%）', pct: 20, flat: 0, traits: ['兽科从者'] },
  { id: 'chaldea_morning', label: '迦勒底之晨（活在当下人类 +20%）', pct: 20, flat: 0, traits: ['活在当下的人类'] },
  { id: 'sincere_stitch', label: '至诚的一针（拥有灵衣 +20%）', pct: 20, flat: 0, traits: ['拥有灵衣之人'] },
  { id: 'alien_god', label: '异星之神（星之力/恶 +20%）', pct: 20, flat: 0, traits: ['星', '恶'] },
  { id: 'portrait', label: '英灵肖像（固定 +50）', pct: 0, flat: 50, traits: [] },
  { id: 'none', label: '无羁绊加成 (+0%)', pct: 0, flat: 0, traits: [] },
];

const LOCKED_CE_OPTIONS: { label: string; cost: number }[] = [
  { label: '自动分配羁绊礼装（不锁定）', cost: 0 },
  { label: '锁定：黑之圣杯（Cost 12）', cost: 12 },
  { label: '锁定：其他 5★ 战斗礼装（Cost 12）', cost: 12 },
  { label: '锁定：4★ 战斗礼装（Cost 9）', cost: 9 },
  { label: '锁定：3★ 战斗礼装（Cost 5）', cost: 5 },
];

function createInitialDraftSlots(): OptimizerDraftSlot[] {
  return [1, 2, 3, 4, 5].map((slot) => ({
    slot,
    sn: '',
    isGrand: false,
    lockedCeLabel: '',
    lockedCeCost: 0,
  }));
}

export function BondOptimizerTab({ preset, onApplyTeamToHome, onNotify }: Props) {
  const [servants, setServants] = useState<OwnedServantRecord[]>([]);
  const [bondCes, setBondCes] = useState<BondCeCatalogItem[]>([]);
  const [showCeDrawer, setShowCeDrawer] = useState(true);

  // Party-style 5 own slots (empty = auto, filled = locked!) + Support slot 6
  const [draftSlots, setDraftSlots] = useState<OptimizerDraftSlot[]>(createInitialDraftSlots);
  const [supportPresetId, setSupportPresetId] = useState('teatime');
  const [pickerSlot, setPickerSlot] = useState<number | null>(null);
  const [pickerQuery, setPickerQuery] = useState('');

  // Compact constraints
  const [mode, setMode] = useState<BattleMode>(preset.battle_mode || 'normal');
  const [maxCost, setMaxCost] = useState(113);
  const [baseBond, setBaseBond] = useState(1318);
  const [maxBondLevel, setMaxBondLevel] = useState(14);
  const [onlyOwned, setOnlyOwned] = useState(true);
  const [allowedClasses, setAllowedClasses] = useState<string[]>([]);
  const [topK, setTopK] = useState(5);

  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<BondTeamRecommendation[] | null>(null);

  useEffect(() => {
    Promise.all([api.getRoster(), api.listBondCes()])
      .then(([rosterRes, ces]) => {
        setServants(rosterRes.servants);
        setBondCes(ces);
        if (rosterRes.stats.owned === 0) {
          setOnlyOwned(false);
        }
      })
      .catch((err) => {
        onNotify(`加载仓库/礼装数据失败：${err instanceof Error ? err.message : String(err)}`, true);
      });
  }, [onNotify]);

  const servantBySn = useMemo(() => {
    const map: Record<string, OwnedServantRecord> = {};
    for (const s of servants) map[s.sn] = s;
    return map;
  }, [servants]);

  const ceById = useMemo(() => {
    const map: Record<string, BondCeCatalogItem> = {};
    for (const c of bondCes) map[c.id] = c;
    return map;
  }, [bondCes]);

  const pickerCandidates = useMemo(() => {
    const used = new Set(draftSlots.map((d) => d.sn).filter(Boolean));
    const q = pickerQuery.trim().toLowerCase();
    return servants
      .filter((s) => {
        if (used.has(s.sn)) return false;
        if (onlyOwned && !s.owned) return false;
        if (
          allowedClasses.length > 0 &&
          !allowedClasses.some((c) => c.toLowerCase() === s.servant_class.toLowerCase())
        ) {
          return false;
        }
        if (q) {
          const hay = `${s.name} ${s.sn} ${s.servant_class} ${s.traits.join(' ')}`.toLowerCase();
          return hay.includes(q);
        }
        return true;
      })
      .slice(0, 40);
  }, [servants, draftSlots, pickerQuery, onlyOwned, allowedClasses]);

  const ownedCeCount = useMemo(() => bondCes.filter((c) => c.owned).length, [bondCes]);
  const activeSupportCe =
    SUPPORT_BOND_PRESETS.find((p) => p.id === supportPresetId) ?? SUPPORT_BOND_PRESETS[0];

  const updateDraftSlot = (slotNum: number, patch: Partial<OptimizerDraftSlot>) => {
    setDraftSlots((prev) =>
      prev.map((d) => {
        if (d.slot === slotNum) return { ...d, ...patch };
        if (mode === 'grand_single' && patch.isGrand) {
          return { ...d, isGrand: false };
        }
        return d;
      })
    );
  };

  const toggleClass = (cls: string) => {
    setAllowedClasses((prev) =>
      prev.includes(cls) ? prev.filter((c) => c !== cls) : [...prev, cls]
    );
  };

  const updateBondCeItem = async (
    id: string,
    patch: Partial<{ owned: boolean; mlb: boolean; count: number }>
  ) => {
    const next = bondCes.map((c) => (c.id === id ? { ...c, ...patch } : c));
    setBondCes(next);
    try {
      await api.saveBondCes(
        next.map((c) => ({ ce_id: c.id, owned: c.owned, mlb: c.mlb, count: c.count }))
      );
    } catch (err) {
      onNotify(`保存礼装库失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleOptimize = async () => {
    setRunning(true);
    try {
      const requiredSns = draftSlots.map((d) => d.sn).filter(Boolean);
      const lockedCeCosts: Record<string, number> = {};
      const grandSns: string[] = [];
      for (const d of draftSlots) {
        if (!d.sn) continue;
        if (d.lockedCeCost > 0) lockedCeCosts[d.sn] = d.lockedCeCost;
        if (d.isGrand) grandSns.push(d.sn);
      }

      const req: BondOptimizerRequest = {
        battle_mode: mode,
        max_cost: maxCost,
        quest_base_bond: baseBond,
        allowed_classes: allowedClasses,
        required_servant_sns: requiredSns,
        locked_ce_costs: lockedCeCosts,
        excluded_servant_sns: [],
        max_bond_level: maxBondLevel,
        only_owned: onlyOwned,
        support_bond_bonus_pct: activeSupportCe.pct,
        support_bond_bonus_flat: activeSupportCe.flat,
        support_required_traits: activeSupportCe.traits,
        grand_servant_sns: grandSns,
        prefer_lower_bond: true,
        top_k: topK,
      };
      const res = await api.optimizeBond(req);
      setResults(res.recommendations);
      if (res.recommendations.length === 0) {
        onNotify('当前约束下未找到可行配队，请检查 Cost 上限或放宽职阶/已拥有筛选', true);
      } else {
        onNotify(`已生成 Top ${res.recommendations.length} 最优羁绊编队`);
      }
    } catch (err) {
      onNotify(`计算失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setRunning(false);
    }
  };

  const applyRecommendation = (rec: BondTeamRecommendation) => {
    const existingSupport = preset.team_slots.find((s) => s.is_support);
    const nextSlots: TeamSlotConfig[] = [];
    for (let i = 0; i < 5; i++) {
      const slot = rec.slots[i];
      if (slot) {
        const svtMeta = servantBySn[slot.sn];
        const isGrand = slot.is_grand;
        const hasCombatCe = slot.locked_ce_cost > 0;
        const draftMatch = draftSlots.find((d) => d.sn === slot.sn);
        const combatCeName =
          draftMatch?.lockedCeLabel.includes('黑之圣杯')
            ? '黑之圣杯'
            : hasCombatCe
              ? '黑之圣杯'
              : slot.assigned_ce_names[0] || '';
        nextSlots.push({
          slot: i + 1,
          sn: slot.sn,
          name: slot.name,
          servant_class: slot.servant_class,
          rarity: slot.rarity,
          np_color: null,
          avatar_url: svtMeta?.avatar_url || '',
          is_support: false,
          is_grand: isGrand,
          ce_name: combatCeName,
          bond_ce_name: '',
          grand_bond_ce_effect: isGrand ? 'np_50' : 'ignore',
          reward_ce_name: isGrand
            ? hasCombatCe
              ? slot.assigned_ce_names[0] || ''
              : slot.assigned_ce_names[1] || ''
            : '',
          ce_cost: slot.locked_ce_cost + slot.ce_cost,
        });
      } else {
        nextSlots.push({
          slot: i + 1,
          sn: '',
          name: '',
          servant_class: '',
          rarity: 5,
          np_color: null,
          avatar_url: '',
          is_support: false,
          is_grand: false,
          ce_name: '',
          bond_ce_name: '',
          grand_bond_ce_effect: 'ignore',
          reward_ce_name: '',
          ce_cost: 0,
        });
      }
    }
    nextSlots.push({
      slot: 6,
      sn: existingSupport?.sn ?? '',
      name: existingSupport?.name ?? (preset.support.servant_names[0] || ''),
      servant_class: existingSupport?.servant_class ?? '',
      rarity: existingSupport?.rarity ?? 5,
      np_color: existingSupport?.np_color ?? null,
      avatar_url: existingSupport?.avatar_url ?? '',
      is_support: true,
      is_grand: mode !== 'normal',
      ce_name: activeSupportCe.label.split('（')[0],
      bond_ce_name: '',
      grand_bond_ce_effect: mode !== 'normal' ? preset.support.grand_bond_ce_effect : 'ignore',
      reward_ce_name: mode !== 'normal' ? activeSupportCe.label.split('（')[0] : '',
      ce_cost: 0,
    });

    onApplyTeamToHome({
      ...preset,
      battle_mode: mode,
      grand_class:
        mode === 'grand_single' && allowedClasses.length === 1
          ? allowedClasses[0]
          : preset.grand_class,
      team_slots: nextSlots,
      support: {
        ...preset.support,
        grand_servant: mode !== 'normal',
      },
    });
    onNotify(`已将方案 #${rec.rank}（总羁绊 +${rec.total_bond_gain}）一键应用到编队执行页`);
  };

  return (
    <div className="space-y-4">
      {/* Top Bar: Mode + Compact Constraints + Compute Button */}
      <div className="panel-card rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Calculator className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-semibold">羁绊最大化配队</h2>
            {MODES.map((m) => (
              <button
                key={m.value}
                type="button"
                onClick={() => setMode(m.value)}
                title={m.desc}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                  mode === m.value
                    ? 'border-cyan-400/70 bg-cyan-500/20 text-cyan-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                }`}
              >
                {m.value !== 'normal' ? (
                  <Crown className="h-3 w-3 text-cyan-300" />
                ) : (
                  <Swords className="h-3 w-3 text-sky-400" />
                )}
                {m.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            disabled={running}
            onClick={handleOptimize}
            className="inline-flex items-center gap-1.5 rounded-xl bg-sky-500 px-5 py-2 text-xs font-bold text-slate-950 shadow-md shadow-sky-500/20 hover:bg-sky-400 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {running ? '计算最优编队中...' : '开始计算最优羁绊配队'}
          </button>
        </div>

        {/* Compact Constraint Strip */}
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-[var(--border-hairline)] pt-3 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">Cost 上限</span>
            <input
              type="number"
              min={0}
              max={200}
              value={maxCost}
              onChange={(e) => setMaxCost(Number(e.target.value) || 0)}
              className="chaldea-input w-16 py-0.5 text-center text-xs"
            />
            {[113, 115, 117].map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => setMaxCost(c)}
                className="panel-subtle rounded px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:text-sky-300"
              >
                {c}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">基础羁绊</span>
            <input
              type="number"
              min={1}
              max={50000}
              value={baseBond}
              onChange={(e) => setBaseBond(Math.max(1, Number(e.target.value) || 815))}
              className="chaldea-input w-20 py-0.5 text-center text-xs"
            />
            {[815, 1318, 2636, 3164].map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => setBaseBond(b)}
                className="panel-subtle rounded px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:text-sky-300"
              >
                {b}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">候选羁绊</span>
            <select
              value={maxBondLevel}
              onChange={(e) => setMaxBondLevel(Number(e.target.value))}
              className="chaldea-input py-0.5 text-xs"
            >
              <option value={8}>仅 &lt; 9 绊 (≤8)</option>
              <option value={9}>≤ 9 绊</option>
              <option value={14}>未满 15 绊 (≤14)</option>
              <option value={15}>不限</option>
            </select>
          </div>

          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={onlyOwned}
              onChange={(e) => setOnlyOwned(e.target.checked)}
            />
            仅用仓库已拥有从者
          </label>

          <div className="flex items-center gap-1 text-[var(--text-secondary)]">
            <span>Top</span>
            <input
              type="number"
              min={1}
              max={10}
              value={topK}
              onChange={(e) => setTopK(Math.max(1, Math.min(10, Number(e.target.value) || 5)))}
              className="chaldea-input w-12 py-0.5 text-center text-xs"
            />
          </div>
        </div>

        {/* Class filter row */}
        <div className="mt-2.5 flex flex-wrap items-center gap-1 text-[10px]">
          <span className="mr-1 text-[var(--text-muted)]">职阶限制（留空=不限）：</span>
          {ALL_CLASSES.map((c) => {
            const active = allowedClasses.includes(c);
            return (
              <button
                key={c}
                type="button"
                onClick={() => toggleClass(c)}
                className={`rounded border px-2 py-0.5 ${
                  active
                    ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                }`}
              >
                {c}
              </button>
            );
          })}
          {allowedClasses.length > 0 && (
            <button
              type="button"
              onClick={() => setAllowedClasses([])}
              className="ml-1 text-sky-400 hover:underline"
            >
              清空
            </button>
          )}
        </div>
      </div>

      {/* Party-Style 6-Slot Builder (Manually added = Locked; Empty = Auto-fill!) */}
      <div className="panel-card rounded-xl p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs">
            <span className="font-semibold">编队模板（所见即所得）：</span>
            <span className="text-[var(--text-secondary)]">
              手动填入的从者与礼装自动锁定，留空槽位由算法从仓库自动穷举最优补全
            </span>
          </div>
          {draftSlots.some((d) => d.sn) && (
            <button
              type="button"
              onClick={() => setDraftSlots(createInitialDraftSlots())}
              className="text-[11px] text-[var(--text-muted)] hover:text-rose-300"
            >
              全部清空解锁
            </button>
          )}
        </div>

        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
          {draftSlots.map((d) => {
            const svt = d.sn ? servantBySn[d.sn] : undefined;
            const isLocked = Boolean(svt);
            return (
              <div
                key={d.slot}
                className={`flex flex-col justify-between rounded-xl border p-2.5 transition ${
                  isLocked
                    ? d.isGrand && mode !== 'normal'
                      ? 'border-cyan-400/70 bg-cyan-950/20'
                      : 'border-amber-400/55 bg-amber-950/15'
                    : 'border-dashed border-[var(--border-hairline)] bg-[var(--bg-subtle)]/40'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between text-[10px]">
                    <span
                      className={`inline-flex items-center gap-1 font-bold ${
                        isLocked ? 'text-amber-300' : 'text-[var(--text-muted)]'
                      }`}
                    >
                      {isLocked ? (
                        <>
                          <Lock className="h-3 w-3" />
                          位{d.slot} 已锁定
                        </>
                      ) : (
                        <>
                          <Unlock className="h-3 w-3" />
                          位{d.slot} 自动
                        </>
                      )}
                    </span>
                    <div className="flex items-center gap-1">
                      {mode !== 'normal' && isLocked && (
                        <button
                          type="button"
                          onClick={() => updateDraftSlot(d.slot, { isGrand: !d.isGrand })}
                          className={`rounded px-1.5 py-0.5 text-[9px] font-semibold ${
                            d.isGrand
                              ? 'bg-cyan-400/25 text-cyan-200 ring-1 ring-cyan-400/60'
                              : 'bg-slate-700/50 text-slate-400'
                          }`}
                        >
                          冠位
                        </button>
                      )}
                      {isLocked && (
                        <button
                          type="button"
                          onClick={() =>
                            updateDraftSlot(d.slot, {
                              sn: '',
                              isGrand: false,
                              lockedCeLabel: '',
                              lockedCeCost: 0,
                            })
                          }
                          title="清空解锁"
                          className="rounded p-0.5 text-slate-400 hover:text-rose-300"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Servant Picker Card */}
                  <button
                    type="button"
                    onClick={() => {
                      setPickerSlot(d.slot);
                      setPickerQuery('');
                    }}
                    className="mt-2 flex w-full items-center gap-2 rounded-lg border border-[var(--border-hairline)] bg-slate-950/40 p-1.5 text-left hover:border-sky-400/60"
                  >
                    {svt ? (
                      <>
                        <div className="h-10 w-10 shrink-0 overflow-hidden rounded-lg border border-[var(--border-hairline)] bg-slate-900">
                          {svt.avatar_url ? (
                            <img
                              src={svt.avatar_url}
                              alt={svt.name}
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="flex h-full w-full items-center justify-center text-[9px] text-sky-300">
                              {svt.servant_class.slice(0, 3)}
                            </div>
                          )}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-bold">{svt.name}</div>
                          <div className="text-[10px] text-[var(--text-secondary)]">
                            Cost {svt.cost} · 绊{svt.bond_level}
                          </div>
                        </div>
                      </>
                    ) : (
                      <div className="flex h-10 w-full items-center justify-center gap-1 text-[11px] text-[var(--text-muted)]">
                        <Plus className="h-3.5 w-3.5" />
                        点击锁定从者
                      </div>
                    )}
                  </button>
                </div>

                {/* Locked CE Select */}
                <div className="mt-2">
                  <select
                    disabled={!isLocked}
                    value={d.lockedCeLabel || '自动分配羁绊礼装（不锁定）'}
                    onChange={(e) => {
                      const opt = LOCKED_CE_OPTIONS.find((o) => o.label === e.target.value);
                      updateDraftSlot(d.slot, {
                        lockedCeLabel: opt?.label || '',
                        lockedCeCost: opt?.cost ?? 0,
                      });
                    }}
                    className="chaldea-input w-full px-1.5 py-1 text-[10px] disabled:opacity-45"
                  >
                    {LOCKED_CE_OPTIONS.map((o) => (
                      <option key={o.label} value={o.label}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            );
          })}

          {/* Slot 6: Support Bond CE Card (Cost 0) */}
          <div className="flex flex-col justify-between rounded-xl border border-emerald-400/50 bg-emerald-950/15 p-2.5">
            <div>
              <div className="flex items-center justify-between text-[10px]">
                <span className="font-bold text-emerald-300">+助战位（Cost 0）</span>
              </div>
              <div className="mt-2 flex h-10 items-center justify-center rounded-lg border border-emerald-400/25 bg-slate-950/35 text-xs font-semibold text-emerald-200">
                好友 / 助战从者
              </div>
            </div>
            <div className="mt-2">
              <div className="mb-0.5 text-[10px] text-emerald-300/80">助战羁绊礼装假设</div>
              <select
                value={supportPresetId}
                onChange={(e) => setSupportPresetId(e.target.value)}
                className="chaldea-input w-full px-1.5 py-1 text-[10px]"
              >
                {SUPPORT_BOND_PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Authentic CN Bond CE Library (Verified from Atlas Academy CN nice_equip.json) */}
      <div className="panel-card rounded-xl p-4">
        <button
          type="button"
          onClick={() => setShowCeDrawer((v) => !v)}
          className="flex w-full items-center justify-between text-xs font-semibold"
        >
          <span>
            国服真实羁绊加成礼装库（已启用 <strong className="text-sky-300">{ownedCeCount}</strong> /{' '}
            {bondCes.length} · 来源于 Atlas CN 实装数据库）
          </span>
          {showCeDrawer ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {showCeDrawer && (
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {bondCes.map((ce) => (
              <div
                key={ce.id}
                className={`flex items-center justify-between gap-2 rounded-lg border p-2 text-xs transition ${
                  ce.owned
                    ? 'border-sky-400/45 bg-sky-500/10'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/40 opacity-55 hover:opacity-90'
                }`}
              >
                <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                  <input
                    type="checkbox"
                    checked={ce.owned}
                    onChange={(e) => updateBondCeItem(ce.id, { owned: e.target.checked })}
                  />
                  {ce.icon_url && (
                    <img
                      src={ce.icon_url}
                      alt={ce.name}
                      loading="lazy"
                      className="h-8 w-8 shrink-0 rounded border border-[var(--border-hairline)] object-cover"
                    />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-semibold">{ce.name}</div>
                    <div className="truncate text-[10px] text-[var(--text-secondary)]">
                      Cost {ce.cost} · {ce.note}
                    </div>
                  </div>
                </label>
                {ce.owned && (
                  <button
                    type="button"
                    onClick={() => updateBondCeItem(ce.id, { mlb: !ce.mlb })}
                    className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      ce.mlb
                        ? 'bg-amber-500/25 text-amber-200'
                        : 'bg-slate-700/60 text-slate-300'
                    }`}
                  >
                    {ce.mlb ? '满破' : '未满破'}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Top-K Recommendations */}
      {results !== null && (
        <div className="panel-card rounded-xl p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold">最优羁绊配队推荐（按单局总羁绊收益排序）</h3>
            <span className="text-xs text-[var(--text-muted)]">共 {results.length} 套</span>
          </div>

          {results.length === 0 ? (
            <div className="rounded-xl border border-dashed border-amber-400/35 bg-amber-500/5 p-6 text-center text-xs text-amber-200">
              当前约束下无可行配队。建议检查「从者仓库」已拥有数量，或调整 Cost 上限 / 职阶限制。
            </div>
          ) : (
            <div className="space-y-3">
              {results.map((rec) => (
                <div
                  key={rec.rank}
                  className={`rounded-xl border p-3.5 ${
                    rec.rank === 1
                      ? 'border-amber-400/55 bg-amber-950/15'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] pb-2.5">
                    <div className="flex flex-wrap items-center gap-3">
                      <span
                        className={`rounded-lg px-2 py-0.5 text-xs font-bold ${
                          rec.rank === 1
                            ? 'bg-amber-400 text-slate-950'
                            : 'bg-sky-500/20 text-sky-200'
                        }`}
                      >
                        #{rec.rank}
                      </span>
                      <span className="text-base font-bold text-emerald-300">
                        总羁绊 +{rec.total_bond_gain.toLocaleString()}
                      </span>
                      <span className="text-xs text-[var(--text-secondary)]">
                        Cost {rec.total_cost} / {rec.max_cost} · 均加成 +
                        {rec.avg_bonus_percent.toFixed(1)}%
                        {rec.total_bonus_flat > 0 && ` · 固定 +${rec.total_bonus_flat}`}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => applyRecommendation(rec)}
                      className="inline-flex items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-sky-400"
                    >
                      一键应用到编队执行页
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-5">
                    {rec.slots.map((slot) => {
                      const svtMeta = servantBySn[slot.sn];
                      return (
                        <div
                          key={slot.slot}
                          className={`rounded-lg border p-2 text-xs ${
                            slot.is_grand
                              ? 'border-cyan-400/60 bg-cyan-950/20'
                              : 'border-[var(--border-hairline)] bg-slate-950/40'
                          }`}
                        >
                          <div className="flex items-center gap-2">
                            <div className="h-9 w-9 shrink-0 overflow-hidden rounded border border-[var(--border-hairline)] bg-slate-900">
                              {svtMeta?.avatar_url ? (
                                <img
                                  src={svtMeta.avatar_url}
                                  alt={slot.name}
                                  className="h-full w-full object-cover"
                                />
                              ) : (
                                <div className="flex h-full w-full items-center justify-center text-[9px] text-sky-300">
                                  {slot.servant_class.slice(0, 3)}
                                </div>
                              )}
                            </div>
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center gap-1">
                                <span className="truncate font-bold">{slot.name}</span>
                                {slot.is_grand && <Crown className="h-3 w-3 shrink-0 text-cyan-300" />}
                                {slot.is_locked && !slot.is_grand && (
                                  <Lock className="h-3 w-3 shrink-0 text-amber-400" />
                                )}
                              </div>
                              <div className="text-[10px] text-[var(--text-muted)]">
                                Cost {slot.servant_cost} · 绊{slot.bond_level}
                              </div>
                            </div>
                          </div>

                          <div className="mt-2 space-y-1">
                            {slot.locked_ce_cost > 0 && (
                              <div className="rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] text-rose-200">
                                锁定战斗礼装 (Cost {slot.locked_ce_cost})
                              </div>
                            )}
                            {slot.assigned_ce_ids.map((ceId, idx) => {
                              const ceMeta = ceById[ceId];
                              return (
                                <div
                                  key={idx}
                                  className="flex items-center gap-1 rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-200"
                                >
                                  {ceMeta?.icon_url && (
                                    <img
                                      src={ceMeta.icon_url}
                                      alt=""
                                      className="h-4 w-4 shrink-0 rounded-sm"
                                    />
                                  )}
                                  <span className="truncate">{slot.assigned_ce_names[idx]}</span>
                                </div>
                              );
                            })}
                          </div>

                          <div className="mt-1.5 flex items-center justify-between border-t border-[var(--border-hairline)]/50 pt-1 text-[10px]">
                            <span className="font-semibold text-emerald-300">+{slot.bond_gain}</span>
                            <span className="text-[var(--text-muted)]">
                              +{slot.bonus_percent.toFixed(0)}%
                            </span>
                          </div>
                          {slot.matched_traits.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-0.5">
                              {slot.matched_traits.map((t) => (
                                <span
                                  key={t}
                                  className="rounded bg-amber-500/15 px-1 text-[9px] text-amber-300"
                                >
                                  {t}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Servant Lock Picker Modal */}
      {pickerSlot !== null && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setPickerSlot(null)}
        >
          <div
            className="panel-card flex max-h-[80vh] w-full max-w-2xl flex-col rounded-2xl p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">锁定 {pickerSlot} 号位必上从者</h3>
              <button
                type="button"
                onClick={() => setPickerSlot(null)}
                className="rounded p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="relative mt-3">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-[var(--text-muted)]" />
              <input
                autoFocus
                value={pickerQuery}
                onChange={(e) => setPickerQuery(e.target.value)}
                placeholder="搜索从者名、职阶或特性（如 摩根 / 秩序 / 善）..."
                className="chaldea-input w-full pl-9 text-xs"
              />
            </div>
            <div className="mt-3 flex-1 overflow-y-auto pr-1">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {pickerCandidates.map((s) => (
                  <button
                    key={s.sn}
                    type="button"
                    onClick={() => {
                      updateDraftSlot(pickerSlot, {
                        sn: s.sn,
                        isGrand: mode !== 'normal' && s.is_grand,
                      });
                      setPickerSlot(null);
                    }}
                    className="panel-subtle flex items-center gap-2.5 rounded-xl p-2 text-left hover:border-sky-400/60"
                  >
                    <div className="h-10 w-10 shrink-0 overflow-hidden rounded-lg border border-[var(--border-hairline)] bg-slate-900">
                      {s.avatar_url ? (
                        <img src={s.avatar_url} alt={s.name} className="h-full w-full object-cover" />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-[9px] text-sky-300">
                          {s.servant_class.slice(0, 3)}
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between">
                        <span className="truncate text-xs font-bold">{s.name}</span>
                        <span className="text-[10px] text-amber-400">★{s.rarity}</span>
                      </div>
                      <div className="text-[10px] text-[var(--text-secondary)]">
                        {s.servant_class} · Cost {s.cost} · 绊{s.bond_level}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
