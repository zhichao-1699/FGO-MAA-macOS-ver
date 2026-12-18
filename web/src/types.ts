export type ToggleMode = 'ignore' | 'on' | 'off';
export type MlbFilterMode = 'any' | 'mlb_only' | 'non_mlb_only';
export type GrandBondCeEffect = 'ignore' | 'default' | 'np_50';
export type BattleMode = 'normal' | 'grand_single' | 'grand_pillar';
export type SupportClass =
  | 'none'
  | 'all'
  | 'saber'
  | 'archer'
  | 'lancer'
  | 'rider'
  | 'caster'
  | 'assassin'
  | 'berserker'
  | 'extra'
  | 'mix';
export type SupportSelectionMode = 'first' | 'preferred' | 'manual';
export type SupportFallbackMode = 'manual' | 'abort';
export type AppleKind = 'bronze' | 'silver' | 'gold' | 'cobalt' | 'saint_quartz';

export interface SupportPolicy {
  mode: SupportSelectionMode;
  support_class: SupportClass;
  also_check_all: boolean;
  servants: string[];
  craft_essences: string[];
  mlb_only: boolean;
  mlb_mode: MlbFilterMode;
  servant_names: string[];
  np_names: string[];
  ascension_portraits: string[];
  min_class_score: number;
  min_grand_score: number;
  min_append_levels: [number, number, number, number, number];
  friends_only: boolean;
  skill_max: [boolean, boolean, boolean];
  min_skill_levels: [number, number, number];
  swipes_per_update: number;
  max_updates: number;
  refresh_cooldown_sec: number;
  fallback: SupportFallbackMode;
  min_np_level: number;
  min_servant_level: number;
  append_skill_max: [boolean, boolean, boolean, boolean, boolean];
  grand_servant: boolean;
  grand_bond_ce_effect: GrandBondCeEffect;
  require_both_normal_and_reward_ce: boolean;
}

export interface RefillPolicy {
  allowed_apples: AppleKind[];
  max_apples: number;
  allow_saint_quartz: boolean;
  allow_fallback: boolean;
}

export interface TeamSlotConfig {
  slot: number;
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  np_color?: string | null;
  is_support: boolean;
  is_grand: boolean;
  ce_name: string;
  bond_ce_name: string;
  reward_ce_name: string;
  ce_cost: number;
}

export interface BattleAction {
  kind:
    | 'servant_skill'
    | 'master_skill'
    | 'command_spell'
    | 'order_change'
    | 'target_enemy'
    | 'attack'
    | 'noop';
  servant?: number;
  skill?: number;
  targets?: string[];
  target?: string | null;
  enemy?: number;
  nps?: number[];
  cards_before_np?: number;
  starting?: number;
  sub?: number;
  effect?: 'np_charge' | 'heal' | 'revive';
  spell?: number;
}

export interface TurnPlan {
  actions: BattleAction[];
  card_priority?: Record<string, unknown> | null;
}

export interface WavePlan {
  turns: TurnPlan[];
}

export interface BattlePlan {
  name: string;
  waves: WavePlan[];
  party?: number | null;
  default_card_priority?: Record<string, unknown>;
}

export interface PresetConfig {
  id: string;
  name: string;
  description: string;
  battle_mode: BattleMode;
  grand_class: string;
  master_equip_name: string;
  team_slots: TeamSlotConfig[];
  plan_source_type: 'chaldea_url' | 'fga_cmd' | 'yaml' | 'json' | 'visual';
  plan_source: string;
  plan: BattlePlan | null;
  support: SupportPolicy;
  refill: RefillPolicy;
  max_runs: number;
  teapot_mode: ToggleMode;
  max_teapots: number;
  storm_pod_mode: ToggleMode;
  max_storm_pods: number;
  stop_on_max_bond: boolean;
  stop_on_bond_9: boolean;
  bond_9_min_next_exp: number;
  ignore_bond_slots: number[];
  skill_confirmation: boolean;
  auto_disable_skill_confirm: boolean;
  close_repeat_on_stop: boolean;
  auto_enter_last_quest: boolean;
  anomaly_guard_enabled: boolean;
  stuck_timeout_sec: number;
  jitter_px: number;
  jitter_sec: number;
  no_speedup_tap: boolean;
  updated_at: string;
}

export interface RunStateSnapshot {
  state: 'idle' | 'running' | 'stopping_soft' | 'stopping_hard' | 'error';
  run_id: string;
  preset_name: string;
  plan_name: string;
  completed_runs: number;
  max_runs: number;
  turns_played: number;
  stop_reason: string;
  started_at: string;
  last_error: string;
  last_anomaly: Record<string, unknown> | null;
}

export interface WebEventMessage {
  seq: number;
  timestamp: number;
  kind: 'state' | 'log' | 'hook' | 'anomaly' | 'error';
  level: 'info' | 'warn' | 'error';
  message: string;
  data: Record<string, unknown>;
}

export interface DeviceStatus {
  connected: boolean;
  window_title: string;
  playtools_address: string;
  error: string;
}

export interface GlobalStats {
  total_sessions: number;
  total_completed_runs: number;
  avg_run_duration_sec: number;
  total_turns: number;
  total_teapots_used: number;
  drop_totals: Record<string, number>;
}

export interface StatusResponse {
  run: RunStateSnapshot;
  device: DeviceStatus;
  telemetry: GlobalStats;
}

export interface ImportedTeamServant {
  slot: number;
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  np_color: string | null;
  is_support: boolean;
}

export interface PlanImportResponse {
  detected_format: string;
  plan: BattlePlan;
  summary: {
    name: string;
    wave_count: number;
    turn_count: number;
    action_count: number;
    [k: string]: unknown;
  };
  team_servants?: ImportedTeamServant[];
  master_equip?: { sn: string; name: string } | null;
}

export interface ServantFormInfo {
  form_label: string;
  display_names: string[];
  np_names: string[];
  distinct_kit: boolean;
}

export interface ServantCatalogItem {
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  np_color: string | null;
  aliases: string[];
  skill_names: string[];
  skill_target_kinds: string[];
  forms: ServantFormInfo[];
  has_distinct_kits: boolean;
}

export interface MasterEquipCatalogItem {
  sn: string;
  name: string;
  skill_names: string[];
  skill_target_kinds: string[];
}

export interface OwnedServantRecord {
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  cost: number;
  owned: boolean;
  level: number;
  np_level: number;
  bond_level: number;
  skills: [number, number, number];
  appends: [number, number, number, number, number];
  fou_atk: number;
  fou_hp: number;
  is_grand: boolean;
  grand_class: string;
  traits: string[];
  avatar_url: string;
  updated_at: string;
}

export interface RosterResponse {
  servants: OwnedServantRecord[];
  stats: {
    total: number;
    owned: number;
    grand: number;
    atlas_synced: number;
  };
}

export interface BondCeCatalogItem {
  id: string;
  name: string;
  cost: number;
  bonus_percent: number;
  bonus_flat: number;
  non_mlb_percent: number;
  non_mlb_flat: number;
  required_traits: string[];
  required_classes: string[];
  self_only: boolean;
  note: string;
  owned: boolean;
  mlb: boolean;
  count: number;
}

export interface BondOptimizerRequest {
  battle_mode: BattleMode;
  max_cost: number;
  quest_base_bond: number;
  allowed_classes: string[];
  required_servant_sns: string[];
  locked_ce_costs: Record<string, number>;
  excluded_servant_sns: string[];
  max_bond_level: number;
  only_owned: boolean;
  support_bond_bonus_pct: number;
  support_bond_bonus_flat: number;
  support_required_traits: string[];
  grand_servant_sns: string[];
  prefer_lower_bond: boolean;
  top_k: number;
}

export interface BondTeamSlotResult {
  slot: number;
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  servant_cost: number;
  bond_level: number;
  is_locked: boolean;
  is_grand: boolean;
  locked_ce_cost: number;
  assigned_ce_ids: string[];
  assigned_ce_names: string[];
  ce_cost: number;
  bonus_percent: number;
  bonus_flat: number;
  bond_gain: number;
  matched_traits: string[];
}

export interface BondTeamRecommendation {
  rank: number;
  battle_mode: BattleMode;
  total_cost: number;
  max_cost: number;
  total_bond_gain: number;
  avg_bonus_percent: number;
  total_bonus_flat: number;
  slots: BondTeamSlotResult[];
  notes: string[];
}

export interface SessionRecord {
  session_id: string;
  plan_name: string;
  server: string;
  controller_mode: string;
  status: string;
  started_at: string;
  ended_at?: string | null;
}

export interface TaskPluginInfo {
  name: string;
  kind: string;
  description: string;
}

export interface AnomalyFileInfo {
  name: string;
  size_bytes: number;
  modified_at: string;
  url: string;
}

export function createEmptyTeamSlots(): TeamSlotConfig[] {
  return [
    {
      slot: 1,
      sn: '704000',
      name: '摩根',
      servant_class: 'Berserker',
      rarity: 5,
      np_color: 'buster',
      is_support: false,
      is_grand: false,
      ce_name: '黑之圣杯',
      bond_ce_name: '',
      reward_ce_name: '',
      ce_cost: 12,
    },
    {
      slot: 2,
      sn: '2300500',
      name: 'Archetype: Earth',
      servant_class: 'MoonCancer',
      rarity: 5,
      np_color: 'buster',
      is_support: true,
      is_grand: false,
      ce_name: '迦勒底下午茶时光',
      bond_ce_name: '',
      reward_ce_name: '',
      ce_cost: 0,
    },
    {
      slot: 3,
      sn: '2800100',
      name: '奥伯龙',
      servant_class: 'Pretender',
      rarity: 5,
      np_color: 'buster',
      is_support: false,
      is_grand: false,
      ce_name: '迦勒底午餐时光',
      bond_ce_name: '',
      reward_ce_name: '',
      ce_cost: 12,
    },
    {
      slot: 4,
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
    },
    {
      slot: 5,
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
    },
    {
      slot: 6,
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
    },
  ];
}

export function createDefaultBattlePlan(): BattlePlan {
  return {
    name: '摩根+公主+奥伯龙 3T',
    waves: [
      {
        turns: [
          {
            actions: [
              { kind: 'servant_skill', servant: 1, skill: 2, targets: ['servant_2'] },
              { kind: 'servant_skill', servant: 3, skill: 1, targets: [] },
              { kind: 'servant_skill', servant: 3, skill: 2, targets: ['servant_2'] },
              { kind: 'attack', nps: [2], cards_before_np: 0 },
            ],
          },
        ],
      },
      {
        turns: [
          {
            actions: [
              { kind: 'servant_skill', servant: 2, skill: 2, targets: [] },
              { kind: 'servant_skill', servant: 2, skill: 3, targets: [] },
              { kind: 'attack', nps: [2], cards_before_np: 0 },
            ],
          },
        ],
      },
      {
        turns: [
          {
            actions: [
              { kind: 'servant_skill', servant: 1, skill: 1, targets: [] },
              { kind: 'servant_skill', servant: 3, skill: 3, targets: ['servant_1'] },
              { kind: 'attack', nps: [1], cards_before_np: 0 },
            ],
          },
        ],
      },
    ],
  };
}

export function createDefaultPreset(): PresetConfig {
  return {
    id: 'default-3t',
    name: '摩根+公主+奥伯龙 3T',
    description: '标准 3T 速刷配置（支持可视化编排或从剧本工坊一键导入）',
    battle_mode: 'normal',
    grand_class: '',
    master_equip_name: '决战用迦勒底制服',
    team_slots: createEmptyTeamSlots(),
    plan_source_type: 'visual',
    plan_source: 'b2gh25,#,ef5,#,ai14',
    plan: createDefaultBattlePlan(),
    support: {
      mode: 'preferred',
      support_class: 'extra',
      also_check_all: false,
      servants: [],
      craft_essences: [],
      mlb_only: true,
      mlb_mode: 'mlb_only',
      servant_names: ['Archetype: Earth', '爱尔奎特·布伦史塔德'],
      np_names: [],
      ascension_portraits: [],
      min_class_score: 62,
      min_grand_score: 0,
      min_append_levels: [0, 0, 0, 0, 0],
      friends_only: false,
      skill_max: [false, false, false],
      min_skill_levels: [0, 0, 0],
      swipes_per_update: 25,
      max_updates: 5,
      refresh_cooldown_sec: 10,
      fallback: 'manual',
      min_np_level: 5,
      min_servant_level: 120,
      append_skill_max: [false, false, false, false, false],
      grand_servant: false,
      grand_bond_ce_effect: 'ignore',
      require_both_normal_and_reward_ce: false,
    },
    refill: {
      allowed_apples: [],
      max_apples: 0,
      allow_saint_quartz: false,
      allow_fallback: true,
    },
    max_runs: 1,
    teapot_mode: 'off',
    max_teapots: 0,
    storm_pod_mode: 'off',
    max_storm_pods: 0,
    stop_on_max_bond: true,
    stop_on_bond_9: false,
    bond_9_min_next_exp: 200000,
    ignore_bond_slots: [1],
    skill_confirmation: false,
    auto_disable_skill_confirm: true,
    close_repeat_on_stop: true,
    auto_enter_last_quest: true,
    anomaly_guard_enabled: true,
    stuck_timeout_sec: 60,
    jitter_px: 0,
    jitter_sec: 0,
    no_speedup_tap: false,
    updated_at: '',
  };
}

export function normalizePreset(preset: PresetConfig): PresetConfig {
  const slots =
    preset.team_slots && preset.team_slots.length === 6
      ? preset.team_slots
      : Array.from({ length: 6 }, (_, i) => {
          const existing = preset.team_slots?.find((s) => s.slot === i + 1);
          return (
            existing ?? {
              slot: i + 1,
              sn: '',
              name: '',
              servant_class: '',
              rarity: 5,
              np_color: null,
              is_support: i === 1 && !(preset.team_slots ?? []).some((s) => s.is_support),
              is_grand: false,
              ce_name: '',
              bond_ce_name: '',
              reward_ce_name: '',
              ce_cost: 0,
            }
          );
        });
  return {
    ...preset,
    battle_mode: preset.battle_mode || (preset.support.grand_servant ? 'grand_single' : 'normal'),
    grand_class: preset.grand_class ?? '',
    master_equip_name: preset.master_equip_name || '决战用迦勒底制服',
    team_slots: slots,
  };
}
