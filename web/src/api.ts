import type {
  AnomalyFileInfo,
  BondCeCatalogItem,
  BondOptimizerRequest,
  BondTeamRecommendation,
  CeCaptureResponse,
  CeCatalogEntry,
  CeTemplateItem,
  CommandCodeCatalogItem,
  GameLaunchStatus,
  MasterEquipCatalogItem,
  OwnedServantRecord,
  PlanImportResponse,
  PresetConfig,
  RosterResponse,
  RunSettings,
  RunStateSnapshot,
  ServantCatalogItem,
  SessionRecord,
  StatusResponse,
  StorageInfo,
  StorageMigrateResponse,
  StoragePickFolderResponse,
  TaskPluginInfo,
  WebEventMessage,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail ?? JSON.stringify(body);
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export interface ServantSearchParams {
  q?: string;
  servant_class?: string;
  rarity?: number | null;
  owned_only?: boolean;
  bond_min?: number | null;
  bond_max?: number | null;
  bond_capped?: boolean | null;
  form_category?: string;
  sort?: 'id_asc' | 'id_desc' | 'bond_desc' | 'bond_asc' | 'bond_next_asc' | 'featured' | 'rarity';
  offset?: number;
  limit?: number;
}

export const api = {
  getStatus: () => requestJson<StatusResponse>('/api/status'),
  getStorageInfo: () => requestJson<StorageInfo>('/api/system/storage'),
  pickStorageFolder: () =>
    requestJson<StoragePickFolderResponse>('/api/system/storage/pick-folder', {
      method: 'POST',
    }),
  migrateStorage: (payload: {
    mode: 'default' | 'custom';
    target_dir?: string;
    strategy?: 'auto' | 'migrate' | 'switch_only';
  }) =>
    requestJson<StorageMigrateResponse>('/api/system/storage/migrate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getEvents: (limit = 100) => requestJson<WebEventMessage[]>(`/api/events?limit=${limit}`),
  getRunSettings: () => requestJson<RunSettings>('/api/run-settings'),
  saveRunSettings: (settings: RunSettings) =>
    requestJson<RunSettings>('/api/run-settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    }),
  startRun: (payload: {
    preset_id?: string;
    config?: PresetConfig;
    run_settings?: RunSettings;
    entry?: string;
  }) =>
    requestJson<RunStateSnapshot>('/api/run/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stopRun: (mode: 'soft' | 'hard') =>
    requestJson<RunStateSnapshot>('/api/run/stop', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    }),
  importPlan: (source_type: string, content: string) =>
    requestJson<PlanImportResponse>('/api/plans/import', {
      method: 'POST',
      body: JSON.stringify({ source_type, content }),
    }),
  searchServants: (q = '', limit = 30) =>
    requestJson<ServantCatalogItem[]>(
      `/api/catalog/servants?q=${encodeURIComponent(q)}&limit=${limit}`
    ),
  searchServantsPaged: async (
    params: ServantSearchParams
  ): Promise<{ items: ServantCatalogItem[]; total: number }> => {
    const qs = new URLSearchParams();
    if (params.q) qs.set('q', params.q);
    if (params.servant_class && params.servant_class !== '全部') {
      qs.set('servant_class', params.servant_class);
    }
    if (params.rarity !== undefined && params.rarity !== null) {
      qs.set('rarity', String(params.rarity));
    }
    if (params.owned_only) qs.set('owned_only', 'true');
    if (params.bond_min !== undefined && params.bond_min !== null) {
      qs.set('bond_min', String(params.bond_min));
    }
    if (params.bond_max !== undefined && params.bond_max !== null) {
      qs.set('bond_max', String(params.bond_max));
    }
    if (params.bond_capped !== undefined && params.bond_capped !== null) {
      qs.set('bond_capped', params.bond_capped ? 'true' : 'false');
    }
    if (params.form_category) qs.set('form_category', params.form_category);
    if (params.sort) qs.set('sort', params.sort);
    qs.set('offset', String(params.offset ?? 0));
    qs.set('limit', String(params.limit ?? 20));
    const res = await fetch(`/api/catalog/servants?${qs.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const total = Number(res.headers.get('X-Total-Count') ?? '0');
    const items = (await res.json()) as ServantCatalogItem[];
    return { items, total: total || items.length };
  },
  getServantBySn: (sn: string) =>
    requestJson<ServantCatalogItem[]>(
      `/api/catalog/servants?sn=${encodeURIComponent(sn)}&limit=1`
    ),
  listMasterEquips: () => requestJson<MasterEquipCatalogItem[]>('/api/catalog/master-equips'),
  listCommandCodes: (q = '', limit = 250) =>
    requestJson<CommandCodeCatalogItem[]>(
      `/api/catalog/command-codes?q=${encodeURIComponent(q)}&limit=${limit}`
    ),
  expandNames: (servant_names: string[], np_names: string[] = [], exact = false) =>
    requestJson<{ expanded: string[] }>('/api/support/expand-names', {
      method: 'POST',
      body: JSON.stringify({ servant_names, np_names, exact }),
    }),
  listCeTemplates: () => requestJson<CeTemplateItem[]>('/api/support/ce-templates'),
  searchCeCatalog: (q = '', limit = 20) =>
    requestJson<CeCatalogEntry[]>(
      `/api/support/ce-catalog?q=${encodeURIComponent(q)}&limit=${limit}`
    ),
  autoFetchCeTemplate: (payload: { name: string; atlas_id?: number; save_name?: string }) =>
    requestJson<CeTemplateItem>('/api/support/ce-templates/auto-fetch', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  captureSupportForCe: () =>
    requestJson<CeCaptureResponse>('/api/support/ce-templates/capture', { method: 'POST' }),
  detectUploadForCe: (image_base64: string) =>
    requestJson<CeCaptureResponse>('/api/support/ce-templates/detect-upload', {
      method: 'POST',
      body: JSON.stringify({ image_base64 }),
    }),
  createCustomCeTemplate: (payload: {
    name: string;
    image_base64: string;
    x: number;
    y: number;
    w: number;
    h: number;
    auto_inset: boolean;
  }) =>
    requestJson<CeTemplateItem>('/api/support/ce-templates/create', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteCustomCeTemplate: (name: string) =>
    requestJson<{ deleted: boolean }>(`/api/support/ce-templates/${encodeURIComponent(name)}`, {
      method: 'DELETE',
    }),
  launchGame: () => requestJson<GameLaunchStatus>('/api/device/launch-game', { method: 'POST' }),
  getLaunchStatus: () => requestJson<GameLaunchStatus>('/api/device/launch-status'),
  listPresets: () => requestJson<PresetConfig[]>('/api/presets'),
  savePreset: (preset: PresetConfig) =>
    requestJson<PresetConfig>('/api/presets', {
      method: 'POST',
      body: JSON.stringify(preset),
    }),
  deletePreset: (id: string) =>
    requestJson<{ deleted: boolean }>(`/api/presets/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),
  getRoster: () => requestJson<RosterResponse>('/api/roster'),
  saveRosterServant: (record: OwnedServantRecord) =>
    requestJson<OwnedServantRecord>(`/api/roster/servants/${encodeURIComponent(record.sn)}`, {
      method: 'PUT',
      body: JSON.stringify(record),
    }),
  importChaldeaRoster: (data: unknown, mode: 'merge' | 'overwrite' = 'merge') =>
    requestJson<{
      imported: number;
      owned_count: number;
      bond_ces_imported?: number;
      purged_legacy?: number;
      cleared_previous?: number;
      mode?: 'merge' | 'overwrite';
    }>('/api/roster/import-chaldea', {
      method: 'POST',
      body: JSON.stringify({ data, mode }),
    }),
  importCaptureRoster: async (
    payload: File | string,
    mode: 'merge' | 'overwrite' = 'merge'
  ): Promise<{
    imported: number;
    owned_count: number;
    grand_count?: number;
    bond_points_count?: number;
    bond_ces_imported?: number;
    skipped_unknown_count?: number;
    skipped_unknown_sns?: string[];
    purged_legacy?: number;
    cleared_previous?: number;
    mode?: 'merge' | 'overwrite';
  }> => {
    const res = await fetch(`/api/roster/import-capture?mode=${encodeURIComponent(mode)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain; charset=utf-8' },
      body: payload,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        detail = body.detail ?? JSON.stringify(body);
      } catch {
        // ignore non-json error bodies
      }
      throw new Error(detail);
    }
    return await res.json();
  },
  importAutoRoster: async (
    payload: File | string,
    mode: 'merge' | 'overwrite' = 'merge'
  ): Promise<{
    detected_format: 'fgo_capture' | 'chaldea';
    imported: number;
    owned_count: number;
    grand_count?: number;
    bond_points_count?: number;
    bond_ces_imported?: number;
    skipped_unknown_count?: number;
    skipped_unknown_sns?: string[];
    purged_legacy?: number;
    cleared_previous?: number;
    mode?: 'merge' | 'overwrite';
  }> => {
    const res = await fetch(`/api/roster/import-auto?mode=${encodeURIComponent(mode)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain; charset=utf-8' },
      body: payload,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        detail = body.detail ?? JSON.stringify(body);
      } catch {
        // ignore non-json error bodies
      }
      throw new Error(detail);
    }
    return await res.json();
  },
  clearRoster: (resetBondCes = false) =>
    requestJson<{ cleared: number; reset_bond_ces: boolean }>(
      `/api/roster/servants?reset_bond_ces=${resetBondCes ? 'true' : 'false'}`,
      { method: 'DELETE' }
    ),
  bondUpServant: (sn: string, delta = 1) =>
    requestJson<OwnedServantRecord>(
      `/api/roster/bond-up/${encodeURIComponent(sn)}?delta=${delta}`,
      { method: 'POST' }
    ),
  listBondCes: () => requestJson<BondCeCatalogItem[]>('/api/roster/bond-ces'),
  saveBondCes: (items: { ce_id: string; owned: boolean; mlb: boolean; count: number }[]) =>
    requestJson<BondCeCatalogItem[]>('/api/roster/bond-ces', {
      method: 'PUT',
      body: JSON.stringify(items),
    }),
  syncAtlasCatalog: () =>
    requestJson<{ synced_count: number; total_servants?: number; source: string }>(
      '/api/catalog/sync-atlas',
      {
        method: 'POST',
      }
    ),
  optimizeBond: (req: BondOptimizerRequest) =>
    requestJson<{ recommendations: BondTeamRecommendation[] }>('/api/optimizer/bond', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  listSessions: (limit = 20) => requestJson<SessionRecord[]>(`/api/stats/sessions?limit=${limit}`),
  listTasks: () => requestJson<TaskPluginInfo[]>('/api/tasks'),
  dryRunTask: (task_name: string, params: Record<string, unknown>) =>
    requestJson<Record<string, unknown>>('/api/tasks/dry-run', {
      method: 'POST',
      body: JSON.stringify({ task_name, params }),
    }),
  listAnomalies: () => requestJson<AnomalyFileInfo[]>('/api/anomalies'),
};

export function connectEventsWs(
  onInit: (state: RunStateSnapshot, events: WebEventMessage[]) => void,
  onEvent: (event: WebEventMessage) => void,
  onConnectionChange: (online: boolean) => void
): () => void {
  let closed = false;
  let ws: WebSocket | null = null;
  let timer: number | null = null;

  const open = () => {
    if (closed) return;
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${proto}//${window.location.host}/ws/events`);
    ws.onopen = () => onConnectionChange(true);
    ws.onclose = () => {
      onConnectionChange(false);
      if (!closed) {
        timer = window.setTimeout(open, 2000);
      }
    };
    ws.onerror = () => ws?.close();
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'init') {
          onInit(msg.state, msg.events ?? []);
        } else if (typeof msg.seq === 'number') {
          onEvent(msg as WebEventMessage);
        }
      } catch {
        // ignore malformed frames
      }
    };
  };

  open();
  return () => {
    closed = true;
    if (timer !== null) window.clearTimeout(timer);
    ws?.close();
  };
}
