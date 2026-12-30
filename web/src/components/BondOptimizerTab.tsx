import {
  AlertTriangle,
  ArrowRight,
  Ban,
  Calculator,
  ChevronDown,
  ChevronUp,
  Crown,
  GripVertical,
  Lock,
  Plus,
  Shield,
  Sparkles,
  Swords,
  Unlock,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import {
  GRAND_CLASS_GROUPS,
  describeMinMasterLevelForCost,
  isServantClassAllowed,
  type BattleMode,
  type BondCeCatalogItem,
  type BondOptimizerRequest,
  type BondTeamRecommendation,
  type OwnedServantRecord,
  type PresetConfig,
  type ServantCatalogItem,
  type TeamSlotConfig,
} from '../types';
import { ServantPickerModal } from './ServantPickerModal';
import { loadPersisted, savePersisted } from '../utils/persist';

const BOND_OPT_STATE_KEY = 'fgo_maa_ui_v1_bond_optimizer';
const BOND_OPT_RESULTS_VERSION = 2;

interface BondOptPersistedState {
  draftSlots: OptimizerDraftSlot[];
  supportPresetId: string;
  supportSecondPresetId: string;
  mode: BattleMode;
  maxCost: number;
  baseBond: number;
  onlyOwned: boolean;
  grandClassGroup: string;
  topK: number;
  enableBond15Bonus: boolean;
  part2MainQuestMash: boolean;
  mashPaladinCost: boolean;
  excludeCappedServants: boolean;
  excludeBond15: boolean;
  excludeBond10To14: boolean;
  excludeBond9: boolean;
  treat10To14AsCapped: boolean;
  excludedSns: string[];
  resultsVersion?: number;
  results: BondTeamRecommendation[] | null;
  solvedSnapshot: {
    mode: BattleMode;
    supportAuto: boolean;
    supportSecondAuto: boolean;
    allowedClasses: string[];
  } | null;
}

interface Props {
  preset: PresetConfig;
  onApplyTeamToHome: (nextPreset: PresetConfig) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

interface OptimizerDraftSlot {
  slot: number; // 1..6 (1-3 frontline, 4-6 backline)
  sn: string;
  isSupport: boolean;
  isGrand: boolean;
  isCappedOverride: boolean;
  // Normal CE mode: 'auto' | 'combat:<name>:<cost>' | 'bond:<ce_id>'
  lockedCeValue: string;
  // Grand 0-Cost Reward CE mode: 'auto' | 'bond:<ce_id>'
  lockedRewardCeValue: string;
}

const CLASS_SHORT_MAP: Record<string, string> = {
  saber: '剑',
  archer: '弓',
  lancer: '枪',
  rider: '骑',
  caster: '术',
  assassin: '杀',
  berserker: '狂',
  shielder: '盾',
  ruler: '裁',
  avenger: '仇',
  mooncancer: '月',
  alterego: '丑',
  foreigner: '降',
  pretender: '伪',
  beast: '兽',
};

function classShortLabel(cls: string): string {
  if (!cls) return '未知';
  return CLASS_SHORT_MAP[cls.toLowerCase()] ?? cls;
}

const MODES: { value: BattleMode; label: string; desc: string }[] = [
  { value: 'normal', label: '普通战斗', desc: '5 自出 + 1 助战，每人 1 礼装' },
  { value: 'grand_single', label: '冠位战', desc: '限定单职阶/Extra组、至多 1 名冠位（含 0 Cost 奖励礼装位）' },
  { value: 'grand_pillar', label: '冠位柱子战', desc: '不限职阶、多名冠位均享 0 Cost 奖励礼装位' },
];

const BASE_BOND_PRESETS: { label: string; value: number }[] = [
  { label: '终章 / 冠位柱子战 (5436)', value: 5436 },
  { label: '冠位研钻战 最高级 (4748)', value: 4748 },
  { label: '白纸化 90★★ (3164)', value: 3164 },
  { label: '活动 90++ (1318)', value: 1318 },
  { label: '活动 90+ (1098)', value: 1098 },
  { label: '常规 Free (815)', value: 815 },
];

const COMBAT_CE_OPTIONS: { value: string; label: string; name: string; cost: number }[] = [
  { value: 'combat:黑之圣杯:12', label: '黑之圣杯（Cost 12 · 战斗礼装）', name: '黑之圣杯', cost: 12 },
  { value: 'combat:万华镜:12', label: '万华镜（Cost 12 · NP礼装）', name: '万华镜', cost: 12 },
  { value: 'combat:其他5★战斗礼装:12', label: '其他 5★ 攻击/NP礼装（Cost 12）', name: '5★战斗礼装', cost: 12 },
  { value: 'combat:4★战斗礼装:9', label: '4★ 战斗礼装（Cost 9）', name: '4★战斗礼装', cost: 9 },
  { value: 'combat:3★战斗礼装:5', label: '3★ 战斗礼装（Cost 5）', name: '3★战斗礼装', cost: 5 },
];

function createInitialDraftSlots(initialMode: BattleMode = 'normal'): OptimizerDraftSlot[] {
  return [1, 2, 3, 4, 5, 6].map((slot) => ({
    slot,
    sn: '',
    isSupport: slot === 3,
    isGrand: initialMode === 'grand_single' && slot === 1,
    isCappedOverride: false,
    lockedCeValue: 'auto',
    lockedRewardCeValue: 'auto',
  }));
}

export function BondOptimizerTab({ preset, onApplyTeamToHome, onNotify }: Props) {
  const savedState = useMemo(() => {
    const raw = loadPersisted<Partial<BondOptPersistedState> | null>(BOND_OPT_STATE_KEY, null);
    return raw && typeof raw === 'object' ? raw : null;
  }, []);

  const [servants, setServants] = useState<OwnedServantRecord[]>([]);
  const [bondCes, setBondCes] = useState<BondCeCatalogItem[]>([]);
  const [showCeDrawer, setShowCeDrawer] = useState(false);

  // 6-slot WYSIWYG party template matching FormationExecTab (persisted across tab switches & reloads)
  const [draftSlots, setDraftSlots] = useState<OptimizerDraftSlot[]>(() =>
    Array.isArray(savedState?.draftSlots) && savedState.draftSlots.length === 6
      ? savedState.draftSlots
      : createInitialDraftSlots(preset.battle_mode || 'normal')
  );
  const [dragFromSlot, setDragFromSlot] = useState<number | null>(null);
  const [dragOverSlot, setDragOverSlot] = useState<number | null>(null);
  const [supportPresetId, setSupportPresetId] = useState(savedState?.supportPresetId ?? 'auto');
  const [supportSecondPresetId, setSupportSecondPresetId] = useState(
    savedState?.supportSecondPresetId ?? 'auto'
  );

  // Picker modal: either picking for a party slot or adding to excluded list
  const [pickerMode, setPickerMode] = useState<
    { kind: 'slot'; slot: number } | { kind: 'exclude' } | null
  >(null);

  // Quest & FGO Rules
  const [mode, setMode] = useState<BattleMode>(
    savedState?.mode ?? (preset.battle_mode || 'normal')
  );
  const [maxCost, setMaxCost] = useState(savedState?.maxCost ?? 117);
  const [baseBond, setBaseBond] = useState(savedState?.baseBond ?? 4748);
  const [onlyOwned, setOnlyOwned] = useState(savedState?.onlyOwned ?? true);
  const [grandClassGroup, setGrandClassGroup] = useState<string>(
    savedState?.grandClassGroup ?? (preset.battle_mode === 'grand_single' ? preset.grand_class || '' : '')
  );
  const [topK, setTopK] = useState(savedState?.topK ?? 5);

  // Exact FGO Bond Rules switches
  const [enableBond15Bonus, setEnableBond15Bonus] = useState(
    savedState?.enableBond15Bonus ?? true
  );
  const [part2MainQuestMash, setPart2MainQuestMash] = useState(
    savedState?.part2MainQuestMash ?? false
  );
  const [mashPaladinCost, setMashPaladinCost] = useState(savedState?.mashPaladinCost ?? true);

  // Candidate Exclusion Options
  const [excludeCappedServants, setExcludeCappedServants] = useState(
    savedState?.excludeCappedServants ?? true
  );
  const [excludeBond15, setExcludeBond15] = useState(savedState?.excludeBond15 ?? false);
  const [excludeBond10To14, setExcludeBond10To14] = useState(
    savedState?.excludeBond10To14 ?? false
  );
  const [excludeBond9, setExcludeBond9] = useState(savedState?.excludeBond9 ?? false);
  const [treat10To14AsCapped, setTreat10To14AsCapped] = useState(
    savedState?.treat10To14AsCapped ?? false
  );
  const [excludedSns, setExcludedSns] = useState<string[]>(savedState?.excludedSns ?? []);

  const [running, setRunning] = useState(false);
  const hasFreshSavedResults = savedState?.resultsVersion === BOND_OPT_RESULTS_VERSION;
  const [results, setResults] = useState<BondTeamRecommendation[] | null>(
    hasFreshSavedResults ? (savedState?.results ?? null) : null
  );
  const [solvedSnapshot, setSolvedSnapshot] = useState<{
    mode: BattleMode;
    supportAuto: boolean;
    supportSecondAuto: boolean;
    allowedClasses: string[];
  } | null>(hasFreshSavedResults ? (savedState?.solvedSnapshot ?? null) : null);

  useEffect(() => {
    savePersisted<BondOptPersistedState>(BOND_OPT_STATE_KEY, {
      draftSlots,
      supportPresetId,
      supportSecondPresetId,
      mode,
      maxCost,
      baseBond,
      onlyOwned,
      grandClassGroup,
      topK,
      enableBond15Bonus,
      part2MainQuestMash,
      mashPaladinCost,
      excludeCappedServants,
      excludeBond15,
      excludeBond10To14,
      excludeBond9,
      treat10To14AsCapped,
      excludedSns,
      resultsVersion: BOND_OPT_RESULTS_VERSION,
      results,
      solvedSnapshot,
    });
  }, [
    draftSlots,
    supportPresetId,
    supportSecondPresetId,
    mode,
    maxCost,
    baseBond,
    onlyOwned,
    grandClassGroup,
    topK,
    enableBond15Bonus,
    part2MainQuestMash,
    mashPaladinCost,
    excludeCappedServants,
    excludeBond15,
    excludeBond10To14,
    excludeBond9,
    treat10To14AsCapped,
    excludedSns,
    results,
    solvedSnapshot,
  ]);

  useEffect(() => {
    Promise.all([api.getRoster(), api.listBondCes()])
      .then(([rosterRes, ces]) => {
        setServants(rosterRes.servants);
        setBondCes(ces);
        if (savedState?.onlyOwned === undefined && rosterRes.stats.owned === 0) {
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

  const ownedCeCount = useMemo(() => bondCes.filter((c) => c.owned).length, [bondCes]);
  const supportCeOptions = useMemo(() => {
    const dynamic = bondCes
      .filter((ce) => !ce.self_only)
      .map((ce) => {
        const effPct = ce.id === 'teatime' ? 15 : ce.bonus_percent;
        const suffix =
          ce.id === 'teatime'
            ? '助战 +15%'
            : effPct > 0
              ? ce.note || `+${effPct}%`
              : `固定 +${ce.bonus_flat}`;
        return {
          id: ce.id,
          label: `${ce.name}（${suffix}）`,
          shortName: ce.name,
        };
      });
    return [
      { id: 'auto', label: '✨ 自动最优（由算法推荐）', shortName: '' },
      ...dynamic,
      { id: 'none', label: '无羁绊加成 (+0%)', shortName: '' },
    ];
  }, [bondCes]);
  const supportSlotNum = draftSlots.find((d) => d.isSupport)?.slot ?? 6;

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

  const swapDraftSlots = (fromSlotNum: number, toSlotNum: number) => {
    if (fromSlotNum === toSlotNum) return;
    setDraftSlots((prev) => {
      const arr = prev.map((d) => ({ ...d }));
      const a = arr.findIndex((d) => d.slot === fromSlotNum);
      const b = arr.findIndex((d) => d.slot === toSlotNum);
      if (a < 0 || b < 0) return prev;
      const tmp = arr[a];
      arr[a] = { ...arr[b], slot: fromSlotNum };
      arr[b] = { ...tmp, slot: toSlotNum };
      return arr;
    });
  };

  const handleModeChange = (nextMode: BattleMode) => {
    setMode(nextMode);
    setDraftSlots((prev) => {
      if (nextMode === 'normal') {
        return prev.map((d) => ({ ...d, isGrand: false, lockedRewardCeValue: 'auto' }));
      }
      if (nextMode === 'grand_single') {
        const hasGrand = prev.some((d) => !d.isSupport && d.isGrand);
        let assignedFirst = hasGrand;
        let seenGrand = false;
        return prev.map((d) => {
          if (d.isSupport) return { ...d, isGrand: false };
          if (hasGrand) {
            if (d.isGrand) {
              if (seenGrand) return { ...d, isGrand: false, lockedRewardCeValue: 'auto' };
              seenGrand = true;
            }
            return d;
          }
          // In Grand Duel (single), guarantee a Grand slot (prefer first locked servant, else slot 1)
          if (!assignedFirst && (d.sn || d.slot === 1)) {
            assignedFirst = true;
            return { ...d, isGrand: true };
          }
          return d;
        });
      }
      return prev;
    });
  };

  const setSupportSlot = (slotNum: number) => {
    setDraftSlots((prev) =>
      prev.map((d) => ({
        ...d,
        isSupport: d.slot === slotNum,
        sn: d.slot === slotNum ? '' : d.sn,
        isGrand: d.slot === slotNum ? false : d.isGrand,
        lockedCeValue: d.slot === slotNum ? 'auto' : d.lockedCeValue,
        lockedRewardCeValue: d.slot === slotNum ? 'auto' : d.lockedRewardCeValue,
      }))
    );
  };

  const costLevelHint = useMemo(() => describeMinMasterLevelForCost(maxCost), [maxCost]);

  const mismatchedDraftSlots = useMemo(() => {
    if (mode !== 'grand_single' || !grandClassGroup) return [];
    return draftSlots.filter((d) => {
      if (d.isSupport || !d.sn) return false;
      const svt = servantBySn[d.sn];
      return Boolean(svt?.servant_class && !isServantClassAllowed(svt.servant_class, grandClassGroup));
    });
  }, [mode, grandClassGroup, draftSlots, servantBySn]);

  const pendingBondCesRef = useRef<BondCeCatalogItem[] | null>(null);
  const savingBondCesRef = useRef<Promise<void> | null>(null);

  const flushBondCeSaves = async () => {
    if (savingBondCesRef.current) return;
    const run = (async () => {
      while (pendingBondCesRef.current) {
        const snapshot = pendingBondCesRef.current;
        pendingBondCesRef.current = null;
        try {
          await api.saveBondCes(
            snapshot.map((c) => ({ ce_id: c.id, owned: c.owned, mlb: c.mlb, count: c.count }))
          );
        } catch (err) {
          onNotify(`保存礼装库失败：${err instanceof Error ? err.message : String(err)}`, true);
        }
      }
    })();
    savingBondCesRef.current = run;
    try {
      await run;
    } finally {
      savingBondCesRef.current = null;
    }
  };

  const updateBondCeItem = (
    id: string,
    patch: Partial<{ owned: boolean; mlb: boolean; count: number }>
  ) => {
    setBondCes((prev) => {
      const next = prev.map((c) => (c.id === id ? { ...c, ...patch } : c));
      pendingBondCesRef.current = next;
      void flushBondCeSaves();
      return next;
    });
  };

  const handlePickerSelect = (item: ServantCatalogItem) => {
    if (!pickerMode) return;
    if (pickerMode.kind === 'slot') {
      const rec = servantBySn[item.sn];
      const autoCapped =
        (rec?.bond_level ?? item.bond_level) >= 15 ||
        Boolean(rec?.bond_capped ?? item.bond_capped) ||
        (treat10To14AsCapped && (rec?.bond_level ?? item.bond_level) >= 10);
      const currentSlot = draftSlots.find((d) => d.slot === pickerMode.slot);
      const anyGrandYet = draftSlots.some((d) => !d.isSupport && d.isGrand);
      const shouldBeGrand =
        mode !== 'normal' &&
        (Boolean(currentSlot?.isGrand) ||
          Boolean(rec?.is_grand) ||
          (mode === 'grand_single' && !anyGrandYet));
      updateDraftSlot(pickerMode.slot, {
        sn: item.sn,
        isGrand: shouldBeGrand,
        isCappedOverride: autoCapped,
      });
    } else if (pickerMode.kind === 'exclude') {
      setExcludedSns((prev) => (prev.includes(item.sn) ? prev : [...prev, item.sn]));
    }
    setPickerMode(null);
  };

  const handleOptimize = async () => {
    setRunning(true);
    try {
      const slotAssignments: Record<number, string> = {};
      const requiredSns: string[] = [];
      const lockedCeCosts: Record<string, number> = {};
      const lockedCeNames: Record<string, string> = {};
      const lockedCeIds: Record<string, string> = {};
      const lockedRewardCeIds: Record<string, string> = {};
      const grandSns: string[] = [];
      const cappedSns: string[] = [];
      const uncappedSns: string[] = [];

      for (const d of draftSlots) {
        if (d.isSupport || !d.sn) continue;
        slotAssignments[d.slot] = d.sn;
        requiredSns.push(d.sn);
        if (d.isGrand && mode !== 'normal') grandSns.push(d.sn);
        const rec = servantBySn[d.sn];
        if (d.isCappedOverride) {
          cappedSns.push(d.sn);
        } else if ((rec?.bond_level ?? 0) < 15) {
          uncappedSns.push(d.sn);
        }
        if (d.lockedCeValue.startsWith('combat:')) {
          const [, name, costStr] = d.lockedCeValue.split(':');
          lockedCeCosts[d.sn] = Number(costStr) || 12;
          lockedCeNames[d.sn] = name || '战斗礼装';
        } else if (d.lockedCeValue.startsWith('bond:')) {
          lockedCeIds[d.sn] = d.lockedCeValue.slice('bond:'.length);
        }
        if (d.isGrand && mode !== 'normal' && d.lockedRewardCeValue.startsWith('bond:')) {
          lockedRewardCeIds[d.sn] = d.lockedRewardCeValue.slice('bond:'.length);
        }
      }

      const excludedBondLevels: number[] = [];
      if (excludeBond9) excludedBondLevels.push(9);
      if (excludeBond10To14) excludedBondLevels.push(10, 11, 12, 13, 14);
      if (excludeBond15) excludedBondLevels.push(15);

      const cappedBondLevels: number[] = [15];
      if (treat10To14AsCapped) cappedBondLevels.push(10, 11, 12, 13, 14);

      const effectiveAllowedClasses =
        mode === 'grand_single' && grandClassGroup ? [grandClassGroup] : [];

      const isSup1Auto = supportPresetId === 'auto';
      const isSup2Auto = mode !== 'normal' && supportSecondPresetId === 'auto';

      const req: BondOptimizerRequest = {
        battle_mode: mode,
        max_cost: maxCost,
        quest_base_bond: baseBond,
        allowed_classes: effectiveAllowedClasses,
        required_servant_sns: requiredSns,
        slot_assignments: slotAssignments,
        support_slot: supportSlotNum,
        locked_ce_costs: lockedCeCosts,
        locked_ce_names: lockedCeNames,
        locked_ce_ids: lockedCeIds,
        locked_reward_ce_ids: lockedRewardCeIds,
        excluded_servant_sns: excludedSns,
        excluded_bond_levels: excludedBondLevels,
        exclude_capped_servants: excludeCappedServants,
        max_bond_level: 15,
        capped_bond_levels: cappedBondLevels,
        capped_servant_sns: cappedSns,
        uncapped_servant_sns: uncappedSns,
        only_owned: onlyOwned,
        support_ce_auto: isSup1Auto,
        support_ce_id: isSup1Auto || supportPresetId === 'none' ? '' : supportPresetId,
        support_bond_bonus_pct: 0,
        support_bond_bonus_flat: 0,
        support_required_traits: [],
        support_second_ce_auto: isSup2Auto,
        support_second_ce_id:
          mode === 'normal' || isSup2Auto || supportSecondPresetId === 'none'
            ? ''
            : supportSecondPresetId,
        support_second_ce_bonus_pct: 0,
        support_second_ce_bonus_flat: 0,
        support_second_ce_required_traits: [],
        grand_servant_sns: grandSns,
        enable_frontline_bonus: true,
        enable_bond15_bonus: enableBond15Bonus,
        part2_main_quest_mash: part2MainQuestMash,
        mash_paladin_cost: mashPaladinCost,
        prefer_lower_bond: true,
        top_k: topK,
      };
      const res = await api.optimizeBond(req);
      setResults(res.recommendations);
      setSolvedSnapshot({
        mode,
        supportAuto: isSup1Auto,
        supportSecondAuto: isSup2Auto,
        allowedClasses: effectiveAllowedClasses,
      });
      if (res.recommendations.length === 0) {
        onNotify('当前约束下未找到可行配队，请检查 Cost 上限、排除项或已拥有筛选', true);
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
    const byPartySlot = new Map(rec.slots.map((s) => [s.party_slot, s]));
    const nextSlots: TeamSlotConfig[] = [];
    const effMode = solvedSnapshot?.mode ?? rec.battle_mode ?? mode;
    const effSupportCe = rec.support_ce_name || '';
    const effSupportSecondCe = effMode !== 'normal' ? rec.support_second_ce_name || '' : '';
    const effAllowedClasses =
      solvedSnapshot?.allowedClasses ??
      (mode === 'grand_single' && grandClassGroup ? [grandClassGroup] : []);

    for (let p = 1; p <= 6; p++) {
      if (p === rec.support_slot) {
        nextSlots.push({
          slot: p,
          sn: existingSupport?.sn ?? '',
          name: existingSupport?.name ?? (preset.support.servant_names[0] || ''),
          servant_class: existingSupport?.servant_class ?? '',
          rarity: existingSupport?.rarity ?? 5,
          np_color: existingSupport?.np_color ?? null,
          avatar_url: existingSupport?.avatar_url ?? '',
          is_support: true,
          is_grand: effMode !== 'normal',
          ce_name: effSupportCe,
          bond_ce_name: '',
          grand_bond_ce_effect: effMode !== 'normal' ? preset.support.grand_bond_ce_effect : 'ignore',
          reward_ce_name: effMode !== 'normal' ? effSupportSecondCe || effSupportCe : '',
          ce_cost: 0,
        });
        continue;
      }
      const slot = byPartySlot.get(p);
      if (slot) {
        const svtMeta = servantBySn[slot.sn];
        const isGrand = slot.is_grand;
        const rewardCe = isGrand ? slot.reward_ce_name || '' : '';
        const nonRewardAssigned = slot.assigned_ce_names.filter((n) => n !== rewardCe);
        const primaryCe = slot.locked_ce_name || nonRewardAssigned[0] || '';
        nextSlots.push({
          slot: p,
          sn: slot.sn,
          name: slot.name,
          servant_class: slot.servant_class,
          rarity: slot.rarity,
          np_color: null,
          avatar_url: svtMeta?.avatar_url || '',
          is_support: false,
          is_grand: isGrand,
          ce_name: primaryCe,
          bond_ce_name: '',
          grand_bond_ce_effect: isGrand ? 'np_50' : 'ignore',
          reward_ce_name: rewardCe,
          // Only Normal CE slot consumes party Cost; Grand Reward CE slot is 0 Cost.
          ce_cost: slot.locked_ce_cost + slot.ce_cost,
        });
      } else {
        nextSlots.push({
          slot: p,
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

    const syncedSupportCes = Array.from(
      new Set([effSupportCe, effMode !== 'normal' ? effSupportSecondCe : ''].filter(Boolean))
    );
    const syncedNormalCes = effSupportCe ? [effSupportCe] : [];
    const syncedRewardCes =
      effMode !== 'normal' && effSupportSecondCe ? [effSupportSecondCe] : [];
    onApplyTeamToHome({
      ...preset,
      battle_mode: effMode,
      grand_class:
        effMode === 'grand_single' && effAllowedClasses.length === 1
          ? effAllowedClasses[0]
          : preset.grand_class,
      team_slots: nextSlots,
      support: {
        ...preset.support,
        grand_servant: effMode !== 'normal',
        craft_essences: syncedSupportCes,
        grand_normal_ces: syncedNormalCes,
        grand_reward_ces: syncedRewardCes,
      },
    });
    onNotify(`已将方案 #${rec.rank}（总羁绊 +${rec.total_bond_gain}）按 6 槽站位应用到编队执行页`);
  };

  return (
    <div className="space-y-4">
      {/* Top Bar: Mode + Base Bond Presets + FGO Rules + Compute */}
      <div className="panel-card space-y-3 rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Calculator className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-semibold">羁绊最大化配队</h2>
            {MODES.map((m) => (
              <button
                key={m.value}
                type="button"
                onClick={() => handleModeChange(m.value)}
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

        {/* Row 1: Manual Cost + JP Master Level Hint + Base Bond Dropdown + TopK (Item #18) */}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[var(--border-hairline)] pt-3 text-xs">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-[var(--text-secondary)]">Cost 上限</span>
            <input
              type="number"
              min={0}
              max={200}
              value={maxCost}
              onChange={(e) => setMaxCost(Math.max(0, Math.min(200, Number(e.target.value) || 0)))}
              className="chaldea-input w-16 py-1 text-center text-xs font-bold"
            />
            {costLevelHint.text && (
              <span
                className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                  costLevelHint.overCap
                    ? 'border border-rose-400/40 bg-rose-500/15 text-rose-200'
                    : 'bg-sky-500/15 text-sky-200'
                }`}
              >
                {costLevelHint.text}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-[var(--text-secondary)]">关卡基础羁绊</span>
            <input
              type="number"
              min={1}
              max={50000}
              value={baseBond}
              onChange={(e) => setBaseBond(Math.max(1, Number(e.target.value) || 815))}
              className="chaldea-input w-20 py-1 text-center text-xs font-bold"
            />
            <select
              value={
                BASE_BOND_PRESETS.some((p) => p.value === baseBond) ? String(baseBond) : '__custom__'
              }
              onChange={(e) => {
                const v = Number(e.target.value);
                if (!Number.isNaN(v) && v > 0) setBaseBond(v);
              }}
              aria-label="选择推荐关卡基础羁绊"
              className="chaldea-input py-1 text-xs"
            >
              {!BASE_BOND_PRESETS.some((p) => p.value === baseBond) && (
                <option value="__custom__">自定义 ({baseBond})</option>
              )}
              {BASE_BOND_PRESETS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="font-semibold">Top</span>
            <input
              type="number"
              min={1}
              max={10}
              value={topK}
              onChange={(e) => setTopK(Math.max(1, Math.min(10, Number(e.target.value) || 5)))}
              className="chaldea-input w-12 py-1 text-center text-xs font-bold"
            />
          </div>
        </div>

        {/* Row 2: FGO Bond Rules (Frontline bonus always enabled & omitted per Item #15) */}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[var(--border-hairline)] pt-3 text-[13px]">
          <span className="font-bold text-sky-300">羁绊规则</span>
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={enableBond15Bonus}
              onChange={(e) => setEnableBond15Bonus(e.target.checked)}
              className="h-4 w-4 accent-amber-400"
            />
            满15绊全队 +25%/人
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2 text-violet-200">
            <input
              type="checkbox"
              checked={part2MainQuestMash}
              onChange={(e) => setPart2MainQuestMash(e.target.checked)}
              className="h-4 w-4 accent-violet-400"
            />
            <Shield className="h-3.5 w-3.5 text-violet-400" />
            第二部主线玛修 +20%
          </label>
          {part2MainQuestMash && (
            <label className="inline-flex cursor-pointer items-center gap-2 rounded bg-violet-500/15 px-2.5 py-0.5 text-xs text-violet-200">
              <input
                type="checkbox"
                checked={mashPaladinCost}
                onChange={(e) => setMashPaladinCost(e.target.checked)}
                className="h-4 w-4 accent-violet-400"
              />
              圣骑士灵基 Cost 16
            </label>
          )}
        </div>

        {/* Row 3: Candidate Exclusions (Item #9) */}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[var(--border-hairline)] pt-3 text-[13px]">
          <span className="font-bold text-rose-300">排除项</span>
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={onlyOwned}
              onChange={(e) => setOnlyOwned(e.target.checked)}
              className="h-4 w-4 accent-sky-400"
            />
            仅仓库已有
          </label>
          <label
            className="inline-flex cursor-pointer items-center gap-2"
            title="排除仓库里已达当前梦火上限（如10/10、11/11）的非15绊从者，保留已开梦火未满绊的从者"
          >
            <input
              type="checkbox"
              checked={excludeCappedServants}
              onChange={(e) => setExcludeCappedServants(e.target.checked)}
              className="h-4 w-4 accent-rose-400"
            />
            排除已满当前上限
          </label>
          <label
            className="inline-flex cursor-pointer items-center gap-2"
            title="不勾选时，开启「满15绊全队+25%」后算法会自动评估是否带15绊从者/玛修提总收益"
          >
            <input
              type="checkbox"
              checked={excludeBond15}
              onChange={(e) => setExcludeBond15(e.target.checked)}
              className="h-4 w-4 accent-rose-400"
            />
            排除满 15 绊
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={excludeBond10To14}
              onChange={(e) => setExcludeBond10To14(e.target.checked)}
              className="h-4 w-4 accent-rose-400"
            />
            排除全部 10~14 绊
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={excludeBond9}
              onChange={(e) => setExcludeBond9(e.target.checked)}
              className="h-4 w-4 accent-rose-400"
            />
            排除满 9 绊
          </label>
          <label
            className="inline-flex cursor-pointer items-center gap-2 text-[var(--text-secondary)]"
            title="开启后，强制把所有 10~14 绊（含已开梦火）收益记 0；关闭时按仓库是否已达梦火上限判断"
          >
            <input
              type="checkbox"
              checked={treat10To14AsCapped}
              onChange={(e) => setTreat10To14AsCapped(e.target.checked)}
              className="h-4 w-4 accent-amber-400"
            />
            10~14 绊全记 0
          </label>
          <button
            type="button"
            onClick={() => setPickerMode({ kind: 'exclude' })}
            className="panel-subtle inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs text-rose-300 hover:border-rose-400/50"
          >
            <Ban className="h-3.5 w-3.5" />
            排除特定从者
          </button>
        </div>

        {/* Excluded Specific Servants Chips */}
        {excludedSns.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-[var(--text-muted)]">已排除：</span>
            {excludedSns.map((sn) => {
              const s = servantBySn[sn];
              return (
                <span
                  key={sn}
                  className="inline-flex items-center gap-1 rounded-md border border-rose-400/35 bg-rose-500/15 px-2 py-0.5 text-rose-200"
                >
                  {s?.name || sn}
                  <button
                    type="button"
                    onClick={() => setExcludedSns((prev) => prev.filter((x) => x !== sn))}
                    className="hover:text-white"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              );
            })}
            <button
              type="button"
              onClick={() => setExcludedSns([])}
              className="text-[10px] text-[var(--text-muted)] hover:text-rose-300"
            >
              清空排除
            </button>
          </div>
        )}

        {/* Grand Duel Class Restriction ONLY in grand_single mode (Items #18 & #19) */}
        {mode === 'grand_single' && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--border-hairline)] pt-3 text-xs">
            <span className="mr-1 font-bold text-cyan-300">冠位战职阶限制：</span>
            <button
              type="button"
              onClick={() => setGrandClassGroup('')}
              className={`rounded-md border px-2 py-0.5 text-[11px] font-medium ${
                grandClassGroup === ''
                  ? 'border-cyan-400/70 bg-cyan-500/20 text-cyan-200'
                  : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
              }`}
            >
              不限
            </button>
            {GRAND_CLASS_GROUPS.map((g) => {
              const active = grandClassGroup === g.value;
              return (
                <button
                  key={g.value}
                  type="button"
                  onClick={() => setGrandClassGroup(g.value)}
                  className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                    active
                      ? 'border-cyan-400/70 bg-cyan-500/20 text-cyan-100'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {g.label}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Party-Style 6-Slot Builder (Drag-Swap + Movable Support + Manual Combat/Bond CE Selection) */}
      <div className="panel-card rounded-xl p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs">
            <span className="font-semibold">编队模板（先发 1–3 前排 +20% ｜ 替补 4–6 后排）：</span>
            <span className="text-[var(--text-secondary)]">
              支持拖拽换位及移动「+助战」；手动填入的从者与礼装自动锁定，留空位由算法穷举最优补全
            </span>
          </div>
          <div className="flex items-center gap-3 text-[11px]">
            <span
              className={`rounded px-2 py-0.5 font-medium ${
                supportSlotNum <= 3
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'bg-sky-500/15 text-sky-300'
              }`}
            >
              {supportSlotNum <= 3
                ? `助战在前排位${supportSlotNum}：全队自出 +4%`
                : `助战在后排位${supportSlotNum}：前排 3 自出吃满 +20%`}
            </span>
            {draftSlots.some((d) => d.sn) && (
              <button
                type="button"
                onClick={() => setDraftSlots(createInitialDraftSlots(mode))}
                className="text-[var(--text-muted)] hover:text-rose-300"
              >
                全部清空解锁
              </button>
            )}
          </div>
        </div>

        {mismatchedDraftSlots.length > 0 && (
          <div className="mb-3 flex items-center gap-2 rounded-lg border border-rose-400/50 bg-rose-500/15 px-3 py-1.5 text-xs text-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>
              当前限定 <strong>{grandClassGroup}</strong>，但{' '}
              {mismatchedDraftSlots
                .map((d) => {
                  const s = servantBySn[d.sn];
                  return `位${d.slot}「${s?.name || d.sn}」(${s?.servant_class})`;
                })
                .join('、')}{' '}
              职阶不符，计算时将无可行解，请更换从者或切换职阶限制。
            </span>
          </div>
        )}

        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
          {draftSlots.map((d) => {
            const isFront = d.slot <= 3;
            const isDropTarget = dragOverSlot === d.slot && dragFromSlot !== d.slot;

            if (d.isSupport) {
              return (
                <div
                  key={d.slot}
                  draggable
                  onDragStart={() => setDragFromSlot(d.slot)}
                  onDragOver={(e) => {
                    e.preventDefault();
                    if (dragOverSlot !== d.slot) setDragOverSlot(d.slot);
                  }}
                  onDragLeave={() => {
                    if (dragOverSlot === d.slot) setDragOverSlot(null);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (dragFromSlot !== null) swapDraftSlots(dragFromSlot, d.slot);
                    setDragFromSlot(null);
                    setDragOverSlot(null);
                  }}
                  onDragEnd={() => {
                    setDragFromSlot(null);
                    setDragOverSlot(null);
                  }}
                  className={`flex flex-col justify-between rounded-xl border p-2.5 transition ${
                    isDropTarget
                      ? 'border-amber-400 ring-2 ring-amber-400/50 bg-amber-500/10'
                      : 'border-emerald-400/60 bg-emerald-950/20'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between text-[10px]">
                      <span className="inline-flex cursor-grab items-center gap-0.5 font-bold text-emerald-300">
                        <GripVertical className="h-3 w-3" />
                        {isFront ? `先发${d.slot}` : `替补${d.slot}`} · +助战
                      </span>
                      <span className="rounded bg-emerald-500/20 px-1 text-[9px] text-emerald-200">
                        Cost 0
                      </span>
                    </div>
                    <div className="mt-2 flex h-10 flex-col items-center justify-center rounded-lg border border-emerald-400/25 bg-slate-950/35 text-xs font-semibold text-emerald-200">
                      <span>好友 / 助战从者</span>
                      <span className="text-[9px] font-normal text-emerald-300/80">
                        {isFront ? '前排分摊全队 +4%' : '后排不占前排位'}
                      </span>
                    </div>
                  </div>
                  <div className="mt-2 space-y-1.5">
                    <div>
                      <div className="mb-0.5 text-[10px] text-emerald-300/85">
                        {mode !== 'normal' ? '助战通常/羁绊礼装' : '助战羁绊礼装'}
                      </div>
                      <select
                        value={supportPresetId}
                        onChange={(e) => setSupportPresetId(e.target.value)}
                        className="chaldea-input w-full px-1.5 py-1 text-[10px]"
                      >
                        {supportCeOptions.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    {mode !== 'normal' && (
                      <div>
                        <div className="mb-0.5 text-[10px] text-amber-300/85">
                          助战冠位奖励礼装
                        </div>
                        <select
                          value={supportSecondPresetId}
                          onChange={(e) => setSupportSecondPresetId(e.target.value)}
                          className="chaldea-input w-full px-1.5 py-1 text-[10px]"
                        >
                          {supportCeOptions.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                  </div>
                </div>
              );
            }

            const svt = d.sn ? servantBySn[d.sn] : undefined;
            const isLocked = Boolean(svt);
            const showGrandDualCe = mode !== 'normal' && d.isGrand;
            const classMismatch =
              mode === 'grand_single' &&
              Boolean(grandClassGroup) &&
              Boolean(svt?.servant_class) &&
              !isServantClassAllowed(svt!.servant_class, grandClassGroup);
            const effCost =
              svt && svt.sn === '800100' && part2MainQuestMash && mashPaladinCost ? 16 : svt?.cost;

            return (
              <div
                key={d.slot}
                draggable
                onDragStart={() => setDragFromSlot(d.slot)}
                onDragOver={(e) => {
                  e.preventDefault();
                  if (dragOverSlot !== d.slot) setDragOverSlot(d.slot);
                }}
                onDragLeave={() => {
                  if (dragOverSlot === d.slot) setDragOverSlot(null);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  if (dragFromSlot !== null) swapDraftSlots(dragFromSlot, d.slot);
                  setDragFromSlot(null);
                  setDragOverSlot(null);
                }}
                onDragEnd={() => {
                  setDragFromSlot(null);
                  setDragOverSlot(null);
                }}
                className={`flex flex-col justify-between rounded-xl border p-2.5 transition ${
                  isDropTarget
                    ? 'border-amber-400 ring-2 ring-amber-400/50 bg-amber-500/10'
                    : classMismatch
                      ? 'border-rose-500/80 bg-rose-950/25 ring-1 ring-rose-500/50'
                      : showGrandDualCe
                        ? 'border-cyan-400/70 bg-cyan-950/20'
                        : isLocked
                          ? 'border-amber-400/55 bg-amber-950/15'
                          : 'border-dashed border-[var(--border-hairline)] bg-[var(--bg-subtle)]/40'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-1 text-[10px]">
                    <span
                      className={`inline-flex cursor-grab items-center gap-0.5 font-bold ${
                        isLocked ? 'text-amber-300' : 'text-[var(--text-muted)]'
                      }`}
                    >
                      <GripVertical className="h-3 w-3" />
                      {isLocked ? <Lock className="h-2.5 w-2.5" /> : <Unlock className="h-2.5 w-2.5" />}
                      {isFront ? `先发${d.slot}` : `替补${d.slot}`}
                    </span>
                    <div className="flex items-center gap-1">
                      {mode !== 'normal' && (
                        <button
                          type="button"
                          onClick={() =>
                            updateDraftSlot(d.slot, {
                              isGrand: !d.isGrand,
                              lockedRewardCeValue: !d.isGrand ? d.lockedRewardCeValue : 'auto',
                            })
                          }
                          className={`rounded px-1 py-0.5 text-[9px] font-semibold ${
                            d.isGrand
                              ? 'bg-cyan-400/25 text-cyan-200 ring-1 ring-cyan-400/60'
                              : 'bg-slate-700/50 text-slate-400 hover:text-cyan-300'
                          }`}
                        >
                          冠位
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setSupportSlot(d.slot)}
                        className="rounded bg-slate-700/40 px-1 py-0.5 text-[9px] text-slate-400 hover:text-emerald-300"
                      >
                        助战
                      </button>
                      {isLocked && (
                        <button
                          type="button"
                          onClick={() =>
                            updateDraftSlot(d.slot, {
                              sn: '',
                              isGrand: false,
                              isCappedOverride: false,
                              lockedCeValue: 'auto',
                              lockedRewardCeValue: 'auto',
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
                    onClick={() => setPickerMode({ kind: 'slot', slot: d.slot })}
                    className="mt-2 flex w-full items-center gap-2 rounded-lg border border-[var(--border-hairline)] bg-slate-950/40 p-1.5 text-left hover:border-sky-400/60"
                  >
                    {svt ? (
                      <>
                        <div className="relative h-10 w-10 shrink-0 overflow-hidden rounded-lg border border-[var(--border-hairline)] bg-slate-900">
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
                          {classMismatch && (
                            <div className="absolute inset-0 flex items-center justify-center bg-rose-950/80 ring-2 ring-rose-500">
                              <span className="text-center text-[8px] font-black leading-tight text-rose-200">
                                职阶
                                <br />
                                不符
                              </span>
                            </div>
                          )}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-bold">{svt.name}</div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[10px]">
                            <span className="rounded bg-sky-500/20 px-1 py-0 text-[9px] font-semibold text-sky-200">
                              {classShortLabel(svt.servant_class)}
                            </span>
                            <span className="font-semibold text-amber-400">★{svt.rarity}</span>
                            <span className="text-[var(--text-secondary)]">
                              C{effCost} · 绊{svt.bond_level}
                            </span>
                          </div>
                        </div>
                      </>
                    ) : (
                      <div className="flex h-10 w-full items-center justify-center gap-1 text-[11px] text-[var(--text-muted)]">
                        <Plus className="h-3.5 w-3.5" />
                        {showGrandDualCe ? '自动/锁定冠位' : '自动 / 点击锁定'}
                      </div>
                    )}
                  </button>
                </div>

                {/* Manual Combat OR Specific Bond CE Selector (+ Grand 0-Cost Reward CE Slot per Item #15) */}
                <div className="mt-2 space-y-1.5">
                  <div>
                    {showGrandDualCe && (
                      <div className="mb-0.5 text-[10px] text-[var(--text-muted)]">
                        通常礼装位（计入 Cost）
                      </div>
                    )}
                    <select
                      disabled={!isLocked}
                      value={d.lockedCeValue}
                      onChange={(e) => updateDraftSlot(d.slot, { lockedCeValue: e.target.value })}
                      className="chaldea-input w-full px-1.5 py-1 text-[10px] disabled:opacity-45"
                    >
                      <option value="auto">自动分配通常礼装</option>
                      <optgroup label="锁定战斗 / 攻击礼装">
                        {COMBAT_CE_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </optgroup>
                      <optgroup label="手动指定已拥有羁绊加成礼装">
                        {bondCes.map((ce) => (
                          <option key={ce.id} value={`bond:${ce.id}`} disabled={!ce.owned}>
                            {ce.name}（Cost {ce.cost} ·{' '}
                            {ce.bonus_percent > 0 ? `+${ce.bonus_percent}%` : `+${ce.bonus_flat}`}
                            {ce.owned ? '' : ' · 未拥有'}）
                          </option>
                        ))}
                      </optgroup>
                    </select>
                  </div>

                  {showGrandDualCe && (
                    <div>
                      <div className="mb-0.5 text-[10px] text-amber-300/90">
                        冠位奖励礼装位（0 Cost）
                      </div>
                      <select
                        disabled={!isLocked}
                        value={d.lockedRewardCeValue}
                        onChange={(e) =>
                          updateDraftSlot(d.slot, { lockedRewardCeValue: e.target.value })
                        }
                        className="chaldea-input w-full border-amber-400/35 px-1.5 py-1 text-[10px] disabled:opacity-45"
                      >
                        <option value="auto">自动分配奖励羁绊礼装</option>
                        {bondCes.map((ce) => (
                          <option key={ce.id} value={`bond:${ce.id}`} disabled={!ce.owned}>
                            {ce.name}（0 Cost ·{' '}
                            {ce.bonus_percent > 0 ? `+${ce.bonus_percent}%` : `+${ce.bonus_flat}`}
                            {ce.owned ? '' : ' · 未拥有'}）
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  {isLocked && (
                    <label className="flex cursor-pointer items-center justify-between text-[10px] text-[var(--text-secondary)]">
                      <span className="inline-flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={d.isCappedOverride || (svt?.bond_level ?? 0) >= 15}
                          disabled={(svt?.bond_level ?? 0) >= 15}
                          onChange={(e) =>
                            updateDraftSlot(d.slot, { isCappedOverride: e.target.checked })
                          }
                        />
                        已满绊（收益记 0）
                      </span>
                      {(svt?.bond_level ?? 0) === 15 && (
                        <span className="rounded bg-amber-500/20 px-1 text-[9px] text-amber-200">
                          全队+25%
                        </span>
                      )}
                    </label>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Authentic CN Bond CE Library */}
      <div className="panel-card rounded-xl p-4">
        <button
          type="button"
          onClick={() => setShowCeDrawer((v) => !v)}
          className="flex w-full items-center justify-between text-xs font-semibold"
        >
          <span>
            国服羁绊加成礼装库（已启用 <strong className="text-sky-300">{ownedCeCount}</strong> /{' '}
            {bondCes.length} · 点击勾选个人持有与满破状态）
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
                    onChange={(e) =>
                      updateBondCeItem(ce.id, {
                        owned: e.target.checked,
                        count: e.target.checked ? Math.max(1, ce.count) : 0,
                      })
                    }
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

      {/* Top-K Recommendations (Full 6-Slot Layout with Breakdown!) */}
      {results !== null && (
        <div className="panel-card rounded-xl p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold">最优羁绊配队推荐（按单局有效总羁绊收益排序）</h3>
            <span className="text-xs text-[var(--text-muted)]">共 {results.length} 套</span>
          </div>

          {results.length === 0 ? (
            <div className="rounded-xl border border-dashed border-amber-400/35 bg-amber-500/5 p-6 text-center text-xs text-amber-200">
              当前约束下无可行配队。建议放宽 Cost 上限、排除项或取消勾选「仅仓库已拥有」。
            </div>
          ) : (
            <div className="space-y-3">
              {results.map((rec) => {
                const byPartySlot = new Map(rec.slots.map((s) => [s.party_slot, s]));
                return (
                  <div
                    key={rec.rank}
                    className={`rounded-xl border p-3.5 ${
                      rec.rank === 1
                        ? 'border-amber-400/55 bg-amber-950/15'
                        : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] pb-2.5">
                      <div className="flex flex-wrap items-center gap-2.5">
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
                          Cost {rec.total_cost} / {rec.max_cost} · 综合均加成 +
                          {rec.avg_bonus_percent.toFixed(1)}%
                          {rec.total_bonus_flat > 0 && ` · 固定 +${rec.total_bonus_flat}`}
                        </span>
                        {(rec.merged_variant_count ?? 1) > 1 && (
                          <span
                            title="已自动合并总羁绊相同、礼装相同的等价从者组合"
                            className="rounded-md border border-violet-400/40 bg-violet-500/15 px-2 py-0.5 text-[10px] font-semibold text-violet-200"
                          >
                            已统合等价变体
                          </span>
                        )}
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

                    {rec.notes.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {rec.notes.map((n) => (
                          <span
                            key={n}
                            className="rounded bg-sky-500/12 px-2 py-0.5 text-[10px] text-sky-200"
                          >
                            {n}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
                      {[1, 2, 3, 4, 5, 6].map((pSlot) => {
                        if (pSlot === rec.support_slot) {
                          return (
                            <div
                              key={pSlot}
                              className="flex flex-col justify-between rounded-lg border border-emerald-400/50 bg-emerald-950/25 p-2 text-xs"
                            >
                              <div>
                                <div className="flex items-center justify-between text-[10px]">
                                  <span className="font-bold text-emerald-300">
                                    {pSlot <= 3 ? `先发${pSlot}` : `替补${pSlot}`} · +助战
                                  </span>
                                  <span className="text-emerald-200">Cost 0</span>
                                </div>
                                <div className="mt-2 text-center text-xs font-bold text-emerald-200">
                                  好友助战位
                                  {(solvedSnapshot?.supportAuto ||
                                    solvedSnapshot?.supportSecondAuto) && (
                                    <span className="ml-1 rounded bg-emerald-500/25 px-1 py-0.5 text-[9px] font-semibold text-emerald-100">
                                      自动选优
                                    </span>
                                  )}
                                </div>
                                <div className="mt-2 space-y-1">
                                  {rec.support_ce_name ? (
                                    <div className="rounded-md border border-emerald-400/55 bg-emerald-500/20 px-2 py-1 text-xs font-bold text-emerald-100">
                                      <span className="mr-1 text-[10px] font-semibold text-emerald-300">
                                        {rec.battle_mode !== 'normal' ? '通常' : '礼装'}
                                      </span>
                                      {rec.support_ce_name}
                                    </div>
                                  ) : (
                                    <div className="rounded-md border border-dashed border-emerald-500/30 px-2 py-1 text-[11px] text-emerald-300/70">
                                      无助战礼装
                                    </div>
                                  )}
                                  {rec.battle_mode !== 'normal' && rec.support_second_ce_name && (
                                    <div className="rounded-md border border-cyan-400/60 bg-cyan-500/20 px-2 py-1 text-xs font-bold text-cyan-100">
                                      <span className="mr-1 text-[10px] font-semibold text-cyan-300">
                                        奖励
                                      </span>
                                      {rec.support_second_ce_name}
                                    </div>
                                  )}
                                  {(rec.equivalent_support_pairs?.length ?? 0) > 0 && (
                                    <div className="rounded-md border border-emerald-400/35 bg-emerald-950/50 px-1.5 py-1 text-[10px] text-emerald-200">
                                      <span className="font-semibold text-emerald-300">
                                        同分备选：
                                      </span>
                                      {rec.equivalent_support_pairs!
                                        .slice(0, 3)
                                        .map((p) =>
                                          [p.support_ce_name, p.support_second_ce_name]
                                            .filter(Boolean)
                                            .join('+')
                                        )
                                        .join(' / ')}
                                      {rec.equivalent_support_pairs!.length > 3 &&
                                        ` 等${rec.equivalent_support_pairs!.length}组`}
                                    </div>
                                  )}
                                </div>
                              </div>
                              <div className="mt-2 border-t border-emerald-500/25 pt-1 text-[10px] text-emerald-300/80">
                                {pSlot <= 3 ? '前排全队 +4%' : '后排不占前排位'}
                              </div>
                            </div>
                          );
                        }

                        const slot = byPartySlot.get(pSlot);
                        if (!slot) {
                          return (
                            <div
                              key={pSlot}
                              className="flex items-center justify-center rounded-lg border border-dashed border-[var(--border-hairline)] p-2 text-[10px] text-[var(--text-muted)]"
                            >
                              位{pSlot} 空
                            </div>
                          );
                        }
                        const svtMeta = servantBySn[slot.sn];
                        return (
                          <div
                            key={pSlot}
                            className={`flex flex-col justify-between rounded-lg border p-2 text-xs ${
                              slot.is_capped
                                ? 'border-slate-500/50 bg-slate-900/60 opacity-85'
                                : slot.is_grand
                                  ? 'border-cyan-400/50 bg-cyan-950/25'
                                  : slot.is_frontline
                                    ? 'border-sky-400/40 bg-sky-950/20'
                                    : 'border-[var(--border-hairline)] bg-[var(--bg-panel)]'
                            }`}
                          >
                            <div>
                              <div className="flex items-center justify-between text-[10px]">
                                <span
                                  className={`font-bold ${
                                    slot.is_frontline ? 'text-sky-300' : 'text-[var(--text-muted)]'
                                  }`}
                                >
                                  {slot.is_frontline ? `先发${pSlot}` : `替补${pSlot}`}
                                </span>
                                <span className="text-[var(--text-secondary)]">
                                  Cost {slot.servant_cost}
                                </span>
                              </div>

                              <div className="mt-1.5 flex items-center gap-1.5">
                                {svtMeta?.avatar_url && (
                                  <img
                                    src={svtMeta.avatar_url}
                                    alt={slot.name}
                                    className="h-9 w-9 shrink-0 rounded border border-[var(--border-hairline)] object-cover"
                                  />
                                )}
                                <div className="min-w-0 flex-1">
                                  <div className="truncate text-xs font-bold">{slot.name}</div>
                                  <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[10px]">
                                    <span className="rounded bg-sky-500/20 px-1 py-0 text-[9px] font-semibold text-sky-200">
                                      {classShortLabel(slot.servant_class)}
                                    </span>
                                    <span className="font-semibold text-amber-400">
                                      ★{slot.rarity}
                                    </span>
                                    <span className="text-[var(--text-secondary)]">
                                      绊{slot.bond_level}
                                      {slot.is_grand && ' · 👑'}
                                      {slot.is_locked && ' · 🔒'}
                                    </span>
                                  </div>
                                </div>
                              </div>

                              {/* Item #7: Explicit ascension / costume requirement callout */}
                              {slot.recommended_form && (
                                <div className="mt-1.5 rounded-md border border-violet-400/60 bg-violet-500/20 px-2 py-1 text-[11px] font-bold text-violet-100">
                                  需切：{slot.recommended_form}
                                </div>
                              )}

                              {/* Item #6: Prominent Optimal Equipped Craft Essences display */}
                              <div className="mt-2 space-y-1">
                                {slot.locked_ce_name && (
                                  <div className="rounded-md border border-amber-400/55 bg-amber-500/20 px-2 py-1 text-xs font-bold text-amber-100">
                                    <span className="mr-1 text-[10px] font-semibold text-amber-300">
                                      🔒锁定
                                    </span>
                                    {slot.locked_ce_name}
                                  </div>
                                )}
                                {slot.assigned_ce_names
                                  .filter((n) => !slot.reward_ce_name || n !== slot.reward_ce_name)
                                  .map((ceName, idx) => (
                                    <div
                                      key={`norm-${idx}`}
                                      className="rounded-md border border-sky-400/55 bg-sky-500/20 px-2 py-1 text-xs font-bold text-sky-100"
                                    >
                                      <span className="mr-1 text-[10px] font-semibold text-sky-300">
                                        {slot.is_grand ? '通常' : '佩戴'}
                                      </span>
                                      {ceName}
                                    </div>
                                  ))}
                                {slot.reward_ce_name && (
                                  <div className="rounded-md border border-cyan-400/60 bg-cyan-500/20 px-2 py-1 text-xs font-bold text-cyan-100">
                                    <span className="mr-1 text-[10px] font-semibold text-cyan-300">
                                      奖励·0C
                                    </span>
                                    {slot.reward_ce_name}
                                  </div>
                                )}
                                {!slot.locked_ce_name &&
                                  slot.assigned_ce_names.length === 0 &&
                                  !slot.reward_ce_name && (
                                    <div className="rounded-md border border-dashed border-[var(--border-hairline)] px-2 py-1 text-[11px] text-[var(--text-muted)]">
                                      无礼装 / 自由佩戴
                                    </div>
                                  )}
                              </div>
                            </div>

                            <div className="mt-2 border-t border-[var(--border-hairline)] pt-1.5 text-[10px]">
                              {slot.is_capped ? (
                                <div className="font-semibold text-amber-300">
                                  已满绊 · 自身收益 0
                                  {slot.bond_level === 15 && '（全队+25%）'}
                                </div>
                              ) : (
                                <>
                                  <div className="flex items-center justify-between">
                                    <span className="text-[var(--text-muted)]">
                                      站+{slot.party_bonus_percent}% × 加+{slot.ce_bonus_percent}%
                                    </span>
                                    <span className="font-bold text-emerald-300">
                                      +{slot.bond_gain}
                                    </span>
                                  </div>
                                </>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {/* Consolidated Equivalent Substitutes & Swaps Section */}
                    {(() => {
                      const slotsWithEquiv = rec.slots.filter(
                        (s) => (s.equivalent_servants?.length ?? 0) > 0
                      );
                      // Merge slots sharing the exact same equivalent candidate list into one row
                      const mergedServantGroups: {
                        slots: typeof slotsWithEquiv;
                        cands: NonNullable<(typeof slotsWithEquiv)[number]['equivalent_servants']>;
                      }[] = [];
                      const groupByKey = new Map<string, number>();
                      for (const slot of slotsWithEquiv) {
                        const eqs = slot.equivalent_servants ?? [];
                        const sig = eqs
                          .map((c) => `${c.sn}:${c.recommended_form || ''}`)
                          .join('|');
                        const existingIdx = groupByKey.get(sig);
                        if (existingIdx !== undefined) {
                          mergedServantGroups[existingIdx].slots.push(slot);
                        } else {
                          groupByKey.set(sig, mergedServantGroups.length);
                          mergedServantGroups.push({ slots: [slot], cands: eqs });
                        }
                      }

                      const universal5PctCeIds = new Set(
                        bondCes
                          .filter(
                            (ce) =>
                              ce.bonus_percent === 5 &&
                              ce.bonus_flat === 0 &&
                              ce.required_traits.length === 0 &&
                              ce.required_classes.length === 0
                          )
                          .map((ce) => ce.id)
                      );

                      const supEquivs = rec.equivalent_support_pairs ?? [];
                      const fbSwaps = rec.equivalent_front_back_swaps ?? [];
                      const ceSwaps = rec.equivalent_ce_swaps ?? [];
                      if (
                        supEquivs.length === 0 &&
                        fbSwaps.length === 0 &&
                        mergedServantGroups.length === 0 &&
                        ceSwaps.length === 0
                      ) {
                        return null;
                      }
                      return (
                        <div className="mt-3 space-y-2 rounded-xl border border-sky-400/25 bg-slate-950/50 p-3 text-[11px]">
                          <div className="text-xs font-semibold text-sky-200">
                            等价平替备选（总羁绊完全相同）
                          </div>

                          {/* 1. 助战等价礼装 */}
                          {supEquivs.length > 0 && (
                            <div className="grid grid-cols-1 items-center gap-2 rounded-lg border border-emerald-500/20 bg-emerald-950/15 px-3 py-2 md:grid-cols-[minmax(140px,220px)_124px_minmax(0,1fr)] md:gap-x-4">
                              <div className="flex flex-wrap items-center gap-1 md:justify-end">
                                <span className="rounded-md border border-emerald-400/45 bg-emerald-500/18 px-2 py-0.5 text-[11px] font-bold text-emerald-100">
                                  助战：
                                  {[rec.support_ce_name, rec.support_second_ce_name]
                                    .filter(Boolean)
                                    .join(' + ') || '当前组合'}
                                </span>
                              </div>
                              <div className="flex items-center justify-center">
                                <span className="inline-flex items-center whitespace-nowrap rounded-full border border-emerald-400/65 bg-emerald-500/20 px-3 py-0.5 text-[10px] font-black tracking-wide text-emerald-200">
                                  ⇄ 助战可换
                                </span>
                              </div>
                              <div className="flex flex-wrap items-center gap-1.5">
                                {supEquivs.map((pair, idx) => (
                                  <span
                                    key={`sup-eq-${idx}`}
                                    className="rounded-md border border-emerald-400/40 bg-emerald-950/45 px-2 py-0.5 text-[11px] font-semibold text-emerald-100"
                                  >
                                    {[pair.support_ce_name, pair.support_second_ce_name]
                                      .filter(Boolean)
                                      .join(' + ')}
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}

                          {/* 2. 前后台可互换 */}
                          {fbSwaps.length > 0 && (
                            <div className="space-y-1.5">
                              {fbSwaps.map((fb, idx) => (
                                <div
                                  key={`fb-sw-${idx}`}
                                  className="grid grid-cols-1 items-center gap-2 rounded-lg border border-violet-500/20 bg-violet-950/15 px-3 py-2 md:grid-cols-[minmax(140px,220px)_124px_minmax(0,1fr)] md:gap-x-4"
                                >
                                  <div className="flex flex-wrap items-center gap-1 md:justify-end">
                                    {fb.front_slots.map((ps, i) => (
                                      <span
                                        key={`fb-f-${ps}`}
                                        className="rounded-md border border-cyan-400/45 bg-cyan-500/18 px-2 py-0.5 text-[11px] font-bold text-cyan-100"
                                      >
                                        先发{ps} {fb.front_names[i]}
                                      </span>
                                    ))}
                                  </div>
                                  <div className="flex items-center justify-center">
                                    <span className="inline-flex items-center whitespace-nowrap rounded-full border border-violet-400/70 bg-violet-500/22 px-2.5 py-0.5 text-[10px] font-black text-violet-200">
                                      ⇄ 前后台可互换
                                    </span>
                                  </div>
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    {fb.back_slots.map((ps, i) => (
                                      <span
                                        key={`fb-b-${ps}`}
                                        className="rounded-md border border-slate-500/55 bg-slate-800/75 px-2 py-0.5 text-[11px] font-semibold text-slate-100"
                                      >
                                        替补{ps} {fb.back_names[i]}
                                      </span>
                                    ))}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}

                          {/* 3. 等价从者 */}
                          {mergedServantGroups.length > 0 && (
                            <div className="space-y-1.5">
                              {mergedServantGroups.map((grp, gIdx) => (
                                <div
                                  key={`eq-grp-${gIdx}`}
                                  className="grid grid-cols-1 items-center gap-2 rounded-lg border border-sky-500/20 bg-slate-900/55 px-3 py-2 md:grid-cols-[minmax(140px,220px)_124px_minmax(0,1fr)] md:gap-x-4"
                                >
                                  <div className="flex flex-wrap items-center gap-1 md:justify-end">
                                    {grp.slots.map((slot) => (
                                      <span
                                        key={`eq-src-${slot.party_slot}-${slot.sn}`}
                                        className="shrink-0 rounded-md border border-sky-400/45 bg-sky-500/20 px-2 py-0.5 text-[11px] font-bold text-sky-100"
                                      >
                                        {slot.is_frontline
                                          ? `先发${slot.party_slot}`
                                          : `替补${slot.party_slot}`}{' '}
                                        {slot.name}
                                      </span>
                                    ))}
                                  </div>
                                  <div className="flex items-center justify-center">
                                    <span className="inline-flex items-center whitespace-nowrap rounded-full border border-amber-400/70 bg-amber-400/20 px-3 py-0.5 text-[10px] font-black tracking-wide text-amber-200">
                                      ⇄ 可换
                                    </span>
                                  </div>
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    {grp.cands.map((cand) => (
                                      <span
                                        key={`eq-cand-${gIdx}-${cand.sn}`}
                                        className="inline-flex items-center gap-1 rounded-md border border-[var(--border-hairline)] bg-[var(--bg-panel)] px-2 py-0.5 text-[11px] text-[var(--text-primary)]"
                                      >
                                        <span className="font-semibold">{cand.name}</span>
                                        <span className="text-sky-300">
                                          {classShortLabel(cand.servant_class)}
                                        </span>
                                        <span className="text-amber-400">★{cand.rarity}</span>
                                        <span className="text-[var(--text-muted)]">
                                          绊{cand.bond_level}
                                          {cand.is_grand ? '👑' : ''}
                                        </span>
                                        {cand.recommended_form && (
                                          <span className="rounded bg-violet-500/20 px-1 text-[9px] text-violet-200">
                                            {cand.recommended_form}
                                          </span>
                                        )}
                                      </span>
                                    ))}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}

                          {/* 4. 自出礼装平替（通用 5% 加成合并为“其余5%羁绊加成礼装”） */}
                          {ceSwaps.length > 0 && (
                            <div className="space-y-1.5">
                              {ceSwaps.map((sw, idx) => {
                                const nonFiveAlts = sw.alternative_ces.filter(
                                  (a) => !universal5PctCeIds.has(a.ce_id)
                                );
                                const fiveAlts = sw.alternative_ces.filter((a) =>
                                  universal5PctCeIds.has(a.ce_id)
                                );
                                return (
                                  <div
                                    key={`ce-sw-${idx}`}
                                    className="grid grid-cols-1 items-center gap-2 rounded-lg border border-amber-500/20 bg-amber-950/15 px-3 py-2 md:grid-cols-[minmax(140px,220px)_124px_minmax(0,1fr)] md:gap-x-4"
                                  >
                                    <div className="flex flex-wrap items-center gap-1 md:justify-end">
                                      {sw.target_ce_names.map((nm) => (
                                        <span
                                          key={`ce-src-${nm}`}
                                          className="rounded-md border border-amber-400/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-bold text-amber-100"
                                        >
                                          {nm}
                                        </span>
                                      ))}
                                    </div>
                                    <div className="flex items-center justify-center">
                                      <span className="inline-flex items-center whitespace-nowrap rounded-full border border-amber-400/70 bg-amber-400/20 px-3 py-0.5 text-[10px] font-black tracking-wide text-amber-200">
                                        ⇄ 礼装可换
                                      </span>
                                    </div>
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      {nonFiveAlts.map((alt) => (
                                        <span
                                          key={alt.ce_id}
                                          className="rounded-md border border-amber-400/35 bg-amber-950/35 px-2 py-0.5 text-[11px] text-amber-100"
                                        >
                                          {alt.name}
                                          {alt.atk_max > 0 ? ` (ATK ${alt.atk_max})` : ''}
                                        </span>
                                      ))}
                                      {fiveAlts.length > 0 && (
                                        <span
                                          title={`包含：${fiveAlts.map((a) => a.name).join('、')}`}
                                          className="rounded-md border border-amber-400/45 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-100"
                                        >
                                          其余 5% 羁绊加成礼装
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      );
                    })()}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Paginated Servant Picker Modal (Items #5, #16, #20) */}
      {pickerMode && (
        <ServantPickerModal
          title={
            pickerMode.kind === 'slot'
              ? `锁定 ${pickerMode.slot <= 3 ? `先发 ${pickerMode.slot}` : `替补 ${pickerMode.slot}`} 号位从者`
              : '选择要从候选池排除的特定从者'
          }
          defaultOwnedOnly={onlyOwned}
          restrictClassGroup={
            pickerMode.kind === 'slot' && mode === 'grand_single' ? grandClassGroup : ''
          }
          excludedSns={
            pickerMode.kind === 'slot'
              ? draftSlots.map((d) => d.sn).filter(Boolean)
              : excludedSns
          }
          allowClear={pickerMode.kind === 'slot'}
          onSelect={handlePickerSelect}
          onClear={() => {
            if (pickerMode.kind === 'slot') {
              updateDraftSlot(pickerMode.slot, {
                sn: '',
                isGrand: false,
                isCappedOverride: false,
                lockedCeValue: 'auto',
                lockedRewardCeValue: 'auto',
              });
            }
            setPickerMode(null);
          }}
          onClose={() => setPickerMode(null)}
        />
      )}
    </div>
  );
}
