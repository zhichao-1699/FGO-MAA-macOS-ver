import {
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  Check,
  ChevronDown,
  ChevronUp,
  Coffee,
  Crosshair,
  Crown,
  Flame,
  GripVertical,
  Heart,
  Play,
  Plus,
  Search,
  Shield,
  ShieldAlert,
  Sparkles,
  Square,
  StopCircle,
  Swords,
  Trash2,
  Users,
  Wand2,
  X,
  Zap,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import {
  NORMAL_CE_GROUPS,
  REWARD_CE_GROUPS,
  createDefaultBattlePlan,
  createEmptyCardStrategy,
  type AppleKind,
  type BattleAction,
  type BattleMode,
  type BattlePlan,
  type CardSlotRule,
  type CardStrategy,
  type CommandCodeCatalogItem,
  type GrandBondCeEffect,
  type MasterEquipCatalogItem,
  type PresetConfig,
  type RunStateSnapshot,
  type ServantCatalogItem,
  type SupportClass,
  type TeamSlotConfig,
  type ToggleMode,
  type WebEventMessage,
} from '../types';

interface Props {
  preset: PresetConfig;
  run: RunStateSnapshot;
  events: WebEventMessage[];
  masterEquips: MasterEquipCatalogItem[];
  commandCodes: CommandCodeCatalogItem[];
  onChange: (next: PresetConfig) => void;
  onStart: () => void;
  onStop: (mode: 'soft' | 'hard') => void;
  onJumpTab: (tab: 'support' | 'plan' | 'debug') => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

const BATTLE_MODES: { value: BattleMode; label: string; desc: string }[] = [
  { value: 'normal', label: '普通战斗', desc: '6 位编队（5 自出 + 1 助战），单槽礼装' },
  { value: 'grand_single', label: '冠位战', desc: '限定单职阶与单一冠位从者（冠位 3 槽礼装）' },
  { value: 'grand_pillar', label: '冠位柱子战', desc: '主线冠位战：不限职阶、可上多名冠位从者' },
];

const CLASS_OPTIONS = [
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

const SUPPORT_CLASS_MAP: Record<string, SupportClass> = {
  Saber: 'saber',
  Archer: 'archer',
  Lancer: 'lancer',
  Rider: 'rider',
  Caster: 'caster',
  Assassin: 'assassin',
  Berserker: 'berserker',
  Ruler: 'extra',
  Avenger: 'extra',
  MoonCancer: 'extra',
  AlterEgo: 'extra',
  Foreigner: 'extra',
  Pretender: 'extra',
  Beast: 'extra',
  Shielder: 'extra',
};

// No Saint Quartz option per user requirement.
const APPLES: { value: Exclude<AppleKind, 'saint_quartz'>; label: string; color: string }[] = [
  { value: 'cobalt', label: '青铜苗', color: 'border-cyan-400/50 text-cyan-200 bg-cyan-500/15' },
  { value: 'bronze', label: '铜果', color: 'border-orange-400/50 text-orange-200 bg-orange-500/15' },
  { value: 'silver', label: '银果', color: 'border-slate-300/50 text-slate-100 bg-slate-400/15' },
  { value: 'gold', label: '金果', color: 'border-amber-400/50 text-amber-200 bg-amber-500/15' },
];

const TOGGLE_MODES: { value: ToggleMode; label: string }[] = [
  { value: 'ignore', label: '忽略' },
  { value: 'on', label: '开' },
  { value: 'off', label: '关' },
];

const BOND_CE_EFFECT_OPTIONS: { value: GrandBondCeEffect; label: string }[] = [
  { value: 'ignore', label: '无' },
  { value: 'np_50', label: 'NP50%' },
  { value: 'default', label: '羁绊效果' },
];

const CARD_PRIORITY_PRESETS: { label: string; items: { affinity: string; card_type: string }[] }[] =
  [
    {
      label: '红卡优先 (WB/WA/WQ/B/A/Q)',
      items: [
        { affinity: 'weak', card_type: 'buster' },
        { affinity: 'weak', card_type: 'arts' },
        { affinity: 'weak', card_type: 'quick' },
        { affinity: 'normal', card_type: 'buster' },
        { affinity: 'normal', card_type: 'arts' },
        { affinity: 'normal', card_type: 'quick' },
        { affinity: 'resist', card_type: 'buster' },
        { affinity: 'resist', card_type: 'arts' },
        { affinity: 'resist', card_type: 'quick' },
      ],
    },
    {
      label: '蓝卡优先 (WA/WB/WQ/A/B/Q)',
      items: [
        { affinity: 'weak', card_type: 'arts' },
        { affinity: 'weak', card_type: 'buster' },
        { affinity: 'weak', card_type: 'quick' },
        { affinity: 'normal', card_type: 'arts' },
        { affinity: 'normal', card_type: 'buster' },
        { affinity: 'normal', card_type: 'quick' },
        { affinity: 'resist', card_type: 'arts' },
        { affinity: 'resist', card_type: 'buster' },
        { affinity: 'resist', card_type: 'quick' },
      ],
    },
    {
      label: '绿卡优先 (WQ/WA/WB/Q/A/B)',
      items: [
        { affinity: 'weak', card_type: 'quick' },
        { affinity: 'weak', card_type: 'arts' },
        { affinity: 'weak', card_type: 'buster' },
        { affinity: 'normal', card_type: 'quick' },
        { affinity: 'normal', card_type: 'arts' },
        { affinity: 'normal', card_type: 'buster' },
        { affinity: 'resist', card_type: 'quick' },
        { affinity: 'resist', card_type: 'arts' },
        { affinity: 'resist', card_type: 'buster' },
      ],
    },
  ];

const STATE_BADGE: Record<RunStateSnapshot['state'], { label: string; cls: string }> = {
  idle: { label: '待机 IDLE', cls: 'bg-slate-500/20 text-slate-300 border-slate-500/30' },
  running: {
    label: '运行中',
    cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-400/40 animate-pulse',
  },
  stopping_soft: {
    label: '本局完停',
    cls: 'bg-amber-500/20 text-amber-300 border-amber-400/40',
  },
  stopping_hard: {
    label: '急停中',
    cls: 'bg-rose-500/20 text-rose-300 border-rose-400/40',
  },
  error: { label: '异常停机', cls: 'bg-rose-500/20 text-rose-300 border-rose-400/40' },
};

function npBadgeStyle(color?: string | null): string {
  if (color === 'buster') return 'bg-rose-500/20 text-rose-300 border-rose-400/40';
  if (color === 'arts') return 'bg-blue-500/20 text-blue-300 border-blue-400/40';
  if (color === 'quick') return 'bg-emerald-500/20 text-emerald-300 border-emerald-400/40';
  return 'bg-slate-500/20 text-slate-300 border-slate-400/30';
}

function npButtonStyle(color?: string | null): string {
  if (color === 'buster')
    return 'border-rose-400/50 bg-rose-500/20 text-rose-200 hover:bg-rose-500/30';
  if (color === 'arts')
    return 'border-blue-400/50 bg-blue-500/20 text-blue-200 hover:bg-blue-500/30';
  if (color === 'quick')
    return 'border-emerald-400/50 bg-emerald-500/20 text-emerald-200 hover:bg-emerald-500/30';
  return 'border-amber-400/50 bg-amber-500/20 text-amber-200 hover:bg-amber-500/30';
}

function ensurePlan(preset: PresetConfig): BattlePlan {
  if (preset.plan && preset.plan.waves.length > 0) return preset.plan;
  return {
    name: preset.name || '可视化剧本',
    waves: [{ turns: [{ actions: [] }] }, { turns: [{ actions: [] }] }, { turns: [{ actions: [] }] }],
  };
}

function simulatePartyAt(
  baseSlots: TeamSlotConfig[],
  plan: BattlePlan,
  waveIdx: number,
  turnIdx: number
): TeamSlotConfig[] {
  const arr = baseSlots.map((s) => ({ ...s }));
  for (let w = 0; w <= waveIdx && w < plan.waves.length; w++) {
    const turns = plan.waves[w]?.turns ?? [];
    const maxT = w === waveIdx ? Math.min(turnIdx, turns.length - 1) : turns.length - 1;
    for (let t = 0; t <= maxT; t++) {
      for (const act of turns[t]?.actions ?? []) {
        if (act.kind === 'order_change' && act.starting && act.sub) {
          const i = act.starting - 1;
          const j = 2 + act.sub;
          if (arr[i] && arr[j]) {
            const tmp = arr[i];
            arr[i] = arr[j];
            arr[j] = tmp;
          }
        }
      }
    }
  }
  return arr;
}

function formatActionChip(
  act: BattleAction,
  frontline: TeamSlotConfig[],
  masterEquip?: MasterEquipCatalogItem
): { text: string; cls: string } {
  const sName = (idx?: number) => {
    if (!idx) return '?';
    const svt = frontline[idx - 1];
    return svt?.name ? `${idx}号(${svt.name.slice(0, 6)})` : `前排${idx}`;
  };
  const tgtLabel = (t?: string | null) => {
    if (!t) return '';
    if (t.startsWith('servant_')) {
      const n = Number(t.replace('servant_', ''));
      return `→ ${sName(n)}`;
    }
    return `→ ${t}`;
  };

  switch (act.kind) {
    case 'servant_skill': {
      const t = act.targets?.length ? ` ${act.targets.map(tgtLabel).join(' ')}` : '';
      return {
        text: `${sName(act.servant)} S${act.skill}${t}`,
        cls: 'border-sky-400/35 bg-sky-500/15 text-sky-200',
      };
    }
    case 'master_skill': {
      const skName =
        act.skill && masterEquip?.skill_names[act.skill - 1]
          ? `(${masterEquip.skill_names[act.skill - 1]})`
          : '';
      return {
        text: `御主M${act.skill}${skName}${act.target ? ` ${tgtLabel(act.target)}` : ''}`,
        cls: 'border-violet-400/35 bg-violet-500/15 text-violet-200',
      };
    }
    case 'order_change':
      return {
        text: `换人 前排${act.starting} ⇄ 后排${act.sub}`,
        cls: 'border-amber-400/40 bg-amber-500/15 text-amber-200 font-medium',
      };
    case 'target_enemy':
      return {
        text: `锁定 ${act.six_enemy_layout || (act.enemy ?? 0) > 3 ? '6敌' : '敌'}${act.enemy}`,
        cls: 'border-emerald-400/35 bg-emerald-500/15 text-emerald-200',
      };
    case 'command_spell':
      return {
        text: `令咒 ${act.effect === 'heal' ? '全员满血' : 'NP+100%'}${act.target ? ` ${tgtLabel(act.target)}` : ''}`,
        cls: 'border-rose-400/50 bg-gradient-to-r from-rose-500/20 to-amber-500/20 text-amber-100 font-semibold',
      };
    case 'attack': {
      const nps = (act.nps ?? []).map((n) => `${sName(n)}宝具`).join(' + ');
      const pre = act.cards_before_np ? `先${act.cards_before_np}卡再` : '';
      return {
        text: nps ? `${pre}放 ${nps}` : '普通攻击选卡',
        cls: 'border-rose-400/45 bg-rose-500/20 text-rose-200 font-semibold',
      };
    }
    default:
      return { text: '空操作', cls: 'border-slate-500/30 bg-slate-500/15 text-slate-300' };
  }
}

function AvatarThumb({
  url,
  name,
  cls,
  rarity,
  size = 'md',
}: {
  url?: string;
  name: string;
  cls: string;
  rarity: number;
  size?: 'sm' | 'md' | 'lg';
}) {
  const dim = size === 'sm' ? 'h-9 w-9' : size === 'lg' ? 'h-14 w-14' : 'h-11 w-11';
  return (
    <div
      className={`${dim} shrink-0 overflow-hidden rounded-lg border border-[var(--border-hairline)] bg-slate-900/75`}
    >
      {url ? (
        <img src={url} alt={name} className="h-full w-full object-cover" />
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center text-[9px] font-bold text-sky-300">
          <span>{cls.slice(0, 3) || 'SVT'}</span>
          <span className="text-[8px] text-amber-400">★{rarity}</span>
        </div>
      )}
    </div>
  );
}

/** Always-displaying grouped <select> for Craft Essences (no text deletion needed). */
function CeSelect({
  value,
  groups,
  onChange,
  className = '',
}: {
  value: string;
  groups: { group: string; options: { value: string; label: string }[] }[];
  onChange: (val: string) => void;
  className?: string;
}) {
  const knownValues = useMemo(
    () => new Set(groups.flatMap((g) => g.options.map((o) => o.value))),
    [groups]
  );
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={`chaldea-input w-full px-2 py-1 text-[11px] ${className}`}
    >
      {value && !knownValues.has(value) && <option value={value}>{value}（当前）</option>}
      {groups.map((g) => (
        <optgroup key={g.group} label={g.group}>
          {g.options.map((o) => (
            <option key={`${g.group}-${o.value}`} value={o.value}>
              {o.label}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}

export function FormationExecTab({
  preset,
  run,
  events,
  masterEquips,
  commandCodes,
  onChange,
  onStart,
  onStop,
  onJumpTab,
  onNotify,
}: Props) {
  const [activeWave, setActiveWave] = useState(0);
  const [activeTurn, setActiveTurn] = useState(0);
  const [enemyLayout, setEnemyLayout] = useState<3 | 6>(3);
  const [dragFromSlot, setDragFromSlot] = useState<number | null>(null);
  const [dragOverSlot, setDragOverSlot] = useState<number | null>(null);

  const [pickerSlot, setPickerSlot] = useState<number | null>(null);
  const [pickerQuery, setPickerQuery] = useState('');
  const [pickerResults, setPickerResults] = useState<ServantCatalogItem[]>([]);
  const [servantMetaMap, setServantMetaMap] = useState<Record<string, ServantCatalogItem>>({});

  // Centered modal for skill target selection (single-ally / choice / command spell)
  const [pendingSkill, setPendingSkill] = useState<
    | { kind: 'servant_skill'; servant: number; skill: number; label: string; icon?: string }
    | { kind: 'master_skill'; skill: number; label: string; icon?: string }
    | { kind: 'command_spell'; effect: 'np_charge'; label: string }
    | null
  >(null);
  const [showSwapModal, setShowSwapModal] = useState(false);
  const [swapStarting, setSwapStarting] = useState(1);
  const [swapSub, setSwapSub] = useState(1);
  const [cardsBeforeNp, setCardsBeforeNp] = useState(0);
  const [alwaysPromptTarget, setAlwaysPromptTarget] = useState(false);
  const [showAdvCardEditor, setShowAdvCardEditor] = useState(false);
  const [advCardScope, setAdvCardScope] = useState<'turn' | 'extra'>('turn');

  const plan = useMemo(() => ensurePlan(preset), [preset]);
  const safeWaveIdx = Math.min(activeWave, Math.max(0, plan.waves.length - 1));
  const currentWave = plan.waves[safeWaveIdx] ?? { turns: [{ actions: [] }] };
  const safeTurnIdx = Math.min(activeTurn, Math.max(0, currentWave.turns.length - 1));
  const currentTurn = currentWave.turns[safeTurnIdx] ?? { actions: [], card_strategies: [] };

  const activeParty = useMemo(
    () => simulatePartyAt(preset.team_slots, plan, safeWaveIdx, safeTurnIdx),
    [preset.team_slots, plan, safeWaveIdx, safeTurnIdx]
  );
  const frontline = activeParty.slice(0, 3);
  const subline = activeParty.slice(3, 6);

  const activeMasterEquip = useMemo(
    () =>
      masterEquips.find((m) => m.name === preset.master_equip_name) ??
      masterEquips.find((m) => m.name.includes('决战')) ??
      masterEquips[0],
    [masterEquips, preset.master_equip_name]
  );

  // Hydrate exact Atlas CN metadata (avatar, real skill icons, exact single_ally kinds) for slotted servants
  useEffect(() => {
    const missing = preset.team_slots.filter(
      (s) => (s.sn || s.name) && !servantMetaMap[s.sn || s.name]
    );
    if (missing.length === 0) return;
    let cancelled = false;
    Promise.all(
      missing.map((s) =>
        s.sn
          ? api.getServantBySn(s.sn).catch(() => [] as ServantCatalogItem[])
          : api.searchServants(s.name, 5).catch(() => [] as ServantCatalogItem[])
      )
    ).then((batches) => {
      if (cancelled) return;
      const next: Record<string, ServantCatalogItem> = {};
      batches.forEach((items, idx) => {
        const slot = missing[idx];
        const exact = items.find((i) => i.sn === slot.sn) ?? items[0];
        if (exact) {
          next[exact.sn] = exact;
          if (slot.sn) next[slot.sn] = exact;
          if (slot.name) next[slot.name] = exact;
        }
      });
      if (Object.keys(next).length > 0) {
        setServantMetaMap((prev) => ({ ...prev, ...next }));
      }
    });
    return () => {
      cancelled = true;
    };
  }, [preset.team_slots, servantMetaMap]);

  // Servant picker live search
  useEffect(() => {
    if (pickerSlot === null) return;
    const t = window.setTimeout(() => {
      api
        .searchServants(pickerQuery, 30)
        .then(setPickerResults)
        .catch(() => {});
    }, 100);
    return () => window.clearTimeout(t);
  }, [pickerSlot, pickerQuery]);

  const isBusy =
    run.state === 'running' || run.state === 'stopping_soft' || run.state === 'stopping_hard';
  const badge = STATE_BADGE[run.state] ?? STATE_BADGE.idle;
  const latestEvent = events[events.length - 1];

  const updatePlan = (nextPlan: BattlePlan) => {
    onChange({
      ...preset,
      plan_source_type: 'visual',
      plan: nextPlan,
    });
  };

  const updateCurrentTurnActions = (updater: (actions: BattleAction[]) => BattleAction[]) => {
    const waves = plan.waves.map((w, wi) => {
      if (wi !== safeWaveIdx) return w;
      const turns = w.turns.map((t, ti) =>
        ti === safeTurnIdx ? { ...t, actions: updater([...t.actions]) } : t
      );
      return { ...w, turns };
    });
    updatePlan({ ...plan, waves });
  };

  const activeCardStrategies: CardStrategy[] =
    advCardScope === 'turn'
      ? currentTurn.card_strategies ?? []
      : currentWave.extra_card_strategies ?? [];

  const updateActiveCardStrategies = (nextStrategies: CardStrategy[]) => {
    const waves = plan.waves.map((w, wi) => {
      if (wi !== safeWaveIdx) return w;
      if (advCardScope === 'extra') {
        return { ...w, extra_card_strategies: nextStrategies };
      }
      const turns = w.turns.map((t, ti) =>
        ti === safeTurnIdx ? { ...t, card_strategies: nextStrategies } : t
      );
      return { ...w, turns };
    });
    updatePlan({ ...plan, waves });
  };

  const appendAction = (action: BattleAction) => {
    updateCurrentTurnActions((actions) => {
      if (
        action.kind === 'attack' &&
        actions.length > 0 &&
        actions[actions.length - 1].kind === 'attack'
      ) {
        const prev = actions[actions.length - 1];
        actions[actions.length - 1] = {
          ...prev,
          nps: [...(prev.nps ?? []), ...(action.nps ?? [])],
          cards_before_np: action.cards_before_np ?? prev.cards_before_np ?? 0,
        };
        return actions;
      }
      return [...actions, action];
    });
  };

  const handleBattleModeChange = (mode: BattleMode) => {
    const nextSlots = preset.team_slots.map((s) => ({
      ...s,
      is_grand: mode === 'normal' ? false : s.is_grand,
    }));
    if (mode === 'grand_single') {
      let seenGrand = false;
      for (const s of nextSlots) {
        if (!s.is_support && s.is_grand) {
          if (seenGrand) s.is_grand = false;
          seenGrand = true;
        }
      }
    }
    onChange({
      ...preset,
      battle_mode: mode,
      team_slots: nextSlots,
      support: {
        ...preset.support,
        grand_servant: mode !== 'normal',
        support_class:
          mode === 'grand_single' && preset.grand_class && SUPPORT_CLASS_MAP[preset.grand_class]
            ? SUPPORT_CLASS_MAP[preset.grand_class]
            : preset.support.support_class,
      },
    });
  };

  const updateSlot = (slotNum: number, patch: Partial<TeamSlotConfig>) => {
    const next = preset.team_slots.map((s) => (s.slot === slotNum ? { ...s, ...patch } : s));
    // Sync grand_bond_ce_effect to support policy when edited on the +助战 slot
    const edited = next.find((s) => s.slot === slotNum);
    const nextSupport =
      edited?.is_support && patch.grand_bond_ce_effect !== undefined
        ? { ...preset.support, grand_bond_ce_effect: patch.grand_bond_ce_effect }
        : preset.support;
    onChange({ ...preset, team_slots: next, support: nextSupport });
  };

  const swapTwoSlots = (fromSlotNum: number, toSlotNum: number) => {
    if (fromSlotNum === toSlotNum) return;
    const arr = preset.team_slots.map((s) => ({ ...s }));
    const a = arr.findIndex((s) => s.slot === fromSlotNum);
    const b = arr.findIndex((s) => s.slot === toSlotNum);
    if (a < 0 || b < 0) return;
    const tmp = arr[a];
    arr[a] = { ...arr[b], slot: fromSlotNum };
    arr[b] = { ...tmp, slot: toSlotNum };
    onChange({ ...preset, team_slots: arr });
  };

  const setSupportSlot = (slotNum: number) => {
    const target = preset.team_slots.find((s) => s.slot === slotNum);
    const next = preset.team_slots.map((s) => ({
      ...s,
      is_support: s.slot === slotNum,
    }));
    onChange({
      ...preset,
      team_slots: next,
      support:
        target && target.name
          ? {
              ...preset.support,
              servant_names: [target.name],
              grand_bond_ce_effect: target.grand_bond_ce_effect,
            }
          : preset.support,
    });
  };

  const toggleGrandSlot = (slotNum: number) => {
    if (preset.battle_mode === 'normal') return;
    const current = preset.team_slots.find((s) => s.slot === slotNum);
    if (!current) return;
    const wantGrand = !current.is_grand;
    const next = preset.team_slots.map((s) => {
      if (s.slot === slotNum) return { ...s, is_grand: wantGrand };
      if (preset.battle_mode === 'grand_single' && wantGrand && !current.is_support && !s.is_support) {
        return { ...s, is_grand: false };
      }
      return s;
    });
    onChange({ ...preset, team_slots: next });
  };

  const pickServantForSlot = (item: ServantCatalogItem) => {
    if (pickerSlot === null) return;
    const slotObj = preset.team_slots.find((s) => s.slot === pickerSlot);
    setServantMetaMap((prev) => ({ ...prev, [item.sn]: item, [item.name]: item }));
    const nextSlots = preset.team_slots.map((s) =>
      s.slot === pickerSlot
        ? {
            ...s,
            sn: item.sn,
            name: item.name,
            servant_class: item.servant_class,
            rarity: item.rarity,
            np_color: item.np_color,
            avatar_url: item.avatar_url || s.avatar_url || '',
          }
        : s
    );
    const nextSupport = slotObj?.is_support
      ? {
          ...preset.support,
          servant_names: [item.name],
          support_class: SUPPORT_CLASS_MAP[item.servant_class] ?? preset.support.support_class,
        }
      : preset.support;
    onChange({ ...preset, team_slots: nextSlots, support: nextSupport });
    setPickerSlot(null);
    setPickerQuery('');
  };

  const handleServantSkillClick = (pos: number, skillIdx: number) => {
    const slot = frontline[pos - 1];
    const meta = slot ? servantMetaMap[slot.sn] ?? servantMetaMap[slot.name] : undefined;
    const kind = meta?.skill_target_kinds[skillIdx - 1];
    const skillLabel = meta?.skill_names[skillIdx - 1] || `技能 ${skillIdx}`;
    const skillIcon = meta?.skill_icons?.[skillIdx - 1];
    if (alwaysPromptTarget || kind === 'single_ally' || kind === 'special') {
      setPendingSkill({
        kind: 'servant_skill',
        servant: pos,
        skill: skillIdx,
        label: `${slot?.name || `前排${pos}`} · S${skillIdx} ${skillLabel}`,
        icon: skillIcon,
      });
    } else {
      appendAction({ kind: 'servant_skill', servant: pos, skill: skillIdx, targets: [] });
    }
  };

  const handleMasterSkillClick = (skillIdx: number) => {
    const kind = activeMasterEquip?.skill_target_kinds[skillIdx - 1];
    const skillLabel = activeMasterEquip?.skill_names[skillIdx - 1] || `御主技能 ${skillIdx}`;
    const skillIcon = activeMasterEquip?.skill_icons?.[skillIdx - 1];
    if (kind === 'order_change' || skillLabel.includes('换人') || skillLabel.includes('Order Change')) {
      setShowSwapModal(true);
      return;
    }
    if (alwaysPromptTarget || kind === 'single_ally' || kind === 'special') {
      setPendingSkill({
        kind: 'master_skill',
        skill: skillIdx,
        label: `${activeMasterEquip?.name || '御主'} · M${skillIdx} ${skillLabel}`,
        icon: skillIcon,
      });
    } else {
      appendAction({ kind: 'master_skill', skill: skillIdx, target: null });
    }
  };

  const confirmPendingTarget = (target: string | null) => {
    if (!pendingSkill) return;
    if (pendingSkill.kind === 'servant_skill') {
      appendAction({
        kind: 'servant_skill',
        servant: pendingSkill.servant,
        skill: pendingSkill.skill,
        targets: target ? [target] : [],
      });
    } else if (pendingSkill.kind === 'master_skill') {
      appendAction({
        kind: 'master_skill',
        skill: pendingSkill.skill,
        target,
      });
    } else if (pendingSkill.kind === 'command_spell') {
      appendAction({
        kind: 'command_spell',
        effect: 'np_charge',
        spell: 1,
        target,
      });
    }
    setPendingSkill(null);
  };

  const toggleApple = (kind: Exclude<AppleKind, 'saint_quartz'>) => {
    const cur = preset.refill.allowed_apples.filter((x) => x !== 'saint_quartz');
    const next = cur.includes(kind) ? cur.filter((x) => x !== kind) : [...cur, kind];
    onChange({
      ...preset,
      refill: { ...preset.refill, allow_saint_quartz: false, allowed_apples: next },
    });
  };

  const toggleIgnoreBondSlot = (slot: number) => {
    const cur = preset.ignore_bond_slots;
    const next = cur.includes(slot)
      ? cur.filter((x) => x !== slot)
      : [...cur, slot].sort((a, b) => a - b);
    onChange({ ...preset, ignore_bond_slots: next });
  };

  return (
    <div className="space-y-4">
      {/* Top Bar: Battle Mode + Run Controls */}
      <div className="panel-card rounded-xl px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {BATTLE_MODES.map((m) => {
              const active = preset.battle_mode === m.value;
              return (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => handleBattleModeChange(m.value)}
                  title={m.desc}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                    active
                      ? m.value === 'normal'
                        ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                        : 'border-cyan-400/70 bg-cyan-500/20 text-cyan-200 shadow-sm shadow-cyan-500/15'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {m.value !== 'normal' ? (
                    <Crown className="h-3.5 w-3.5 text-cyan-300" />
                  ) : (
                    <Swords className="h-3.5 w-3.5 text-sky-400" />
                  )}
                  {m.label}
                </button>
              );
            })}

            {preset.battle_mode === 'grand_single' && (
              <select
                value={preset.grand_class}
                onChange={(e) => {
                  const cls = e.target.value;
                  onChange({
                    ...preset,
                    grand_class: cls,
                    support: {
                      ...preset.support,
                      support_class: SUPPORT_CLASS_MAP[cls] ?? preset.support.support_class,
                    },
                  });
                }}
                className="chaldea-input py-1 text-xs"
              >
                <option value="">限定职阶（全部）</option>
                {CLASS_OPTIONS.map((c) => (
                  <option key={c} value={c}>
                    {c} 冠位战
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${badge.cls}`}>
              {badge.label}
              {isBusy && ` · ${run.completed_runs}/${run.max_runs || '∞'}局 · ${run.turns_played}T`}
            </span>
            <button
              type="button"
              disabled={isBusy}
              onClick={onStart}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-1.5 text-xs font-bold text-slate-950 shadow-md shadow-sky-500/20 hover:bg-sky-400 disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              启动任务
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('soft')}
              className="inline-flex items-center gap-1 rounded-lg border border-amber-400/40 bg-amber-500/15 px-2.5 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-35"
            >
              <StopCircle className="h-3.5 w-3.5" />
              完停
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('hard')}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-400/40 bg-rose-500/15 px-2.5 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/25 disabled:opacity-35"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              急停
            </button>
            <button
              type="button"
              onClick={() => onJumpTab('debug')}
              className="text-[11px] text-sky-400 hover:underline"
            >
              {run.last_anomaly ? (
                <span className="inline-flex items-center gap-1 text-rose-300">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  异常留证
                </span>
              ) : latestEvent ? (
                <span className="hidden max-w-44 truncate font-mono xl:inline-block">
                  [{latestEvent.kind}] {latestEvent.message}
                </span>
              ) : (
                '日志→'
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Section 1: Draggable 6-Slot Party Board + Real Avatars + Grouped CE Dropdowns */}
      <div className="panel-card rounded-xl p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-semibold">出击编队（先发 1–3 ｜ 替补 4–6）</h2>
            <span className="text-[11px] text-[var(--text-muted)]">
              支持直接拖拽卡片交换任意站位（含将「+助战」拖至后排）
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-violet-300">御主礼装</span>
            <select
              value={activeMasterEquip?.name || preset.master_equip_name}
              onChange={(e) => onChange({ ...preset, master_equip_name: e.target.value })}
              className="chaldea-input max-w-60 py-1 text-xs"
            >
              {masterEquips.length === 0 ? (
                <option value={preset.master_equip_name}>{preset.master_equip_name}</option>
              ) : (
                masterEquips.map((m) => (
                  <option key={m.sn || m.name} value={m.name}>
                    {m.name}
                  </option>
                ))
              )}
            </select>
            <button
              type="button"
              onClick={() => onJumpTab('plan')}
              className="panel-subtle inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs text-sky-300 hover:border-sky-400/50"
            >
              <Wand2 className="h-3.5 w-3.5" />
              剧本工坊导入
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
          {preset.team_slots.map((slot) => {
            const isFront = slot.slot <= 3;
            const showThreeCes = preset.battle_mode !== 'normal' && slot.is_grand;
            const meta = servantMetaMap[slot.sn] ?? servantMetaMap[slot.name];
            const avatarUrl = slot.avatar_url || meta?.avatar_url || '';
            const isDropTarget = dragOverSlot === slot.slot && dragFromSlot !== slot.slot;

            const borderClass = isDropTarget
              ? 'border-amber-400 ring-2 ring-amber-400/50 bg-amber-500/10'
              : slot.is_grand && preset.battle_mode !== 'normal'
                ? 'border-cyan-400/70 bg-cyan-950/20 shadow-md shadow-cyan-500/10'
                : slot.is_support
                  ? 'border-emerald-400/60 bg-emerald-950/15'
                  : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]';

            return (
              <div
                key={slot.slot}
                draggable
                onDragStart={() => setDragFromSlot(slot.slot)}
                onDragOver={(e) => {
                  e.preventDefault();
                  if (dragOverSlot !== slot.slot) setDragOverSlot(slot.slot);
                }}
                onDragLeave={() => {
                  if (dragOverSlot === slot.slot) setDragOverSlot(null);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  if (dragFromSlot !== null) swapTwoSlots(dragFromSlot, slot.slot);
                  setDragFromSlot(null);
                  setDragOverSlot(null);
                }}
                onDragEnd={() => {
                  setDragFromSlot(null);
                  setDragOverSlot(null);
                }}
                className={`flex flex-col justify-between rounded-xl border p-2.5 transition ${borderClass}`}
              >
                <div>
                  {/* Header with Drag Handle + Role Pills */}
                  <div className="flex items-center justify-between gap-1">
                    <div className="flex cursor-grab items-center gap-1 active:cursor-grabbing">
                      <GripVertical className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                          isFront
                            ? 'bg-sky-500/20 text-sky-300'
                            : 'bg-slate-600/30 text-slate-300'
                        }`}
                      >
                        {isFront ? `先发${slot.slot}` : `替补${slot.slot}`}
                      </span>
                    </div>
                    <div className="flex items-center gap-1">
                      {preset.battle_mode !== 'normal' && (
                        <button
                          type="button"
                          onClick={() => toggleGrandSlot(slot.slot)}
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            slot.is_grand
                              ? 'bg-cyan-400/25 text-cyan-200 ring-1 ring-cyan-400/60'
                              : 'bg-slate-700/40 text-slate-400 hover:text-cyan-300'
                          }`}
                        >
                          冠位
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setSupportSlot(slot.slot)}
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          slot.is_support
                            ? 'bg-emerald-500/25 text-emerald-200 ring-1 ring-emerald-400/60'
                            : 'bg-slate-700/40 text-slate-400 hover:text-emerald-300'
                        }`}
                      >
                        {slot.is_support ? '+助战' : '助战'}
                      </button>
                    </div>
                  </div>

                  {/* Servant Picker Card with Real Avatar */}
                  <button
                    type="button"
                    onClick={() => {
                      setPickerSlot(slot.slot);
                      setPickerQuery(slot.name || '');
                    }}
                    className="mt-2 flex w-full items-center gap-2 rounded-lg border border-[var(--border-hairline)] bg-slate-950/40 p-1.5 text-left transition hover:border-sky-400/60"
                  >
                    {slot.name ? (
                      <>
                        <AvatarThumb
                          url={avatarUrl}
                          name={slot.name}
                          cls={slot.servant_class}
                          rarity={slot.rarity}
                        />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1">
                            <span className="truncate text-xs font-bold">{slot.name}</span>
                            {slot.np_color && (
                              <span
                                className={`shrink-0 rounded border px-1 text-[8px] uppercase ${npBadgeStyle(slot.np_color)}`}
                              >
                                {slot.np_color[0]}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 truncate text-[10px] text-[var(--text-secondary)]">
                            {slot.servant_class} ·{' '}
                            <span className="text-amber-400">★{slot.rarity}</span>
                          </div>
                        </div>
                      </>
                    ) : (
                      <div className="flex h-11 w-full items-center justify-center gap-1 text-[11px] text-[var(--text-muted)]">
                        <Plus className="h-3.5 w-3.5" />
                        选择从者
                      </div>
                    )}
                  </button>
                </div>

                {/* Craft Essence Select(s) - Always full dropdown */}
                <div className="mt-2 space-y-1.5">
                  <div>
                    <div className="mb-0.5 text-[10px] text-[var(--text-muted)]">
                      {showThreeCes ? '通常礼装' : '概念礼装'}
                    </div>
                    <CeSelect
                      value={slot.ce_name}
                      groups={NORMAL_CE_GROUPS}
                      onChange={(val) => updateSlot(slot.slot, { ce_name: val })}
                    />
                  </div>

                  {showThreeCes && (
                    <>
                      {/* 3 side-by-side mutually-exclusive square checkboxes for Bond CE Effect */}
                      <div>
                        <div
                          className="mb-0.5 text-[10px] text-cyan-300/90"
                          title={
                            slot.is_support
                              ? '用于筛选符合该羁绊礼装效果的冠位助战'
                              : '用于核对编队界面自身冠位羁绊礼装设置是否一致'
                          }
                        >
                          羁绊礼装（{slot.is_support ? '助战筛选' : '编队校验'}）
                        </div>
                        <div className="grid grid-cols-3 gap-1">
                          {BOND_CE_EFFECT_OPTIONS.map((opt) => {
                            const checked = (slot.grand_bond_ce_effect || 'ignore') === opt.value;
                            return (
                              <button
                                key={opt.value}
                                type="button"
                                onClick={() =>
                                  updateSlot(slot.slot, { grand_bond_ce_effect: opt.value })
                                }
                                className={`flex items-center justify-center gap-1 rounded border px-1 py-1 text-[10px] font-medium transition ${
                                  checked
                                    ? 'border-cyan-400/70 bg-cyan-500/25 text-cyan-100'
                                    : 'border-[var(--border-hairline)] bg-slate-950/35 text-[var(--text-muted)] hover:text-cyan-200'
                                }`}
                              >
                                <span
                                  className={`flex h-3 w-3 shrink-0 items-center justify-center rounded-[3px] border ${
                                    checked
                                      ? 'border-cyan-300 bg-cyan-400 text-slate-950'
                                      : 'border-slate-500'
                                  }`}
                                >
                                  {checked && <Check className="h-2.5 w-2.5 stroke-[3]" />}
                                </span>
                                <span className="truncate">{opt.label}</span>
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      {/* Grand Reward CE dropdown (Bond-only real CN CEs) */}
                      <div>
                        <div className="mb-0.5 text-[10px] text-amber-300/90">奖励加成礼装</div>
                        <CeSelect
                          value={slot.reward_ce_name}
                          groups={REWARD_CE_GROUPS}
                          onChange={(val) => updateSlot(slot.slot, { reward_ce_name: val })}
                          className="border-amber-400/30"
                        />
                      </div>
                    </>
                  )}

                  {slot.is_support && (
                    <button
                      type="button"
                      onClick={() => onJumpTab('support')}
                      className="flex w-full items-center justify-between rounded-md border border-emerald-400/30 bg-emerald-500/10 px-2 py-1 text-[10px] text-emerald-300 hover:bg-emerald-500/20"
                    >
                      <span className="truncate">
                        筛选：{preset.support.servant_names[0] || '默认'} · Lv
                        {preset.support.min_servant_level || '不限'}
                      </span>
                      <span className="shrink-0 font-semibold">详细→</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Section 2: Split Left/Right Visual Battle Script Builder */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* LEFT PANE (7 cols): Interactive Battle Controls */}
        <div className="panel-card rounded-xl p-4 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-2.5">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Sparkles className="h-4 w-4 text-amber-400" />
              可视化战斗操作台
            </h2>
            <div className="flex items-center gap-2 text-[11px]">
              <label className="inline-flex cursor-pointer items-center gap-1 text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={alwaysPromptTarget}
                  onChange={(e) => setAlwaysPromptTarget(e.target.checked)}
                />
                全技能弹选人
              </label>
              <button
                type="button"
                onClick={() => {
                  updatePlan(createDefaultBattlePlan());
                  setActiveWave(0);
                  setActiveTurn(0);
                  onNotify('已恢复默认 3T 剧本');
                }}
                className="panel-subtle rounded px-2 py-0.5 hover:border-sky-400/50"
              >
                重置 3T
              </button>
            </div>
          </div>

          {/* Wave & Turn Bar */}
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {plan.waves.map((w, wIdx) => (
                <button
                  key={wIdx}
                  type="button"
                  onClick={() => {
                    setActiveWave(wIdx);
                    setActiveTurn(0);
                  }}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-semibold ${
                    safeWaveIdx === wIdx
                      ? 'border-amber-400/60 bg-amber-500/20 text-amber-200'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                  }`}
                >
                  W{wIdx + 1}
                  <span className="ml-1 text-[10px] opacity-75">
                    ({w.turns.reduce((acc, t) => acc + t.actions.length, 0)})
                  </span>
                </button>
              ))}
              <button
                type="button"
                onClick={() => {
                  updatePlan({ ...plan, waves: [...plan.waves, { turns: [{ actions: [] }] }] });
                  setActiveWave(plan.waves.length);
                  setActiveTurn(0);
                }}
                className="panel-subtle rounded-lg px-2 py-1 text-xs text-sky-300"
              >
                +波次
              </button>
              {plan.waves.length > 1 && (
                <button
                  type="button"
                  onClick={() => {
                    updatePlan({ ...plan, waves: plan.waves.filter((_, i) => i !== safeWaveIdx) });
                    setActiveWave(Math.max(0, safeWaveIdx - 1));
                    setActiveTurn(0);
                  }}
                  className="panel-subtle rounded-lg p-1 text-[var(--text-muted)] hover:text-rose-300"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <div className="flex items-center gap-1">
              {currentWave.turns.map((_, tIdx) => (
                <button
                  key={tIdx}
                  type="button"
                  onClick={() => setActiveTurn(tIdx)}
                  className={`rounded border px-2 py-0.5 text-[11px] ${
                    safeTurnIdx === tIdx
                      ? 'border-sky-400/60 bg-sky-500/20 font-semibold text-sky-200'
                      : 'border-[var(--border-hairline)] text-[var(--text-secondary)]'
                  }`}
                >
                  T{tIdx + 1}
                </button>
              ))}
              <button
                type="button"
                onClick={() => {
                  const waves = plan.waves.map((w, wi) =>
                    wi === safeWaveIdx ? { ...w, turns: [...w.turns, { actions: [] }] } : w
                  );
                  updatePlan({ ...plan, waves });
                  setActiveTurn(currentWave.turns.length);
                }}
                className="panel-subtle rounded px-2 py-0.5 text-[11px] text-sky-300"
              >
                +回合
              </button>
            </div>
          </div>

          {/* Frontline 3 Servants: Avatars + Skill Icons + NP */}
          <div className="mt-3 space-y-2">
            {frontline.map((slot, idx) => {
              const pos = idx + 1;
              const meta = servantMetaMap[slot.sn] ?? servantMetaMap[slot.name];
              const avatarUrl = slot.avatar_url || meta?.avatar_url || '';
              return (
                <div
                  key={`deck-${pos}`}
                  className="panel-subtle flex flex-wrap items-center justify-between gap-2 rounded-xl border p-2.5"
                >
                  {/* Avatar + Name */}
                  <div className="flex min-w-32 items-center gap-2">
                    <AvatarThumb
                      url={avatarUrl}
                      name={slot.name || `前排${pos}`}
                      cls={slot.servant_class}
                      rarity={slot.rarity}
                      size="sm"
                    />
                    <div className="min-w-0">
                      <div className="text-[10px] font-bold text-sky-400">前排 {pos}</div>
                      <div className="max-w-28 truncate text-xs font-bold">
                        {slot.name || `位 ${pos}`}
                      </div>
                    </div>
                  </div>

                  {/* 3 Real Skill Icon Buttons */}
                  <div className="flex flex-1 flex-wrap items-center gap-1.5">
                    {[1, 2, 3].map((sIdx) => {
                      const skName = meta?.skill_names[sIdx - 1] || `技能${sIdx}`;
                      const skIcon = meta?.skill_icons?.[sIdx - 1];
                      const skKind = meta?.skill_target_kinds[sIdx - 1];
                      const needsTgt = skKind === 'single_ally' || skKind === 'special';
                      return (
                        <button
                          key={sIdx}
                          type="button"
                          onClick={() => handleServantSkillClick(pos, sIdx)}
                          title={`${skName}${needsTgt ? '（需选择单体目标）' : ''}`}
                          className="flex min-w-24 flex-1 items-center gap-1.5 rounded-lg border border-sky-400/25 bg-slate-950/50 px-2 py-1.5 text-left transition hover:border-sky-400/70 hover:bg-sky-500/15"
                        >
                          {skIcon ? (
                            <img
                              src={skIcon}
                              alt={skName}
                              className="h-6 w-6 shrink-0 rounded"
                            />
                          ) : (
                            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded bg-sky-500/20 text-[10px] font-bold text-sky-300">
                              S{sIdx}
                            </span>
                          )}
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1 text-[9px] text-sky-400">
                              <span>S{sIdx}</span>
                              {needsTgt && (
                                <span className="rounded bg-amber-500/25 px-1 text-[8px] text-amber-200">
                                  选人
                                </span>
                              )}
                            </div>
                            <div className="truncate text-[11px] font-medium">{skName}</div>
                          </div>
                        </button>
                      );
                    })}
                  </div>

                  {/* NP Button */}
                  <button
                    type="button"
                    onClick={() =>
                      appendAction({ kind: 'attack', nps: [pos], cards_before_np: cardsBeforeNp })
                    }
                    className={`shrink-0 rounded-lg border px-2.5 py-2 text-xs font-bold transition ${npButtonStyle(slot.np_color)}`}
                  >
                    宝具{pos}
                  </button>
                </div>
              );
            })}
          </div>

          {/* Master Skills + Command Spell (distinct color!) + Order Change */}
          <div className="panel-subtle mt-3 rounded-xl p-2.5">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-semibold text-violet-300">
                御主技能与令咒 · {activeMasterEquip?.name || preset.master_equip_name}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setShowSwapModal(true)}
                  className="inline-flex items-center gap-1 rounded-md border border-amber-400/45 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-200 hover:bg-amber-500/25"
                >
                  <ArrowLeftRight className="h-3 w-3" />
                  换人
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setPendingSkill({
                      kind: 'command_spell',
                      effect: 'np_charge',
                      label: '令咒 · NP +100%',
                    })
                  }
                  className="inline-flex items-center gap-1 rounded-md border border-rose-400/60 bg-gradient-to-r from-rose-600/35 to-amber-500/30 px-2.5 py-0.5 text-[11px] font-bold text-amber-100 hover:from-rose-500/45"
                >
                  <Zap className="h-3 w-3 text-amber-300" />
                  令咒充能
                </button>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              {[1, 2, 3].map((mIdx) => {
                const name = activeMasterEquip?.skill_names[mIdx - 1] || `御主技${mIdx}`;
                const icon = activeMasterEquip?.skill_icons?.[mIdx - 1];
                return (
                  <button
                    key={mIdx}
                    type="button"
                    onClick={() => handleMasterSkillClick(mIdx)}
                    className="flex items-center gap-1.5 rounded-lg border border-violet-400/30 bg-violet-500/10 px-2 py-1.5 text-left text-[11px] text-violet-200 hover:bg-violet-500/20"
                  >
                    {icon ? (
                      <img src={icon} alt={name} className="h-5 w-5 shrink-0 rounded" />
                    ) : (
                      <span className="text-[10px] font-bold text-violet-300">M{mIdx}</span>
                    )}
                    <span className="truncate">{name}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Enemy Target (3-enemy / 6-enemy toggle) + Quick Attack Controls */}
          <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {/* Enemy Targets */}
            <div className="panel-subtle rounded-xl p-2.5">
              <div className="mb-1.5 flex items-center justify-between text-[11px]">
                <span className="inline-flex items-center gap-1 font-semibold text-emerald-300">
                  <Crosshair className="h-3.5 w-3.5" />
                  切换敌方目标
                </span>
                <div className="flex gap-1 text-[10px]">
                  {([3, 6] as const).map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setEnemyLayout(n)}
                      className={`rounded px-1.5 py-0.5 font-semibold ${
                        enemyLayout === n
                          ? 'bg-emerald-500/25 text-emerald-200 ring-1 ring-emerald-400/50'
                          : 'bg-slate-800/60 text-slate-400'
                      }`}
                    >
                      {n}敌关卡
                    </button>
                  ))}
                </div>
              </div>

              {enemyLayout === 3 ? (
                <div className="grid grid-cols-3 gap-1.5">
                  {[1, 2, 3].map((enemy) => (
                    <button
                      key={enemy}
                      type="button"
                      onClick={() =>
                        appendAction({ kind: 'target_enemy', enemy, six_enemy_layout: false })
                      }
                      className="rounded-lg border border-emerald-400/35 bg-emerald-500/10 py-1.5 text-[11px] text-emerald-200 hover:bg-emerald-500/20"
                    >
                      敌{enemy}({enemy === 1 ? '左' : enemy === 2 ? '中' : '右'})
                    </button>
                  ))}
                </div>
              ) : (
                <div className="space-y-1">
                  <div className="grid grid-cols-3 gap-1">
                    {[4, 5, 6].map((enemy) => (
                      <button
                        key={enemy}
                        type="button"
                        onClick={() =>
                          appendAction({ kind: 'target_enemy', enemy, six_enemy_layout: true })
                        }
                        className="rounded border border-emerald-400/30 bg-emerald-950/40 py-1 text-[10px] text-emerald-300 hover:bg-emerald-500/20"
                      >
                        后排 敌{enemy}
                      </button>
                    ))}
                  </div>
                  <div className="grid grid-cols-3 gap-1">
                    {[1, 2, 3].map((enemy) => (
                      <button
                        key={enemy}
                        type="button"
                        onClick={() =>
                          appendAction({ kind: 'target_enemy', enemy, six_enemy_layout: true })
                        }
                        className="rounded border border-emerald-400/45 bg-emerald-500/15 py-1 text-[10px] font-medium text-emerald-200 hover:bg-emerald-500/25"
                      >
                        前排 敌{enemy}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Attack, Pre-NP cards & Default Card Priority */}
            <div className="panel-subtle rounded-xl p-2.5">
              <div className="mb-1.5 flex items-center justify-between text-[11px]">
                <span className="font-semibold text-rose-300">普攻与垫刀设置</span>
                <div className="flex items-center gap-1 text-[10px]">
                  <span className="text-[var(--text-muted)]">宝具前垫刀</span>
                  {[0, 1, 2].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setCardsBeforeNp(n)}
                      className={`rounded px-1.5 py-0.5 ${
                        cardsBeforeNp === n
                          ? 'bg-rose-500/30 text-rose-100'
                          : 'bg-slate-800/60 text-slate-400'
                      }`}
                    >
                      {n}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => appendAction({ kind: 'attack', nps: [], cards_before_np: 0 })}
                  className="shrink-0 rounded-lg border border-rose-400/35 bg-rose-500/15 px-2.5 py-1 text-[11px] text-rose-200 hover:bg-rose-500/25"
                >
                  纯普攻
                </button>
                <select
                  onChange={(e) => {
                    const chosen = CARD_PRIORITY_PRESETS[Number(e.target.value)];
                    if (chosen) {
                      updatePlan({ ...plan, default_card_priority: { items: chosen.items } });
                    }
                  }}
                  defaultValue="0"
                  className="chaldea-input flex-1 py-1 text-[11px]"
                >
                  {CARD_PRIORITY_PRESETS.map((p, idx) => (
                    <option key={p.label} value={idx}>
                      {p.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* BBC-Style Detailed Card / Crit / Command Code / Mixed NP-Card Strategy Editor */}
          <div className="panel-subtle mt-3 rounded-xl p-2.5">
            <button
              type="button"
              onClick={() => setShowAdvCardEditor((v) => !v)}
              className="flex w-full items-center justify-between text-xs font-semibold text-amber-300"
            >
              <span>
                进阶出卡策略（暴击率 / 指令纹章 / 宝具与指令卡任意混排）
                {activeCardStrategies.length > 0 && (
                  <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px]">
                    已配 {activeCardStrategies.length} 条
                  </span>
                )}
              </span>
              {showAdvCardEditor ? (
                <ChevronUp className="h-4 w-4" />
              ) : (
                <ChevronDown className="h-4 w-4" />
              )}
            </button>

            {showAdvCardEditor && (
              <div className="mt-2.5 space-y-2.5 border-t border-[var(--border-hairline)] pt-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex gap-1 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setAdvCardScope('turn')}
                      className={`rounded px-2 py-0.5 ${
                        advCardScope === 'turn'
                          ? 'bg-sky-500/25 text-sky-200 ring-1 ring-sky-400/50'
                          : 'bg-slate-800/60 text-slate-400'
                      }`}
                    >
                      当前 W{safeWaveIdx + 1}-T{safeTurnIdx + 1} 出卡
                    </button>
                    <button
                      type="button"
                      onClick={() => setAdvCardScope('extra')}
                      className={`rounded px-2 py-0.5 ${
                        advCardScope === 'extra'
                          ? 'bg-amber-500/25 text-amber-200 ring-1 ring-amber-400/50'
                          : 'bg-slate-800/60 text-slate-400'
                      }`}
                    >
                      W{safeWaveIdx + 1} 补刀回合出卡
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      updateActiveCardStrategies([
                        ...activeCardStrategies,
                        createEmptyCardStrategy(activeCardStrategies.length + 1),
                      ])
                    }
                    className="inline-flex items-center gap-1 rounded-md border border-sky-400/40 bg-sky-500/15 px-2.5 py-1 text-[11px] font-semibold text-sky-200 hover:bg-sky-500/25"
                  >
                    <Plus className="h-3 w-3" />
                    添加策略档位
                  </button>
                </div>

                {activeCardStrategies.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-[var(--border-hairline)] p-3 text-center text-[11px] text-[var(--text-muted)]">
                    未配置进阶出卡策略（默认按普攻优先级出卡）。点击「添加策略档位」可按第 1/2/3 张卡精细设定暴击星%、指令纹章、及宝具与指令卡混排顺序。
                  </div>
                ) : (
                  <div className="space-y-2">
                    {activeCardStrategies.map((strat, sIdx) => (
                      <CardStrategyRow
                        key={sIdx}
                        strategy={strat}
                        index={sIdx}
                        frontline={frontline}
                        commandCodes={commandCodes}
                        onUpdate={(nextStrat) =>
                          updateActiveCardStrategies(
                            activeCardStrategies.map((st, i) => (i === sIdx ? nextStrat : st))
                          )
                        }
                        onDelete={() =>
                          updateActiveCardStrategies(
                            activeCardStrategies.filter((_, i) => i !== sIdx)
                          )
                        }
                      />
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* RIGHT PANE (5 cols): Dedicated Live Action Sequence Timeline */}
        <div className="panel-card flex flex-col justify-between rounded-xl p-4 lg:col-span-5">
          <div>
            <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-2.5">
              <div>
                <h3 className="text-sm font-semibold text-amber-300">
                  操作序列 · WAVE {safeWaveIdx + 1} / Turn {safeTurnIdx + 1}
                </h3>
                <p className="text-[11px] text-[var(--text-muted)]">
                  共 {currentTurn.actions.length} 步操作
                  {(currentTurn.card_strategies?.length ?? 0) > 0 &&
                    ` · 含 ${currentTurn.card_strategies?.length} 条暴击/纹章出卡策略`}
                </p>
              </div>
              {currentTurn.actions.length > 0 && (
                <button
                  type="button"
                  onClick={() => updateCurrentTurnActions(() => [])}
                  className="text-[11px] text-[var(--text-muted)] hover:text-rose-300"
                >
                  清空本回合
                </button>
              )}
            </div>

            {/* Active Turn Vertical Step List */}
            <div className="mt-3 max-h-80 space-y-1.5 overflow-y-auto pr-1">
              {currentTurn.actions.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[var(--border-hairline)] py-8 text-center text-xs text-[var(--text-muted)]">
                  在左侧点选从者技能、御主技能、换人或宝具后，
                  <br />
                  操作步骤会实时显示在这里
                </div>
              ) : (
                currentTurn.actions.map((act, idx) => {
                  const chip = formatActionChip(act, frontline, activeMasterEquip);
                  return (
                    <div
                      key={idx}
                      className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs ${chip.cls}`}
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-black/25 font-mono text-[10px]">
                          {idx + 1}
                        </span>
                        <span className="truncate">{chip.text}</span>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        {idx > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              updateCurrentTurnActions((arr) => {
                                [arr[idx - 1], arr[idx]] = [arr[idx], arr[idx - 1]];
                                return arr;
                              })
                            }
                            className="rounded p-0.5 opacity-70 hover:bg-black/25 hover:opacity-100"
                            title="上移"
                          >
                            <ArrowUp className="h-3 w-3" />
                          </button>
                        )}
                        {idx < currentTurn.actions.length - 1 && (
                          <button
                            type="button"
                            onClick={() =>
                              updateCurrentTurnActions((arr) => {
                                [arr[idx + 1], arr[idx]] = [arr[idx], arr[idx + 1]];
                                return arr;
                              })
                            }
                            className="rounded p-0.5 opacity-70 hover:bg-black/25 hover:opacity-100"
                            title="下移"
                          >
                            <ArrowDown className="h-3 w-3" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            updateCurrentTurnActions((arr) => arr.filter((_, i) => i !== idx))
                          }
                          className="rounded p-0.5 opacity-70 hover:bg-rose-500/30 hover:opacity-100"
                          title="删除"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* All Waves Compact Summary */}
          <div className="mt-4 space-y-1.5 border-t border-[var(--border-hairline)] pt-3">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              全波次剧本总览（点击切换编辑）
            </div>
            {plan.waves.map((w, wi) => {
              const waveParty = simulatePartyAt(preset.team_slots, plan, wi, 0).slice(0, 3);
              const allActs = w.turns.flatMap((t) => t.actions);
              return (
                <button
                  key={wi}
                  type="button"
                  onClick={() => {
                    setActiveWave(wi);
                    setActiveTurn(0);
                  }}
                  className={`w-full rounded-lg border px-2.5 py-1.5 text-left transition ${
                    wi === safeWaveIdx
                      ? 'border-amber-400/55 bg-amber-500/10'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50 hover:border-sky-400/40'
                  }`}
                >
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="font-bold text-amber-300">WAVE {wi + 1}</span>
                    <span className="text-[var(--text-muted)]">{allActs.length} 步</span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {allActs.length === 0 ? (
                      <span className="text-[10px] text-[var(--text-muted)]">自动普攻</span>
                    ) : (
                      allActs.map((act, ai) => {
                        const fmt = formatActionChip(act, waveParty, activeMasterEquip);
                        return (
                          <span
                            key={ai}
                            className={`rounded border px-1.5 py-0.5 text-[10px] ${fmt.cls}`}
                          >
                            {fmt.text}
                          </span>
                        );
                      })
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Section 3: Compact Sleek Farming / Apple / Teapot / Bond Guard Bar (NO Saint Quartz) */}
      <div className="panel-card rounded-xl px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2.5">
          {/* Runs & Apples */}
          <div className="flex flex-wrap items-center gap-2">
            <Flame className="h-3.5 w-3.5 text-amber-400" />
            <span className="text-[var(--text-secondary)]">刷本</span>
            <input
              type="number"
              min={0}
              max={999}
              value={preset.max_runs}
              onChange={(e) =>
                onChange({ ...preset, max_runs: Math.max(0, Number(e.target.value) || 0) })
              }
              title="目标刷本次数（0=无限）"
              className="chaldea-input w-14 py-0.5 text-center text-xs"
            />
            <span className="text-[var(--text-secondary)]">局 · 苹果上限</span>
            <input
              type="number"
              min={0}
              max={999}
              value={preset.refill.max_apples}
              onChange={(e) =>
                onChange({
                  ...preset,
                  refill: {
                    ...preset.refill,
                    allow_saint_quartz: false,
                    max_apples: Math.max(0, Number(e.target.value) || 0),
                  },
                })
              }
              className="chaldea-input w-14 py-0.5 text-center text-xs"
            />
            <div className="flex gap-1">
              {APPLES.map((a) => {
                const active = preset.refill.allowed_apples.includes(a.value);
                return (
                  <button
                    key={a.value}
                    type="button"
                    onClick={() => toggleApple(a.value)}
                    className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                      active
                        ? a.color
                        : 'border-[var(--border-hairline)] text-[var(--text-muted)]'
                    }`}
                  >
                    {a.label}
                  </button>
                );
              })}
            </div>
          </div>

          <span className="hidden h-4 w-px bg-[var(--border-hairline)] xl:inline-block" />

          {/* Teapot & Storm Pod */}
          <div className="flex flex-wrap items-center gap-2">
            <Coffee className="h-3.5 w-3.5 text-violet-400" />
            <span className="text-[var(--text-secondary)]">茶壶</span>
            <div className="flex rounded-md border border-[var(--border-hairline)] p-0.5">
              {TOGGLE_MODES.map((m) => (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => onChange({ ...preset, teapot_mode: m.value })}
                  className={`rounded px-1.5 py-0.5 text-[10px] ${
                    preset.teapot_mode === m.value
                      ? 'bg-sky-500/25 font-semibold text-sky-200'
                      : 'text-[var(--text-muted)]'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <input
              type="number"
              min={0}
              max={999}
              value={preset.max_teapots}
              onChange={(e) =>
                onChange({ ...preset, max_teapots: Math.max(0, Number(e.target.value) || 0) })
              }
              title="茶壶上限（0=不限）"
              className="chaldea-input w-12 py-0.5 text-center text-xs"
            />

            <span className="ml-1 text-[var(--text-secondary)]">风暴罐</span>
            <div className="flex rounded-md border border-[var(--border-hairline)] p-0.5">
              {TOGGLE_MODES.map((m) => (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => onChange({ ...preset, storm_pod_mode: m.value })}
                  className={`rounded px-1.5 py-0.5 text-[10px] ${
                    preset.storm_pod_mode === m.value
                      ? 'bg-violet-500/25 font-semibold text-violet-200'
                      : 'text-[var(--text-muted)]'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <input
              type="number"
              min={0}
              max={999}
              value={preset.max_storm_pods}
              onChange={(e) =>
                onChange({ ...preset, max_storm_pods: Math.max(0, Number(e.target.value) || 0) })
              }
              title="风暴罐上限（0=不限）"
              className="chaldea-input w-12 py-0.5 text-center text-xs"
            />
          </div>

          <span className="hidden h-4 w-px bg-[var(--border-hairline)] xl:inline-block" />

          {/* Bond Guard & Safety Flags */}
          <div className="flex flex-wrap items-center gap-3">
            <Heart className="h-3.5 w-3.5 text-rose-400" />
            <label className="inline-flex cursor-pointer items-center gap-1">
              <input
                type="checkbox"
                checked={preset.stop_on_max_bond}
                onChange={(e) => onChange({ ...preset, stop_on_max_bond: e.target.checked })}
              />
              满绊停
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1">
              <input
                type="checkbox"
                checked={preset.stop_on_bond_9}
                onChange={(e) => onChange({ ...preset, stop_on_bond_9: e.target.checked })}
              />
              满9绊停
            </label>
            <div className="flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>忽略位</span>
              {[1, 2, 3, 4, 5].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => toggleIgnoreBondSlot(s)}
                  className={`h-5 w-5 rounded text-[10px] font-bold ${
                    preset.ignore_bond_slots.includes(s)
                      ? 'bg-rose-500/25 text-rose-200 ring-1 ring-rose-400/50'
                      : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
            <label className="inline-flex cursor-pointer items-center gap-1 text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={preset.anomaly_guard_enabled}
                onChange={(e) => onChange({ ...preset, anomaly_guard_enabled: e.target.checked })}
              />
              <Shield className="h-3 w-3 text-emerald-400" />
              异常保护
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1 text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={preset.auto_disable_skill_confirm}
                onChange={(e) =>
                  onChange({ ...preset, auto_disable_skill_confirm: e.target.checked })
                }
              />
              自动关技能确认
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1 text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={preset.close_repeat_on_stop && preset.auto_enter_last_quest}
                onChange={(e) =>
                  onChange({
                    ...preset,
                    close_repeat_on_stop: e.target.checked,
                    auto_enter_last_quest: e.target.checked,
                  })
                }
              />
              续刷上次关卡
            </label>
          </div>
        </div>
      </div>

      {/* Real Centered Modal: Skill / Command Spell Target Picker */}
      {pendingSkill && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setPendingSkill(null)}
        >
          <div
            className="panel-card w-full max-w-lg rounded-2xl border-amber-400/50 p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
              <div className="flex items-center gap-2">
                {'icon' in pendingSkill && pendingSkill.icon && (
                  <img src={pendingSkill.icon} alt="" className="h-7 w-7 rounded" />
                )}
                <div>
                  <h3 className="text-sm font-bold text-amber-200">选择技能释放目标</h3>
                  <div className="text-xs text-[var(--text-secondary)]">{pendingSkill.label}</div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setPendingSkill(null)}
                className="rounded p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-3">
              {[1, 2, 3].map((pos) => {
                const svt = frontline[pos - 1];
                const meta = svt ? servantMetaMap[svt.sn] ?? servantMetaMap[svt.name] : undefined;
                const url = svt?.avatar_url || meta?.avatar_url || '';
                return (
                  <button
                    key={pos}
                    type="button"
                    onClick={() => confirmPendingTarget(`servant_${pos}`)}
                    className="panel-subtle flex flex-col items-center gap-2 rounded-xl border border-amber-400/35 p-3 transition hover:border-amber-300 hover:bg-amber-500/15"
                  >
                    <AvatarThumb
                      url={url}
                      name={svt?.name || `前排${pos}`}
                      cls={svt?.servant_class || ''}
                      rarity={svt?.rarity || 5}
                      size="lg"
                    />
                    <div className="text-center">
                      <div className="text-[10px] font-bold text-amber-300">前排 {pos}</div>
                      <div className="max-w-28 truncate text-xs font-semibold">
                        {svt?.name || `位 ${pos}`}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>

            {pendingSkill.kind === 'servant_skill' && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-hairline)] pt-3 text-[11px]">
                <span className="text-[var(--text-muted)]">特殊多选技能：</span>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ['choice_2_a', '二选一左'],
                      ['choice_2_b', '二选一右'],
                      ['choice_3_a', '三选一左'],
                      ['choice_3_b', '三选一中'],
                      ['choice_3_c', '三选一右'],
                    ] as const
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => confirmPendingTarget(val)}
                      className="panel-subtle rounded px-2 py-1 hover:border-sky-400/50"
                    >
                      {lbl}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => confirmPendingTarget(null)}
                    className="panel-subtle rounded px-2 py-1 text-slate-400 hover:text-white"
                  >
                    无需目标
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Centered Order Change Modal */}
      {showSwapModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setShowSwapModal(false)}
        >
          <div
            className="panel-card w-full max-w-xl rounded-2xl border-amber-400/50 p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
              <h3 className="flex items-center gap-2 text-sm font-bold text-amber-200">
                <ArrowLeftRight className="h-4 w-4" />
                换人（Order Change）
              </h3>
              <button
                type="button"
                onClick={() => setShowSwapModal(false)}
                className="rounded p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-4">
              <div>
                <div className="mb-2 text-xs font-semibold text-sky-300">选择前排换下</div>
                <div className="space-y-1.5">
                  {[1, 2, 3].map((n) => {
                    const s = frontline[n - 1];
                    const meta = s ? servantMetaMap[s.sn] ?? servantMetaMap[s.name] : undefined;
                    return (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setSwapStarting(n)}
                        className={`flex w-full items-center gap-2 rounded-lg border p-2 text-left text-xs ${
                          swapStarting === n
                            ? 'border-amber-300 bg-amber-500/20 font-bold'
                            : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]'
                        }`}
                      >
                        <AvatarThumb
                          url={s?.avatar_url || meta?.avatar_url}
                          name={s?.name || `前排${n}`}
                          cls={s?.servant_class || ''}
                          rarity={s?.rarity || 5}
                          size="sm"
                        />
                        <span>
                          前排 {n} · {s?.name || '空'}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <div className="mb-2 text-xs font-semibold text-emerald-300">选择后排换上</div>
                <div className="space-y-1.5">
                  {[1, 2, 3].map((n) => {
                    const s = subline[n - 1];
                    const meta = s ? servantMetaMap[s.sn] ?? servantMetaMap[s.name] : undefined;
                    return (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setSwapSub(n)}
                        className={`flex w-full items-center gap-2 rounded-lg border p-2 text-left text-xs ${
                          swapSub === n
                            ? 'border-amber-300 bg-amber-500/20 font-bold'
                            : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]'
                        }`}
                      >
                        <AvatarThumb
                          url={s?.avatar_url || meta?.avatar_url}
                          name={s?.name || `替补${n + 3}`}
                          cls={s?.servant_class || ''}
                          rarity={s?.rarity || 5}
                          size="sm"
                        />
                        <span>
                          替补 {n + 3} · {s?.name || '空'}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowSwapModal(false)}
                className="panel-subtle rounded-lg px-3.5 py-1.5 text-xs"
              >
                取消
              </button>
              <button
                type="button"
                onClick={() => {
                  appendAction({ kind: 'order_change', starting: swapStarting, sub: swapSub });
                  setShowSwapModal(false);
                }}
                className="rounded-lg bg-amber-400 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-300"
              >
                确认换人
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Servant Picker Modal with Real Avatars & Skill Icons */}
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
              <h3 className="text-sm font-semibold">
                选择 {pickerSlot <= 3 ? `先发 ${pickerSlot}` : `替补 ${pickerSlot}`} 号位从者
              </h3>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    updateSlot(pickerSlot, {
                      sn: '',
                      name: '',
                      servant_class: '',
                      np_color: null,
                      avatar_url: '',
                    });
                    setPickerSlot(null);
                  }}
                  className="rounded-md border border-rose-400/35 px-2 py-1 text-xs text-rose-300 hover:bg-rose-500/15"
                >
                  清空槽位
                </button>
                <button
                  type="button"
                  onClick={() => setPickerSlot(null)}
                  className="rounded-md p-1 text-slate-400 hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="relative mt-3">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-[var(--text-muted)]" />
              <input
                autoFocus
                value={pickerQuery}
                onChange={(e) => setPickerQuery(e.target.value)}
                placeholder="输入从者名、外号（如 摩根 / 公主 / 奥伯龙 / 杀狐 / C呆）..."
                className="chaldea-input w-full pl-9 text-xs"
              />
            </div>

            <div className="mt-3 flex-1 overflow-y-auto pr-1">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {pickerResults.map((item) => (
                  <button
                    key={item.sn}
                    type="button"
                    onClick={() => pickServantForSlot(item)}
                    className="panel-subtle flex items-center gap-2.5 rounded-xl p-2.5 text-left transition hover:border-sky-400/60"
                  >
                    <AvatarThumb
                      url={item.avatar_url}
                      name={item.name}
                      cls={item.servant_class}
                      rarity={item.rarity}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-xs font-bold">{item.name}</span>
                        <span className="text-[10px] text-amber-400">★{item.rarity}</span>
                      </div>
                      <div className="text-[10px] text-[var(--text-secondary)]">
                        {item.servant_class} · SN {item.sn}
                      </div>
                      {item.skill_names.length > 0 && (
                        <div className="mt-1 flex items-center gap-1">
                          {item.skill_names.slice(0, 3).map((sk, i) => (
                            <span
                              key={i}
                              className="inline-flex max-w-20 items-center gap-0.5 truncate rounded bg-slate-900/60 px-1 py-0.5 text-[9px] text-sky-300"
                            >
                              {item.skill_icons?.[i] && (
                                <img src={item.skill_icons[i]} alt="" className="h-3 w-3 rounded-sm" />
                              )}
                              <span className="truncate">{sk}</span>
                            </span>
                          ))}
                        </div>
                      )}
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

/** BBC-style 3-slot card / crit / command-code / mixed NP-card strategy row. */
function CardStrategyRow({
  strategy,
  index,
  frontline,
  commandCodes,
  onUpdate,
  onDelete,
}: {
  strategy: CardStrategy;
  index: number;
  frontline: TeamSlotConfig[];
  commandCodes: CommandCodeCatalogItem[];
  onUpdate: (next: CardStrategy) => void;
  onDelete: () => void;
}) {
  const updateSlotRule = (slotKey: 'slot1' | 'slot2' | 'slot3', patch: Partial<CardSlotRule>) => {
    onUpdate({
      ...strategy,
      [slotKey]: { ...strategy[slotKey], ...patch },
    });
  };

  const renderSlot = (slotKey: 'slot1' | 'slot2' | 'slot3', title: string) => {
    const rule = strategy[slotKey];
    const pat = rule.card_patterns[0] || '**';
    const svtPart = pat[0] || '*';
    const colorPart = pat[1] || '*';
    return (
      <div className="rounded-lg border border-[var(--border-hairline)] bg-slate-950/50 p-2 space-y-1.5">
        <div className="flex items-center justify-between text-[10px]">
          <span className="font-bold text-sky-300">{title}</span>
          <select
            value={rule.rule_type}
            onChange={(e) => {
              const rt = e.target.value as 'any' | 'np' | 'card';
              updateSlotRule(slotKey, {
                rule_type: rt,
                np_slots: rt === 'np' ? [1] : [],
                card_patterns: rt === 'card' ? ['**'] : [],
              });
            }}
            className="chaldea-input py-0 text-[10px]"
          >
            <option value="any">任意卡</option>
            <option value="np">宝具卡</option>
            <option value="card">指令卡</option>
          </select>
        </div>

        {rule.rule_type === 'np' && (
          <select
            value={rule.np_slots[0] ?? 1}
            onChange={(e) => updateSlotRule(slotKey, { np_slots: [Number(e.target.value)] })}
            className="chaldea-input w-full py-0.5 text-[10px]"
          >
            {[1, 2, 3].map((p) => (
              <option key={p} value={p}>
                前排{p}宝具 ({frontline[p - 1]?.name?.slice(0, 5) || `位${p}`})
              </option>
            ))}
          </select>
        )}

        {rule.rule_type === 'card' && (
          <>
            <div className="grid grid-cols-2 gap-1">
              <select
                value={svtPart}
                onChange={(e) =>
                  updateSlotRule(slotKey, { card_patterns: [`${e.target.value}${colorPart}`] })
                }
                className="chaldea-input py-0.5 text-[10px]"
              >
                <option value="*">任意从者</option>
                {[1, 2, 3].map((p) => (
                  <option key={p} value={String(p)}>
                    {p}号({frontline[p - 1]?.name?.slice(0, 4) || `位${p}`})
                  </option>
                ))}
              </select>
              <select
                value={colorPart}
                onChange={(e) =>
                  updateSlotRule(slotKey, { card_patterns: [`${svtPart}${e.target.value}`] })
                }
                className="chaldea-input py-0.5 text-[10px]"
              >
                <option value="*">任意色</option>
                <option value="B">红卡 B</option>
                <option value="A">蓝卡 A</option>
                <option value="Q">绿卡 Q</option>
              </select>
            </div>

            {/* Crit Star % */}
            <div className="flex items-center gap-1 text-[10px]">
              <span className="text-[var(--text-muted)]">暴击</span>
              <select
                value={rule.crit_op}
                onChange={(e) =>
                  updateSlotRule(slotKey, { crit_op: e.target.value as 'ge' | 'le' })
                }
                className="chaldea-input py-0 text-[10px]"
              >
                <option value="ge">≥</option>
                <option value="le">≤</option>
              </select>
              <input
                type="number"
                min={0}
                max={100}
                step={10}
                value={rule.crit_threshold}
                onChange={(e) =>
                  updateSlotRule(slotKey, {
                    crit_threshold: Math.max(0, Math.min(100, Number(e.target.value) || 0)),
                  })
                }
                className="chaldea-input w-12 py-0 text-center text-[10px]"
              />
              <span>%</span>
            </div>

            {/* Command Code selector */}
            <select
              value={rule.command_codes[0] || ''}
              onChange={(e) =>
                updateSlotRule(slotKey, {
                  command_codes: e.target.value ? [e.target.value] : [],
                })
              }
              className="chaldea-input w-full py-0.5 text-[10px]"
            >
              <option value="">不限指令纹章</option>
              {commandCodes.map((cc) => (
                <option key={cc.id} value={cc.name}>
                  ★{cc.rarity} {cc.name}
                </option>
              ))}
            </select>
          </>
        )}
      </div>
    );
  };

  return (
    <div className="rounded-xl border border-amber-400/30 bg-slate-900/60 p-2.5">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-2">
          <span className="rounded bg-amber-500/20 px-1.5 py-0.5 font-bold text-amber-200">
            档位 {index + 1}
          </span>
          <label className="inline-flex cursor-pointer items-center gap-1 text-[10px] text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={strategy.color_first}
              onChange={(e) => onUpdate({ ...strategy, color_first: e.target.checked })}
            />
            同档色卡优先
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1 text-[10px] text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={strategy.breakpoints[0]}
              onChange={(e) =>
                onUpdate({ ...strategy, breakpoints: [e.target.checked, strategy.breakpoints[1]] })
              }
            />
            1-2断点
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1 text-[10px] text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={strategy.breakpoints[1]}
              onChange={(e) =>
                onUpdate({ ...strategy, breakpoints: [strategy.breakpoints[0], e.target.checked] })
              }
            />
            2-3断点
          </label>
        </div>
        <button
          type="button"
          onClick={onDelete}
          className="text-slate-400 hover:text-rose-300"
          title="删除策略"
        >
          <Trash2 className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {renderSlot('slot1', '第 1 张卡')}
        {renderSlot('slot2', '第 2 张卡')}
        {renderSlot('slot3', '第 3 张卡')}
      </div>
    </div>
  );
}
