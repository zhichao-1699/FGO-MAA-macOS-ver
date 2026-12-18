import {
  AlertTriangle,
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  Coffee,
  Crosshair,
  Crown,
  Flame,
  Heart,
  Lock,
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
  Unlock,
  Users,
  Wand2,
  X,
  Zap,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import {
  createDefaultBattlePlan,
  type AppleKind,
  type BattleAction,
  type BattleMode,
  type BattlePlan,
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

const COMMON_CES = [
  '黑之圣杯',
  '万华镜',
  '迦勒底午餐时光',
  '迦勒底下午茶时光',
  '英灵肖像',
  '名侦探福尔摩斯',
  '活动加成礼装',
];

const APPLES: { value: AppleKind; label: string; color: string }[] = [
  { value: 'cobalt', label: '青铜树苗', color: 'border-cyan-400/40 text-cyan-300 bg-cyan-500/10' },
  { value: 'bronze', label: '铜苹果', color: 'border-orange-400/40 text-orange-300 bg-orange-500/10' },
  { value: 'silver', label: '银苹果', color: 'border-slate-300/40 text-slate-200 bg-slate-400/10' },
  { value: 'gold', label: '金苹果', color: 'border-amber-400/40 text-amber-300 bg-amber-500/10' },
];

const TOGGLE_MODES: { value: ToggleMode; label: string }[] = [
  { value: 'ignore', label: '忽略' },
  { value: 'on', label: '开启' },
  { value: 'off', label: '关闭' },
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

/** Replay order-change actions prior to (waveIdx, turnIdx) to know who is currently on the frontline. */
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
        text: `${sName(act.servant)} 技能${act.skill}${t}`,
        cls: 'border-sky-400/35 bg-sky-500/15 text-sky-200',
      };
    }
    case 'master_skill': {
      const skName =
        act.skill && masterEquip?.skill_names[act.skill - 1]
          ? `(${masterEquip.skill_names[act.skill - 1]})`
          : '';
      return {
        text: `御主技能${act.skill}${skName}${act.target ? ` ${tgtLabel(act.target)}` : ''}`,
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
        text: `切换目标 → 敌${act.enemy}`,
        cls: 'border-emerald-400/35 bg-emerald-500/15 text-emerald-200',
      };
    case 'command_spell':
      return {
        text: `令咒 ${act.effect === 'heal' ? '全体满血' : act.effect === 'revive' ? '复活' : 'NP+100%'}${act.target ? ` ${tgtLabel(act.target)}` : ''}`,
        cls: 'border-fuchsia-400/40 bg-fuchsia-500/15 text-fuchsia-200',
      };
    case 'attack': {
      const nps = (act.nps ?? []).map((n) => `${sName(n)}宝具`).join(' + ');
      const pre = act.cards_before_np ? `先出${act.cards_before_np}卡再` : '';
      return {
        text: nps ? `${pre}释放 ${nps}` : '普通攻击选卡',
        cls: 'border-rose-400/45 bg-rose-500/20 text-rose-200 font-semibold',
      };
    }
    default:
      return { text: '空操作', cls: 'border-slate-500/30 bg-slate-500/15 text-slate-300' };
  }
}

export function FormationExecTab({
  preset,
  run,
  events,
  masterEquips,
  onChange,
  onStart,
  onStop,
  onJumpTab,
  onNotify,
}: Props) {
  const [activeWave, setActiveWave] = useState(0);
  const [activeTurn, setActiveTurn] = useState(0);
  const [pickerSlot, setPickerSlot] = useState<number | null>(null);
  const [pickerQuery, setPickerQuery] = useState('');
  const [pickerResults, setPickerResults] = useState<ServantCatalogItem[]>([]);
  const [servantMetaMap, setServantMetaMap] = useState<Record<string, ServantCatalogItem>>({});

  // Target prompt for single-ally / choice skills
  const [pendingSkill, setPendingSkill] = useState<
    | { kind: 'servant_skill'; servant: number; skill: number; label: string }
    | { kind: 'master_skill'; skill: number; label: string }
    | { kind: 'command_spell'; effect: 'np_charge'; label: string }
    | null
  >(null);
  const [showSwapModal, setShowSwapModal] = useState(false);
  const [swapStarting, setSwapStarting] = useState(1);
  const [swapSub, setSwapSub] = useState(1);
  const [cardsBeforeNp, setCardsBeforeNp] = useState(0);
  const [alwaysPromptTarget, setAlwaysPromptTarget] = useState(false);
  const [sqUnlockConfirm, setSqUnlockConfirm] = useState(false);

  const plan = useMemo(() => ensurePlan(preset), [preset]);
  const safeWaveIdx = Math.min(activeWave, Math.max(0, plan.waves.length - 1));
  const currentWave = plan.waves[safeWaveIdx] ?? { turns: [{ actions: [] }] };
  const safeTurnIdx = Math.min(activeTurn, Math.max(0, currentWave.turns.length - 1));
  const currentTurn = currentWave.turns[safeTurnIdx] ?? { actions: [] };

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

  // Fetch metadata (real Chinese skill names & target kinds) for every servant currently in the 6 slots
  useEffect(() => {
    const missing = preset.team_slots.filter(
      (s) => (s.sn || s.name) && !servantMetaMap[s.sn || s.name]
    );
    if (missing.length === 0) return;
    let cancelled = false;
    Promise.all(
      missing.map((s) => api.searchServants(s.sn || s.name, 5).catch(() => [] as ServantCatalogItem[]))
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

  // Live servant picker search
  useEffect(() => {
    if (pickerSlot === null) return;
    const t = window.setTimeout(() => {
      api
        .searchServants(pickerQuery, 30)
        .then(setPickerResults)
        .catch(() => {});
    }, 120);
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

  const appendAction = (action: BattleAction) => {
    updateCurrentTurnActions((actions) => {
      if (action.kind === 'attack' && actions.length > 0 && actions[actions.length - 1].kind === 'attack') {
        const prev = actions[actions.length - 1];
        const mergedNps = [...(prev.nps ?? []), ...(action.nps ?? [])];
        actions[actions.length - 1] = {
          ...prev,
          nps: mergedNps,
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
      // Ensure at most 1 non-support slot is Grand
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
    onChange({ ...preset, team_slots: next });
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
          ? { ...preset.support, servant_names: [target.name] }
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
      // In single-class Grand Battle, allow only 1 non-support Grand servant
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
          }
        : s
    );
    const nextSupport =
      slotObj?.is_support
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
    if (alwaysPromptTarget || kind === 'single_ally' || kind === 'special') {
      setPendingSkill({
        kind: 'servant_skill',
        servant: pos,
        skill: skillIdx,
        label: `${slot?.name || `前排${pos}`} · ${skillLabel}`,
      });
    } else {
      appendAction({ kind: 'servant_skill', servant: pos, skill: skillIdx, targets: [] });
    }
  };

  const handleMasterSkillClick = (skillIdx: number) => {
    const kind = activeMasterEquip?.skill_target_kinds[skillIdx - 1];
    const skillLabel = activeMasterEquip?.skill_names[skillIdx - 1] || `御主技能 ${skillIdx}`;
    if (kind === 'order_change' || skillLabel.includes('换人')) {
      setShowSwapModal(true);
      return;
    }
    if (alwaysPromptTarget || kind === 'single_ally' || kind === 'special') {
      setPendingSkill({
        kind: 'master_skill',
        skill: skillIdx,
        label: `${activeMasterEquip?.name || '御主'} · ${skillLabel}`,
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

  const toggleApple = (kind: AppleKind) => {
    const cur = preset.refill.allowed_apples;
    const next = cur.includes(kind) ? cur.filter((x) => x !== kind) : [...cur, kind];
    onChange({ ...preset, refill: { ...preset.refill, allowed_apples: next } });
  };

  const toggleIgnoreBondSlot = (slot: number) => {
    const cur = preset.ignore_bond_slots;
    const next = cur.includes(slot)
      ? cur.filter((x) => x !== slot)
      : [...cur, slot].sort((a, b) => a - b);
    onChange({ ...preset, ignore_bond_slots: next });
  };

  return (
    <div className="space-y-5">
      {/* Top Bar: Battle Mode + Run Control Strip */}
      <div className="panel-card rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          {/* Battle Mode Switcher */}
          <div className="flex flex-wrap items-center gap-2">
            {BATTLE_MODES.map((m) => {
              const active = preset.battle_mode === m.value;
              return (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => handleBattleModeChange(m.value)}
                  title={m.desc}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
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
                className="chaldea-input py-1.5 text-xs"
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

          {/* Primary Run Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${badge.cls}`}>
              {badge.label}
              {isBusy && ` · ${run.completed_runs}/${run.max_runs || '∞'}局 · ${run.turns_played}T`}
            </span>
            <button
              type="button"
              disabled={isBusy}
              onClick={onStart}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 shadow-md shadow-sky-500/20 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              启动任务
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('soft')}
              className="inline-flex items-center gap-1 rounded-lg border border-amber-400/40 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-35"
            >
              <StopCircle className="h-3.5 w-3.5" />
              本局完停
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('hard')}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-400/40 bg-rose-500/15 px-3 py-2 text-xs font-medium text-rose-300 hover:bg-rose-500/25 disabled:opacity-35"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              急停
            </button>
          </div>
        </div>

        {/* Mode explanation & live single-line ticker */}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-hairline)] pt-2.5 text-[11px] text-[var(--text-secondary)]">
          <span>
            {BATTLE_MODES.find((m) => m.value === preset.battle_mode)?.desc}
            {preset.battle_mode === 'grand_pillar' && ' · 可为任意多名从者开启「戴冠」配置 3 槽礼装'}
          </span>
          <button
            type="button"
            onClick={() => onJumpTab('debug')}
            className="inline-flex items-center gap-1.5 font-mono text-[11px] text-sky-400 hover:underline"
          >
            {run.last_anomaly ? (
              <span className="inline-flex items-center gap-1 text-rose-300">
                <ShieldAlert className="h-3.5 w-3.5" />
                异常停机：{String(run.last_anomaly.anomaly_kind ?? 'anomaly')}（点击查看留证）
              </span>
            ) : latestEvent ? (
              <span className="max-w-md truncate">
                最新日志：[{latestEvent.kind}] {latestEvent.message}
              </span>
            ) : (
              <span>查看调试与运行记录 →</span>
            )}
          </button>
        </div>
      </div>

      {/* Section 1: In-Game 6-Slot Party Board + Master Mystic Code */}
      <div className="panel-card rounded-xl p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-semibold">出击编队（先发 1–3 ｜ 替补 4–6）</h2>
            <span className="text-[11px] text-[var(--text-muted)]">
              点击从者卡位可从国服目录检索更换，同步驱动下方技能名称
            </span>
          </div>

          {/* Master Mystic Code Selector */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-violet-300">御主礼装</span>
            <select
              value={preset.master_equip_name}
              onChange={(e) => onChange({ ...preset, master_equip_name: e.target.value })}
              className="chaldea-input max-w-60 py-1 text-xs"
            >
              {masterEquips.length === 0 ? (
                <option value={preset.master_equip_name}>{preset.master_equip_name}</option>
              ) : (
                masterEquips.map((m) => (
                  <option key={m.name} value={m.name}>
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
              从剧本工坊导入
            </button>
          </div>
        </div>

        {/* 6-Slot Party Cards */}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {preset.team_slots.map((slot) => {
            const isFront = slot.slot <= 3;
            const showThreeCes = preset.battle_mode !== 'normal' && slot.is_grand;
            const borderClass = slot.is_grand && preset.battle_mode !== 'normal'
              ? 'border-cyan-400/70 bg-cyan-950/20 shadow-md shadow-cyan-500/10'
              : slot.is_support
                ? 'border-emerald-400/60 bg-emerald-950/15'
                : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]';

            return (
              <div
                key={slot.slot}
                className={`flex flex-col justify-between rounded-xl border p-3 transition ${borderClass}`}
              >
                {/* Slot Header */}
                <div>
                  <div className="flex items-center justify-between gap-1">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-bold tracking-wide ${
                        isFront
                          ? 'bg-sky-500/20 text-sky-300'
                          : 'bg-slate-600/30 text-slate-300'
                      }`}
                    >
                      {isFront ? `先发 ${slot.slot}` : `替补 ${slot.slot}`}
                    </span>
                    <div className="flex items-center gap-1">
                      {preset.battle_mode !== 'normal' && (
                        <button
                          type="button"
                          onClick={() => toggleGrandSlot(slot.slot)}
                          title={slot.is_grand ? '取消冠位标记' : '设为冠位从者（展开3槽礼装）'}
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold transition ${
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
                        title="设为助战位置"
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold transition ${
                          slot.is_support
                            ? 'bg-emerald-500/25 text-emerald-200 ring-1 ring-emerald-400/60'
                            : 'bg-slate-700/40 text-slate-400 hover:text-emerald-300'
                        }`}
                      >
                        {slot.is_support ? '+助战' : '助战'}
                      </button>
                    </div>
                  </div>

                  {/* Servant Picker Trigger */}
                  <button
                    type="button"
                    onClick={() => {
                      setPickerSlot(slot.slot);
                      setPickerQuery(slot.name || '');
                    }}
                    className="mt-2.5 flex min-h-16 w-full flex-col justify-between rounded-lg border border-[var(--border-hairline)] bg-slate-950/35 p-2 text-left transition hover:border-sky-400/60"
                  >
                    {slot.name ? (
                      <>
                        <div className="flex items-center justify-between gap-1">
                          <span className="truncate text-xs font-bold text-[var(--text-primary)]">
                            {slot.name}
                          </span>
                          {slot.np_color && (
                            <span
                              className={`shrink-0 rounded border px-1 text-[9px] uppercase ${npBadgeStyle(slot.np_color)}`}
                            >
                              {slot.np_color[0]}
                            </span>
                          )}
                        </div>
                        <div className="mt-1 flex items-center justify-between text-[10px] text-[var(--text-secondary)]">
                          <span className="truncate">{slot.servant_class || '未指定职阶'}</span>
                          <span className="text-amber-400">{'★'.repeat(Math.min(5, slot.rarity))}</span>
                        </div>
                      </>
                    ) : (
                      <div className="flex h-full items-center justify-center gap-1 py-3 text-[11px] text-[var(--text-muted)]">
                        <Plus className="h-3.5 w-3.5" />
                        选择从者
                      </div>
                    )}
                  </button>
                </div>

                {/* Craft Essence Slot(s) */}
                <div className="mt-2.5 space-y-1.5">
                  <div>
                    <div className="mb-0.5 text-[10px] text-[var(--text-muted)]">
                      {showThreeCes ? '通常礼装' : '概念礼装'}
                    </div>
                    <input
                      list="common-ce-list"
                      value={slot.ce_name}
                      onChange={(e) => updateSlot(slot.slot, { ce_name: e.target.value })}
                      placeholder={slot.is_support ? '助战礼装（如 下午茶）' : '黑杯 / 午餐...'}
                      className="chaldea-input w-full px-2 py-1 text-[11px]"
                    />
                  </div>
                  {showThreeCes && (
                    <>
                      <div>
                        <div className="mb-0.5 text-[10px] text-cyan-300/80">羁绊礼装（冠位专属）</div>
                        <input
                          value={slot.bond_ce_name}
                          onChange={(e) => updateSlot(slot.slot, { bond_ce_name: e.target.value })}
                          placeholder="NP50% / 羁绊效果"
                          className="chaldea-input w-full border-cyan-400/30 px-2 py-1 text-[11px]"
                        />
                      </div>
                      <div>
                        <div className="mb-0.5 text-[10px] text-amber-300/80">奖励礼装（羁绊加成）</div>
                        <input
                          list="common-ce-list"
                          value={slot.reward_ce_name}
                          onChange={(e) => updateSlot(slot.slot, { reward_ce_name: e.target.value })}
                          placeholder="午餐 / 特性+20%..."
                          className="chaldea-input w-full border-amber-400/30 px-2 py-1 text-[11px]"
                        />
                      </div>
                    </>
                  )}
                  {slot.is_support && (
                    <button
                      type="button"
                      onClick={() => onJumpTab('support')}
                      className="mt-1 flex w-full items-center justify-between rounded-md border border-emerald-400/30 bg-emerald-500/10 px-2 py-1 text-[10px] text-emerald-300 hover:bg-emerald-500/20"
                    >
                      <span className="truncate">
                        筛选：{preset.support.servant_names[0] || '默认'} · Lv{preset.support.min_servant_level || '任意'}
                      </span>
                      <span className="shrink-0 font-semibold">详细 →</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        <datalist id="common-ce-list">
          {COMMON_CES.map((ce) => (
            <option key={ce} value={ce} />
          ))}
        </datalist>
      </div>

      {/* Section 2: Interactive Visual Battle Script Builder */}
      <div className="panel-card rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] pb-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Sparkles className="h-4 w-4 text-amber-400" />
              可视化战斗剧本编排（像游戏本体一样点选技能、换人、目标与宝具）
            </h2>
            <p className="mt-0.5 text-[11px] text-[var(--text-secondary)]">
              实时同步至执行剧本，无需手写 YAML 或切换工具；若前序波次含换人，本回合前排会自动联动替换
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={alwaysPromptTarget}
                onChange={(e) => setAlwaysPromptTarget(e.target.checked)}
              />
              所有技能均弹目标选择
            </label>
            <button
              type="button"
              onClick={() => {
                updatePlan(createDefaultBattlePlan());
                setActiveWave(0);
                setActiveTurn(0);
                onNotify('已恢复默认 3T 演示剧本');
              }}
              className="panel-subtle rounded-md px-2.5 py-1 text-[11px] hover:border-sky-400/50"
            >
              重置默认 3T
            </button>
          </div>
        </div>

        {/* Wave / Turn Tabs */}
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
                className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                  safeWaveIdx === wIdx
                    ? 'border-amber-400/60 bg-amber-500/20 text-amber-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                WAVE {wIdx + 1}
                <span className="ml-1.5 text-[10px] opacity-75">
                  ({w.turns.reduce((acc, t) => acc + t.actions.length, 0)}步)
                </span>
              </button>
            ))}
            <button
              type="button"
              onClick={() => {
                updatePlan({
                  ...plan,
                  waves: [...plan.waves, { turns: [{ actions: [] }] }],
                });
                setActiveWave(plan.waves.length);
                setActiveTurn(0);
              }}
              className="panel-subtle inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs text-sky-300 hover:border-sky-400/50"
            >
              <Plus className="h-3 w-3" />
              波次
            </button>
            {plan.waves.length > 1 && (
              <button
                type="button"
                onClick={() => {
                  const nextWaves = plan.waves.filter((_, idx) => idx !== safeWaveIdx);
                  updatePlan({ ...plan, waves: nextWaves });
                  setActiveWave(Math.max(0, safeWaveIdx - 1));
                  setActiveTurn(0);
                }}
                title="删除当前波次"
                className="panel-subtle rounded-lg p-1.5 text-[var(--text-muted)] hover:text-rose-300"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          {/* Turn selector within current wave */}
          <div className="flex items-center gap-1.5">
            {currentWave.turns.map((_, tIdx) => (
              <button
                key={tIdx}
                type="button"
                onClick={() => setActiveTurn(tIdx)}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  safeTurnIdx === tIdx
                    ? 'border-sky-400/60 bg-sky-500/20 font-semibold text-sky-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                }`}
              >
                第 {tIdx + 1} 回合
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
              className="panel-subtle rounded-md px-2 py-1 text-xs text-sky-300 hover:border-sky-400/50"
            >
              +补刀回合
            </button>
          </div>
        </div>

        {/* Interactive In-Game Frontline Deck (3 Servants) */}
        <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-3">
          {frontline.map((slot, idx) => {
            const pos = idx + 1;
            const meta = servantMetaMap[slot.sn] ?? servantMetaMap[slot.name];
            return (
              <div
                key={`front-${pos}`}
                className="panel-subtle rounded-xl border p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="mr-1.5 rounded bg-sky-500/20 px-1.5 py-0.5 text-[10px] font-bold text-sky-300">
                      前排 {pos}
                    </span>
                    <span className="truncate text-xs font-bold">
                      {slot.name || `未指定从者 ${pos}`}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      appendAction({ kind: 'attack', nps: [pos], cards_before_np: cardsBeforeNp })
                    }
                    className={`shrink-0 rounded-lg border px-2.5 py-1 text-xs font-bold transition ${npButtonStyle(slot.np_color)}`}
                  >
                    释放宝具 {pos}
                  </button>
                </div>

                {/* 3 Skill Buttons */}
                <div className="mt-2.5 grid grid-cols-3 gap-1.5">
                  {[1, 2, 3].map((sIdx) => {
                    const skName = meta?.skill_names[sIdx - 1] || `技能 ${sIdx}`;
                    const skKind = meta?.skill_target_kinds[sIdx - 1];
                    const needsTgt = skKind === 'single_ally' || skKind === 'special';
                    return (
                      <button
                        key={sIdx}
                        type="button"
                        onClick={() => handleServantSkillClick(pos, sIdx)}
                        className="flex flex-col items-start rounded-lg border border-sky-400/25 bg-slate-950/45 px-2 py-1.5 text-left transition hover:border-sky-400/60 hover:bg-sky-500/15"
                      >
                        <div className="flex w-full items-center justify-between text-[10px] text-sky-400">
                          <span className="font-bold">S{sIdx}</span>
                          {needsTgt && (
                            <span className="rounded bg-amber-500/20 px-1 text-[9px] text-amber-300">
                              选人
                            </span>
                          )}
                        </div>
                        <span className="mt-0.5 w-full truncate text-[11px] font-medium text-[var(--text-primary)]">
                          {skName}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>

        {/* Inline Target Selector Prompt when clicking a Single-Ally / Special Skill */}
        {pendingSkill && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/50 bg-amber-500/10 p-3">
            <div className="text-xs font-semibold text-amber-200">
              为「{pendingSkill.label}」选择释放目标：
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {[1, 2, 3].map((pos) => (
                <button
                  key={pos}
                  type="button"
                  onClick={() => confirmPendingTarget(`servant_${pos}`)}
                  className="rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1 text-xs font-semibold text-amber-100 hover:bg-amber-500/35"
                >
                  前排 {pos} · {frontline[pos - 1]?.name || `位${pos}`}
                </button>
              ))}
              {pendingSkill.kind === 'servant_skill' && (
                <>
                  <button
                    type="button"
                    onClick={() => confirmPendingTarget('choice_2_a')}
                    className="panel-subtle rounded-lg px-2 py-1 text-[11px]"
                  >
                    二选一左
                  </button>
                  <button
                    type="button"
                    onClick={() => confirmPendingTarget('choice_2_b')}
                    className="panel-subtle rounded-lg px-2 py-1 text-[11px]"
                  >
                    二选一右
                  </button>
                  <button
                    type="button"
                    onClick={() => confirmPendingTarget(null)}
                    className="panel-subtle rounded-lg px-2 py-1 text-[11px]"
                  >
                    无需目标
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={() => setPendingSkill(null)}
                className="rounded-lg p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* Master Skills, Order Change, Target Enemy, Card Strategy & Command Spells Bar */}
        <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-12">
          {/* Master Skills + Swap */}
          <div className="panel-subtle rounded-xl p-3 lg:col-span-5">
            <div className="mb-2 flex items-center justify-between text-[11px] font-semibold text-violet-300">
              <span>御主技能 · {activeMasterEquip?.name || preset.master_equip_name}</span>
              <button
                type="button"
                onClick={() => setShowSwapModal((v) => !v)}
                className="inline-flex items-center gap-1 rounded border border-amber-400/40 bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-200 hover:bg-amber-500/25"
              >
                <ArrowLeftRight className="h-3 w-3" />
                换人
              </button>
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              {[1, 2, 3].map((mIdx) => {
                const name = activeMasterEquip?.skill_names[mIdx - 1] || `御主技${mIdx}`;
                return (
                  <button
                    key={mIdx}
                    type="button"
                    onClick={() => handleMasterSkillClick(mIdx)}
                    className="truncate rounded-lg border border-violet-400/30 bg-violet-500/10 px-2 py-1.5 text-[11px] text-violet-200 hover:bg-violet-500/20"
                  >
                    M{mIdx} · {name}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Target Enemy + Command Spell */}
          <div className="panel-subtle rounded-xl p-3 lg:col-span-4">
            <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300">
              <Crosshair className="h-3.5 w-3.5" />
              切换敌方目标 / 令咒
            </div>
            <div className="flex flex-wrap gap-1.5">
              {[1, 2, 3].map((enemy) => (
                <button
                  key={enemy}
                  type="button"
                  onClick={() => appendAction({ kind: 'target_enemy', enemy })}
                  className="rounded-lg border border-emerald-400/35 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] text-emerald-200 hover:bg-emerald-500/20"
                >
                  敌{enemy}({enemy === 1 ? '左' : enemy === 2 ? '中' : '右'})
                </button>
              ))}
              <button
                type="button"
                onClick={() =>
                  setPendingSkill({
                    kind: 'command_spell',
                    effect: 'np_charge',
                    label: '令咒 · NP +100%',
                  })
                }
                className="inline-flex items-center gap-1 rounded-lg border border-fuchsia-400/35 bg-fuchsia-500/10 px-2 py-1.5 text-[11px] text-fuchsia-200 hover:bg-fuchsia-500/20"
              >
                <Zap className="h-3 w-3" />
                令咒充能
              </button>
            </div>
          </div>

          {/* Attack & Card Priority */}
          <div className="panel-subtle rounded-xl p-3 lg:col-span-3">
            <div className="mb-2 flex items-center justify-between text-[11px] font-semibold text-rose-300">
              <span>出卡与垫刀</span>
              <div className="flex items-center gap-1 text-[10px]">
                <span>垫刀</span>
                {[0, 1, 2].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setCardsBeforeNp(n)}
                    className={`rounded px-1.5 py-0.5 ${
                      cardsBeforeNp === n
                        ? 'bg-rose-500/30 text-rose-100'
                        : 'bg-slate-700/40 text-slate-400'
                    }`}
                  >
                    {n}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => appendAction({ kind: 'attack', nps: [], cards_before_np: 0 })}
                className="rounded-lg border border-rose-400/35 bg-rose-500/15 px-2.5 py-1.5 text-[11px] text-rose-200 hover:bg-rose-500/25"
              >
                纯普攻出卡
              </button>
              <select
                onChange={(e) => {
                  const chosen = CARD_PRIORITY_PRESETS[Number(e.target.value)];
                  if (chosen) {
                    updatePlan({ ...plan, default_card_priority: { items: chosen.items } });
                    onNotify(`出卡优先级已切换为：${chosen.label}`);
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

        {/* Inline Order Change Panel */}
        {showSwapModal && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-400/50 bg-amber-500/10 p-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-semibold text-amber-200">换人设置：前排</span>
              {[1, 2, 3].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setSwapStarting(n)}
                  className={`rounded-md border px-2.5 py-1 ${
                    swapStarting === n
                      ? 'border-amber-300 bg-amber-500/30 font-bold text-amber-100'
                      : 'border-[var(--border-hairline)] bg-slate-900/40 text-slate-300'
                  }`}
                >
                  {n} · {frontline[n - 1]?.name || `前排${n}`}
                </button>
              ))}
              <ArrowLeftRight className="h-4 w-4 text-amber-300" />
              <span className="font-semibold text-amber-200">后排</span>
              {[1, 2, 3].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setSwapSub(n)}
                  className={`rounded-md border px-2.5 py-1 ${
                    swapSub === n
                      ? 'border-amber-300 bg-amber-500/30 font-bold text-amber-100'
                      : 'border-[var(--border-hairline)] bg-slate-900/40 text-slate-300'
                  }`}
                >
                  {n + 3} · {subline[n - 1]?.name || `后排${n}`}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  appendAction({ kind: 'order_change', starting: swapStarting, sub: swapSub });
                  setShowSwapModal(false);
                }}
                className="rounded-lg bg-amber-400 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-300"
              >
                确认换人
              </button>
              <button
                type="button"
                onClick={() => setShowSwapModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* Active Turn Action Sequence Chips */}
        <div className="mt-4 rounded-xl border border-[var(--border-hairline)] bg-slate-950/45 p-3">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-semibold text-amber-300">
              WAVE {safeWaveIdx + 1} · 第 {safeTurnIdx + 1} 回合操作序列（共 {currentTurn.actions.length} 步）
            </span>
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
          {currentTurn.actions.length === 0 ? (
            <div className="py-3 text-center text-xs text-[var(--text-muted)]">
              点击上方前排技能、御主技能、换人或宝具按钮逐步添加动作（留空则按出卡优先级自动普攻）
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              {currentTurn.actions.map((act, idx) => {
                const chip = formatActionChip(act, frontline, activeMasterEquip);
                return (
                  <div
                    key={idx}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs ${chip.cls}`}
                  >
                    <span className="mr-0.5 font-mono text-[10px] opacity-65">{idx + 1}.</span>
                    <span>{chip.text}</span>
                    {idx > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          updateCurrentTurnActions((arr) => {
                            [arr[idx - 1], arr[idx]] = [arr[idx], arr[idx - 1]];
                            return arr;
                          })
                        }
                        className="ml-0.5 opacity-60 hover:opacity-100"
                        title="前移"
                      >
                        <ArrowLeft className="h-3 w-3" />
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
                        className="opacity-60 hover:opacity-100"
                        title="后移"
                      >
                        <ArrowRight className="h-3 w-3" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        updateCurrentTurnActions((arr) => arr.filter((_, i) => i !== idx))
                      }
                      className="ml-0.5 opacity-60 hover:text-rose-200 hover:opacity-100"
                      title="删除"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Full Script Compact Overview Strip */}
        <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-3">
          {plan.waves.map((w, wi) => {
            const waveParty = simulatePartyAt(preset.team_slots, plan, wi, 0).slice(0, 3);
            return (
              <button
                key={wi}
                type="button"
                onClick={() => {
                  setActiveWave(wi);
                  setActiveTurn(0);
                }}
                className={`rounded-lg border p-2.5 text-left transition ${
                  wi === safeWaveIdx
                    ? 'border-amber-400/50 bg-amber-500/10'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/60 hover:border-sky-400/40'
                }`}
              >
                <div className="text-[10px] font-bold tracking-wider text-amber-400 uppercase">
                  WAVE {wi + 1} 总览
                </div>
                <div className="mt-1 flex flex-wrap gap-1">
                  {w.turns.flatMap((t) => t.actions).length === 0 ? (
                    <span className="text-[10px] text-[var(--text-muted)]">仅自动普攻</span>
                  ) : (
                    w.turns
                      .flatMap((t) => t.actions)
                      .map((act, ai) => {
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

      {/* Section 3: Unified Farming, AP Refill, Teapot/StormPod & Bond Guard Panel */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Card 1: Run Count & AP Refill */}
        <div className="panel-card rounded-xl p-4">
          <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-300">
            <Flame className="h-4 w-4 text-amber-400" />
            刷本次数与苹果补充
          </h3>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">
                目标刷本次数（0=无限）
              </label>
              <input
                type="number"
                min={0}
                max={999}
                value={preset.max_runs}
                onChange={(e) =>
                  onChange({ ...preset, max_runs: Math.max(0, Number(e.target.value) || 0) })
                }
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
            <div>
              <label className="text-[11px] text-[var(--text-secondary)]">
                苹果消耗上限（0=不吃）
              </label>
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
                      max_apples: Math.max(0, Number(e.target.value) || 0),
                    },
                  })
                }
                className="chaldea-input mt-1 w-full text-xs"
              />
            </div>
          </div>

          <div className="mt-3 flex flex-wrap gap-1.5">
            {APPLES.map((a) => {
              const active = preset.refill.allowed_apples.includes(a.value);
              return (
                <button
                  key={a.value}
                  type="button"
                  onClick={() => toggleApple(a.value)}
                  className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                    active
                      ? a.color
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                  }`}
                >
                  {a.label}
                </button>
              );
            })}
          </div>

          <label className="mt-2.5 flex cursor-pointer items-center gap-2 text-[11px] text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={preset.refill.allow_fallback}
              onChange={(e) =>
                onChange({
                  ...preset,
                  refill: { ...preset.refill, allow_fallback: e.target.checked },
                })
              }
            />
            所选苹果用尽时回退至列表内下一种苹果
          </label>

          {/* Saint Quartz Hard Lock */}
          <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-950/20 p-2.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="inline-flex items-center gap-1 font-semibold text-rose-300">
                {preset.refill.allow_saint_quartz ? (
                  <Unlock className="h-3.5 w-3.5" />
                ) : (
                  <Lock className="h-3.5 w-3.5" />
                )}
                圣晶石碎石保护锁
              </span>
              {!preset.refill.allow_saint_quartz ? (
                <button
                  type="button"
                  onClick={() => setSqUnlockConfirm((v) => !v)}
                  className="text-[10px] text-rose-300 underline"
                >
                  {sqUnlockConfirm ? '取消' : '解锁'}
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() =>
                    onChange({
                      ...preset,
                      refill: {
                        ...preset.refill,
                        allow_saint_quartz: false,
                        allowed_apples: preset.refill.allowed_apples.filter(
                          (x) => x !== 'saint_quartz'
                        ),
                      },
                    })
                  }
                  className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-200"
                >
                  重新锁定
                </button>
              )}
            </div>
            {sqUnlockConfirm && !preset.refill.allow_saint_quartz && (
              <div className="mt-2 flex items-center justify-between gap-2 text-[10px] text-rose-200">
                <span className="inline-flex items-center gap-1">
                  <AlertTriangle className="h-3 w-3" />
                  确认允许消耗圣晶石？
                </span>
                <button
                  type="button"
                  onClick={() => {
                    onChange({
                      ...preset,
                      refill: {
                        ...preset.refill,
                        allow_saint_quartz: true,
                        allowed_apples: preset.refill.allowed_apples.includes('saint_quartz')
                          ? preset.refill.allowed_apples
                          : [...preset.refill.allowed_apples, 'saint_quartz'],
                      },
                    });
                    setSqUnlockConfirm(false);
                  }}
                  className="rounded bg-rose-500 px-2 py-0.5 font-semibold text-slate-950"
                >
                  确认解锁
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Card 2: Teapot & Storm Pod */}
        <div className="panel-card rounded-xl p-4">
          <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-violet-300">
            <Coffee className="h-4 w-4 text-violet-400" />
            茶壶与风暴罐管理
          </h3>
          <div className="mt-3 space-y-3">
            <div className="panel-subtle rounded-lg p-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium">星光茶壶</span>
                <div className="flex gap-1">
                  {TOGGLE_MODES.map((m) => (
                    <button
                      key={m.value}
                      type="button"
                      onClick={() => onChange({ ...preset, teapot_mode: m.value })}
                      className={`rounded px-2 py-0.5 text-[11px] ${
                        preset.teapot_mode === m.value
                          ? 'bg-sky-500/25 font-semibold text-sky-200 ring-1 ring-sky-400/50'
                          : 'text-[var(--text-muted)]'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                <span>最大消耗数（0=不限）</span>
                <input
                  type="number"
                  min={0}
                  max={999}
                  value={preset.max_teapots}
                  onChange={(e) =>
                    onChange({ ...preset, max_teapots: Math.max(0, Number(e.target.value) || 0) })
                  }
                  className="chaldea-input w-20 py-0.5 text-center text-xs"
                />
              </div>
            </div>

            <div className="panel-subtle rounded-lg p-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium">白纸化风暴罐</span>
                <div className="flex gap-1">
                  {TOGGLE_MODES.map((m) => (
                    <button
                      key={m.value}
                      type="button"
                      onClick={() => onChange({ ...preset, storm_pod_mode: m.value })}
                      className={`rounded px-2 py-0.5 text-[11px] ${
                        preset.storm_pod_mode === m.value
                          ? 'bg-violet-500/25 font-semibold text-violet-200 ring-1 ring-violet-400/50'
                          : 'text-[var(--text-muted)]'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                <span>最大消耗数（0=不限）</span>
                <input
                  type="number"
                  min={0}
                  max={999}
                  value={preset.max_storm_pods}
                  onChange={(e) =>
                    onChange({
                      ...preset,
                      max_storm_pods: Math.max(0, Number(e.target.value) || 0),
                    })
                  }
                  className="chaldea-input w-20 py-0.5 text-center text-xs"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Card 3: Bond Guard & Runtime Safety */}
        <div className="panel-card rounded-xl p-4">
          <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-rose-300">
            <Heart className="h-4 w-4 text-rose-400" />
            羁绊守卫与异常保护
          </h3>
          <div className="mt-3 space-y-2 text-xs">
            <label className="flex cursor-pointer items-center justify-between">
              <span>满羁绊（MAX）自动停机</span>
              <input
                type="checkbox"
                checked={preset.stop_on_max_bond}
                onChange={(e) => onChange({ ...preset, stop_on_max_bond: e.target.checked })}
              />
            </label>
            <label className="flex cursor-pointer items-center justify-between">
              <span>满 9 绊自动停机（防溢绊）</span>
              <input
                type="checkbox"
                checked={preset.stop_on_bond_9}
                onChange={(e) => onChange({ ...preset, stop_on_bond_9: e.target.checked })}
              />
            </label>
            {preset.stop_on_bond_9 && (
              <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                <span>NEXT 经验防误报阈值</span>
                <input
                  type="number"
                  step={10000}
                  min={0}
                  value={preset.bond_9_min_next_exp}
                  onChange={(e) =>
                    onChange({
                      ...preset,
                      bond_9_min_next_exp: Math.max(0, Number(e.target.value) || 0),
                    })
                  }
                  className="chaldea-input w-28 py-0.5 text-right text-xs"
                />
              </div>
            )}

            <div className="flex items-center justify-between pt-1 text-[11px]">
              <span className="text-[var(--text-secondary)]">忽略羁绊检查槽位</span>
              <div className="flex gap-1">
                {[1, 2, 3, 4, 5].map((s) => {
                  const active = preset.ignore_bond_slots.includes(s);
                  return (
                    <button
                      key={s}
                      type="button"
                      onClick={() => toggleIgnoreBondSlot(s)}
                      className={`h-6 w-6 rounded text-[11px] font-bold ${
                        active
                          ? 'bg-rose-500/25 text-rose-200 ring-1 ring-rose-400/50'
                          : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                      }`}
                    >
                      {s}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="mt-2 space-y-1.5 border-t border-[var(--border-hairline)] pt-2 text-[11px] text-[var(--text-secondary)]">
              <label className="flex cursor-pointer items-center justify-between">
                <span className="inline-flex items-center gap-1">
                  <Shield className="h-3.5 w-3.5 text-emerald-400" />
                  全局异常保护（跨日/断线/闪退自动停机）
                </span>
                <input
                  type="checkbox"
                  checked={preset.anomaly_guard_enabled}
                  onChange={(e) => onChange({ ...preset, anomaly_guard_enabled: e.target.checked })}
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between">
                <span>自动关闭战斗技能使用确认</span>
                <input
                  type="checkbox"
                  checked={preset.auto_disable_skill_confirm}
                  onChange={(e) =>
                    onChange({ ...preset, auto_disable_skill_confirm: e.target.checked })
                  }
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between">
                <span>停机关闭连续出击 / 续刷首行上次关卡</span>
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
              </label>
            </div>
          </div>
        </div>
      </div>

      {/* Servant Picker Modal */}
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
                placeholder="输入从者名、外号（如 公主 / 摩根 / 奥伯龙 / 杀狐 / C呆）..."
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
                    className="panel-subtle flex flex-col rounded-xl p-3 text-left transition hover:border-sky-400/60"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-xs font-bold">{item.name}</span>
                      <div className="flex items-center gap-1">
                        {item.np_color && (
                          <span
                            className={`rounded border px-1 text-[9px] uppercase ${npBadgeStyle(item.np_color)}`}
                          >
                            {item.np_color}
                          </span>
                        )}
                        <span className="text-[10px] text-amber-400">★{item.rarity}</span>
                      </div>
                    </div>
                    <div className="mt-0.5 text-[10px] text-[var(--text-secondary)]">
                      {item.servant_class} · SN {item.sn}
                    </div>
                    {item.skill_names.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {item.skill_names.slice(0, 3).map((sk, i) => (
                          <span
                            key={i}
                            className="rounded bg-slate-900/60 px-1.5 py-0.5 text-[10px] text-sky-300"
                          >
                            S{i + 1}:{sk}
                          </span>
                        ))}
                      </div>
                    )}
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
