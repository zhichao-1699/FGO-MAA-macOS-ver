export type ToggleMode = 'ignore' | 'on' | 'off';
export type MlbFilterMode = 'any' | 'mlb_only' | 'non_mlb_only';
export type GrandBondCeEffect = 'ignore' | 'default' | 'np_50';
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

export interface BattleAction {
  kind?: string;
  servant?: number;
  skill?: number;
  targets?: string[];
  target?: string | null;
  enemy?: number;
  nps?: number[];
  starting?: number;
  sub?: number;
  effect?: string;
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
  plan_source_type: 'chaldea_url' | 'fga_cmd' | 'yaml' | 'json';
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

export function createDefaultPreset(): PresetConfig {
  return {
    id: 'default-3t',
    name: '摩根+公主+奥伯龙 3T',
    description: '标准 3T 速刷配置（支持直接替换为 Chaldea Laplace 分享链接）',
    plan_source_type: 'fga_cmd',
    plan_source: 'b2gh25,#,ef5,#,ai14',
    plan: null,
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
