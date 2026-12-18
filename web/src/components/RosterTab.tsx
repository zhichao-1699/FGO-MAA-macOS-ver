import {
  Check,
  CloudDownload,
  Crown,
  Database,
  Heart,
  Plus,
  Search,
  Sparkles,
  Upload,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import type { OwnedServantRecord, RosterResponse } from '../types';

interface Props {
  onNotify: (msg: string, isError?: boolean) => void;
}

const CLASSES = [
  '全部',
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

export function RosterTab({ onNotify }: Props) {
  const [data, setData] = useState<RosterResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncingAtlas, setSyncingAtlas] = useState(false);

  // Filters
  const [query, setQuery] = useState('');
  const [ownership, setOwnership] = useState<'all' | 'owned' | 'unowned' | 'grand'>('all');
  const [clsFilter, setClsFilter] = useState('全部');
  const [rarityFilter, setRarityFilter] = useState<number | null>(null);
  const [bondFilter, setBondFilter] = useState<'all' | 'lt9' | '9to14' | '15'>('all');
  const [visibleLimit, setVisibleLimit] = useState(60);

  // Modals
  const [editing, setEditing] = useState<OwnedServantRecord | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);
  const [importJsonText, setImportJsonText] = useState('');
  const [importing, setImporting] = useState(false);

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
        if (bondFilter === 'lt9' && s.bond_level >= 9) return false;
        if (bondFilter === '9to14' && (s.bond_level < 9 || s.bond_level > 14)) return false;
        if (bondFilter === '15' && s.bond_level < 15) return false;
        if (q) {
          const hay = `${s.name} ${s.sn} ${s.servant_class} ${s.traits.join(' ')}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => Number(b.owned) - Number(a.owned) || b.rarity - a.rarity || b.bond_level - a.bond_level);
  }, [data, query, ownership, clsFilter, rarityFilter, bondFilter]);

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
      const res = await api.importChaldeaRoster(parsed);
      setShowImportModal(false);
      setImportJsonText('');
      await loadRoster();
      onNotify(`成功导入 ${res.imported} 条从者记录（已拥有 ${res.owned_count} 名）`);
    } catch (err) {
      onNotify(`Chaldea JSON 导入失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setImporting(false);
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
              onClick={() => setShowImportModal(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400"
            >
              <Upload className="h-3.5 w-3.5" />
              导入 Chaldea 练度 JSON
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

      {/* Filter Bar */}
      <div className="panel-card flex flex-wrap items-center gap-2.5 rounded-xl p-3.5 text-xs">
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

        <div className="flex gap-1">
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
              onClick={() => setOwnership(val)}
              className={`rounded-lg border px-2.5 py-1.5 font-medium ${
                ownership === val
                  ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                  : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>

        <select
          value={clsFilter}
          onChange={(e) => setClsFilter(e.target.value)}
          className="chaldea-input py-1.5 text-xs"
        >
          {CLASSES.map((c) => (
            <option key={c} value={c}>
              职阶：{c}
            </option>
          ))}
        </select>

        <select
          value={rarityFilter === null ? '' : String(rarityFilter)}
          onChange={(e) => setRarityFilter(e.target.value === '' ? null : Number(e.target.value))}
          className="chaldea-input py-1.5 text-xs"
        >
          <option value="">全部星级</option>
          {[5, 4, 3, 2, 1, 0].map((r) => (
            <option key={r} value={r}>
              ★{r}
            </option>
          ))}
        </select>

        <select
          value={bondFilter}
          onChange={(e) => setBondFilter(e.target.value as 'all' | 'lt9' | '9to14' | '15')}
          className="chaldea-input py-1.5 text-xs"
        >
          <option value="all">全部羁绊</option>
          <option value="lt9">低于 9 绊 (0-8)</option>
          <option value="9to14">9 ~ 14 绊</option>
          <option value="15">已满 15 绊</option>
        </select>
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
                        <span className="rounded bg-rose-500/15 px-1.5 py-0.5 font-semibold text-rose-300">
                          绊{s.bond_level}
                        </span>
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
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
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

      {/* Import Chaldea JSON Modal */}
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
              <h3 className="text-sm font-semibold">导入 Chaldea 个人从者练度 JSON</h3>
              <button
                type="button"
                onClick={() => setShowImportModal(false)}
                className="rounded p-1 text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              支持 Chaldea App 导出的账户 JSON（含 <code>servants</code> / <code>users[].servants</code>），自动解析等级、宝具、羁绊、主被动技能与芙芙值。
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
              rows={8}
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
                className="rounded-lg bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400 disabled:opacity-40"
              >
                {importing ? '导入中...' : '确认导入'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
