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

export function BondOptimizerTab({ preset, onApplyTeamToHome, onNotify }: Props) {
  const [servants, setServants] = useState<OwnedServantRecord[]>([]);
  const [bondCes, setBondCes] = useState<BondCeCatalogItem[]>([]);
  const [showCeDrawer, setShowCeDrawer] = useState(false);

  // Optimizer form state
  const [mode, setMode] = useState<BattleMode>(preset.battle_mode || 'normal');
  const [maxCost, setMaxCost] = useState(113);
  const [baseBond, setBaseBond] = useState(1318);
  const [maxBondLevel, setMaxBondLevel] = useState(14);
  const [onlyOwned, setOnlyOwned] = useState(true);
  const [allowedClasses, setAllowedClasses] = useState<string[]>([]);
  const [lockedSns, setLockedSns] = useState<string[]>([]);
  const [lockedCeCosts, setLockedCeCosts] = useState<Record<string, number>>({});
  const [supportPct, setSupportPct] = useState(15);
  const [supportFlat, setSupportFlat] = useState(0);
  const [supportTrait, setSupportTrait] = useState('');
  const [topK, setTopK] = useState(5);

  const [lockQuery, setLockQuery] = useState('');
  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<BondTeamRecommendation[] | null>(null);

  useEffect(() => {
    Promise.all([api.getRoster(), api.listBondCes()])
      .then(([rosterRes, ces]) => {
        setServants(rosterRes.servants);
        setBondCes(ces);
        // If user has 0 owned servants yet, default onlyOwned to false so they can immediately test!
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

  const lockSuggestions = useMemo(() => {
    const q = lockQuery.trim().toLowerCase();
    if (!q) return [];
    return servants
      .filter(
        (s) =>
          !lockedSns.includes(s.sn) &&
          (!onlyOwned || s.owned) &&
          (`${s.name} ${s.sn} ${s.servant_class}`.toLowerCase().includes(q))
      )
      .slice(0, 8);
  }, [servants, lockQuery, lockedSns, onlyOwned]);

  const ownedCeCount = useMemo(() => bondCes.filter((c) => c.owned).length, [bondCes]);

  const toggleClass = (cls: string) => {
    setAllowedClasses((prev) =>
      prev.includes(cls) ? prev.filter((c) => c !== cls) : [...prev, cls]
    );
  };

  const addLockedServant = (sn: string) => {
    if (lockedSns.length >= 5 || lockedSns.includes(sn)) return;
    setLockedSns([...lockedSns, sn]);
    setLockQuery('');
  };

  const removeLockedServant = (sn: string) => {
    setLockedSns((prev) => prev.filter((x) => x !== sn));
    setLockedCeCosts((prev) => {
      const next = { ...prev };
      delete next[sn];
      return next;
    });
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
      // Only send locked_ce_costs entries with > 0 cost (so 0 means free for a Bond CE)
      const cleanedLockedCosts: Record<string, number> = {};
      for (const sn of lockedSns) {
        if ((lockedCeCosts[sn] ?? 0) > 0) {
          cleanedLockedCosts[sn] = lockedCeCosts[sn];
        }
      }
      const req: BondOptimizerRequest = {
        battle_mode: mode,
        max_cost: maxCost,
        quest_base_bond: baseBond,
        allowed_classes: allowedClasses,
        required_servant_sns: lockedSns,
        locked_ce_costs: cleanedLockedCosts,
        excluded_servant_sns: [],
        max_bond_level: maxBondLevel,
        only_owned: onlyOwned,
        support_bond_bonus_pct: supportPct,
        support_bond_bonus_flat: supportFlat,
        support_required_traits: supportTrait.trim() ? [supportTrait.trim()] : [],
        grand_servant_sns: [],
        prefer_lower_bond: true,
        top_k: topK,
      };
      const res = await api.optimizeBond(req);
      setResults(res.recommendations);
      if (res.recommendations.length === 0) {
        onNotify('当前约束下未找到可行配队（请检查 Cost 上限、职阶限制或仓库已拥有从者数量）', true);
      } else {
        onNotify(`计算完成：已生成 Top ${res.recommendations.length} 最优羁绊配队`);
      }
    } catch (err) {
      onNotify(`计算失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setRunning(false);
    }
  };

  const applyRecommendation = (rec: BondTeamRecommendation) => {
    // Map the 5 owned recommended slots into slots 1..5, keeping slot 6 (or existing support) as Support
    const existingSupport = preset.team_slots.find((s) => s.is_support);
    const nextSlots: TeamSlotConfig[] = [];
    for (let i = 0; i < 5; i++) {
      const slot = rec.slots[i];
      if (slot) {
        const isGrand = slot.is_grand;
        const hasCombatCe = slot.locked_ce_cost > 0;
        nextSlots.push({
          slot: i + 1,
          sn: slot.sn,
          name: slot.name,
          servant_class: slot.servant_class,
          rarity: slot.rarity,
          np_color: null,
          is_support: false,
          is_grand: isGrand,
          ce_name: hasCombatCe ? `输出礼装(Cost ${slot.locked_ce_cost})` : slot.assigned_ce_names[0] || '',
          bond_ce_name: isGrand ? '冠位羁绊礼装' : '',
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
          is_support: false,
          is_grand: false,
          ce_name: '',
          bond_ce_name: '',
          reward_ce_name: '',
          ce_cost: 0,
        });
      }
    }
    nextSlots.push({
      slot: 6,
      sn: existingSupport?.sn ?? '',
      name: existingSupport?.name ?? (preset.support.servant_names[0] || '助战从者'),
      servant_class: existingSupport?.servant_class ?? '',
      rarity: existingSupport?.rarity ?? 5,
      np_color: existingSupport?.np_color ?? null,
      is_support: true,
      is_grand: mode !== 'normal',
      ce_name: supportTrait ? `${supportTrait}羁绊+${supportPct}%` : `下午茶 +${supportPct}%`,
      bond_ce_name: '',
      reward_ce_name: '',
      ce_cost: 0,
    });

    onApplyTeamToHome({
      ...preset,
      battle_mode: mode,
      grand_class: mode === 'grand_single' && allowedClasses.length === 1 ? allowedClasses[0] : preset.grand_class,
      team_slots: nextSlots,
      support: {
        ...preset.support,
        grand_servant: mode !== 'normal',
      },
    });
    onNotify(`已将最优方案 #${rec.rank}（总羁绊 +${rec.total_bond_gain}，Cost ${rec.total_cost}/${rec.max_cost}）应用至编队执行页`);
  };

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      {/* Left: Constraints & Bond CE Library */}
      <div className="space-y-4 lg:col-span-5">
        <div className="panel-card rounded-xl p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Calculator className="h-4 w-4 text-sky-400" />
            羁绊最大化自动配队器（REQ-15）
          </h2>
          <p className="mt-1 text-[11px] text-[var(--text-secondary)]">
            综合个人从者仓库、已有羁绊加成礼装（含特性 +20%）、Cost 上限与冠位 3 槽礼装机制，快速求解单局收益最高的 Top-K 编队。
          </p>

          {/* Battle Mode */}
          <div className="mt-3">
            <label className="text-[11px] font-medium text-[var(--text-secondary)]">战斗模式</label>
            <div className="mt-1.5 grid grid-cols-3 gap-1.5">
              {MODES.map((m) => (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => setMode(m.value)}
                  title={m.desc}
                  className={`rounded-lg border px-2 py-1.5 text-xs font-semibold transition ${
                    mode === m.value
                      ? 'border-cyan-400/60 bg-cyan-500/20 text-cyan-200'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>

          {/* Cost & Quest Base Bond */}
          <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">队伍 Cost 上限</label>
              <input
                type="number"
                min={0}
                max={200}
                value={maxCost}
                onChange={(e) => setMaxCost(Number(e.target.value) || 0)}
                className="chaldea-input mt-1 w-full text-xs"
              />
              <div className="mt-1 flex gap-1 text-[10px]">
                {[113, 115, 117].map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setMaxCost(c)}
                    className="panel-subtle rounded px-1.5 py-0.5 text-[var(--text-muted)] hover:text-sky-300"
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">关卡基础羁绊值</label>
              <input
                type="number"
                min={1}
                max={50000}
                value={baseBond}
                onChange={(e) => setBaseBond(Math.max(1, Number(e.target.value) || 815))}
                className="chaldea-input mt-1 w-full text-xs"
              />
              <div className="mt-1 flex flex-wrap gap-1 text-[10px]">
                {[815, 1318, 2636, 3164].map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() => setBaseBond(b)}
                    className="panel-subtle rounded px-1.5 py-0.5 text-[var(--text-muted)] hover:text-sky-300"
                  >
                    {b}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Bond Level Cap & Support CE */}
          <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">候选从者最高羁绊</label>
              <select
                value={maxBondLevel}
                onChange={(e) => setMaxBondLevel(Number(e.target.value))}
                className="chaldea-input mt-1 w-full text-xs"
              >
                <option value={8}>仅低于 9 绊 (≤8)</option>
                <option value={9}>9 绊及以下 (≤9)</option>
                <option value={14}>未满 15 绊 (≤14)</option>
                <option value={15}>不限（含满绊）</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">助战羁绊礼装加成 %</label>
              <div className="mt-1 flex gap-1.5">
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={supportPct}
                  onChange={(e) => setSupportPct(Number(e.target.value) || 0)}
                  className="chaldea-input w-16 text-xs"
                />
                <input
                  value={supportTrait}
                  onChange={(e) => setSupportTrait(e.target.value)}
                  placeholder="特性(空=全员)"
                  className="chaldea-input flex-1 text-xs"
                />
              </div>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={onlyOwned}
                onChange={(e) => setOnlyOwned(e.target.checked)}
              />
              仅从「已拥有」从者中配队
            </label>
            <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
              <span>助战固定值</span>
              <input
                type="number"
                min={0}
                max={200}
                value={supportFlat}
                onChange={(e) => setSupportFlat(Number(e.target.value) || 0)}
                className="chaldea-input w-14 py-0.5 text-center text-xs"
              />
              <span>返回前</span>
              <input
                type="number"
                min={1}
                max={10}
                value={topK}
                onChange={(e) => setTopK(Math.max(1, Math.min(10, Number(e.target.value) || 5)))}
                className="chaldea-input w-12 py-0.5 text-center text-xs"
              />
              <span>组</span>
            </div>
          </div>

          {/* Class Filter */}
          <div className="mt-3">
            <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
              <span>职阶限制（留空=不限）</span>
              {allowedClasses.length > 0 && (
                <button
                  type="button"
                  onClick={() => setAllowedClasses([])}
                  className="text-sky-400 hover:underline"
                >
                  清空
                </button>
              )}
            </div>
            <div className="mt-1.5 flex flex-wrap gap-1">
              {ALL_CLASSES.map((c) => {
                const active = allowedClasses.includes(c);
                return (
                  <button
                    key={c}
                    type="button"
                    onClick={() => toggleClass(c)}
                    className={`rounded border px-2 py-0.5 text-[10px] ${
                      active
                        ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                        : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                    }`}
                  >
                    {c}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Locked Required Servants */}
          <div className="mt-3 border-t border-[var(--border-hairline)] pt-3">
            <label className="text-[11px] font-medium text-[var(--text-secondary)]">
              锁定必上核心从者（如打手/拐，最多 5 位，可指定输出礼装 Cost）
            </label>
            <div className="relative mt-1.5">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
              <input
                value={lockQuery}
                onChange={(e) => setLockQuery(e.target.value)}
                placeholder="输入从者名添加锁定（如 摩根 / 公主 / 奥伯龙）..."
                className="chaldea-input w-full py-1.5 pl-8 text-xs"
              />
              {lockSuggestions.length > 0 && (
                <div className="panel-card absolute z-20 mt-1 max-h-48 w-full overflow-y-auto rounded-lg p-1 shadow-xl">
                  {lockSuggestions.map((s) => (
                    <button
                      key={s.sn}
                      type="button"
                      onClick={() => addLockedServant(s.sn)}
                      className="flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-xs hover:bg-sky-500/15"
                    >
                      <span>
                        <strong>{s.name}</strong>{' '}
                        <span className="text-[10px] text-[var(--text-muted)]">
                          {s.servant_class} · Cost {s.cost} · 绊{s.bond_level}
                        </span>
                      </span>
                      <Plus className="h-3.5 w-3.5 text-sky-400" />
                    </button>
                  ))}
                </div>
              )}
            </div>

            {lockedSns.length > 0 && (
              <div className="mt-2 space-y-1.5">
                {lockedSns.map((sn) => {
                  const s = servantBySn[sn];
                  return (
                    <div
                      key={sn}
                      className="panel-subtle flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs"
                    >
                      <span className="inline-flex items-center gap-1.5 truncate">
                        <Lock className="h-3 w-3 text-amber-400" />
                        <strong>{s?.name || sn}</strong>
                        <span className="text-[10px] text-[var(--text-muted)]">
                          (Cost {s?.cost ?? 16})
                        </span>
                      </span>
                      <div className="flex items-center gap-1.5">
                        <span className="text-[10px] text-[var(--text-muted)]">输出礼装Cost</span>
                        <select
                          value={lockedCeCosts[sn] ?? 0}
                          onChange={(e) =>
                            setLockedCeCosts((prev) => ({
                              ...prev,
                              [sn]: Number(e.target.value),
                            }))
                          }
                          className="chaldea-input py-0.5 text-[11px]"
                        >
                          <option value={0}>0（带羁绊礼装）</option>
                          <option value={12}>12（5★黑杯/宝石）</option>
                          <option value={9}>9（4★礼装）</option>
                          <option value={5}>5（3★礼装）</option>
                        </select>
                        <button
                          type="button"
                          onClick={() => removeLockedServant(sn)}
                          className="text-slate-400 hover:text-rose-300"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Run Optimizer Button */}
          <button
            type="button"
            disabled={running}
            onClick={handleOptimize}
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl bg-sky-500 px-4 py-2.5 text-sm font-bold text-slate-950 shadow-lg shadow-sky-500/20 hover:bg-sky-400 disabled:opacity-50"
          >
            <Sparkles className="h-4 w-4" />
            {running ? '正在穷举最优羁绊编队...' : '开始计算最优羁绊配队'}
          </button>
        </div>

        {/* Owned Bond CE Checklist (Collapsible) */}
        <div className="panel-card rounded-xl p-4">
          <button
            type="button"
            onClick={() => setShowCeDrawer((v) => !v)}
            className="flex w-full items-center justify-between text-xs font-semibold"
          >
            <span>
              我的羁绊加成礼装库（已启用 <strong className="text-sky-300">{ownedCeCount}</strong> /{' '}
              {bondCes.length}）
            </span>
            {showCeDrawer ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>

          {showCeDrawer && (
            <div className="mt-3 max-h-80 space-y-1.5 overflow-y-auto pr-1 text-xs">
              {bondCes.map((ce) => (
                <div
                  key={ce.id}
                  className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 ${
                    ce.owned
                      ? 'border-sky-400/35 bg-sky-500/10'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50 opacity-65'
                  }`}
                >
                  <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                    <input
                      type="checkbox"
                      checked={ce.owned}
                      onChange={(e) => updateBondCeItem(ce.id, { owned: e.target.checked })}
                    />
                    <span className="truncate font-medium">{ce.name}</span>
                    <span className="shrink-0 text-[10px] text-[var(--text-muted)]">
                      Cost {ce.cost} ·{' '}
                      {ce.bonus_percent > 0
                        ? `+${ce.mlb ? ce.bonus_percent : ce.non_mlb_percent}%`
                        : `+${ce.mlb ? ce.bonus_flat : ce.non_mlb_flat}`}
                    </span>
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
      </div>

      {/* Right: Top-K Recommendations */}
      <div className="space-y-4 lg:col-span-7">
        <div className="panel-card rounded-xl p-5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">推荐最优配队方案</h3>
            {results && (
              <span className="text-xs text-[var(--text-muted)]">共 {results.length} 套候选</span>
            )}
          </div>

          {!results ? (
            <div className="mt-5 rounded-xl border border-dashed border-[var(--border-hairline)] p-10 text-center text-xs text-[var(--text-muted)]">
              在左侧设置战斗模式、Cost 上限、必上核心打手与羁绊礼装库后，点击「开始计算最优羁绊配队」即可获得按单局总羁绊排序的 Top-K 方案。
            </div>
          ) : results.length === 0 ? (
            <div className="mt-5 rounded-xl border border-dashed border-amber-400/35 bg-amber-500/5 p-8 text-center text-xs text-amber-200">
              当前条件下无可行配队。建议：检查「从者仓库」是否已点亮足够从者、或放宽 Cost 上限 / 取消「仅已拥有」试算。
            </div>
          ) : (
            <div className="mt-4 space-y-4">
              {results.map((rec) => (
                <div
                  key={rec.rank}
                  className={`rounded-xl border p-4 ${
                    rec.rank === 1
                      ? 'border-amber-400/55 bg-amber-950/15 shadow-md shadow-amber-500/10'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/60'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] pb-3">
                    <div className="flex flex-wrap items-center gap-3">
                      <span
                        className={`rounded-lg px-2.5 py-1 text-xs font-bold ${
                          rec.rank === 1
                            ? 'bg-amber-400 text-slate-950'
                            : 'bg-sky-500/20 text-sky-200'
                        }`}
                      >
                        #{rec.rank}
                      </span>
                      <div>
                        <div className="text-base font-bold text-emerald-300">
                          单局总羁绊 +{rec.total_bond_gain.toLocaleString()}
                        </div>
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          Cost {rec.total_cost} / {rec.max_cost} · 均加成 +
                          {rec.avg_bonus_percent.toFixed(1)}%
                          {rec.total_bonus_flat > 0 && ` · 固定总加成 +${rec.total_bonus_flat}`}
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => applyRecommendation(rec)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-sky-400"
                    >
                      一键应用到编队执行页
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  {/* 5 Owned Slots */}
                  <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-5">
                    {rec.slots.map((slot) => (
                      <div
                        key={slot.slot}
                        className={`rounded-lg border p-2.5 text-xs ${
                          slot.is_grand
                            ? 'border-cyan-400/60 bg-cyan-950/20'
                            : 'border-[var(--border-hairline)] bg-slate-950/40'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="truncate font-bold">{slot.name}</span>
                          {slot.is_grand && <Crown className="h-3 w-3 shrink-0 text-cyan-300" />}
                          {slot.is_locked && !slot.is_grand && (
                            <Lock className="h-3 w-3 shrink-0 text-amber-400" />
                          )}
                        </div>
                        <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                          {slot.servant_class} · Cost {slot.servant_cost} · 绊{slot.bond_level}
                        </div>

                        <div className="mt-2 space-y-1">
                          {slot.locked_ce_cost > 0 && (
                            <div className="rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] text-rose-200">
                              输出礼装 (Cost {slot.locked_ce_cost})
                            </div>
                          )}
                          {slot.assigned_ce_names.length > 0 ? (
                            slot.assigned_ce_names.map((ceName, idx) => (
                              <div
                                key={idx}
                                className="truncate rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-200"
                                title={ceName}
                              >
                                {ceName}
                              </div>
                            ))
                          ) : slot.locked_ce_cost === 0 ? (
                            <div className="text-[10px] text-[var(--text-muted)]">无羁绊礼装</div>
                          ) : null}
                        </div>

                        <div className="mt-2 flex items-center justify-between border-t border-[var(--border-hairline)]/50 pt-1 text-[10px]">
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
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
