import type {
  AnomalyFileInfo,
  BondCeCatalogItem,
  BondOptimizerRequest,
  BondTeamRecommendation,
  CommandCodeCatalogItem,
  MasterEquipCatalogItem,
  OwnedServantRecord,
  PlanImportResponse,
  PresetConfig,
  RosterResponse,
  RunStateSnapshot,
  ServantCatalogItem,
  SessionRecord,
  StatusResponse,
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

export const api = {
  getStatus: () => requestJson<StatusResponse>('/api/status'),
  getEvents: (limit = 100) => requestJson<WebEventMessage[]>(`/api/events?limit=${limit}`),
  startRun: (payload: { preset_id?: string; config?: PresetConfig; entry?: string }) =>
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
  importChaldeaRoster: (data: unknown) =>
    requestJson<{ imported: number; owned_count: number }>('/api/roster/import-chaldea', {
      method: 'POST',
      body: JSON.stringify({ data }),
    }),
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
    requestJson<{ synced_count: number; source: string }>('/api/catalog/sync-atlas', {
      method: 'POST',
    }),
  optimizeBond: (req: BondOptimizerRequest) =>
    requestJson<{ recommendations: BondTeamRecommendation[] }>('/api/optimizer/bond', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  listSessions: (limit = 20) => requestJson<SessionRecord[]>(`/api/stats/sessions?limit=${limit}`),
  listTasks: () => requestJson<TaskPluginInfo[]>('/api/tasks'),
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
