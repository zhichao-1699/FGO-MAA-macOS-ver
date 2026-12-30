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
  grand_normal_ces?: string[];
  grand_reward_ces?: string[];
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
  enabled: boolean;
  preferred_apples: AppleKind[];
  max_apples: number;
  allow_saint_quartz: boolean;
  allow_fallback: boolean;
  max_scrolls?: number;
}

/** Independent farming/session settings, decoupled from saved formation presets. */
export interface RunSettings {
  refill: RefillPolicy;
  max_runs: number;
  drain_remaining_ap: boolean;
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
  card_click_delay_sec: number;
  jitter_px: number;
  jitter_sec: number;
  no_speedup_tap: boolean;
  playtools_port?: number | null;
}

export interface TeamSlotConfig {
  slot: number;
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  np_color?: string | null;
  avatar_url?: string;
  is_support: boolean;
  is_grand: boolean;
  ce_name: string;
  ce_candidates?: string[];
  bond_ce_name: string;
  grand_bond_ce_effect: GrandBondCeEffect;
  reward_ce_name: string;
  reward_ce_candidates?: string[];
  ce_cost: number;
}

export interface CardSlotRule {
  rule_type: 'np' | 'card' | 'any';
  np_slots: number[];
  card_patterns: string[];
  crit_threshold: number;
  crit_op: 'ge' | 'le';
  command_codes: string[];
}

export interface CardStrategy {
  name: string;
  slot1: CardSlotRule;
  slot2: CardSlotRule;
  slot3: CardSlotRule;
  color_first: boolean;
  breakpoints: [boolean, boolean];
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
  six_enemy_layout?: boolean;
  nps?: number[];
  cards_before_np?: number;
  starting?: number;
  sub?: number;
  effect?: 'np_charge' | 'heal' | 'revive';
  spell?: number;
}

export interface TurnPlan {
  actions: BattleAction[];
  card_strategies?: CardStrategy[];
  card_priority?: Record<string, unknown> | null;
}

export interface WavePlan {
  turns: TurnPlan[];
  extra_card_strategies?: CardStrategy[];
}

export interface BattlePlan {
  name: string;
  waves: WavePlan[];
  party?: number | null;
  default_card_priority?: Record<string, unknown>;
}

/** Pure formation + support + battle script preset (no farming run counts or apples). */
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
  updated_at: string;
}

export interface StorageInfo {
  framework_root: string;
  master_db_dir: string;
  bundled_master_db_dir?: string;
  master_cache_dir?: string;
  master_db_ready: boolean;
  master_meta: {
    schema_version?: number;
    built_at?: string;
    source?: string;
    servant_count?: number;
    master_equip_count?: number;
    command_code_count?: number;
    equip_count?: number;
    multi_form_profile_count?: number;
    multi_form_summary?: {
      distinct_kit_by_name?: number;
      distinct_kit_by_np?: number;
      same_kit_multi_name?: number;
    };
  };
  user_data_dir: string;
  default_user_data_dir?: string;
  storage_configured?: boolean;
  needs_storage_setup?: boolean;
  has_existing_default_data?: boolean;
  files: {
    roster_db: string;
    presets_json: string;
    run_settings_json: string;
    telemetry_db: string;
    log_dir: string;
  };
  migrated_legacy_files: string[];
}

export interface StoragePickFolderResponse {
  cancelled: boolean;
  path: string;
  resolved_user_data_dir: string;
}

export interface StorageMigrateResponse {
  migrated: boolean;
  adopted_existing?: boolean;
  source_dir: string;
  target_dir: string;
  copied_files: number;
  backup_dir?: string;
  storage: StorageInfo;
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
  distinguish_by: 'none' | 'name' | 'np';
  kit_summary: string;
}

export interface ServantCatalogItem {
  sn: string;
  collection_no?: number;
  name: string;
  servant_class: string;
  rarity: number;
  cost: number;
  np_color: string | null;
  np_names: string[];
  avatar_url: string;
  aliases: string[];
  skill_names: string[];
  skill_icons: string[];
  skill_target_kinds: string[];
  forms: ServantFormInfo[];
  has_distinct_kits: boolean;
  form_category: 'normal' | 'same_kit_multi_name' | 'distinct_kit_by_np' | 'distinct_kit_by_name' | string;
  owned: boolean;
  bond_level: number;
  bond_capped: boolean;
  bond_points?: number;
  bond_limit?: number;
  bond_to_next?: number | null;
}

export interface MasterEquipCatalogItem {
  sn: string;
  name: string;
  icon_url: string;
  skill_names: string[];
  skill_icons: string[];
  skill_target_kinds: string[];
  has_order_change: boolean;
}

export interface CommandCodeCatalogItem {
  id: string;
  name: string;
  rarity: number;
  icon_url: string;
}

export interface OwnedServantRecord {
  sn: string;
  collection_no?: number;
  name: string;
  servant_class: string;
  rarity: number;
  cost: number;
  owned: boolean;
  level: number;
  np_level: number;
  bond_level: number;
  bond_capped: boolean;
  bond_points?: number;
  bond_limit?: number;
  bond_growth?: number[];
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
  atlas_id: number;
  icon_url: string;
  bonus_percent: number;
  bonus_flat: number;
  non_mlb_percent: number;
  non_mlb_flat: number;
  required_traits: string[];
  required_all_traits: string[];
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
  slot_assignments: Record<number, string>;
  support_slot: number;
  locked_ce_costs: Record<string, number>;
  locked_ce_names: Record<string, string>;
  locked_ce_ids: Record<string, string>;
  locked_reward_ce_ids?: Record<string, string>;
  excluded_servant_sns: string[];
  excluded_bond_levels: number[];
  exclude_capped_servants?: boolean;
  max_bond_level: number;
  capped_bond_levels: number[];
  capped_servant_sns: string[];
  uncapped_servant_sns?: string[];
  only_owned: boolean;
  support_ce_auto?: boolean;
  support_ce_id?: string;
  support_bond_bonus_pct: number;
  support_bond_bonus_flat: number;
  support_required_traits: string[];
  support_second_ce_auto?: boolean;
  support_second_ce_id?: string;
  support_second_ce_bonus_pct: number;
  support_second_ce_bonus_flat: number;
  support_second_ce_required_traits: string[];
  grand_servant_sns: string[];
  enable_frontline_bonus: boolean;
  enable_bond15_bonus: boolean;
  part2_main_quest_mash: boolean;
  mash_paladin_cost: boolean;
  prefer_lower_bond: boolean;
  top_k: number;
}

export interface EquivalentServantOption {
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  servant_cost: number;
  bond_level: number;
  is_grand: boolean;
  recommended_form?: string;
}

export interface EquivalentCeOption {
  ce_id: string;
  name: string;
  cost: number;
  atk_max: number;
}

export interface EquivalentCeSwap {
  target_ce_ids: string[];
  target_ce_names: string[];
  alternative_ces: EquivalentCeOption[];
}

export interface EquivalentSupportPair {
  support_ce_id: string;
  support_ce_name: string;
  support_second_ce_id: string;
  support_second_ce_name: string;
}

export interface FrontBackSwapGroup {
  front_slots: number[];
  front_names: string[];
  back_slots: number[];
  back_names: string[];
}

export interface BondTeamSlotResult {
  slot: number;
  party_slot: number;
  is_frontline: boolean;
  sn: string;
  name: string;
  servant_class: string;
  rarity: number;
  servant_cost: number;
  bond_level: number;
  is_capped: boolean;
  is_locked: boolean;
  is_grand: boolean;
  locked_ce_cost: number;
  locked_ce_id: string;
  locked_ce_name: string;
  assigned_ce_ids: string[];
  assigned_ce_names: string[];
  reward_ce_id?: string;
  reward_ce_name?: string;
  ce_cost: number;
  ce_bonus_percent: number;
  party_bonus_percent: number;
  bonus_percent: number;
  bonus_flat: number;
  bond_gain: number;
  matched_traits: string[];
  recommended_form?: string;
  equivalent_servants?: EquivalentServantOption[];
}

export interface BondTeamRecommendation {
  rank: number;
  battle_mode: BattleMode;
  support_slot: number;
  support_ce_id?: string;
  support_ce_name?: string;
  support_second_ce_id?: string;
  support_second_ce_name?: string;
  total_cost: number;
  max_cost: number;
  total_bond_gain: number;
  avg_bonus_percent: number;
  total_bonus_flat: number;
  slots: BondTeamSlotResult[];
  notes: string[];
  equivalent_support_pairs?: EquivalentSupportPair[];
  equivalent_ce_swaps?: EquivalentCeSwap[];
  equivalent_front_back_swaps?: FrontBackSwapGroup[];
  merged_variant_count?: number;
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

export interface CeTemplateItem {
  name: string;
  source: 'builtin' | 'custom';
  category: 'bond' | 'combat' | 'qp' | 'custom' | string;
  image_url: string;
  official_name?: string;
  atlas_id?: number;
}

export interface CeCatalogEntry {
  id: number;
  collection_no: number;
  name: string;
  rarity: number;
  cost: number;
  type: string;
}

export interface DetectedCeBox {
  label: string;
  row_index: number;
  slot_kind: 'normal' | 'grand_normal' | 'grand_reward';
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface CeCaptureResponse {
  image_base64: string;
  width: number;
  height: number;
  detected_boxes: DetectedCeBox[];
}

export interface GameLaunchStatus {
  status: 'idle' | 'launching' | 'waiting_window' | 'advancing_boot' | 'entered_home' | 'error';
  message: string;
  entered_home: boolean;
  taps_sent: number;
  confirmations_clicked: number;
  matched_keyword: string;
}

/** Real CN FGO Bond CEs grouped for always-visible <select> menus. */
export const REWARD_CE_GROUPS: { group: string; options: { value: string; label: string }[] }[] = [
  {
    group: '通用',
    options: [{ value: '', label: '任意礼装' }],
  },
  {
    group: '20% 特性/职阶羁绊加成（国服实装）',
    options: [
      { value: '来自ＮＦＦ的爱', label: '来自ＮＦＦ的爱（兽科 +20%）' },
      { value: '迦勒底之晨', label: '迦勒底之晨（活在当下的人类 +20%）' },
      { value: '检查报告', label: '检查报告（秩序且善 +20%）' },
      { value: '手稿之翼', label: '手稿之翼（Caster +20%）' },
      { value: '秘密任务', label: '秘密任务（Rider +20%）' },
      { value: '至诚的一针', label: '至诚的一针（拥有灵衣 +20%）' },
      { value: '献给幸福的新娘', label: '献给幸福的新娘（秩序女性 +20%）' },
      { value: '异星之神', label: '异星之神（星之力或恶 +20%）' },
      { value: '迦勒底之人', label: '迦勒底之人（混沌且七骑士 +20%）' },
    ],
  },
  {
    group: '10% / 5% / +50 通用羁绊加成',
    options: [
      { value: '迦勒底午餐时光', label: '迦勒底午餐时光（全队 +10%）' },
      { value: '迦勒底午茶时光', label: '迦勒底午茶时光（自+5% / 助战+15%）' },
      { value: '名侦探芙尔摩斯', label: '名侦探芙尔摩斯（羁绊+5% & QP+5%）' },
      { value: '迦勒底晚餐时光', label: '迦勒底晚餐时光（羁绊+5% & 御主经验+5%）' },
      { value: '格兰·卡瓦洛', label: '格兰·卡瓦洛（羁绊+5% & 礼装经验+5%）' },
      { value: '无雪之夜过后', label: '无雪之夜过后（羁绊+5% & 友情+25）' },
      { value: '英灵肖像', label: '英灵肖像（Cost 5 固定 +50）' },
      { value: '英灵极点', label: '英灵极点（Cost 9 全队 +2%）' },
    ],
  },
];

/** Normal CE / Regular servant CE menu: Black Grail + common combat CEs + all real Bond CEs. */
export const NORMAL_CE_GROUPS: { group: string; options: { value: string; label: string }[] }[] = [
  {
    group: '常规 / 战斗礼装',
    options: [
      { value: '', label: '任意礼装' },
      { value: '黑之圣杯', label: '黑之圣杯（Cost 12 · 宝威+80%）' },
      { value: '万华镜', label: '万华镜（Cost 12 · NP+80%/100%）' },
      { value: '虚数魔术', label: '虚数魔术（Cost 9 · NP+75%）' },
      { value: '活动5★攻击/NP礼装', label: '活动 5★ 攻击/NP 礼装（Cost 12）' },
    ],
  },
  ...REWARD_CE_GROUPS.slice(1),
];

export function createEmptyCardSlotRule(): CardSlotRule {
  return {
    rule_type: 'any',
    np_slots: [],
    card_patterns: [],
    crit_threshold: 0,
    crit_op: 'ge',
    command_codes: [],
  };
}

export function createEmptyCardStrategy(index = 1): CardStrategy {
  return {
    name: `出卡策略 ${index}`,
    slot1: createEmptyCardSlotRule(),
    slot2: createEmptyCardSlotRule(),
    slot3: createEmptyCardSlotRule(),
    color_first: true,
    breakpoints: [false, false],
  };
}

export function createDefaultRunSettings(): RunSettings {
  return {
    refill: {
      enabled: true,
      preferred_apples: ['gold', 'silver', 'cobalt', 'bronze'],
      max_apples: 0,
      allow_saint_quartz: false,
      allow_fallback: true,
      max_scrolls: 2,
    },
    max_runs: 1,
    drain_remaining_ap: false,
    teapot_mode: 'ignore',
    max_teapots: 0,
    storm_pod_mode: 'ignore',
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
    card_click_delay_sec: 0.45,
    jitter_px: 0,
    jitter_sec: 0,
    no_speedup_tap: false,
    playtools_port: null,
  };
}

export function normalizeRunSettings(raw: Partial<RunSettings> | null | undefined): RunSettings {
  const def = createDefaultRunSettings();
  if (!raw) return def;
  const rawRefill = (raw.refill ?? {}) as Partial<RefillPolicy> & { allowed_apples?: AppleKind[] };
  const apples = Array.isArray(rawRefill.preferred_apples)
    ? rawRefill.preferred_apples
    : Array.isArray(rawRefill.allowed_apples)
      ? rawRefill.allowed_apples
      : def.refill.preferred_apples;
  const enabled = rawRefill.enabled ?? def.refill.enabled;
  return {
    ...def,
    ...raw,
    max_runs: Math.max(1, Number(raw.max_runs) || 1),
    drain_remaining_ap: Boolean(raw.drain_remaining_ap),
    card_click_delay_sec:
      typeof raw.card_click_delay_sec === 'number' && raw.card_click_delay_sec >= 0.1
        ? raw.card_click_delay_sec
        : def.card_click_delay_sec,
    refill: {
      enabled: Boolean(enabled),
      preferred_apples: enabled ? apples.filter((a) => a !== 'saint_quartz') : [],
      max_apples: rawRefill.max_apples ?? 0,
      allow_saint_quartz: false,
      allow_fallback: rawRefill.allow_fallback ?? true,
      max_scrolls: rawRefill.max_scrolls ?? 2,
    },
    ignore_bond_slots: Array.isArray(raw.ignore_bond_slots) ? raw.ignore_bond_slots : [],
    playtools_port:
      typeof raw.playtools_port === 'number' &&
      raw.playtools_port >= 1 &&
      raw.playtools_port <= 65535
        ? Math.trunc(raw.playtools_port)
        : null,
  };
}

/** Completely blank 6-slot team for new drafts / "全部清除" (no pre-filled servants or CEs). */
export function createBlankTeamSlots(): TeamSlotConfig[] {
  return [1, 2, 3, 4, 5, 6].map((slot) => ({
    slot,
    sn: '',
    name: '',
    servant_class: '',
    rarity: 5,
    np_color: null,
    avatar_url: '',
    is_support: slot === 2,
    is_grand: false,
    ce_name: '',
    bond_ce_name: '',
    grand_bond_ce_effect: 'ignore' as GrandBondCeEffect,
    reward_ce_name: '',
    ce_cost: 0,
  }));
}

export function createBlankBattlePlan(name = '空白 3T 剧本'): BattlePlan {
  return {
    name,
    waves: [
      { turns: [{ actions: [], card_strategies: [] }] },
      { turns: [{ actions: [], card_strategies: [] }] },
      { turns: [{ actions: [], card_strategies: [] }] },
    ],
  };
}

export function createBlankSupportPolicy(): SupportPolicy {
  return {
    mode: 'preferred',
    support_class: 'all',
    also_check_all: false,
    servants: [],
    craft_essences: [],
    grand_normal_ces: [],
    grand_reward_ces: [],
    mlb_only: true,
    mlb_mode: 'mlb_only',
    servant_names: [],
    np_names: [],
    ascension_portraits: [],
    min_class_score: 0,
    min_grand_score: 0,
    min_append_levels: [0, 0, 0, 0, 0],
    friends_only: false,
    skill_max: [false, false, false],
    min_skill_levels: [10, 10, 10],
    swipes_per_update: 25,
    max_updates: 5,
    refresh_cooldown_sec: 10,
    fallback: 'manual',
    min_np_level: 1,
    min_servant_level: 1,
    append_skill_max: [false, false, false, false, false],
    grand_servant: false,
    grand_bond_ce_effect: 'ignore',
    require_both_normal_and_reward_ce: false,
  };
}

export function createBlankPreset(id: string, name: string): PresetConfig {
  return {
    id,
    name,
    description: '',
    battle_mode: 'normal',
    grand_class: '',
    master_equip_name: '决战用迦勒底制服',
    team_slots: createBlankTeamSlots(),
    plan_source_type: 'visual',
    plan_source: '',
    plan: createBlankBattlePlan(name),
    support: createBlankSupportPolicy(),
    updated_at: '',
  };
}

/** Official FGO Grand Duel (冠位研钻战) class groups: 7 standard + 2 Extra groups (4 classes each). */
export const GRAND_EXTRA_1_CLASSES = ['Ruler', 'Avenger', 'MoonCancer', 'Shielder'] as const;
export const GRAND_EXTRA_2_CLASSES = ['AlterEgo', 'Foreigner', 'Pretender', 'Beast'] as const;

export const GRAND_CLASS_GROUPS: {
  value: string;
  label: string;
  shortLabel: string;
  classes: readonly string[];
  supportClass: SupportClass;
}[] = [
  { value: 'Saber', label: 'Saber（剑）', shortLabel: '剑', classes: ['Saber'], supportClass: 'saber' },
  { value: 'Archer', label: 'Archer（弓）', shortLabel: '弓', classes: ['Archer'], supportClass: 'archer' },
  { value: 'Lancer', label: 'Lancer（枪）', shortLabel: '枪', classes: ['Lancer'], supportClass: 'lancer' },
  { value: 'Rider', label: 'Rider（骑）', shortLabel: '骑', classes: ['Rider'], supportClass: 'rider' },
  { value: 'Caster', label: 'Caster（术）', shortLabel: '术', classes: ['Caster'], supportClass: 'caster' },
  { value: 'Assassin', label: 'Assassin（杀）', shortLabel: '杀', classes: ['Assassin'], supportClass: 'assassin' },
  { value: 'Berserker', label: 'Berserker（狂）', shortLabel: '狂', classes: ['Berserker'], supportClass: 'berserker' },
  {
    value: 'Extra I',
    label: 'Extra Ⅰ（裁 / 仇 / 月 / 盾）',
    shortLabel: 'EX1',
    classes: GRAND_EXTRA_1_CLASSES,
    supportClass: 'extra',
  },
  {
    value: 'Extra II',
    label: 'Extra Ⅱ（丑 / 降 / 伪 / 兽）',
    shortLabel: 'EX2',
    classes: GRAND_EXTRA_2_CLASSES,
    supportClass: 'extra',
  },
];

export function expandGrandClassGroup(group: string): string[] {
  const norm = group.trim().toLowerCase().replace(/\s+/g, '');
  if (!norm || norm === 'all' || norm === '全部') return [];
  if (norm === 'extrai' || norm === 'extra1' || norm === 'extra_1' || norm === 'ex1') {
    return [...GRAND_EXTRA_1_CLASSES];
  }
  if (norm === 'extraii' || norm === 'extra2' || norm === 'extra_2' || norm === 'ex2') {
    return [...GRAND_EXTRA_2_CLASSES];
  }
  if (norm === 'extra') {
    return [...GRAND_EXTRA_1_CLASSES, ...GRAND_EXTRA_2_CLASSES];
  }
  return [group.trim()];
}

export function isServantClassAllowed(
  servantClass: string,
  restriction: string | string[]
): boolean {
  if (!servantClass) return true;
  const groups = Array.isArray(restriction) ? restriction : restriction ? [restriction] : [];
  if (groups.length === 0) return true;
  const allowed = new Set(
    groups.flatMap((g) => expandGrandClassGroup(g)).map((c) => c.toLowerCase())
  );
  if (allowed.size === 0) return true;
  return allowed.has(servantClass.toLowerCase());
}

export function grandClassShortLabel(group: string): string {
  const hit = GRAND_CLASS_GROUPS.find((g) => g.value.toLowerCase() === group.toLowerCase());
  return hit ? hit.shortLabel : group.slice(0, 4);
}

/** Authoritative FGO JP Master Level -> Max Party Cost mapping (Mooncell verified, Lv.1–200). */
export const JP_COST_MIN_MASTER_LEVEL: Record<number, number> = {
  56: 1, 57: 3, 58: 5, 59: 7, 60: 9, 61: 11, 62: 13, 63: 15, 64: 17, 65: 19,
  66: 21, 67: 23, 68: 25, 69: 27, 70: 29, 71: 31, 72: 33, 73: 35, 74: 37, 75: 39,
  76: 41, 77: 43, 78: 45, 79: 47, 80: 49, 81: 51, 82: 53, 83: 55, 84: 57, 85: 59,
  86: 61, 87: 63, 88: 65, 89: 67, 90: 69, 91: 71, 92: 73, 93: 75, 94: 77, 95: 79,
  96: 81, 97: 83, 98: 85, 99: 87, 100: 89, 101: 92, 102: 95, 103: 98, 104: 101,
  105: 104, 106: 107, 107: 111, 108: 115, 109: 119, 110: 123, 111: 127,
  112: 140, 113: 150, 114: 160, 115: 170, 116: 180, 117: 190, 118: 200,
};

export function describeMinMasterLevelForCost(cost: number): {
  text: string;
  overCap: boolean;
} {
  if (cost <= 56) return { text: '至少御主 Lv.1', overCap: false };
  if (cost > 118) return { text: '超出日服上限（Lv.200 = Cost 118）', overCap: true };
  const lv = JP_COST_MIN_MASTER_LEVEL[Math.floor(cost)];
  if (lv !== undefined) {
    return { text: `至少需御主 Lv.${lv}`, overCap: false };
  }
  return { text: '', overCap: false };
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
      avatar_url: 'https://static.atlasacademy.io/CN/Faces/f_7040000.png',
      is_support: false,
      is_grand: false,
      ce_name: '黑之圣杯',
      bond_ce_name: '',
      grand_bond_ce_effect: 'ignore',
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
      avatar_url: 'https://static.atlasacademy.io/CN/Faces/f_23005000.png',
      is_support: true,
      is_grand: false,
      ce_name: '迦勒底午茶时光',
      bond_ce_name: '',
      grand_bond_ce_effect: 'ignore',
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
      avatar_url: 'https://static.atlasacademy.io/CN/Faces/f_28001000.png',
      is_support: false,
      is_grand: false,
      ce_name: '迦勒底午餐时光',
      bond_ce_name: '',
      grand_bond_ce_effect: 'ignore',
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
      avatar_url: '',
      is_support: false,
      is_grand: false,
      ce_name: '',
      bond_ce_name: '',
      grand_bond_ce_effect: 'ignore',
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
      avatar_url: '',
      is_support: false,
      is_grand: false,
      ce_name: '',
      bond_ce_name: '',
      grand_bond_ce_effect: 'ignore',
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
      avatar_url: '',
      is_support: false,
      is_grand: false,
      ce_name: '',
      bond_ce_name: '',
      grand_bond_ce_effect: 'ignore',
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
            card_strategies: [],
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
            card_strategies: [],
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
            card_strategies: [],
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
    description: '标准 3T 速刷配置',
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
      craft_essences: ['迦勒底午茶时光'],
      grand_normal_ces: ['迦勒底午茶时光'],
      grand_reward_ces: [],
      mlb_only: true,
      mlb_mode: 'mlb_only',
      servant_names: ['Archetype: Earth', '爱尔奎特·布伦史塔德'],
      np_names: ['空想具现化'],
      ascension_portraits: [],
      min_class_score: 62,
      min_grand_score: 0,
      min_append_levels: [0, 0, 0, 0, 0],
      friends_only: false,
      skill_max: [false, false, false],
      min_skill_levels: [10, 10, 10],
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
    updated_at: '',
  };
}

export function normalizePreset(preset: PresetConfig): PresetConfig {
  const slots =
    preset.team_slots && preset.team_slots.length === 6
      ? preset.team_slots.map((s, i) => ({
          ...s,
          slot: i + 1,
          avatar_url: s.avatar_url ?? '',
          grand_bond_ce_effect: s.grand_bond_ce_effect ?? 'ignore',
        }))
      : Array.from({ length: 6 }, (_, i) => {
          const existing = preset.team_slots?.find((s) => s.slot === i + 1);
          return existing
            ? {
                ...existing,
                slot: i + 1,
                avatar_url: existing.avatar_url ?? '',
                grand_bond_ce_effect: existing.grand_bond_ce_effect ?? 'ignore',
              }
            : {
                slot: i + 1,
                sn: '',
                name: '',
                servant_class: '',
                rarity: 5,
                np_color: null,
                avatar_url: '',
                is_support: i === 1 && !(preset.team_slots ?? []).some((s) => s.is_support),
                is_grand: false,
                ce_name: '',
                bond_ce_name: '',
                grand_bond_ce_effect: 'ignore' as GrandBondCeEffect,
                reward_ce_name: '',
                ce_cost: 0,
              };
        });
  const battleMode = preset.battle_mode || (preset.support.grand_servant ? 'grand_single' : 'normal');
  const supportSlot = slots.find((s) => s.is_support);
  const cleanCe = (val?: string) => {
    const t = (val ?? '').trim();
    return t && !t.includes('活动') ? t : '';
  };
  const normNormalList = Array.from(
    new Set(
      [
        ...(preset.support.grand_normal_ces ?? []),
        ...(supportSlot?.ce_candidates ?? []),
        cleanCe(supportSlot?.ce_name),
      ]
        .map(cleanCe)
        .filter(Boolean)
    )
  );
  const normRewardList = Array.from(
    new Set(
      [
        ...(preset.support.grand_reward_ces ?? []),
        ...(supportSlot?.reward_ce_candidates ?? []),
        cleanCe(supportSlot?.reward_ce_name),
      ]
        .map(cleanCe)
        .filter(Boolean)
    )
  );
  const mergedCraftEssences =
    battleMode !== 'normal'
      ? Array.from(
          new Set([
            ...normNormalList,
            ...normRewardList,
            ...(preset.support.craft_essences ?? []).map(cleanCe).filter(Boolean),
          ])
        )
      : (preset.support.craft_essences ?? []).length > 0
        ? Array.from(new Set((preset.support.craft_essences ?? []).map(cleanCe).filter(Boolean)))
        : normNormalList;

  return {
    id: preset.id,
    name: preset.name,
    description: preset.description ?? '',
    battle_mode: battleMode,
    grand_class: preset.grand_class ?? '',
    master_equip_name: preset.master_equip_name || '决战用迦勒底制服',
    team_slots: slots,
    plan_source_type: preset.plan_source_type ?? 'visual',
    plan_source: preset.plan_source ?? '',
    plan: preset.plan ?? null,
    support: {
      ...preset.support,
      craft_essences: mergedCraftEssences,
      grand_normal_ces: normNormalList,
      grand_reward_ces: normRewardList,
    },
    updated_at: preset.updated_at ?? '',
  };
}
