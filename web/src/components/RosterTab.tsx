import {
  AlertTriangle,
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  Check,
  CloudDownload,
  Crown,
  Database,
  FileCode2,
  Heart,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import type { OwnedServantRecord, RosterResponse } from '../types';
import { loadPersisted, savePersisted } from '../utils/persist';
import { BondDetailModal, computeServantBondToNext } from './BondDetailModal';

interface Props {
  onNotify: (msg: string, isError?: boolean) => void;
}

const CLASS_TABS: { value: string; label: string }[] = [
  { value: '全部', label: '全部' },
  { value: 'Saber', label: '剑' },
  { value: 'Archer', label: '弓' },
  { value: 'Lancer', label: '枪' },
  { value: 'Rider', label: '骑' },
  { value: 'Caster', label: '术' },
  { value: 'Assassin', label: '杀' },
  { value: 'Berserker', label: '狂' },
  { value: 'Shielder', label: '盾' },
  { value: 'Ruler', label: '裁' },
  { value: 'Avenger', label: '仇' },
  { value: 'MoonCancer', label: '月' },
  { value: 'AlterEgo', label: '丑' },
  { value: 'Foreigner', label: '降' },
  { value: 'Pretender', label: '伪' },
  { value: 'Beast', label: '兽' },
];

const RARITY_OPTIONS = [5, 4, 3, 2, 1, 0];

type RosterBondFilter = 'all' | '0to5' | '6to8' | '9' | '10to14' | '15' | 'uncapped' | 'capped';
type RosterSortOrder = 'id_asc' | 'id_desc' | 'bond_desc' | 'bond_asc' | 'bond_next_asc';

const BOND_OPTIONS: { value: RosterBondFilter; label: string }[] = [
  { value: 'all', label: '全部羁绊' },
  { value: '0to5', label: '0~5 绊' },
  { value: '6to8', label: '6~8 绊' },
  { value: '9', label: '9 绊' },
  { value: '10to14', label: '10~14 绊' },
  { value: '15', label: '满 15 绊' },
  { value: 'uncapped', label: '未满当前上限' },
  { value: 'capped', label: '已满当前上限' },
];

const SORT_OPTIONS: { value: RosterSortOrder; label: string }[] = [
  { value: 'id_asc', label: 'ID 升序' },
  { value: 'id_desc', label: 'ID 降序' },
  { value: 'bond_desc', label: '羁绊降序' },
  { value: 'bond_asc', label: '羁绊升序' },
  { value: 'bond_next_asc', label: '距升级最近' },
];

const ROSTER_UI_KEY = 'fgo_maa_ui_v1_roster';

interface RosterUiState {
  query: string;
  ownership: 'all' | 'owned' | 'unowned' | 'grand';
  clsFilter: string;
  rarityFilter: number | null;
  bondFilter: RosterBondFilter;
  sortOrder: RosterSortOrder;
}

export function RosterTab({ onNotify }: Props) {
  const initialUi = useMemo(() => {
    const raw = loadPersisted<Record<string, unknown>>(ROSTER_UI_KEY, {});
    const validBonds: RosterBondFilter[] = [
      'all',
      '0to5',
      '6to8',
      '9',
      '10to14',
      '15',
      'uncapped',
      'capped',
    ];
    const validSorts: RosterSortOrder[] = [
      'id_asc',
      'id_desc',
      'bond_desc',
      'bond_asc',
      'bond_next_asc',
    ];
    const bVal = validBonds.includes(raw.bondFilter as RosterBondFilter)
      ? (raw.bondFilter as RosterBondFilter)
      : 'all';
    const sVal = validSorts.includes(raw.sortOrder as RosterSortOrder)
      ? (raw.sortOrder as RosterSortOrder)
      : 'id_asc';
    return {
      query: typeof raw.query === 'string' ? raw.query : '',
      ownership:
        raw.ownership === 'owned' || raw.ownership === 'unowned' || raw.ownership === 'grand'
          ? raw.ownership
          : 'all',
      clsFilter: typeof raw.clsFilter === 'string' ? raw.clsFilter : '全部',
      rarityFilter: typeof raw.rarityFilter === 'number' ? raw.rarityFilter : null,
      bondFilter: bVal,
      sortOrder: sVal,
    } as RosterUiState;
  }, []);

  const [data, setData] = useState<RosterResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncingAtlas, setSyncingAtlas] = useState(false);

  // Filters (persisted across tab switches & reloads)
  const [query, setQuery] = useState(initialUi.query);
  const [ownership, setOwnership] = useState<'all' | 'owned' | 'unowned' | 'grand'>(
    initialUi.ownership
  );
  const [clsFilter, setClsFilter] = useState(initialUi.clsFilter);
  const [rarityFilter, setRarityFilter] = useState<number | null>(initialUi.rarityFilter);
  const [bondFilter, setBondFilter] = useState<RosterBondFilter>(initialUi.bondFilter);
  const [sortOrder, setSortOrder] = useState<RosterSortOrder>(initialUi.sortOrder);
  const [visibleLimit, setVisibleLimit] = useState(60);

  useEffect(() => {
    savePersisted<RosterUiState>(ROSTER_UI_KEY, {
      query,
      ownership,
      clsFilter,
      rarityFilter,
      bondFilter,
      sortOrder,
    });
  }, [query, ownership, clsFilter, rarityFilter, bondFilter, sortOrder]);

  // Modals
  const [editing, setEditing] = useState<OwnedServantRecord | null>(null);
  const [bondDetailServant, setBondDetailServant] = useState<OwnedServantRecord | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);
  const [importSource, setImportSource] = useState<'capture' | 'chaldea'>('capture');
  const [importMode, setImportMode] = useState<'merge' | 'overwrite'>('merge');
  const [importJsonText, setImportJsonText] = useState('');
  const [captureFile, setCaptureFile] = useState<File | null>(null);
  const [captureText, setCaptureText] = useState('');
  const [importing, setImporting] = useState(false);
  const [showClearModal, setShowClearModal] = useState(false);
  const [clearConfirmChecked, setClearConfirmChecked] = useState(false);
  const [clearResetBondCes, setClearResetBondCes] = useState(false);
  const [clearing, setClearing] = useState(false);

  const loadRoster = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getRoster();
      setData(res);
    } catch (err) {
      onNotify(`加载从者仓库失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setLoading(false);
    }
  }, [onNotify]);

  useEffect(() => {
    loadRoster();
  }, [loadRoster]);

  const filtered = useMemo(() => {
    const list = data?.servants ?? [];
    const q = query.trim().toLowerCase();
    return list
      .filter((s) => {
        if (ownership === 'owned' && !s.owned) return false;
        if (ownership === 'unowned' && s.owned) return false;
        if (ownership === 'grand' && !(s.owned && s.is_grand)) return false;
        if (clsFilter !== '全部' && s.servant_class.toLowerCase() !== clsFilter.toLowerCase()) {
          return false;
        }
        if (rarityFilter !== null && s.rarity !== rarityFilter) return false;
        const isCapped = s.bond_capped || s.bond_level >= 15;
        if (bondFilter === '0to5' && s.bond_level > 5) return false;
        if (bondFilter === '6to8' && (s.bond_level < 6 || s.bond_level > 8)) return false;
        if (bondFilter === '9' && s.bond_level !== 9) return false;
        if (bondFilter === '10to14' && (s.bond_level < 10 || s.bond_level > 14)) return false;
        if (bondFilter === '15' && s.bond_level < 15) return false;
        if (bondFilter === 'uncapped' && (!s.owned || isCapped)) return false;
        if (bondFilter === 'capped' && (!s.owned || !isCapped)) return false;
        if (q) {
          const hay = `${s.name} ${s.sn} ${s.servant_class} ${s.traits.join(' ')}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        const aNo = a.collection_no || 999999;
        const bNo = b.collection_no || 999999;
        if (sortOrder === 'id_desc') {
          if (a.collection_no && b.collection_no) return b.collection_no - a.collection_no;
          if (a.collection_no) return -1;
          if (b.collection_no) return 1;
          return Number(b.sn) - Number(a.sn);
        }
        if (sortOrder === 'bond_desc') {
          if (a.owned !== b.owned) return a.owned ? -1 : 1;
          if (a.bond_level !== b.bond_level) return b.bond_level - a.bond_level;
          const aPts = a.bond_points ?? 0;
          const bPts = b.bond_points ?? 0;
          if (aPts !== bPts) return bPts - aPts;
          return aNo - bNo;
        }
        if (sortOrder === 'bond_asc') {
          if (a.owned !== b.owned) return a.owned ? -1 : 1;
          if (a.bond_level !== b.bond_level) return a.bond_level - b.bond_level;
          const aPts = a.bond_points ?? 0;
          const bPts = b.bond_points ?? 0;
          if (aPts !== bPts) return aPts - bPts;
          return aNo - bNo;
        }
        if (sortOrder === 'bond_next_asc') {
          if (a.owned !== b.owned) return a.owned ? -1 : 1;
          const aCap = a.bond_capped || a.bond_level >= 15;
          const bCap = b.bond_capped || b.bond_level >= 15;
          const aNext = aCap ? null : computeServantBondToNext(a);
          const bNext = bCap ? null : computeServantBondToNext(b);
          const aValid = aNext !== null && aNext > 0;
          const bValid = bNext !== null && bNext > 0;
          if (aValid !== bValid) return aValid ? -1 : 1;
          if (aValid && bValid && aNext !== bNext) return aNext! - bNext!;
          if (a.bond_level !== b.bond_level) return b.bond_level - a.bond_level;
          return aNo - bNo;
        }
        return aNo - bNo || Number(a.sn) - Number(b.sn);
      });
  }, [data, query, ownership, clsFilter, rarityFilter, bondFilter, sortOrder]);

  const handleQuickToggleOwned = async (svt: OwnedServantRecord, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const saved = await api.saveRosterServant({
        ...svt,
        owned: !svt.owned,
        level: !svt.owned && svt.level === 1 ? (svt.rarity === 5 ? 90 : 80) : svt.level,
      });
      setData((prev) =>
        prev
          ? {
              ...prev,
              servants: prev.servants.map((item) => (item.sn === saved.sn ? saved : item)),
              stats: {
                ...prev.stats,
                owned: prev.stats.owned + (saved.owned ? 1 : -1),
              },
            }
          : prev
      );
      onNotify(saved.owned ? `已点亮「${saved.name}」` : `已取消拥有「${saved.name}」`);
    } catch (err) {
      onNotify(`更新失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleSaveEdit = async () => {
    if (!editing) return;
    setSavingEdit(true);
    try {
      const saved = await api.saveRosterServant(editing);
      setData((prev) => {
        if (!prev) return prev;
        const nextList = prev.servants.map((s) => (s.sn === saved.sn ? saved : s));
        return {
          servants: nextList,
          stats: {
            ...prev.stats,
            owned: nextList.filter((s) => s.owned).length,
            grand: nextList.filter((s) => s.owned && s.is_grand).length,
          },
        };
      });
      setEditing(null);
      onNotify(`已保存「${saved.name}」练度信息`);
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setSavingEdit(false);
    }
  };

  const handleQuickBondUp = async (sn: string) => {
    try {
      const updated = await api.bondUpServant(sn, 1);
      setEditing(updated);
      setData((prev) =>
        prev
          ? {
              ...prev,
              servants: prev.servants.map((s) => (s.sn === updated.sn ? updated : s)),
            }
          : prev
      );
      onNotify(`「${updated.name}」羁绊已提升至 Lv.${updated.bond_level}`);
    } catch (err) {
      onNotify(`羁绊+1 失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleImportChaldea = async () => {
    if (!importJsonText.trim()) return;
    setImporting(true);
    try {
      const parsed = JSON.parse(importJsonText);
      const res = await api.importChaldeaRoster(parsed, importMode);
      setShowImportModal(false);
      setImportJsonText('');
      await loadRoster();
      const ceMsg =
        res.bond_ces_imported && res.bond_ces_imported > 0
          ? `，同步 ${res.bond_ces_imported} 张羁绊礼装`
          : '';
      const modeLabel = importMode === 'overwrite' ? '已覆盖导入' : '已合并导入';
      onNotify(`${modeLabel} ${res.imported} 条从者记录（已拥有 ${res.owned_count} 名${ceMsg}）`);
    } catch (err) {
      onNotify(`Chaldea JSON 导入失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setImporting(false);
    }
  };

  const handleImportCapture = async () => {
    const payload = captureFile ?? captureText.trim();
    if (!payload) return;
    setImporting(true);
    try {
      const res = await api.importCaptureRoster(payload, importMode);
      setShowImportModal(false);
      setCaptureFile(null);
      setCaptureText('');
      await loadRoster();
      const ceMsg =
        res.bond_ces_imported && res.bond_ces_imported > 0
          ? `，${res.bond_ces_imported} 张羁绊礼装`
          : '';
      const ptsMsg =
        res.bond_points_count && res.bond_points_count > 0
          ? `，含 ${res.bond_points_count} 名精确羁绊点数`
          : '';
      const modeLabel = importMode === 'overwrite' ? '抓包覆盖导入' : '抓包合并导入';
      onNotify(`${modeLabel}完成：${res.owned_count} 名已拥有从者${ptsMsg}${ceMsg}`);
    } catch (err) {
      onNotify(`抓包响应导入失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setImporting(false);
    }
  };

  const handleClearRoster = async () => {
    setClearing(true);
    try {
      const res = await api.clearRoster(clearResetBondCes);
      setShowClearModal(false);
      setClearConfirmChecked(false);
      setClearResetBondCes(false);
      await loadRoster();
      onNotify(
        `已清空 ${res.cleared} 条个人从者仓库记录${res.reset_bond_ces ? '（羁绊礼装库已重置为默认）' : ''}`
      );
    } catch (err) {
      onNotify(`清空失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setClearing(false);
    }
  };

  const handleSyncAtlas = async () => {
    setSyncingAtlas(true);
    try {
      const res = await api.syncAtlasCatalog();
      await loadRoster();
      onNotify(`Atlas CN 图鉴同步完成：更新 ${res.synced_count} 名从者头像、Cost 与特性`);
    } catch (err) {
      onNotify(`Atlas CN 同步失败（请检查网络连接）：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setSyncingAtlas(false);
    }
  };

  const handleFileUpload = (file: File | null) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') setImportJsonText(reader.result);
    };
    reader.readAsText(file, 'utf-8');
  };

  return (
    <div className="space-y-4">
      {/* Header & Actions */}
      <div className="panel-card rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Database className="h-4 w-4 text-sky-400" />
              个人从者仓库（SQLite 本地持久化 · 刷本羁绊升级自动回写）
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              已拥有从者高亮展示等级、宝具、羁绊、主/被动技能、芙芙与戴冠状态；无需登录游戏随时查看，并直接为「羁绊配队」提供数据
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setImportSource('capture');
                setShowImportModal(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-emerald-400"
            >
              <FileCode2 className="h-3.5 w-3.5" />
              导入抓包响应（含精确羁绊）
            </button>
            <button
              type="button"
              onClick={() => {
                setImportSource('chaldea');
                setShowImportModal(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400"
            >
              <Upload className="h-3.5 w-3.5" />
              导入 Chaldea JSON
            </button>
            <button
              type="button"
              disabled={syncingAtlas}
              onClick={handleSyncAtlas}
              className="panel-subtle inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-cyan-300 hover:border-cyan-400/50 disabled:opacity-50"
            >
              <CloudDownload className="h-3.5 w-3.5" />
              {syncingAtlas ? '正在拉取 Atlas CN...' : '同步 Atlas CN 头像与特性'}
            </button>
          </div>
        </div>

        {/* Compact Roster Counts */}
        {data && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-[var(--border-hairline)] pt-3 text-xs">
            <span className="panel-subtle rounded-md px-2.5 py-1">
              图鉴总数：<strong className="text-[var(--text-primary)]">{data.stats.total}</strong>
            </span>
            <span className="rounded-md border border-sky-400/35 bg-sky-500/15 px-2.5 py-1 text-sky-200">
              已拥有：<strong>{data.stats.owned}</strong>
            </span>
            <span className="rounded-md border border-cyan-400/35 bg-cyan-500/15 px-2.5 py-1 text-cyan-200">
              已戴冠：<strong>{data.stats.grand}</strong>
            </span>
            <span className="panel-subtle rounded-md px-2.5 py-1 text-[var(--text-secondary)]">
              Atlas 特性缓存：<strong>{data.stats.atlas_synced}</strong>
              {data.stats.atlas_synced === 0 && '（点击右上同步可解锁全部 +20% 特性礼装匹配）'}
            </span>
          </div>
        )}
      </div>

      {/* Unified Click-Pill Filter Bar (Item #2) */}
      <div className="panel-card space-y-2.5 rounded-xl p-3.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-52 flex-1">
            <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setVisibleLimit(60);
              }}
              placeholder="搜索从者名、SN、职阶或特性（如 善 / 秩序 / 王 / 神性）..."
              className="chaldea-input w-full py-1.5 pl-8 text-xs"
            />
          </div>

          <div className="flex flex-wrap gap-1">
            {(
              [
                ['all', '全部'],
                ['owned', '已拥有'],
                ['unowned', '未拥有'],
                ['grand', '已戴冠'],
              ] as const
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                onClick={() => {
                  setOwnership(val);
                  setVisibleLimit(60);
                }}
                className={`rounded-lg border px-2.5 py-1.5 font-medium transition ${
                  ownership === val
                    ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1">
            <span className="mr-0.5 text-[11px] font-semibold text-[var(--text-muted)]">排序</span>
            {SORT_OPTIONS.map((opt) => {
              const active = sortOrder === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setSortOrder(opt.value)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                    active
                      ? 'border-sky-400/70 bg-sky-500/20 text-sky-200'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {opt.value.endsWith('asc') ? (
                    <ArrowUpNarrowWide className="h-3 w-3" />
                  ) : (
                    <ArrowDownWideNarrow className="h-3 w-3" />
                  )}
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Class Pills (matching ServantPickerModal) */}
        <div className="flex flex-wrap items-center gap-1 border-t border-[var(--border-hairline)] pt-2">
          <span className="mr-1 text-[11px] font-semibold text-[var(--text-muted)]">职阶</span>
          {CLASS_TABS.map((t) => {
            const active = clsFilter === t.value;
            return (
              <button
                key={t.value}
                type="button"
                onClick={() => {
                  setClsFilter(t.value);
                  setVisibleLimit(60);
                }}
                className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                  active
                    ? 'border-sky-400/70 bg-sky-500/20 text-sky-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {t.label}
              </button>
            );
          })}
        </div>

        {/* Rarity + Bond Level Pills */}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-t border-[var(--border-hairline)] pt-2">
          <div className="flex flex-wrap items-center gap-1">
            <span className="mr-1 text-[11px] font-semibold text-[var(--text-muted)]">星级</span>
            <button
              type="button"
              onClick={() => {
                setRarityFilter(null);
                setVisibleLimit(60);
              }}
              className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                rarityFilter === null
                  ? 'border-amber-400/70 bg-amber-500/20 text-amber-200'
                  : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              全部
            </button>
            {RARITY_OPTIONS.map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => {
                  setRarityFilter(r);
                  setVisibleLimit(60);
                }}
                className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                  rarityFilter === r
                    ? 'border-amber-400/70 bg-amber-500/20 text-amber-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                ★{r}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1">
            <span className="mr-1 text-[11px] font-semibold text-[var(--text-muted)]">羁绊</span>
            {BOND_OPTIONS.map((b) => (
              <button
                key={b.value}
                type="button"
                onClick={() => {
                  setBondFilter(b.value);
                  setVisibleLimit(60);
                }}
                className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                  bondFilter === b.value
                    ? 'border-rose-400/65 bg-rose-500/20 text-rose-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {b.label}
              </button>
            ))}
          </div>

          {(query || ownership !== 'all' || clsFilter !== '全部' || rarityFilter !== null || bondFilter !== 'all') && (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                setOwnership('all');
                setClsFilter('全部');
                setRarityFilter(null);
                setBondFilter('all');
                setVisibleLimit(60);
              }}
              className="ml-auto text-[11px] text-[var(--text-muted)] hover:text-sky-300"
            >
              重置筛选
            </button>
          )}
        </div>
      </div>

      {/* Servant Grid */}
      {loading ? (
        <div className="panel-card rounded-xl p-10 text-center text-xs text-[var(--text-muted)]">
          正在加载本地从者仓库...
        </div>
      ) : filtered.length === 0 ? (
        <div className="panel-card rounded-xl p-10 text-center text-xs text-[var(--text-muted)]">
          当前筛选条件下无匹配从者
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filtered.slice(0, visibleLimit).map((s) => (
              <div
                key={s.sn}
                onClick={() => setEditing({ ...s })}
                className={`group cursor-pointer rounded-xl border p-3 transition ${
                  s.owned
                    ? s.is_grand
                      ? 'border-cyan-400/70 bg-cyan-950/20 shadow-md shadow-cyan-500/10 hover:border-cyan-300'
                      : 'border-sky-400/40 bg-[var(--bg-panel)] hover:border-sky-400'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/40 opacity-55 hover:opacity-90'
                }`}
              >
                <div className="flex items-start gap-2.5">
                  {/* Avatar / Emblem */}
                  <div className="relative h-12 w-12 shrink-0 overflow-hidden rounded-lg border border-[var(--border-hairline)] bg-slate-900/70">
                    {s.avatar_url ? (
                      <img
                        src={s.avatar_url}
                        alt={s.name}
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full w-full flex-col items-center justify-center text-[10px] font-bold text-sky-300">
                        <span>{s.servant_class.slice(0, 3) || 'SVT'}</span>
                        <span className="text-[9px] text-amber-400">★{s.rarity}</span>
                      </div>
                    )}
                    {s.owned && s.is_grand && (
                      <span
                        title="冠位从者"
                        className="absolute top-0.5 right-0.5 rounded bg-cyan-500/90 p-0.5 text-slate-950"
                      >
                        <Crown className="h-2.5 w-2.5" />
                      </span>
                    )}
                  </div>

                  {/* Header info */}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-xs font-bold">{s.name}</span>
                      <button
                        type="button"
                        onClick={(e) => handleQuickToggleOwned(s, e)}
                        title={s.owned ? '点击取消拥有' : '点击标记已拥有'}
                        className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          s.owned
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : 'bg-slate-700/60 text-slate-300 hover:bg-sky-500/30 hover:text-sky-200'
                        }`}
                      >
                        {s.owned ? <Check className="inline h-3 w-3" /> : <Plus className="inline h-3 w-3" />}
                        {s.owned ? '已拥有' : '拥有'}
                      </button>
                    </div>
                    <div className="mt-0.5 flex items-center gap-2 text-[10px] text-[var(--text-secondary)]">
                      <span>{s.servant_class || '未知职阶'}</span>
                      <span className="text-amber-400">★{s.rarity}</span>
                      <span>Cost {s.cost}</span>
                    </div>

                    {s.owned && (
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10px]">
                        <span className="rounded bg-slate-900/70 px-1.5 py-0.5 font-semibold text-sky-300">
                          Lv.{s.level}
                        </span>
                        <span className="rounded bg-slate-900/70 px-1.5 py-0.5 font-semibold text-amber-300">
                          宝{s.np_level}
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setBondDetailServant(s);
                          }}
                          title="点击查看羁绊进度与升至 15 绊逐级所需"
                          className="rounded bg-rose-500/18 px-1.5 py-0.5 font-semibold text-rose-300 ring-1 ring-rose-400/30 transition hover:bg-rose-500/30 hover:text-rose-100"
                        >
                          绊{s.bond_level}
                          {(s.bond_level >= 15 || s.bond_capped) && ' 满'}
                        </button>
                        <span className="font-mono text-[var(--text-secondary)]">
                          {s.skills.join('/')}
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Extra stats & traits for owned */}
                {(s.owned || s.traits.length > 0) && (
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-1 border-t border-[var(--border-hairline)]/60 pt-1.5 text-[10px]">
                    {s.owned ? (
                      <span className="font-mono text-[var(--text-muted)]">
                        被动 {s.appends.join('/')} · 芙芙 +{s.fou_atk}/+{s.fou_hp}
                      </span>
                    ) : (
                      <span className="text-[var(--text-muted)]">SN {s.sn}</span>
                    )}
                    {s.traits.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {s.traits.slice(0, 4).map((t) => (
                          <span
                            key={t}
                            className="rounded bg-sky-500/10 px-1 py-0.5 text-[9px] text-sky-300"
                          >
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>

          {filtered.length > visibleLimit && (
            <div className="text-center">
              <button
                type="button"
                onClick={() => setVisibleLimit((n) => n + 60)}
                className="panel-subtle rounded-lg px-4 py-2 text-xs text-sky-300 hover:border-sky-400/50"
              >
                加载更多（当前显示 {visibleLimit} / {filtered.length}）
              </button>
            </div>
          )}
        </>
      )}

      {/* Tucked-away Danger Zone Footer (Item #4: isolated from frequent buttons) */}
      <div className="mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/20 bg-rose-950/10 px-4 py-3 text-xs">
        <div className="text-[var(--text-muted)]">
          <span className="font-semibold text-rose-300/90">危险操作区：</span>
          需要重新整理个人仓库时，可在此清空已保存的个人从者练度（不影响基础图鉴总库）。
        </div>
        <button
          type="button"
          onClick={() => {
            setClearConfirmChecked(false);
            setClearResetBondCes(false);
            setShowClearModal(true);
          }}
          className="inline-flex items-center gap-1.5 rounded-lg border border-rose-400/40 bg-rose-500/12 px-3 py-1.5 text-xs font-semibold text-rose-300 transition hover:bg-rose-500/25"
        >
          <Trash2 className="h-3.5 w-3.5" />
          清空个人仓库数据
        </button>
      </div>

      {/* Servant Edit Modal */}
      {editing && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setEditing(null)}
        >
          <div
            className="panel-card w-full max-w-lg rounded-2xl p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
              <div>
                <h3 className="text-sm font-bold">
                  {editing.name}
                  <span className="ml-2 text-xs font-normal text-[var(--text-secondary)]">
                    {editing.servant_class} · ★{editing.rarity} · Cost {editing.cost}
                  </span>
                </h3>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setBondDetailServant(editing)}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-400/45 bg-rose-500/15 px-2.5 py-1 text-[11px] font-semibold text-rose-200 hover:bg-rose-500/25"
                >
                  <Heart className="h-3 w-3" />
                  羁绊升级明细
                </button>
                <button
                  type="button"
                  onClick={() => setEditing(null)}
                  className="rounded p-1 text-slate-400 hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex cursor-pointer items-center gap-2 font-semibold">
                  <input
                    type="checkbox"
                    checked={editing.owned}
                    onChange={(e) => setEditing({ ...editing, owned: e.target.checked })}
                  />
                  已拥有该从者
                </label>
                <label className="inline-flex cursor-pointer items-center gap-2 font-semibold text-cyan-300">
                  <input
                    type="checkbox"
                    checked={editing.is_grand}
                    onChange={(e) =>
                      setEditing({
                        ...editing,
                        is_grand: e.target.checked,
                        owned: e.target.checked ? true : editing.owned,
                      })
                    }
                  />
                  <Crown className="h-3.5 w-3.5" />
                  已戴冠（冠位从者）
                </label>
                <label className="inline-flex cursor-pointer items-center gap-2 text-amber-200">
                  <input
                    type="checkbox"
                    checked={editing.bond_capped || editing.bond_level >= 15}
                    disabled={editing.bond_level >= 15}
                    onChange={(e) => setEditing({ ...editing, bond_capped: e.target.checked })}
                  />
                  已满当前羁绊（配队计算收益为 0）
                </label>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="text-[11px] text-[var(--text-secondary)]">等级 (1-120)</label>
                  <input
                    type="number"
                    min={1}
                    max={120}
                    value={editing.level}
                    onChange={(e) =>
                      setEditing({
                        ...editing,
                        level: Math.max(1, Math.min(120, Number(e.target.value) || 1)),
                      })
                    }
                    className="chaldea-input mt-1 w-full text-xs"
                  />
                </div>
                <div>
                  <label className="text-[11px] text-[var(--text-secondary)]">宝具等级 (1-5)</label>
                  <input
                    type="number"
                    min={1}
                    max={5}
                    value={editing.np_level}
                    onChange={(e) =>
                      setEditing({
                        ...editing,
                        np_level: Math.max(1, Math.min(5, Number(e.target.value) || 1)),
                      })
                    }
                    className="chaldea-input mt-1 w-full text-xs"
                  />
                </div>
                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-[11px] text-[var(--text-secondary)]">羁绊 (0-15)</label>
                    <button
                      type="button"
                      onClick={() => handleQuickBondUp(editing.sn)}
                      className="inline-flex items-center gap-0.5 text-[10px] text-rose-300 hover:underline"
                    >
                      <Heart className="h-2.5 w-2.5" />
                      +1
                    </button>
                  </div>
                  <input
                    type="number"
                    min={0}
                    max={15}
                    value={editing.bond_level}
                    onChange={(e) =>
                      setEditing({
                        ...editing,
                        bond_level: Math.max(0, Math.min(15, Number(e.target.value) || 0)),
                      })
                    }
                    className="chaldea-input mt-1 w-full text-xs"
                  />
                </div>
              </div>

              <div>
                <label className="text-[11px] text-[var(--text-secondary)]">主动技能 1 / 2 / 3</label>
                <div className="mt-1 grid grid-cols-3 gap-2">
                  {[0, 1, 2].map((i) => (
                    <input
                      key={i}
                      type="number"
                      min={1}
                      max={10}
                      value={editing.skills[i]}
                      onChange={(e) => {
                        const next: [number, number, number] = [...editing.skills];
                        next[i] = Math.max(1, Math.min(10, Number(e.target.value) || 1));
                        setEditing({ ...editing, skills: next });
                      }}
                      className="chaldea-input text-center text-xs"
                    />
                  ))}
                </div>
              </div>

              <div>
                <label className="text-[11px] text-[var(--text-secondary)]">被动技能 1 ~ 5（0=未解锁）</label>
                <div className="mt-1 grid grid-cols-5 gap-2">
                  {[0, 1, 2, 3, 4].map((i) => (
                    <input
                      key={i}
                      type="number"
                      min={0}
                      max={10}
                      value={editing.appends[i]}
                      onChange={(e) => {
                        const next: [number, number, number, number, number] = [...editing.appends];
                        next[i] = Math.max(0, Math.min(10, Number(e.target.value) || 0));
                        setEditing({ ...editing, appends: next });
                      }}
                      className="chaldea-input text-center text-xs"
                    />
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-[11px] text-[var(--text-secondary)]">ATK 芙芙 (0-2000)</label>
                  <input
                    type="number"
                    step={100}
                    min={0}
                    max={2000}
                    value={editing.fou_atk}
                    onChange={(e) =>
                      setEditing({
                        ...editing,
                        fou_atk: Math.max(0, Math.min(2000, Number(e.target.value) || 0)),
                      })
                    }
                    className="chaldea-input mt-1 w-full text-xs"
                  />
                </div>
                <div>
                  <label className="text-[11px] text-[var(--text-secondary)]">HP 芙芙 (0-2000)</label>
                  <input
                    type="number"
                    step={100}
                    min={0}
                    max={2000}
                    value={editing.fou_hp}
                    onChange={(e) =>
                      setEditing({
                        ...editing,
                        fou_hp: Math.max(0, Math.min(2000, Number(e.target.value) || 0)),
                      })
                    }
                    className="chaldea-input mt-1 w-full text-xs"
                  />
                </div>
              </div>

              {editing.traits.length > 0 && (
                <div>
                  <div className="text-[11px] text-[var(--text-secondary)]">从者特性</div>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {editing.traits.map((t) => (
                      <span
                        key={t}
                        className="rounded bg-sky-500/15 px-2 py-0.5 text-[10px] text-sky-300"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="panel-subtle rounded-lg px-3.5 py-2 text-xs"
              >
                取消
              </button>
              <button
                type="button"
                disabled={savingEdit}
                onClick={handleSaveEdit}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
              >
                <Sparkles className="h-3.5 w-3.5" />
                {savingEdit ? '保存中...' : '保存到仓库'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bond Detail Secondary Popup Modal */}
      {bondDetailServant && (
        <BondDetailModal
          servant={bondDetailServant}
          onClose={() => setBondDetailServant(null)}
        />
      )}

      {/* Import Roster Modal (FGO Capture Response OR Chaldea JSON) */}
      {showImportModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setShowImportModal(false)}
        >
          <div
            className="panel-card w-full max-w-xl rounded-2xl p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">导入个人从者与羁绊数据</h3>
              <button
                type="button"
                onClick={() => setShowImportModal(false)}
                className="rounded p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Source Tabs: FGO Capture vs Chaldea JSON */}
            <div className="mt-3 grid grid-cols-2 gap-1.5 rounded-xl bg-slate-950/60 p-1 text-xs">
              <button
                type="button"
                onClick={() => setImportSource('capture')}
                className={`rounded-lg py-1.5 font-semibold transition ${
                  importSource === 'capture'
                    ? 'bg-emerald-500/25 text-emerald-200 ring-1 ring-emerald-400/50'
                    : 'text-[var(--text-secondary)] hover:text-white'
                }`}
              >
                抓包响应（推荐 · 含精确羁绊值）
              </button>
              <button
                type="button"
                onClick={() => setImportSource('chaldea')}
                className={`rounded-lg py-1.5 font-semibold transition ${
                  importSource === 'chaldea'
                    ? 'bg-sky-500/25 text-sky-200 ring-1 ring-sky-400/50'
                    : 'text-[var(--text-secondary)] hover:text-white'
                }`}
              >
                Chaldea 练度 JSON
              </button>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setImportMode('merge')}
                className={`rounded-xl border p-2.5 text-left transition ${
                  importMode === 'merge'
                    ? 'border-sky-400/70 bg-sky-500/18 text-sky-100'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50 text-[var(--text-secondary)]'
                }`}
              >
                <div className="text-xs font-bold">合并更新（推荐）</div>
                <div className="mt-0.5 text-[11px] opacity-80">
                  更新导入文件中包含的从者，保留其他手动修改记录
                </div>
              </button>
              <button
                type="button"
                onClick={() => setImportMode('overwrite')}
                className={`rounded-xl border p-2.5 text-left transition ${
                  importMode === 'overwrite'
                    ? 'border-amber-400/70 bg-amber-500/18 text-amber-100'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50 text-[var(--text-secondary)]'
                }`}
              >
                <div className="text-xs font-bold">完全覆盖</div>
                <div className="mt-0.5 text-[11px] opacity-80">
                  先清空原有个人从者记录，再按本次文件完整重建
                </div>
              </button>
            </div>

            {importMode === 'overwrite' && (
              <div className="mt-2.5 flex items-center gap-2 rounded-lg border border-amber-400/40 bg-amber-500/12 px-3 py-1.5 text-[11px] text-amber-200">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                覆盖模式会清空原有个人练度后再写入，请确认文件包含完整的账号数据。
              </div>
            )}

            {importSource === 'capture' ? (
              <div className="mt-3 space-y-2.5">
                <p className="text-xs text-[var(--text-secondary)]">
                  直接选择 FGO 登录抓包响应文件（如 <code>stream-response.txt</code>，自动兼容 Base64、URL 编码与已解码 JSON），一步导入全部练度、冠位、羁绊礼装与<strong>精确到个位数的羁绊点数</strong>。
                </p>
                <div className="rounded-xl border border-dashed border-emerald-400/40 bg-emerald-950/15 p-3">
                  <input
                    type="file"
                    accept=".txt,.json,text/plain,application/json"
                    onChange={(e) => setCaptureFile(e.target.files?.[0] ?? null)}
                    className="w-full text-xs text-[var(--text-secondary)]"
                  />
                  {captureFile && (
                    <div className="mt-1.5 flex items-center justify-between text-[11px] text-emerald-200">
                      <span>
                        已选文件：<strong>{captureFile.name}</strong>（
                        {(captureFile.size / 1024 / 1024).toFixed(2)} MB）
                      </span>
                      <button
                        type="button"
                        onClick={() => setCaptureFile(null)}
                        className="text-rose-300 hover:underline"
                      >
                        移除
                      </button>
                    </div>
                  )}
                </div>
                {!captureFile && (
                  <textarea
                    value={captureText}
                    onChange={(e) => setCaptureText(e.target.value)}
                    rows={4}
                    placeholder="大文件（>1MB）建议直接点上方选文件上传，避免卡顿；小片段也可直接粘贴 Base64 或解码 JSON..."
                    className="chaldea-input w-full font-mono text-xs"
                  />
                )}
                <div className="mt-4 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowImportModal(false)}
                    className="panel-subtle rounded-lg px-3.5 py-2 text-xs"
                  >
                    取消
                  </button>
                  <button
                    type="button"
                    disabled={importing || (!captureFile && !captureText.trim())}
                    onClick={handleImportCapture}
                    className={`rounded-lg px-4 py-2 text-xs font-bold disabled:opacity-40 ${
                      importMode === 'overwrite'
                        ? 'bg-amber-400 text-slate-950 hover:bg-amber-300'
                        : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                    }`}
                  >
                    {importing
                      ? '正在解析抓包...'
                      : importMode === 'overwrite'
                        ? '确认覆盖导入抓包'
                        : '确认合并导入抓包'}
                  </button>
                </div>
              </div>
            ) : (
              <div className="mt-3">
                <p className="text-xs text-[var(--text-secondary)]">
                  支持 Chaldea App 导出的账户 JSON（含 <code>servants</code> / <code>users[].servants</code>），自动解析等级、宝具、羁绊等级、主被动技能与芙芙值。
                </p>
                <div className="mt-3">
                  <input
                    type="file"
                    accept=".json,application/json"
                    onChange={(e) => handleFileUpload(e.target.files?.[0] ?? null)}
                    className="text-xs text-[var(--text-secondary)]"
                  />
                </div>
                <textarea
                  value={importJsonText}
                  onChange={(e) => setImportJsonText(e.target.value)}
                  rows={6}
                  placeholder='{"servants": {"2300500": {"obtain": true, "lv": 120, "np": 5, "bond": 8, "skills": [10,10,10], "grand": true}}}'
                  className="chaldea-input mt-3 w-full font-mono text-xs"
                />
                <div className="mt-4 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowImportModal(false)}
                    className="panel-subtle rounded-lg px-3.5 py-2 text-xs"
                  >
                    取消
                  </button>
                  <button
                    type="button"
                    disabled={importing || !importJsonText.trim()}
                    onClick={handleImportChaldea}
                    className={`rounded-lg px-4 py-2 text-xs font-bold disabled:opacity-40 ${
                      importMode === 'overwrite'
                        ? 'bg-amber-400 text-slate-950 hover:bg-amber-300'
                        : 'bg-sky-500 text-slate-950 hover:bg-sky-400'
                    }`}
                  >
                    {importing
                      ? '导入中...'
                      : importMode === 'overwrite'
                        ? '确认覆盖导入'
                        : '确认合并导入'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Clear Roster Double-Safety Confirmation Modal (Item #4) */}
      {showClearModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setShowClearModal(false)}
        >
          <div
            className="panel-card w-full max-w-md rounded-2xl border-rose-500/50 p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 text-base font-bold text-rose-300">
              <AlertTriangle className="h-5 w-5 shrink-0" />
              确认清空个人从者仓库
            </div>
            <p className="mt-2.5 text-xs leading-relaxed text-[var(--text-secondary)]">
              此操作将删除本地 <code>user_data/roster.db</code> 中保存的所有个人拥有状态、等级、羁绊、主被动技能与戴冠标记，且无法撤销（基础图鉴总库与头像不受影响）。
            </p>
            <div className="mt-4 space-y-2.5 rounded-xl border border-rose-400/30 bg-rose-950/20 p-3 text-xs">
              <label className="flex cursor-pointer items-center gap-2 font-semibold text-rose-200">
                <input
                  type="checkbox"
                  checked={clearConfirmChecked}
                  onChange={(e) => setClearConfirmChecked(e.target.checked)}
                  className="h-4 w-4 accent-rose-500"
                />
                我已确认要清空当前所有个人从者练度记录
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={clearResetBondCes}
                  onChange={(e) => setClearResetBondCes(e.target.checked)}
                  className="h-4 w-4 accent-amber-400"
                />
                同时将个人羁绊礼装库恢复为默认勾选状态
              </label>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowClearModal(false)}
                className="panel-subtle rounded-lg px-4 py-1.5 text-xs font-medium"
              >
                取消
              </button>
              <button
                type="button"
                disabled={!clearConfirmChecked || clearing}
                onClick={handleClearRoster}
                className="rounded-lg bg-rose-500 px-4 py-1.5 text-xs font-bold text-white hover:bg-rose-400 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {clearing ? '清空中...' : '确认清空仓库'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
