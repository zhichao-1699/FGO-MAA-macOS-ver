import {
  AlertTriangle,
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  Bookmark,
  Check,
  ChevronDown,
  ChevronUp,
  Coffee,
  CopyPlus,
  Crosshair,
  Crown,
  Flame,
  GripVertical,
  Heart,
  Info,
  Lock,
  Maximize2,
  Play,
  Plus,
  RotateCcw,
  Save,
  Shield,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Square,
  StopCircle,
  Swords,
  Trash2,
  Wand2,
  X,
  Zap,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import bronzeAppleImg from '../assets/apples/bronze_apple.png';
import cobaltAppleImg from '../assets/apples/cobalt_apple.png';
import goldAppleImg from '../assets/apples/gold_apple.png';
import silverAppleImg from '../assets/apples/silver_apple.png';
import {
  GRAND_CLASS_GROUPS,
  NORMAL_CE_GROUPS,
  REWARD_CE_GROUPS,
  createBlankBattlePlan,
  createBlankSupportPolicy,
  createBlankTeamSlots,
  createDefaultBattlePlan,
  createEmptyCardStrategy,
  grandClassShortLabel,
  isServantClassAllowed,
  type AppleKind,
  type BattleAction,
  type BattleMode,
  type BattlePlan,
  type CardSlotRule,
  type CardStrategy,
  type CeTemplateItem,
  type CommandCodeCatalogItem,
  type GrandBondCeEffect,
  type MasterEquipCatalogItem,
  type PresetConfig,
  type RunSettings,
  type RunStateSnapshot,
  type ServantCatalogItem,
  type SupportClass,
  type TeamSlotConfig,
  type ToggleMode,
  type WebEventMessage,
} from '../types';
import { ServantPickerModal } from './ServantPickerModal';
import { SupportPanel, computeAutoFormSelection } from './SupportPanel';
import { loadPersisted, savePersisted } from '../utils/persist';

const FORMATION_UI_KEY = 'fgo_maa_ui_v1_formation';

interface Props {
  presets: PresetConfig[];
  preset: PresetConfig;
  runSettings: RunSettings;
  run: RunStateSnapshot;
  events: WebEventMessage[];
  masterEquips: MasterEquipCatalogItem[];
  commandCodes: CommandCodeCatalogItem[];
  onSelectPreset: (picked: PresetConfig) => void;
  onNewPreset: () => void;
  onSavePreset: () => void;
  onSaveAsNewPreset: () => void;
  onDeletePreset: () => void;
  onChange: (next: PresetConfig) => void;
  onRunSettingsChange: (next: RunSettings) => void;
  onStart: () => void;
  onStop: (mode: 'soft' | 'hard') => void;
  onOpenRunControl: () => void;
  onJumpTab: (tab: 'plan' | 'debug') => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

const BATTLE_MODES: { value: BattleMode; label: string; desc: string }[] = [
  { value: 'normal', label: '普通战斗', desc: '6 位编队（5 自出 + 1 助战），单槽礼装' },
  { value: 'grand_single', label: '冠位战', desc: '限定单职阶与单一冠位从者（冠位 3 槽礼装）' },
  { value: 'grand_pillar', label: '冠位柱子战', desc: '主线冠位战：不限职阶、可上多名冠位从者' },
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
  'Extra I': 'extra',
  'Extra II': 'extra',
};

function syncSupportCeFields(
  slot: TeamSlotConfig | undefined,
  battleMode: BattleMode,
  currentSupport: PresetConfig['support'],
  changedField?: 'ce_name' | 'reward_ce_name' | 'all'
): Pick<PresetConfig['support'], 'craft_essences' | 'grand_normal_ces' | 'grand_reward_ces'> {
  const clean = (val?: string) => {
    const t = (val ?? '').trim();
    return t && !t.includes('活动') ? t : '';
  };
  const slotPrimary = clean(slot?.ce_name);
  const slotReward = clean(slot?.reward_ce_name);

  let normalList = (currentSupport.grand_normal_ces ?? []).map(clean).filter(Boolean);
  let rewardList = (currentSupport.grand_reward_ces ?? []).map(clean).filter(Boolean);

  if (changedField === 'ce_name' || changedField === 'all') {
    const tail = normalList.slice(1).filter((x) => x !== slotPrimary);
    normalList = slotPrimary ? [slotPrimary, ...tail] : tail;
  } else if (normalList.length === 0 && slotPrimary) {
    normalList = [slotPrimary];
  }

  if (battleMode !== 'normal') {
    if (changedField === 'reward_ce_name' || changedField === 'all') {
      const tail = rewardList.slice(1).filter((x) => x !== slotReward);
      rewardList = slotReward ? [slotReward, ...tail] : tail;
    } else if (rewardList.length === 0 && slotReward) {
      rewardList = [slotReward];
    }
    const merged = Array.from(new Set([...normalList, ...rewardList]));
    return {
      grand_normal_ces: normalList,
      grand_reward_ces: rewardList,
      craft_essences: merged,
    };
  }

  return {
    grand_normal_ces: normalList,
    grand_reward_ces: [],
    craft_essences: normalList,
  };
}

const APPLES: {
  value: Exclude<AppleKind, 'saint_quartz'>;
  label: string;
  icon: string;
  color: string;
}[] = [
  {
    value: 'gold',
    label: '金果',
    icon: goldAppleImg,
    color: 'border-amber-400/80 text-amber-200 bg-amber-500/20 ring-1 ring-amber-400/40',
  },
  {
    value: 'silver',
    label: '银果',
    icon: silverAppleImg,
    color: 'border-slate-300/80 text-slate-100 bg-slate-400/20 ring-1 ring-slate-300/40',
  },
  {
    value: 'cobalt',
    label: '青果',
    icon: cobaltAppleImg,
    color: 'border-cyan-400/80 text-cyan-200 bg-cyan-500/20 ring-1 ring-cyan-400/40',
  },
  {
    value: 'bronze',
    label: '铜果',
    icon: bronzeAppleImg,
    color: 'border-orange-400/80 text-orange-200 bg-orange-500/20 ring-1 ring-orange-400/40',
  },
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
      label: '红卡优先 (克制红→蓝→绿)',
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
      label: '蓝卡优先 (克制蓝→红→绿)',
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
      label: '绿卡优先 (克制绿→蓝→红)',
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
  idle: { label: '待机', cls: 'bg-slate-500/20 text-slate-300 border-slate-500/30' },
  running: {
    label: '运行中',
    cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-400/40 animate-pulse',
  },
  stopping_soft: {
    label: '完停中',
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

function formatSlotRuleShort(rule: CardSlotRule, frontline: TeamSlotConfig[]): string {
  if (rule.rule_type === 'any') return '任意卡';
  if (rule.rule_type === 'np') {
    const p = rule.np_slots[0] ?? 1;
    const nm = frontline[p - 1]?.name?.slice(0, 4) || `位${p}`;
    return `${p}号(${nm})宝具`;
  }
  const pat = rule.card_patterns[0] || '**';
  const svtP = pat[0] === '*' ? '任意' : `${pat[0]}号`;
  const colP =
    pat[1] === 'B' ? '红' : pat[1] === 'A' ? '蓝' : pat[1] === 'Q' ? '绿' : '色';
  const critStr =
    rule.crit_threshold > 0
      ? ` 暴${rule.crit_op === 'ge' ? '≥' : '≤'}${rule.crit_threshold}%`
      : '';
  const ccStr = rule.command_codes[0] ? ` [${rule.command_codes[0].slice(0, 5)}]` : '';
  return `${svtP}${colP}卡${critStr}${ccStr}`;
}

function formatStrategySummary(strat: CardStrategy, frontline: TeamSlotConfig[]): string {
  return [strat.slot1, strat.slot2, strat.slot3]
    .map((r) => formatSlotRuleShort(r, frontline))
    .join(' → ');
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
      return {
        text: nps ? `释放 ${nps}` : '出卡 / 普攻',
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
  presets,
  preset,
  runSettings,
  run,
  events,
  masterEquips,
  commandCodes,
  onSelectPreset,
  onNewPreset,
  onSavePreset,
  onSaveAsNewPreset,
  onDeletePreset,
  onChange,
  onRunSettingsChange,
  onStart,
  onStop,
  onOpenRunControl,
  onJumpTab,
  onNotify,
}: Props) {
  const savedUi = useMemo(
    () =>
      loadPersisted<{
        activeWave?: number;
        activeTurn?: number;
        enemyLayout?: 3 | 6;
        supportExpanded?: boolean;
        alwaysPromptTarget?: boolean;
      }>(FORMATION_UI_KEY, {}),
    []
  );
  const [activeWave, setActiveWave] = useState(savedUi.activeWave ?? 0);
  const [activeTurn, setActiveTurn] = useState(savedUi.activeTurn ?? 0);
  const [enemyLayout, setEnemyLayout] = useState<3 | 6>(savedUi.enemyLayout === 6 ? 6 : 3);
  const [dragFromSlot, setDragFromSlot] = useState<number | null>(null);
  const [dragOverSlot, setDragOverSlot] = useState<number | null>(null);

  const [pickerSlot, setPickerSlot] = useState<number | null>(null);
  const [servantMetaMap, setServantMetaMap] = useState<Record<string, ServantCatalogItem>>({});
  const [supportExpanded, setSupportExpanded] = useState(savedUi.supportExpanded ?? false);
  const [ceTemplates, setCeTemplates] = useState<CeTemplateItem[]>([]);
  const [grandNormalSlotCount, setGrandNormalSlotCount] = useState(4);
  const [grandRewardSlotCount, setGrandRewardSlotCount] = useState(4);

  useEffect(() => {
    api
      .listCeTemplates()
      .then(setCeTemplates)
      .catch(() => {});
  }, []);

  const grandNormalList = useMemo(() => {
    const raw = (preset.support.grand_normal_ces ?? []).filter(Boolean);
    if (raw.length > 0) return raw;
    const sup = preset.team_slots.find((s) => s.is_support);
    const primary = (sup?.ce_name ?? '').trim();
    return primary && !primary.includes('活动') ? [primary] : [];
  }, [preset.support.grand_normal_ces, preset.team_slots]);

  const grandRewardList = useMemo(() => {
    const raw = (preset.support.grand_reward_ces ?? []).filter(Boolean);
    if (raw.length > 0) return raw;
    const sup = preset.team_slots.find((s) => s.is_support);
    const reward = (sup?.reward_ce_name ?? '').trim();
    return reward && !reward.includes('活动') ? [reward] : [];
  }, [preset.support.grand_reward_ces, preset.team_slots]);

  useEffect(() => {
    if (grandNormalList.length > grandNormalSlotCount) {
      setGrandNormalSlotCount(grandNormalList.length);
    }
  }, [grandNormalList.length, grandNormalSlotCount]);

  useEffect(() => {
    if (grandRewardList.length > grandRewardSlotCount) {
      setGrandRewardSlotCount(grandRewardList.length);
    }
  }, [grandRewardList.length, grandRewardSlotCount]);

  const setGrandSupportCandidateAt = (kind: 'normal' | 'reward', idx: number, value: string) => {
    const base = kind === 'normal' ? [...grandNormalList] : [...grandRewardList];
    const totalCount = Math.max(
      kind === 'normal' ? grandNormalSlotCount : grandRewardSlotCount,
      idx + 1
    );
    const arr = Array.from({ length: totalCount }, (_, i) => base[i] ?? '');
    arr[idx] = value;
    const compacted = Array.from(new Set(arr.map((x) => x.trim()).filter(Boolean)));
    const nextNormal = kind === 'normal' ? compacted : grandNormalList;
    const nextReward = kind === 'reward' ? compacted : grandRewardList;
    const merged = Array.from(new Set([...nextNormal, ...nextReward]));
    const nextSlots = preset.team_slots.map((s) =>
      s.is_support
        ? {
            ...s,
            ce_name: nextNormal[0] ?? '',
            ce_candidates: nextNormal,
            reward_ce_name: nextReward[0] ?? '',
            reward_ce_candidates: nextReward,
          }
        : s
    );
    onChange({
      ...preset,
      team_slots: nextSlots,
      support: {
        ...preset.support,
        mode: 'preferred',
        grand_normal_ces: nextNormal,
        grand_reward_ces: nextReward,
        craft_essences: merged,
      },
    });
  };

  const supportCeGroups = useMemo(() => {
    const customOpts = ceTemplates
      .filter((t) => t.source === 'custom')
      .map((t) => ({ value: t.name, label: `[自建] ${t.name}` }));
    const bondOpts = ceTemplates
      .filter((t) => t.category === 'bond')
      .map((t) => ({ value: t.name, label: t.name }));
    const combatOpts = ceTemplates
      .filter((t) => t.category === 'combat' || t.category === 'qp')
      .map((t) => ({ value: t.name, label: t.name }));
    const groups: { group: string; options: { value: string; label: string }[] }[] = [];
    if (customOpts.length > 0) groups.push({ group: '自建 / 图鉴模板', options: customOpts });
    if (bondOpts.length > 0) groups.push({ group: '羁绊加成礼装', options: bondOpts });
    if (combatOpts.length > 0) groups.push({ group: '战斗 / QP 礼装', options: combatOpts });
    return groups.length > 0 ? groups : NORMAL_CE_GROUPS;
  }, [ceTemplates]);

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
  const [alwaysPromptTarget, setAlwaysPromptTarget] = useState(
    savedUi.alwaysPromptTarget ?? false
  );

  useEffect(() => {
    savePersisted(FORMATION_UI_KEY, {
      activeWave,
      activeTurn,
      enemyLayout,
      supportExpanded,
      alwaysPromptTarget,
    });
  }, [activeWave, activeTurn, enemyLayout, supportExpanded, alwaysPromptTarget]);

  // Intuitive Card Strategy Draft Builder (Item #4)
  const [showAdvCardEditor, setShowAdvCardEditor] = useState(false);
  const [advCardScope, setAdvCardScope] = useState<'turn' | 'extra'>('turn');
  const [draftStrategy, setDraftStrategy] = useState<CardStrategy>(() => createEmptyCardStrategy(1));
  const [editingStratIdx, setEditingStratIdx] = useState<number | null>(null);
  const [showBreakpointAdvanced, setShowBreakpointAdvanced] = useState(false);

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

  // Hydrate Atlas CN metadata for slotted servants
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

  const isBusy =
    run.state === 'running' || run.state === 'stopping_soft' || run.state === 'stopping_hard';
  const badge = STATE_BADGE[run.state] ?? STATE_BADGE.idle;
  const latestEvent = events[events.length - 1];
  const isSavedPreset = presets.some((p) => p.id === preset.id);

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

  const updateActiveCardStrategies = (nextStrategies: CardStrategy[], ensureAttackAction = false) => {
    const waves = plan.waves.map((w, wi) => {
      if (wi !== safeWaveIdx) return w;
      if (advCardScope === 'extra') {
        return { ...w, extra_card_strategies: nextStrategies };
      }
      const turns = w.turns.map((t, ti) => {
        if (ti !== safeTurnIdx) return t;
        let nextActions = t.actions;
        if (ensureAttackAction && !t.actions.some((a) => a.kind === 'attack')) {
          nextActions = [...t.actions, { kind: 'attack', nps: [], cards_before_np: 0 }];
        }
        return { ...t, actions: nextActions, card_strategies: nextStrategies };
      });
      return { ...w, turns };
    });
    updatePlan({ ...plan, waves });
  };

  const handleCommitDraftStrategy = () => {
    const nextList =
      editingStratIdx !== null
        ? activeCardStrategies.map((st, i) => (i === editingStratIdx ? draftStrategy : st))
        : [...activeCardStrategies, { ...draftStrategy, name: `档位 ${activeCardStrategies.length + 1}` }];
    updateActiveCardStrategies(nextList, advCardScope === 'turn');
    onNotify(
      editingStratIdx !== null
        ? `已更新出卡策略档位 #${editingStratIdx + 1}`
        : advCardScope === 'turn'
          ? `已将出卡策略加入 W${safeWaveIdx + 1}-T${safeTurnIdx + 1} 操作序列`
          : `已将补刀策略加入 W${safeWaveIdx + 1} 补刀出卡`
    );
    setEditingStratIdx(null);
    setDraftStrategy(createEmptyCardStrategy(nextList.length + 1));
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
          cards_before_np: prev.cards_before_np ?? 0,
        };
        return actions;
      }
      return [...actions, action];
    });
  };

  const handleBattleModeChange = (mode: BattleMode) => {
    const nextSlots = preset.team_slots.map((s) => ({
      ...s,
      // In Grand modes, the Friend Support slot is always a Grand servant by default
      is_grand: mode === 'normal' ? false : s.is_support ? true : s.is_grand,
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
    const supSlot = nextSlots.find((s) => s.is_support);
    const syncedCes = syncSupportCeFields(supSlot, mode, preset.support, 'all');
    onChange({
      ...preset,
      battle_mode: mode,
      grand_class: mode === 'grand_single' ? preset.grand_class : '',
      team_slots: nextSlots,
      support: {
        ...preset.support,
        grand_servant: mode !== 'normal',
        ...syncedCes,
        support_class:
          mode === 'grand_single' && preset.grand_class && SUPPORT_CLASS_MAP[preset.grand_class]
            ? SUPPORT_CLASS_MAP[preset.grand_class]
            : preset.support.support_class,
      },
    });
  };

  const handleClearWorkspace = () => {
    onChange({
      ...preset,
      battle_mode: 'normal',
      grand_class: '',
      master_equip_name: '决战用迦勒底制服',
      team_slots: createBlankTeamSlots(),
      plan_source_type: 'visual',
      plan_source: '',
      plan: createBlankBattlePlan(preset.name || '空白 3T 剧本'),
      support: createBlankSupportPolicy(),
    });
    setActiveWave(0);
    setActiveTurn(0);
    onNotify('已清空右侧编队、助战与操作序列（保留左侧预设名称）');
  };

  const updateSlot = (slotNum: number, patch: Partial<TeamSlotConfig>) => {
    const next = preset.team_slots.map((s) => (s.slot === slotNum ? { ...s, ...patch } : s));
    const edited = next.find((s) => s.slot === slotNum);
    let nextSupport = preset.support;
    if (edited?.is_support) {
      const supportPatch: Partial<PresetConfig['support']> = {};
      if (patch.grand_bond_ce_effect !== undefined) {
        supportPatch.grand_bond_ce_effect = patch.grand_bond_ce_effect;
      }
      if (
        patch.ce_name !== undefined ||
        patch.reward_ce_name !== undefined ||
        patch.is_grand !== undefined
      ) {
        const changedKind =
          patch.ce_name !== undefined && patch.reward_ce_name === undefined
            ? 'ce_name'
            : patch.reward_ce_name !== undefined && patch.ce_name === undefined
              ? 'reward_ce_name'
              : 'all';
        Object.assign(
          supportPatch,
          syncSupportCeFields(edited, preset.battle_mode, preset.support, changedKind)
        );
      }
      if (Object.keys(supportPatch).length > 0) {
        nextSupport = { ...preset.support, ...supportPatch };
      }
    }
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

  const setSupportSlot = async (slotNum: number) => {
    const target = preset.team_slots.find((s) => s.slot === slotNum);
    const next = preset.team_slots.map((s) => ({
      ...s,
      is_support: s.slot === slotNum,
    }));
    let nextSupport = preset.support;
    if (target && (target.sn || target.name)) {
      let meta = servantMetaMap[target.sn] ?? servantMetaMap[target.name];
      if (!meta) {
        try {
          const fetched = target.sn
            ? await api.getServantBySn(target.sn)
            : await api.searchServants(target.name, 5);
          meta = fetched.find((i) => i.sn === target.sn) ?? fetched[0];
          if (meta) {
            const resolvedMeta = meta;
            setServantMetaMap((prev) => ({
              ...prev,
              [resolvedMeta.sn]: resolvedMeta,
              [resolvedMeta.name]: resolvedMeta,
            }));
          }
        } catch {
          // keep fallback
        }
      }
      const syncedCes = syncSupportCeFields(target, preset.battle_mode, preset.support, 'all');
      if (meta) {
        const auto = computeAutoFormSelection(meta);
        nextSupport = {
          ...preset.support,
          mode: 'preferred',
          servant_names: auto.servant_names,
          np_names: auto.np_names,
          ...syncedCes,
          support_class: SUPPORT_CLASS_MAP[meta.servant_class] ?? preset.support.support_class,
          grand_bond_ce_effect: target.grand_bond_ce_effect,
        };
        if (meta.has_distinct_kits) {
          setSupportExpanded(true);
        }
      } else {
        nextSupport = {
          ...preset.support,
          mode: 'preferred',
          servant_names: [target.name],
          np_names: [],
          ...syncedCes,
          grand_bond_ce_effect: target.grand_bond_ce_effect,
        };
      }
    } else {
      const syncedCes = syncSupportCeFields(target, preset.battle_mode, preset.support, 'all');
      nextSupport = {
        ...preset.support,
        servant_names: [],
        np_names: [],
        ...syncedCes,
      };
    }
    onChange({
      ...preset,
      team_slots: next,
      support: nextSupport,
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
    const supSlot = next.find((s) => s.is_support);
    onChange({
      ...preset,
      team_slots: next,
      support: current.is_support
        ? {
            ...preset.support,
            ...syncSupportCeFields(supSlot, preset.battle_mode, preset.support, 'all'),
          }
        : preset.support,
    });
  };

  const pickServantForSlot = async (item: ServantCatalogItem) => {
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

    let nextSupport = preset.support;
    if (slotObj?.is_support) {
      const auto = computeAutoFormSelection(item);
      nextSupport = {
        ...preset.support,
        mode: 'preferred',
        servant_names: auto.servant_names,
        np_names: auto.np_names,
        support_class: SUPPORT_CLASS_MAP[item.servant_class] ?? preset.support.support_class,
      };
      if (item.has_distinct_kits && item.forms.length > 0) {
        setSupportExpanded(true);
        onNotify(`「${item.name}」为异模组从者，已在助战筛选中展开形态选择`);
      }
    }
    onChange({ ...preset, team_slots: nextSlots, support: nextSupport });
    setPickerSlot(null);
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

  const activeApples = runSettings.refill?.enabled
    ? (runSettings.refill.preferred_apples ?? []).filter((x) => x !== 'saint_quartz')
    : [];

  const toggleApple = (kind: Exclude<AppleKind, 'saint_quartz'>) => {
    const next = activeApples.includes(kind)
      ? activeApples.filter((x) => x !== kind)
      : [...activeApples, kind];
    onRunSettingsChange({
      ...runSettings,
      refill: {
        ...runSettings.refill,
        enabled: next.length > 0,
        allow_saint_quartz: false,
        preferred_apples: next,
      },
    });
  };

  const toggleIgnoreBondSlot = (slot: number) => {
    const cur = runSettings.ignore_bond_slots;
    const next = cur.includes(slot)
      ? cur.filter((x) => x !== slot)
      : [...cur, slot].sort((a, b) => a - b);
    onRunSettingsChange({ ...runSettings, ignore_bond_slots: next });
  };

  const modeBadge = (p: PresetConfig) => {
    if (p.battle_mode === 'grand_single') {
      return {
        label: p.grand_class ? `冠位·${grandClassShortLabel(p.grand_class)}` : '冠位战',
        cls: 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/40',
        isGrand: true,
      };
    }
    if (p.battle_mode === 'grand_pillar') {
      return {
        label: '冠位柱',
        cls: 'bg-violet-500/20 text-violet-200 border border-violet-400/40',
        isGrand: true,
      };
    }
    return {
      label: '普通',
      cls: 'bg-slate-700/50 text-slate-300 border border-slate-600/40',
      isGrand: false,
    };
  };

  const mismatchedClassSlots = useMemo(() => {
    if (preset.battle_mode !== 'grand_single' || !preset.grand_class) return [];
    return preset.team_slots.filter(
      (s) => s.name && s.servant_class && !isServantClassAllowed(s.servant_class, preset.grand_class)
    );
  }, [preset.battle_mode, preset.grand_class, preset.team_slots]);

  return (
    <div className="flex w-full min-w-[1140px] flex-row items-start gap-4">
      {/* LEFT MULTI-CARD FLOATING STICKY RAIL (Items #4, #6, #7, #17) */}
      <div className="sticky top-0 left-0 z-20 w-[268px] shrink-0 space-y-3">
        {/* Floating Card 1: Saved Formation Presets */}
        <div
          className={`panel-card rounded-xl bg-[var(--bg-panel-solid)]/95 p-3.5 shadow-lg transition-opacity ${
            isBusy ? 'pointer-events-none opacity-55' : ''
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-sm font-bold text-[var(--text-primary)]">
              <Bookmark className="h-4 w-4 text-sky-400" />
              编队预设
              <span className="rounded bg-slate-800/70 px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-secondary)]">
                {presets.length}
              </span>
            </div>
            {/* Subtle compact Delete Current button (Item #6) */}
            <button
              type="button"
              disabled={!isSavedPreset}
              onClick={onDeletePreset}
              title="删除当前预设"
              className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] text-[var(--text-muted)] transition hover:bg-rose-500/15 hover:text-rose-300 disabled:opacity-30"
            >
              <Trash2 className="h-3 w-3" />
              删除
            </button>
          </div>

          {/* Preset Dropdown + Compact "+" New Blank Draft Button (Item #7) */}
          <div className="mt-2.5 flex items-center gap-1.5">
            <select
              value={isSavedPreset ? preset.id : '__draft__'}
              onChange={(e) => {
                const picked = presets.find((p) => p.id === e.target.value);
                if (picked) onSelectPreset(picked);
              }}
              aria-label="选择已保存编队预设"
              className="chaldea-input min-w-0 flex-1 py-1.5 text-xs font-semibold"
            >
              {!isSavedPreset && (
                <option value="__draft__">[新草稿] {preset.name || '未命名'}</option>
              )}
              {presets.map((p) => {
                const mb = modeBadge(p);
                return (
                  <option key={p.id} value={p.id}>
                    [{mb.label}] {p.name}
                  </option>
                );
              })}
            </select>
            <button
              type="button"
              onClick={onNewPreset}
              title="新建空白草稿"
              aria-label="新建空白草稿"
              className="panel-subtle flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-sky-300 transition hover:border-sky-400/60 hover:bg-sky-500/15"
            >
              <Plus className="h-4 w-4" />
            </button>
          </div>

          {/* Current Preset Name + Overwrite / Save-as-New */}
          <div className="mt-2.5 space-y-2 border-t border-[var(--border-hairline)] pt-2.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">
                编队名称
              </label>
              {(() => {
                const mb = modeBadge(preset);
                return (
                  <span
                    className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-semibold ${mb.cls}`}
                  >
                    {mb.isGrand && <Crown className="h-2.5 w-2.5" />}
                    {mb.label}
                  </span>
                );
              })()}
            </div>
            <input
              value={preset.name}
              onChange={(e) => onChange({ ...preset, name: e.target.value })}
              placeholder="输入预设名称..."
              className="chaldea-input w-full py-1.5 text-xs font-medium"
            />
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                onClick={onSavePreset}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-sky-400/50 bg-sky-500/20 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-500/30"
              >
                <Save className="h-3.5 w-3.5" />
                {isSavedPreset ? '覆盖当前' : '保存新预设'}
              </button>
              <button
                type="button"
                onClick={onSaveAsNewPreset}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-emerald-400/45 bg-emerald-500/15 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/25"
              >
                <CopyPlus className="h-3.5 w-3.5" />
                另存新组
              </button>
            </div>
          </div>
        </div>

        {/* Floating Card 2: Execution + Runs & Apples */}
        <div className="panel-card space-y-3 rounded-xl bg-[var(--bg-panel-solid)]/95 p-3.5 shadow-lg">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-sm font-bold text-amber-300">
              <Flame className="h-4 w-4" />
              刷本统筹
            </span>
            <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}>
              {badge.label}
              {isBusy && ` ${run.completed_runs}/${run.max_runs}`}
            </span>
          </div>

          <div className="grid grid-cols-3 gap-1.5">
            {isBusy ? (
              <button
                type="button"
                onClick={onOpenRunControl}
                className="col-span-3 inline-flex items-center justify-center gap-1.5 rounded-lg border border-emerald-400/55 bg-emerald-500/20 py-2 text-xs font-bold text-emerald-200 hover:bg-emerald-500/30"
              >
                <Maximize2 className="h-3.5 w-3.5" />
                打开战斗控制窗口
              </button>
            ) : (
              <button
                type="button"
                disabled={isBusy}
                onClick={onStart}
                className="col-span-3 inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-500 py-2 text-sm font-bold text-slate-950 shadow-md shadow-sky-500/20 hover:bg-sky-400 disabled:opacity-40"
              >
                <Play className="h-4 w-4 fill-current" />
                启动当前编队
              </button>
            )}
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('soft')}
              className="col-span-2 inline-flex items-center justify-center gap-1 rounded-lg border border-amber-400/40 bg-amber-500/15 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-35"
            >
              <StopCircle className="h-3.5 w-3.5" />
              本局完停
            </button>
            <button
              type="button"
              disabled={!isBusy}
              onClick={() => onStop('hard')}
              className="inline-flex items-center justify-center gap-1 rounded-lg border border-rose-400/40 bg-rose-500/15 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/25 disabled:opacity-35"
            >
              <Square className="h-3 w-3 fill-current" />
              急停
            </button>
          </div>

          <div
            className={`space-y-2.5 border-t border-[var(--border-hairline)] pt-2.5 transition-opacity ${
              isBusy ? 'pointer-events-none opacity-50' : ''
            }`}
          >
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-[13px] font-bold text-[var(--text-primary)]">
                  刷本局数
                </label>
                <input
                  type="number"
                  min={1}
                  max={999}
                  value={runSettings.max_runs}
                  onChange={(e) =>
                    onRunSettingsChange({
                      ...runSettings,
                      max_runs: Math.max(1, Math.min(999, Number(e.target.value) || 1)),
                    })
                  }
                  className="chaldea-input mt-1 w-full px-2 py-1.5 text-center text-sm font-bold"
                />
              </div>
              <div>
                <label className="block text-[13px] font-bold text-[var(--text-primary)]">
                  苹果上限
                </label>
                <input
                  type="number"
                  min={0}
                  max={999}
                  value={runSettings.refill.max_apples}
                  onChange={(e) =>
                    onRunSettingsChange({
                      ...runSettings,
                      refill: {
                        ...runSettings.refill,
                        allow_saint_quartz: false,
                        max_apples: Math.max(0, Math.min(999, Number(e.target.value) || 0)),
                      },
                    })
                  }
                  title="0 表示不限制苹果数"
                  className="chaldea-input mt-1 w-full px-2 py-1.5 text-center text-sm font-bold"
                />
              </div>
            </div>

            <label className="inline-flex cursor-pointer items-center gap-2 text-[13px] font-medium text-[var(--text-primary)]">
              <input
                type="checkbox"
                checked={runSettings.drain_remaining_ap}
                onChange={(e) =>
                  onRunSettingsChange({
                    ...runSettings,
                    drain_remaining_ap: e.target.checked,
                  })
                }
                className="h-4 w-4 accent-amber-400"
              />
              跑完后耗尽剩余体力
            </label>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-[13px] font-bold text-[var(--text-primary)]">
                  自动补充苹果
                </span>
                {activeApples.length > 1 && (
                  <span
                    title="每次补体力都会按编号顺序双向循环检索，中途关卡/任务掉落新苹果会自动回用"
                    className="text-[10px] text-[var(--text-muted)]"
                  >
                    按序循环顺延
                  </span>
                )}
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                {APPLES.map((a) => {
                  const orderIdx = activeApples.indexOf(a.value);
                  const active = orderIdx >= 0;
                  return (
                    <button
                      key={a.value}
                      type="button"
                      onClick={() => toggleApple(a.value)}
                      className={`relative flex flex-col items-center gap-1 rounded-lg border px-1 py-1.5 text-xs font-semibold transition ${
                        active
                          ? a.color
                          : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50 text-[var(--text-muted)] opacity-60 hover:opacity-100'
                      }`}
                    >
                      {active && activeApples.length > 1 && (
                        <span className="absolute top-0.5 right-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-slate-950/80 text-[9px] font-black text-amber-300">
                          {orderIdx + 1}
                        </span>
                      )}
                      <img
                        src={a.icon}
                        alt={a.label}
                        className="h-7 w-7 rounded object-cover"
                      />
                      <span>{a.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>

        {/* Floating Card 3: Teapot & Storm Pod (Item #4 separate card) */}
        <div
          className={`panel-card space-y-2.5 rounded-xl bg-[var(--bg-panel-solid)]/95 p-3.5 shadow-lg transition-opacity ${
            isBusy ? 'pointer-events-none opacity-55' : ''
          }`}
        >
          <div className="flex items-center gap-1.5 text-[13px] font-bold text-sky-300">
            <Coffee className="h-3.5 w-3.5" />
            茶壶与风暴罐
          </div>

          <div className="flex items-center gap-1.5">
            <span className="w-12 shrink-0 text-[13px] font-semibold text-[var(--text-primary)]">
              茶壶
            </span>
            <div className="flex shrink-0 rounded-md border border-[var(--border-hairline)] p-0.5">
              {TOGGLE_MODES.map((m) => (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => onRunSettingsChange({ ...runSettings, teapot_mode: m.value })}
                  className={`rounded px-1.5 py-0.5 text-xs ${
                    runSettings.teapot_mode === m.value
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
              value={runSettings.max_teapots}
              onChange={(e) =>
                onRunSettingsChange({
                  ...runSettings,
                  max_teapots: Math.max(0, Math.min(999, Number(e.target.value) || 0)),
                })
              }
              title="茶壶上限（0 为不限）"
              className="chaldea-input ml-auto w-14 px-1.5 py-1 text-center text-xs font-semibold"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <span className="w-12 shrink-0 text-[13px] font-semibold text-[var(--text-primary)]">
              风暴罐
            </span>
            <div className="flex shrink-0 rounded-md border border-[var(--border-hairline)] p-0.5">
              {TOGGLE_MODES.map((m) => (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => onRunSettingsChange({ ...runSettings, storm_pod_mode: m.value })}
                  className={`rounded px-1.5 py-0.5 text-xs ${
                    runSettings.storm_pod_mode === m.value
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
              value={runSettings.max_storm_pods}
              onChange={(e) =>
                onRunSettingsChange({
                  ...runSettings,
                  max_storm_pods: Math.max(0, Math.min(999, Number(e.target.value) || 0)),
                })
              }
              title="风暴罐上限（0 为不限）"
              className="chaldea-input ml-auto w-14 px-1.5 py-1 text-center text-xs font-semibold"
            />
          </div>
        </div>

        {/* Floating Card 4: Bond Stop, Safety Guards & Click Timing (Item #4 + #17) */}
        <div className="panel-card space-y-2.5 rounded-xl bg-[var(--bg-panel-solid)]/95 p-3.5 shadow-lg">
          <div className="flex items-center gap-1.5 text-[13px] font-bold text-emerald-300">
            <Shield className="h-3.5 w-3.5" />
            羁绊停机与保护
          </div>

          <div className={isBusy ? 'pointer-events-none space-y-2.5 opacity-55' : 'space-y-2.5'}>
          <div className="flex items-center gap-5 text-[13px] font-medium text-[var(--text-primary)]">
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={runSettings.stop_on_max_bond}
                onChange={(e) =>
                  onRunSettingsChange({ ...runSettings, stop_on_max_bond: e.target.checked })
                }
                className="h-4 w-4 accent-rose-400"
              />
              <Heart className="h-3.5 w-3.5 text-rose-400" />
              满绊停
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={runSettings.stop_on_bond_9}
                onChange={(e) =>
                  onRunSettingsChange({ ...runSettings, stop_on_bond_9: e.target.checked })
                }
                className="h-4 w-4 accent-amber-400"
              />
              满9绊停
            </label>
          </div>

          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span className="font-medium">忽略羁绊位</span>
            <div className="flex gap-1">
              {[1, 2, 3, 4, 5].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => toggleIgnoreBondSlot(s)}
                  className={`h-6 w-6 rounded text-xs font-bold ${
                    runSettings.ignore_bond_slots.includes(s)
                      ? 'bg-rose-500/25 text-rose-200 ring-1 ring-rose-400/50'
                      : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-2 border-t border-[var(--border-hairline)] pt-2 text-[13px] text-[var(--text-primary)]">
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={runSettings.anomaly_guard_enabled}
                onChange={(e) =>
                  onRunSettingsChange({ ...runSettings, anomaly_guard_enabled: e.target.checked })
                }
                className="h-4 w-4 accent-emerald-400"
              />
              异常保护留证即停
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={runSettings.auto_disable_skill_confirm}
                onChange={(e) =>
                  onRunSettingsChange({
                    ...runSettings,
                    auto_disable_skill_confirm: e.target.checked,
                  })
                }
                className="h-4 w-4 accent-sky-400"
              />
              自动关闭技能确认
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={runSettings.close_repeat_on_stop && runSettings.auto_enter_last_quest}
                onChange={(e) =>
                  onRunSettingsChange({
                    ...runSettings,
                    close_repeat_on_stop: e.target.checked,
                    auto_enter_last_quest: e.target.checked,
                  })
                }
                className="h-4 w-4 accent-sky-400"
              />
              续刷「上次执行」关卡
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={runSettings.jitter_px > 0 || runSettings.jitter_sec > 0}
                onChange={(e) =>
                  onRunSettingsChange({
                    ...runSettings,
                    jitter_px: e.target.checked ? Math.max(4, runSettings.jitter_px) : 0,
                    jitter_sec: e.target.checked ? Math.max(0.08, runSettings.jitter_sec) : 0,
                  })
                }
                className="h-4 w-4 accent-cyan-400"
              />
              仿真点击抖动
              {(runSettings.jitter_px > 0 || runSettings.jitter_sec > 0) && (
                <span className="ml-auto font-mono text-[11px] text-cyan-300">
                  ±{runSettings.jitter_px}px
                </span>
              )}
            </label>
            <div className="flex items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
              <span className="inline-flex items-center gap-1">
                <SlidersHorizontal className="h-3 w-3 text-sky-400" />
                选卡点击间隔
              </span>
              <div className="flex items-center gap-1">
                <input
                  type="number"
                  step={0.05}
                  min={0.15}
                  max={1.5}
                  value={runSettings.card_click_delay_sec}
                  onChange={(e) =>
                    onRunSettingsChange({
                      ...runSettings,
                      card_click_delay_sec: Math.max(
                        0.15,
                        Math.min(1.5, Number(e.target.value) || 0.45)
                      ),
                    })
                  }
                  className="chaldea-input w-14 px-1.5 py-0.5 text-center font-mono text-xs font-semibold"
                />
                <span>秒</span>
              </div>
            </div>
          </div>
          </div>

          {/* Live Log Shortcut */}
          <button
            type="button"
            onClick={() => onJumpTab('debug')}
            className="panel-subtle flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs text-sky-300 hover:border-sky-400/50"
          >
            {run.last_anomaly ? (
              <span className="inline-flex items-center gap-1 text-rose-300">
                <ShieldAlert className="h-3.5 w-3.5" />
                查看异常留证
              </span>
            ) : latestEvent ? (
              <span className="truncate font-mono">
                [{latestEvent.kind}] {latestEvent.message}
              </span>
            ) : (
              <span>查看实时日志</span>
            )}
            <span className="shrink-0">→</span>
          </button>
        </div>
      </div>

      {/* RIGHT MAIN WORKSPACE (Item #1: centered in remaining width, locked while battle is running) */}
      <div className="relative flex min-w-[856px] flex-1 justify-center">
        {isBusy && (
          <div className="absolute inset-0 z-20 flex items-start justify-center rounded-xl bg-slate-950/35 pt-24 backdrop-blur-[2px]">
            <div className="panel-card sticky top-28 flex max-w-md flex-col items-center gap-3 rounded-2xl border border-amber-400/45 bg-slate-950/92 px-6 py-5 text-center shadow-2xl">
              <div className="flex h-10 w-10 items-center justify-center rounded-full border border-amber-400/40 bg-amber-500/15 text-amber-300">
                <Lock className="h-5 w-5" />
              </div>
              <div>
                <div className="text-sm font-bold text-slate-100">
                  自动战斗执行中 · 右侧配置区已锁定
                </div>
                <div className="mt-1 text-xs text-slate-400">
                  为防止运行期间误改编队、助战或操作序列，右侧主体面板已暂时屏蔽。
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onOpenRunControl}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sky-400/50 bg-sky-500/20 px-3.5 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-500/30"
                >
                  <Maximize2 className="h-3.5 w-3.5" />
                  打开战斗控制台
                </button>
                <button
                  type="button"
                  onClick={() => onStop('hard')}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-400/55 bg-rose-500/25 px-3 py-1.5 text-xs font-bold text-rose-100 hover:bg-rose-500/40"
                >
                  <Square className="h-3 w-3 fill-current" />
                  立即急停
                </button>
              </div>
            </div>
          </div>
        )}
        <div
          aria-disabled={isBusy}
          className={`w-full max-w-[1140px] space-y-4 transition-all ${
            isBusy ? 'pointer-events-none select-none opacity-35 grayscale-[25%]' : ''
          }`}
        >
        {/* Section 1: Battle Mode + Draggable 6-Slot Party Board */}
        <div className="panel-card rounded-xl p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {BATTLE_MODES.map((m) => {
                const active = preset.battle_mode === m.value;
                return (
                  <button
                    key={m.value}
                    type="button"
                    onClick={() => handleBattleModeChange(m.value)}
                    title={m.desc}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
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
                  <option value="">限定职阶（未选）</option>
                  {GRAND_CLASS_GROUPS.map((g) => (
                    <option key={g.value} value={g.value}>
                      {g.label}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-violet-300">御主礼装</span>
              <select
                value={activeMasterEquip?.name || preset.master_equip_name}
                onChange={(e) => onChange({ ...preset, master_equip_name: e.target.value })}
                className="chaldea-input max-w-48 py-1 text-xs"
              >
                {masterEquips.length === 0 ? (
                  <option value={preset.master_equip_name}>{preset.master_equip_name}</option>
                ) : (
                  masterEquips.map((m) => (
                    <option key={m.sn || m.name} value={m.name}>
                      {m.name}
                      {m.has_order_change ? ' [可换人]' : ''}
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
                导入剧本
              </button>
              <button
                type="button"
                onClick={handleClearWorkspace}
                title="清空右侧编队、助战与操作序列（保留左侧预设名）"
                className="panel-subtle inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs text-rose-300 hover:border-rose-400/50 hover:bg-rose-500/10"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                全部清除
              </button>
            </div>
          </div>

          {mismatchedClassSlots.length > 0 && (
            <div className="mb-3 flex items-center gap-2 rounded-lg border border-rose-400/50 bg-rose-500/15 px-3 py-1.5 text-xs text-rose-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
              <span>
                当前冠位战限定 <strong>{preset.grand_class}</strong>，但{' '}
                {mismatchedClassSlots.map((s) => `位${s.slot}「${s.name}」(${s.servant_class})`).join('、')}{' '}
                职阶不符，请更换或调整职阶限制。
              </span>
            </div>
          )}

          {(() => {
            const hasGrandSupport =
              preset.battle_mode !== 'normal' &&
              preset.team_slots.some((s) => s.is_support && s.is_grand);
            return (
              <div className={`grid gap-2.5 ${hasGrandSupport ? 'grid-cols-7' : 'grid-cols-6'}`}>
                {preset.team_slots.map((slot) => {
                  const isFront = slot.slot <= 3;
                  const showThreeCes = preset.battle_mode !== 'normal' && slot.is_grand;
                  const isGrandSupportCard = showThreeCes && slot.is_support;
                  const meta = servantMetaMap[slot.sn] ?? servantMetaMap[slot.name];
                  const avatarUrl = slot.avatar_url || meta?.avatar_url || '';
                  const isDropTarget = dragOverSlot === slot.slot && dragFromSlot !== slot.slot;
                  const classMismatch =
                    preset.battle_mode === 'grand_single' &&
                    Boolean(preset.grand_class) &&
                    Boolean(slot.name) &&
                    Boolean(slot.servant_class) &&
                    !isServantClassAllowed(slot.servant_class, preset.grand_class);

                  const borderClass = isDropTarget
                    ? 'border-amber-400 ring-2 ring-amber-400/50 bg-amber-500/10'
                    : classMismatch
                      ? 'border-rose-500/80 bg-rose-950/25 ring-1 ring-rose-500/50'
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
                      className={`flex flex-col justify-between rounded-xl border p-2 transition ${borderClass} ${
                        isGrandSupportCard ? 'col-span-2' : 'col-span-1'
                      }`}
                    >
                  <div>
                    <div className="flex items-center justify-between gap-1">
                      <div className="flex cursor-grab items-center gap-0.5 active:cursor-grabbing">
                        <GripVertical className="h-3 w-3 text-[var(--text-muted)]" />
                        <span
                          className={`rounded px-1 py-0.5 text-[10px] font-bold ${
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
                            className={`rounded px-1 py-0.5 text-[9px] font-semibold ${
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
                          className={`rounded px-1 py-0.5 text-[9px] font-semibold ${
                            slot.is_support
                              ? 'bg-emerald-500/25 text-emerald-200 ring-1 ring-emerald-400/60'
                              : 'bg-slate-700/40 text-slate-400 hover:text-emerald-300'
                          }`}
                        >
                          {slot.is_support ? '+助战' : '助战'}
                        </button>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => setPickerSlot(slot.slot)}
                      className="mt-2 flex w-full items-center gap-2 rounded-lg border border-[var(--border-hairline)] bg-slate-950/40 p-1.5 text-left transition hover:border-sky-400/60"
                    >
                      {slot.name ? (
                        <>
                          <div className="relative shrink-0">
                            <AvatarThumb
                              url={avatarUrl}
                              name={slot.name}
                              cls={slot.servant_class}
                              rarity={slot.rarity}
                              size="sm"
                            />
                            {classMismatch && (
                              <div className="absolute inset-0 flex items-center justify-center rounded-lg bg-rose-950/80 ring-2 ring-rose-500">
                                <span className="px-0.5 text-center text-[8px] font-black leading-tight text-rose-200">
                                  职阶
                                  <br />
                                  不符
                                </span>
                              </div>
                            )}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1">
                              <span className="truncate text-[11px] font-bold">{slot.name}</span>
                              {slot.np_color && (
                                <span
                                  className={`shrink-0 rounded border px-0.5 text-[8px] uppercase ${npBadgeStyle(slot.np_color)}`}
                                >
                                  {slot.np_color[0]}
                                </span>
                              )}
                            </div>
                            <div className="truncate text-[10px] text-[var(--text-secondary)]">
                              {slot.servant_class} ·{' '}
                              <span className="text-amber-400">★{slot.rarity}</span>
                            </div>
                          </div>
                        </>
                      ) : (
                        <div className="flex h-9 w-full items-center justify-center gap-1 text-[11px] text-[var(--text-muted)]">
                          <Plus className="h-3.5 w-3.5" />
                          选择从者
                        </div>
                      )}
                    </button>
                  </div>

                  <div className="mt-2 space-y-1.5">
                    {isGrandSupportCard ? (
                      <>
                        {/* Grand Support Bond CE Effect */}
                        <div>
                          <div className="mb-0.5 text-[10px] text-cyan-300/90">
                            羁绊礼装（助战筛选）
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
                                  className={`flex items-center justify-center gap-0.5 rounded border px-1 py-1 text-[9px] font-medium transition ${
                                    checked
                                      ? 'border-cyan-400/70 bg-cyan-500/25 text-cyan-100'
                                      : 'border-[var(--border-hairline)] bg-slate-950/35 text-[var(--text-muted)]'
                                  }`}
                                >
                                  <span
                                    className={`flex h-2.5 w-2.5 shrink-0 items-center justify-center rounded-[2px] border ${
                                      checked
                                        ? 'border-cyan-300 bg-cyan-400 text-slate-950'
                                        : 'border-slate-500'
                                    }`}
                                  >
                                    {checked && <Check className="h-2 w-2 stroke-[3]" />}
                                  </span>
                                  <span className="truncate">{opt.label}</span>
                                </button>
                              );
                            })}
                          </div>
                        </div>

                        {/* Directly inside Formation Card: 4+4 Ordered Normal & Reward CE Candidates */}
                        <div className="grid grid-cols-2 gap-1.5">
                          {(
                            [
                              {
                                kind: 'normal' as const,
                                title: '通常备选',
                                titleCls: 'text-sky-300',
                                borderCls: 'border-sky-400/25',
                                list: grandNormalList,
                                count: grandNormalSlotCount,
                                onAdd: () => setGrandNormalSlotCount((c) => Math.min(10, c + 1)),
                              },
                              {
                                kind: 'reward' as const,
                                title: '奖励备选',
                                titleCls: 'text-amber-300',
                                borderCls: 'border-amber-400/30',
                                list: grandRewardList,
                                count: grandRewardSlotCount,
                                onAdd: () => setGrandRewardSlotCount((c) => Math.min(10, c + 1)),
                              },
                            ] as const
                          ).map((col) => (
                            <div key={col.kind} className="space-y-1">
                              <div className="flex items-center justify-between">
                                <span className={`text-[10px] font-semibold ${col.titleCls}`}>
                                  {col.title}（按序）
                                </span>
                                <button
                                  type="button"
                                  onClick={col.onAdd}
                                  title={`增加${col.title}位`}
                                  className="inline-flex items-center rounded border border-[var(--border-hairline)] bg-slate-900/70 px-1 py-0.5 text-[9px] text-sky-300 hover:border-sky-400/60"
                                >
                                  <Plus className="h-2.5 w-2.5" />
                                </button>
                              </div>
                              {Array.from({ length: col.count }, (_, idx) => {
                                const val = col.list[idx] ?? '';
                                return (
                                  <div key={idx} className="flex items-center gap-1">
                                    <span className="w-3 shrink-0 text-center font-mono text-[9px] font-bold text-[var(--text-muted)]">
                                      {idx + 1}
                                    </span>
                                    <select
                                      value={val}
                                      onChange={(e) =>
                                        setGrandSupportCandidateAt(col.kind, idx, e.target.value)
                                      }
                                      className={`chaldea-input min-w-0 flex-1 px-1 py-0.5 text-[10px] ${col.borderCls}`}
                                    >
                                      <option value="">
                                        {idx === 0 ? '任意' : '—'}
                                      </option>
                                      {val &&
                                        !supportCeGroups.some((g) =>
                                          g.options.some((o) => o.value === val)
                                        ) && <option value={val}>{val}</option>}
                                      {supportCeGroups.map((g) => (
                                        <optgroup key={g.group} label={g.group}>
                                          {g.options.map((o) => (
                                            <option key={`${g.group}-${o.value}`} value={o.value}>
                                              {o.label}
                                            </option>
                                          ))}
                                        </optgroup>
                                      ))}
                                    </select>
                                  </div>
                                );
                              })}
                            </div>
                          ))}
                        </div>
                      </>
                    ) : (
                      <>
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
                            <div>
                              <div className="mb-0.5 text-[10px] text-cyan-300/90">
                                羁绊礼装（编队校验）
                              </div>
                              <div className="grid grid-cols-3 gap-1">
                                {BOND_CE_EFFECT_OPTIONS.map((opt) => {
                                  const checked =
                                    (slot.grand_bond_ce_effect || 'ignore') === opt.value;
                                  return (
                                    <button
                                      key={opt.value}
                                      type="button"
                                      onClick={() =>
                                        updateSlot(slot.slot, { grand_bond_ce_effect: opt.value })
                                      }
                                      className={`flex items-center justify-center gap-0.5 rounded border px-1 py-1 text-[9px] font-medium transition ${
                                        checked
                                          ? 'border-cyan-400/70 bg-cyan-500/25 text-cyan-100'
                                          : 'border-[var(--border-hairline)] bg-slate-950/35 text-[var(--text-muted)]'
                                      }`}
                                    >
                                      <span
                                        className={`flex h-2.5 w-2.5 shrink-0 items-center justify-center rounded-[2px] border ${
                                          checked
                                            ? 'border-cyan-300 bg-cyan-400 text-slate-950'
                                            : 'border-slate-500'
                                        }`}
                                      >
                                        {checked && <Check className="h-2 w-2 stroke-[3]" />}
                                      </span>
                                      <span className="truncate">{opt.label}</span>
                                    </button>
                                  );
                                })}
                              </div>
                            </div>

                            <div>
                              <div className="mb-0.5 text-[10px] text-amber-300/90">
                                奖励加成礼装
                              </div>
                              <CeSelect
                                value={slot.reward_ce_name}
                                groups={REWARD_CE_GROUPS}
                                onChange={(val) => updateSlot(slot.slot, { reward_ce_name: val })}
                                className="border-amber-400/30"
                              />
                            </div>
                          </>
                        )}
                      </>
                    )}

                    {slot.is_support && (
                      <button
                        type="button"
                        onClick={() => setSupportExpanded((v) => !v)}
                        className="flex w-full items-center justify-between rounded-md border border-emerald-400/35 bg-emerald-500/12 px-2 py-1 text-[10px] text-emerald-200 hover:bg-emerald-500/20"
                      >
                        <span className="truncate">
                          {supportExpanded ? '收起助战筛选' : '配置助战练度与形态'}
                        </span>
                        {supportExpanded ? (
                          <ChevronUp className="h-3 w-3 shrink-0" />
                        ) : (
                          <ChevronDown className="h-3 w-3 shrink-0" />
                        )}
                      </button>
                    )}
                  </div>
                </div>
                  );
                })}
              </div>
            );
          })()}
        </div>

        {/* Section 1.5: Inline Smart Support Filter (Item #6 + Item #5) */}
        <SupportPanel
          preset={preset}
          expanded={supportExpanded}
          ceTemplates={ceTemplates}
          onCeTemplatesChange={setCeTemplates}
          onToggleExpanded={() => setSupportExpanded((v) => !v)}
          onChange={onChange}
          onNotify={onNotify}
        />

        {/* Section 2: Split Left/Right Visual Battle Script Builder (Item #14: items-start so sequence doesn't stretch) */}
        <div className="grid grid-cols-12 items-start gap-4">
          {/* LEFT PANE (7 cols): Interactive Battle Controls */}
          <div className="panel-card col-span-7 rounded-xl p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-2.5">
              <h2 className="flex items-center gap-2 text-sm font-bold">
                <Sparkles className="h-4 w-4 text-amber-400" />
                战斗操作台
              </h2>
              <div className="flex items-center gap-3 text-xs">
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-[13px] text-[var(--text-primary)]">
                  <input
                    type="checkbox"
                    checked={alwaysPromptTarget}
                    onChange={(e) => setAlwaysPromptTarget(e.target.checked)}
                    className="h-4 w-4 accent-sky-400"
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
                    className="panel-subtle flex flex-wrap items-center justify-between gap-2 rounded-xl border p-2"
                  >
                    <div className="flex min-w-28 items-center gap-2">
                      <AvatarThumb
                        url={avatarUrl}
                        name={slot.name || `前排${pos}`}
                        cls={slot.servant_class}
                        rarity={slot.rarity}
                        size="sm"
                      />
                      <div className="min-w-0">
                        <div className="text-[10px] font-bold text-sky-400">前排 {pos}</div>
                        <div className="max-w-24 truncate text-xs font-bold">
                          {slot.name || `位 ${pos}`}
                        </div>
                      </div>
                    </div>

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
                            className="flex min-w-20 flex-1 items-center gap-1.5 rounded-lg border border-sky-400/25 bg-slate-950/50 px-2 py-1.5 text-left transition hover:border-sky-400/70 hover:bg-sky-500/15"
                          >
                            {skIcon ? (
                              <img src={skIcon} alt={skName} className="h-6 w-6 shrink-0 rounded" />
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

                    <button
                      type="button"
                      onClick={() =>
                        appendAction({ kind: 'attack', nps: [pos], cards_before_np: 0 })
                      }
                      className={`shrink-0 rounded-lg border px-2.5 py-2 text-xs font-bold transition ${npButtonStyle(slot.np_color)}`}
                    >
                      宝具{pos}
                    </button>
                  </div>
                );
              })}
            </div>

            {/* Master Skills + Command Spell (Item #3: NO standalone Order Change button!) */}
            <div className="panel-subtle mt-3 rounded-xl p-2.5">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] font-semibold text-violet-300">
                  御主技能与令咒 · {activeMasterEquip?.name || preset.master_equip_name}
                </span>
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
              <div className="grid grid-cols-3 gap-1.5">
                {[1, 2, 3].map((mIdx) => {
                  const name = activeMasterEquip?.skill_names[mIdx - 1] || `御主技${mIdx}`;
                  const icon = activeMasterEquip?.skill_icons?.[mIdx - 1];
                  const kind = activeMasterEquip?.skill_target_kinds[mIdx - 1];
                  const isSwap =
                    kind === 'order_change' || name.includes('换人') || name.includes('Order Change');
                  return (
                    <button
                      key={mIdx}
                      type="button"
                      onClick={() => handleMasterSkillClick(mIdx)}
                      className={`flex items-center gap-1.5 rounded-lg border px-2 py-1.5 text-left text-[11px] transition ${
                        isSwap
                          ? 'border-amber-400/45 bg-amber-500/12 text-amber-200 hover:bg-amber-500/20'
                          : 'border-violet-400/30 bg-violet-500/10 text-violet-200 hover:bg-violet-500/20'
                      }`}
                    >
                      {icon ? (
                        <img src={icon} alt={name} className="h-5 w-5 shrink-0 rounded" />
                      ) : (
                        <span className="text-[10px] font-bold">M{mIdx}</span>
                      )}
                      <span className="min-w-0 flex-1 truncate">{name}</span>
                      {isSwap && (
                        <span className="inline-flex shrink-0 items-center gap-0.5 rounded bg-amber-500/25 px-1 text-[9px] font-semibold text-amber-200">
                          <ArrowLeftRight className="h-2.5 w-2.5" />
                          换人
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Enemy Target + Default Fallback Card Priority (Item #4: Clean & No confusing pre-NP UI) */}
            <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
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
                        {n}敌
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
                          后敌{enemy}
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
                          前敌{enemy}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Clean Default Fallback Priority + Normal Attack */}
              <div className="panel-subtle rounded-xl p-2.5">
                <div className="mb-1.5 text-xs font-semibold text-rose-300">默认保底出卡</div>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => appendAction({ kind: 'attack', nps: [], cards_before_np: 0 })}
                    className="shrink-0 rounded-lg border border-rose-400/35 bg-rose-500/15 px-2.5 py-1 text-[11px] font-medium text-rose-200 hover:bg-rose-500/25"
                  >
                    +纯普攻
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

            {/* Intuitive Advanced Card / Pad-Card Strategy Builder (Item #4) */}
            <div className="panel-subtle mt-3 rounded-xl p-2.5">
              <button
                type="button"
                onClick={() => setShowAdvCardEditor((v) => !v)}
                className="flex w-full items-center justify-between text-xs font-semibold text-amber-300"
              >
                <span>
                  进阶出卡 / 垫刀策略
                  {(currentTurn.card_strategies?.length ?? 0) +
                    (currentWave.extra_card_strategies?.length ?? 0) >
                    0 && (
                    <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[11px]">
                      已配 {(currentTurn.card_strategies?.length ?? 0) + (currentWave.extra_card_strategies?.length ?? 0)} 条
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
                        onClick={() => {
                          setAdvCardScope('turn');
                          setEditingStratIdx(null);
                        }}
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
                        onClick={() => {
                          setAdvCardScope('extra');
                          setEditingStratIdx(null);
                        }}
                        className={`rounded px-2 py-0.5 ${
                          advCardScope === 'extra'
                            ? 'bg-amber-500/25 text-amber-200 ring-1 ring-amber-400/50'
                            : 'bg-slate-800/60 text-slate-400'
                        }`}
                      >
                        W{safeWaveIdx + 1} 补刀回合出卡
                      </button>
                    </div>
                    <span className="text-[10px] text-[var(--text-muted)]">
                      例如垫刀：第1张选「1号红卡」+ 第2张选「宝具」→ 点击下方加入操作序列
                    </span>
                  </div>

                  {/* Single clean 3-slot Draft Builder */}
                  <div className="rounded-xl border border-amber-400/35 bg-slate-900/60 p-2.5">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <span className="font-semibold text-amber-200">
                        {editingStratIdx !== null
                          ? `正在编辑档位 #${editingStratIdx + 1}`
                          : '配置出卡顺序（第 1 → 第 2 → 第 3 张）'}
                      </span>
                      <span className="rounded bg-slate-950/60 px-2 py-0.5 text-[10px] text-sky-200">
                        预览：{formatStrategySummary(draftStrategy, frontline)}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                      {(['slot1', 'slot2', 'slot3'] as const).map((slotKey, sIdx) => (
                        <CardSlotRuleEditor
                          key={slotKey}
                          title={`第 ${sIdx + 1} 张卡`}
                          rule={draftStrategy[slotKey]}
                          frontline={frontline}
                          commandCodes={commandCodes}
                          onUpdate={(nextRule) =>
                            setDraftStrategy({ ...draftStrategy, [slotKey]: nextRule })
                          }
                        />
                      ))}
                    </div>

                    {/* Optional Advanced Target Breakpoint Toggle with clear plain-Chinese explanation */}
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-hairline)] pt-2">
                      <button
                        type="button"
                        onClick={() => setShowBreakpointAdvanced((v) => !v)}
                        className="inline-flex items-center gap-1 text-[10px] text-[var(--text-muted)] hover:text-sky-300"
                      >
                        <Info className="h-3 w-3" />
                        高级目标切换/排序选项（可选）
                        {showBreakpointAdvanced ? (
                          <ChevronUp className="h-3 w-3" />
                        ) : (
                          <ChevronDown className="h-3 w-3" />
                        )}
                      </button>

                      <div className="flex items-center gap-2">
                        {editingStratIdx !== null && (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingStratIdx(null);
                              setDraftStrategy(createEmptyCardStrategy(activeCardStrategies.length + 1));
                            }}
                            className="panel-subtle rounded-lg px-2.5 py-1 text-[11px]"
                          >
                            取消编辑
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={handleCommitDraftStrategy}
                          className="inline-flex items-center gap-1 rounded-lg bg-amber-400 px-3 py-1.5 text-[11px] font-bold text-slate-950 hover:bg-amber-300"
                        >
                          <Plus className="h-3.5 w-3.5" />
                          {editingStratIdx !== null
                            ? '保存修改到操作序列'
                            : advCardScope === 'turn'
                              ? '添加到本回合操作序列'
                              : '添加到本波补刀序列'}
                        </button>
                      </div>
                    </div>

                    {showBreakpointAdvanced && (
                      <div className="mt-2 space-y-2 rounded-lg bg-slate-950/60 p-2.5 text-xs text-[var(--text-primary)]">
                        <label className="flex cursor-pointer items-center gap-2">
                          <input
                            type="checkbox"
                            checked={draftStrategy.color_first}
                            onChange={(e) =>
                              setDraftStrategy({ ...draftStrategy, color_first: e.target.checked })
                            }
                            className="h-4 w-4 accent-sky-400"
                          />
                          <span>优先按设定色卡颜色挑选</span>
                        </label>
                        <label className="flex cursor-pointer items-center gap-2">
                          <input
                            type="checkbox"
                            checked={draftStrategy.breakpoints[0]}
                            onChange={(e) =>
                              setDraftStrategy({
                                ...draftStrategy,
                                breakpoints: [e.target.checked, draftStrategy.breakpoints[1]],
                              })
                            }
                            className="h-4 w-4 accent-amber-400"
                          />
                          <span>第 1→2 卡击杀后允许切敌</span>
                        </label>
                        <label className="flex cursor-pointer items-center gap-2">
                          <input
                            type="checkbox"
                            checked={draftStrategy.breakpoints[1]}
                            onChange={(e) =>
                              setDraftStrategy({
                                ...draftStrategy,
                                breakpoints: [draftStrategy.breakpoints[0], e.target.checked],
                              })
                            }
                            className="h-4 w-4 accent-amber-400"
                          />
                          <span>第 2→3 卡击杀后允许切敌</span>
                        </label>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* RIGHT PANE (5 cols): Dedicated Live Action + Card Strategy Sequence Timeline */}
          <div className="panel-card col-span-5 flex flex-col self-start rounded-xl p-4">
            <div>
              <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-2.5">
                <div>
                  <h3 className="text-sm font-semibold text-amber-300">
                    操作序列 · WAVE {safeWaveIdx + 1} / Turn {safeTurnIdx + 1}
                  </h3>
                  <p className="text-[11px] text-[var(--text-muted)]">
                    {currentTurn.actions.length} 步技能/宝具
                    {(currentTurn.card_strategies?.length ?? 0) > 0 &&
                      ` · ${currentTurn.card_strategies?.length} 档进阶出卡策略`}
                  </p>
                </div>
                {(currentTurn.actions.length > 0 || (currentTurn.card_strategies?.length ?? 0) > 0) && (
                  <button
                    type="button"
                    onClick={() => {
                      const waves = plan.waves.map((w, wi) =>
                        wi !== safeWaveIdx
                          ? w
                          : {
                              ...w,
                              turns: w.turns.map((t, ti) =>
                                ti === safeTurnIdx ? { ...t, actions: [], card_strategies: [] } : t
                              ),
                            }
                      );
                      updatePlan({ ...plan, waves });
                    }}
                    className="text-[11px] text-[var(--text-muted)] hover:text-rose-300"
                  >
                    清空本回合
                  </button>
                )}
              </div>

              {/* Active Turn Vertical Step List */}
              <div className="mt-3 max-h-64 space-y-1.5 overflow-y-auto pr-1">
                {currentTurn.actions.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[var(--border-hairline)] py-6 text-center text-xs text-[var(--text-muted)]">
                    在左侧点选从者技能、御主技能或宝具，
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

              {/* Integrated Turn & Extra Card Strategies right inside Operation Sequence (Item #4) */}
              {((currentTurn.card_strategies?.length ?? 0) > 0 ||
                (currentWave.extra_card_strategies?.length ?? 0) > 0) && (
                <div className="mt-3 space-y-1.5 border-t border-[var(--border-hairline)] pt-2.5">
                  <div className="text-[10px] font-semibold text-amber-300">
                    本回合进阶出卡 / 垫刀策略（按档位依次匹配）
                  </div>
                  {(currentTurn.card_strategies ?? []).map((st, sIdx) => (
                    <div
                      key={`turn-st-${sIdx}`}
                      className="flex items-center justify-between gap-2 rounded-lg border border-amber-400/40 bg-amber-500/12 px-2.5 py-1.5 text-[11px] text-amber-100"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setShowAdvCardEditor(true);
                          setAdvCardScope('turn');
                          setEditingStratIdx(sIdx);
                          setDraftStrategy(st);
                        }}
                        className="min-w-0 flex-1 text-left"
                        title="点击载入左侧编辑"
                      >
                        <span className="mr-1.5 rounded bg-amber-500/30 px-1 py-0.5 font-mono text-[9px] font-bold">
                          档{sIdx + 1}
                        </span>
                        <span className="truncate">{formatStrategySummary(st, frontline)}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const next = (currentTurn.card_strategies ?? []).filter(
                            (_, i) => i !== sIdx
                          );
                          const waves = plan.waves.map((w, wi) =>
                            wi !== safeWaveIdx
                              ? w
                              : {
                                  ...w,
                                  turns: w.turns.map((t, ti) =>
                                    ti === safeTurnIdx ? { ...t, card_strategies: next } : t
                                  ),
                                }
                          );
                          updatePlan({ ...plan, waves });
                        }}
                        className="rounded p-0.5 text-amber-200/70 hover:bg-rose-500/30 hover:text-rose-200"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                  {(currentWave.extra_card_strategies ?? []).map((st, sIdx) => (
                    <div
                      key={`extra-st-${sIdx}`}
                      className="flex items-center justify-between gap-2 rounded-lg border border-sky-400/35 bg-sky-500/10 px-2.5 py-1.5 text-[11px] text-sky-100"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setShowAdvCardEditor(true);
                          setAdvCardScope('extra');
                          setEditingStratIdx(sIdx);
                          setDraftStrategy(st);
                        }}
                        className="min-w-0 flex-1 text-left"
                      >
                        <span className="mr-1.5 rounded bg-sky-500/25 px-1 py-0.5 font-mono text-[9px] font-bold">
                          W{safeWaveIdx + 1}补刀#{sIdx + 1}
                        </span>
                        <span className="truncate">{formatStrategySummary(st, frontline)}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const next = (currentWave.extra_card_strategies ?? []).filter(
                            (_, i) => i !== sIdx
                          );
                          const waves = plan.waves.map((w, wi) =>
                            wi === safeWaveIdx ? { ...w, extra_card_strategies: next } : w
                          );
                          updatePlan({ ...plan, waves });
                        }}
                        className="rounded p-0.5 text-sky-200/70 hover:bg-rose-500/30 hover:text-rose-200"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* All Waves Compact Summary */}
            <div className="mt-4 space-y-1.5 border-t border-[var(--border-hairline)] pt-3">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                全波次剧本总览（点击切换编辑）
              </div>
              {plan.waves.map((w, wi) => {
                const waveParty = simulatePartyAt(preset.team_slots, plan, wi, 0).slice(0, 3);
                const allActs = w.turns.flatMap((t) => t.actions);
                const stratCount =
                  w.turns.reduce((acc, t) => acc + (t.card_strategies?.length ?? 0), 0) +
                  (w.extra_card_strategies?.length ?? 0);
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
                      <span className="text-[var(--text-muted)]">
                        {allActs.length} 步{stratCount > 0 ? ` · ${stratCount} 策略` : ''}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {allActs.length === 0 && stratCount === 0 ? (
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
        </div>
      </div>

      {/* Centered Modal: Skill / Command Spell Target Picker */}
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

      {/* Centered Order Change Modal (triggered ONLY via Mystic Code swap skill) */}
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

      {/* Paginated & Filtered Servant Picker Modal (Item #5, #16, #20) */}
      {pickerSlot !== null && (
        <ServantPickerModal
          title={`选择 ${pickerSlot <= 3 ? `先发 ${pickerSlot}` : `替补 ${pickerSlot}`} 号位从者`}
          showFormFilter={preset.team_slots.find((s) => s.slot === pickerSlot)?.is_support}
          restrictClassGroup={preset.battle_mode === 'grand_single' ? preset.grand_class : ''}
          allowClear
          onSelect={pickServantForSlot}
          onClear={() => {
            const clearedSlot = preset.team_slots.find((s) => s.slot === pickerSlot);
            const nextSlots = preset.team_slots.map((s) =>
              s.slot === pickerSlot
                ? {
                    ...s,
                    sn: '',
                    name: '',
                    servant_class: '',
                    np_color: null,
                    avatar_url: '',
                  }
                : s
            );
            onChange({
              ...preset,
              team_slots: nextSlots,
              support: clearedSlot?.is_support
                ? { ...preset.support, servant_names: [], np_names: [] }
                : preset.support,
            });
            setPickerSlot(null);
          }}
          onClose={() => setPickerSlot(null)}
        />
      )}
    </div>
  );
}

function CardSlotRuleEditor({
  title,
  rule,
  frontline,
  commandCodes,
  onUpdate,
}: {
  title: string;
  rule: CardSlotRule;
  frontline: TeamSlotConfig[];
  commandCodes: CommandCodeCatalogItem[];
  onUpdate: (next: CardSlotRule) => void;
}) {
  const pat = rule.card_patterns[0] || '**';
  const svtPart = pat[0] || '*';
  const colorPart = pat[1] || '*';

  return (
    <div className="space-y-1.5 rounded-lg border border-[var(--border-hairline)] bg-slate-950/50 p-2">
      <div className="flex items-center justify-between text-[10px]">
        <span className="font-bold text-sky-300">{title}</span>
        <select
          value={rule.rule_type}
          onChange={(e) => {
            const rt = e.target.value as 'any' | 'np' | 'card';
            onUpdate({
              ...rule,
              rule_type: rt,
              np_slots: rt === 'np' ? [1] : [],
              card_patterns: rt === 'card' ? ['**'] : [],
            });
          }}
          className="chaldea-input py-0 text-[10px]"
        >
          <option value="any">任意卡</option>
          <option value="np">宝具卡</option>
          <option value="card">指定指令卡</option>
        </select>
      </div>

      {rule.rule_type === 'np' && (
        <select
          value={rule.np_slots[0] ?? 1}
          onChange={(e) => onUpdate({ ...rule, np_slots: [Number(e.target.value)] })}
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
              onChange={(e) => onUpdate({ ...rule, card_patterns: [`${e.target.value}${colorPart}`] })}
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
              onChange={(e) => onUpdate({ ...rule, card_patterns: [`${svtPart}${e.target.value}`] })}
              className="chaldea-input py-0.5 text-[10px]"
            >
              <option value="*">任意色</option>
              <option value="B">红卡 B</option>
              <option value="A">蓝卡 A</option>
              <option value="Q">绿卡 Q</option>
            </select>
          </div>

          <div className="flex items-center gap-1 text-[10px]">
            <span className="text-[var(--text-muted)]">暴击</span>
            <select
              value={rule.crit_op}
              onChange={(e) => onUpdate({ ...rule, crit_op: e.target.value as 'ge' | 'le' })}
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
                onUpdate({
                  ...rule,
                  crit_threshold: Math.max(0, Math.min(100, Number(e.target.value) || 0)),
                })
              }
              className="chaldea-input w-12 py-0 text-center text-[10px]"
            />
            <span>%</span>
          </div>

          <select
            value={rule.command_codes[0] || ''}
            onChange={(e) =>
              onUpdate({
                ...rule,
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
}
