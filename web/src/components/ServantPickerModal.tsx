import { ArrowDownWideNarrow, ArrowUpNarrowWide, Check, ChevronLeft, ChevronRight, Crown, Search, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { expandGrandClassGroup, type ServantCatalogItem } from '../types';

interface Props {
  title: string;
  initialQuery?: string;
  defaultOwnedOnly?: boolean;
  showFormFilter?: boolean;
  excludedSns?: string[];
  /** Optional Grand Duel class/group restriction (e.g. 'Saber', 'Extra I', 'Extra II'). */
  restrictClassGroup?: string;
  allowClear?: boolean;
  onSelect: (servant: ServantCatalogItem) => void;
  onClear?: () => void;
  onClose: () => void;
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

const RARITIES = [5, 4, 3, 2, 1, 0];
const PAGE_SIZE = 30;

type PickerBondFilter = 'all' | '0to5' | '6to8' | '9' | '10to14' | '15' | 'uncapped' | 'capped';
type PickerSortOrder = 'id_asc' | 'id_desc' | 'bond_desc' | 'bond_asc' | 'bond_next_asc';

const BOND_FILTER_TABS: { value: PickerBondFilter; label: string }[] = [
  { value: 'all', label: '全部' },
  { value: '0to5', label: '0~5绊' },
  { value: '6to8', label: '6~8绊' },
  { value: '9', label: '9绊' },
  { value: '10to14', label: '10~14绊' },
  { value: '15', label: '15绊' },
  { value: 'uncapped', label: '未满上限' },
  { value: 'capped', label: '已满上限' },
];

const SORT_TABS: { value: PickerSortOrder; label: string }[] = [
  { value: 'id_asc', label: 'ID升' },
  { value: 'id_desc', label: 'ID降' },
  { value: 'bond_desc', label: '羁绊降' },
  { value: 'bond_asc', label: '羁绊升' },
  { value: 'bond_next_asc', label: '距升级最近' },
];

function formatCompactBondRemaining(n: number): string {
  if (n >= 10000) {
    return `${(n / 10000).toFixed(n >= 100000 ? 1 : 2)}万`;
  }
  return n.toLocaleString();
}

export function formCategoryBadge(cat: string): { label: string; cls: string } | null {
  if (cat === 'distinct_kit_by_name') {
    return {
      label: '异模组·名区分',
      cls: 'bg-rose-500/20 text-rose-200 border border-rose-400/40',
    };
  }
  if (cat === 'distinct_kit_by_np') {
    return {
      label: '异模组·宝具区分',
      cls: 'bg-amber-500/20 text-amber-200 border border-amber-400/40',
    };
  }
  if (cat === 'same_kit_multi_name') {
    return {
      label: '多灵基名',
      cls: 'bg-sky-500/20 text-sky-200 border border-sky-400/40',
    };
  }
  return null;
}

export function ServantPickerModal({
  title,
  initialQuery = '',
  defaultOwnedOnly = false,
  showFormFilter = false,
  excludedSns = [],
  restrictClassGroup = '',
  allowClear = false,
  onSelect,
  onClear,
  onClose,
}: Props) {
  const allowedClasses = useMemo(
    () => (restrictClassGroup ? expandGrandClassGroup(restrictClassGroup) : []),
    [restrictClassGroup]
  );

  const visibleClassTabs = useMemo(() => {
    if (allowedClasses.length === 0) return CLASS_TABS;
    const allowedSet = new Set(allowedClasses.map((c) => c.toLowerCase()));
    const subset = CLASS_TABS.filter((t) => allowedSet.has(t.value.toLowerCase()));
    if (subset.length > 1) {
      return [{ value: '__restricted_all__', label: `全部 (${restrictClassGroup})` }, ...subset];
    }
    return subset;
  }, [allowedClasses, restrictClassGroup]);

  const [query, setQuery] = useState(initialQuery);
  const [clsFilter, setClsFilter] = useState(
    allowedClasses.length === 1
      ? allowedClasses[0]
      : allowedClasses.length > 1
        ? '__restricted_all__'
        : '全部'
  );
  const [rarityFilter, setRarityFilter] = useState<number | null>(null);
  const [bondFilter, setBondFilter] = useState<PickerBondFilter>('all');
  const [ownedOnly, setOwnedOnly] = useState(defaultOwnedOnly);
  const [formCategory, setFormCategory] = useState('');
  const [sortOrder, setSortOrder] = useState<PickerSortOrder>('id_asc');
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<ServantCatalogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);

  const effectiveClassParam =
    clsFilter === '__restricted_all__'
      ? allowedClasses.join(',')
      : allowedClasses.length > 0 && clsFilter === '全部'
        ? allowedClasses.join(',')
        : clsFilter;

  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        let bond_min: number | null = null;
        let bond_max: number | null = null;
        let bond_capped: boolean | null = null;
        if (bondFilter === '0to5') {
          bond_min = 0;
          bond_max = 5;
        } else if (bondFilter === '6to8') {
          bond_min = 6;
          bond_max = 8;
        } else if (bondFilter === '9') {
          bond_min = 9;
          bond_max = 9;
        } else if (bondFilter === '10to14') {
          bond_min = 10;
          bond_max = 14;
        } else if (bondFilter === '15') {
          bond_min = 15;
          bond_max = 15;
        } else if (bondFilter === 'uncapped') {
          bond_capped = false;
        } else if (bondFilter === 'capped') {
          bond_capped = true;
        }
        const effectiveOwnedOnly = ownedOnly || bondFilter !== 'all';
        const res = await api.searchServantsPaged({
          q: query.trim(),
          servant_class: effectiveClassParam,
          rarity: rarityFilter,
          owned_only: effectiveOwnedOnly,
          bond_min,
          bond_max,
          bond_capped,
          form_category: formCategory,
          sort: sortOrder,
          offset: (page - 1) * PAGE_SIZE,
          limit: PAGE_SIZE,
        });
        if (!alive) return;
        setItems(res.items);
        setTotal(res.total);
      } catch {
        // ignore transient errors
      } finally {
        if (alive) setLoading(false);
      }
    }, 80);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [query, effectiveClassParam, rarityFilter, bondFilter, ownedOnly, formCategory, sortOrder, page]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const excludedSet = new Set(excludedSns);

  const resetToFirstPage = (fn: () => void) => {
    fn();
    setPage(1);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={onClose}
    >
      <div
        className="panel-card flex max-h-[88vh] w-full max-w-4xl flex-col rounded-2xl p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-bold">{title}</h3>
            {allowedClasses.length > 0 && (
              <span className="inline-flex items-center gap-1 rounded-md border border-cyan-400/50 bg-cyan-500/15 px-2 py-0.5 text-[11px] font-semibold text-cyan-200">
                <Crown className="h-3 w-3" />
                仅显示限定职阶：{restrictClassGroup}
              </span>
            )}
            <span className="text-[11px] text-[var(--text-muted)]">
              共 {total} 名 · 第 {page}/{totalPages} 页
            </span>
          </div>
          <div className="flex items-center gap-2">
            {allowClear && onClear && (
              <button
                type="button"
                onClick={onClear}
                className="rounded-md border border-rose-400/35 px-2.5 py-1 text-xs text-rose-300 hover:bg-rose-500/15"
              >
                清空槽位
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rounded-md p-1 text-slate-400 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Search + Sort + Owned-only Checkbox */}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <div className="relative min-w-52 flex-1">
            <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-[var(--text-muted)]" />
            <input
              autoFocus
              value={query}
              onChange={(e) => resetToFirstPage(() => setQuery(e.target.value))}
              placeholder="搜从者名、外号（摩根 / 公主 / 大总统 / 所长 / 妖兰 / C呆 / 杀狐）或 ID..."
              className="chaldea-input w-full pl-9 text-xs"
            />
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {SORT_TABS.map((opt) => {
              const active = sortOrder === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => resetToFirstPage(() => setSortOrder(opt.value))}
                  className={`inline-flex items-center gap-0.5 rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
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
          <label className="panel-subtle inline-flex cursor-pointer items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium">
            <input
              type="checkbox"
              checked={ownedOnly}
              onChange={(e) => resetToFirstPage(() => setOwnedOnly(e.target.checked))}
              className="h-4 w-4 accent-sky-400"
            />
            仅仓库已有
          </label>
        </div>

        {/* Class Filter Pills (All 7 standard + 8 individual Extra subclasses) */}
        <div className="mt-2.5 flex flex-wrap items-center gap-1 text-[11px]">
          <span className="mr-0.5 text-[var(--text-muted)]">职阶：</span>
          {visibleClassTabs.map((t) => {
            const active = clsFilter === t.value;
            return (
              <button
                key={t.value}
                type="button"
                onClick={() => resetToFirstPage(() => setClsFilter(t.value))}
                className={`rounded-md border px-2 py-0.5 font-medium transition ${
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

        {/* Rarity + Optional Multi-Form Category Filters */}
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1">
            <span className="mr-0.5 text-[var(--text-muted)]">星级：</span>
            <button
              type="button"
              onClick={() => resetToFirstPage(() => setRarityFilter(null))}
              className={`rounded-md border px-2 py-0.5 ${
                rarityFilter === null
                  ? 'border-amber-400/70 bg-amber-500/20 font-semibold text-amber-200'
                  : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
              }`}
            >
              全部
            </button>
            {RARITIES.map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => resetToFirstPage(() => setRarityFilter(r))}
                className={`rounded-md border px-2 py-0.5 ${
                  rarityFilter === r
                    ? 'border-amber-400/70 bg-amber-500/20 font-semibold text-amber-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                }`}
              >
                ★{r}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1">
            <span className="mr-0.5 text-[var(--text-muted)]">羁绊：</span>
            {BOND_FILTER_TABS.map((b) => (
              <button
                key={b.value}
                type="button"
                onClick={() => resetToFirstPage(() => setBondFilter(b.value))}
                className={`rounded-md border px-2 py-0.5 ${
                  bondFilter === b.value
                    ? 'border-rose-400/70 bg-rose-500/20 font-semibold text-rose-200'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                }`}
              >
                {b.label}
              </button>
            ))}
          </div>

          {showFormFilter && (
            <div className="flex items-center gap-1">
              <span className="text-[var(--text-muted)]">形态：</span>
              {(
                [
                  ['', '全部'],
                  ['distinct_kit', '异模组'],
                  ['same_kit_multi_name', '多灵基名'],
                ] as const
              ).map(([val, lbl]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => resetToFirstPage(() => setFormCategory(val))}
                  className={`rounded-md border px-2 py-0.5 ${
                    formCategory === val
                      ? 'border-rose-400/60 bg-rose-500/20 font-semibold text-rose-200'
                      : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Compact Paginated Results Grid (No skills shown; 3 cols, 30 per page) */}
        <div className="mt-3 flex-1 overflow-y-auto pr-1">
          {loading && items.length === 0 ? (
            <div className="py-12 text-center text-xs text-[var(--text-muted)]">加载从者库...</div>
          ) : items.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--border-hairline)] py-10 text-center text-xs text-[var(--text-muted)]">
              当前筛选条件下无匹配从者
              {ownedOnly && (
                <div className="mt-2">
                  <button
                    type="button"
                    onClick={() => resetToFirstPage(() => setOwnedOnly(false))}
                    className="text-sky-400 hover:underline"
                  >
                    取消「仅仓库已有」查看全部图鉴
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
              {items.map((item) => {
                const isExcluded = excludedSet.has(item.sn);
                const badge = formCategoryBadge(item.form_category);
                return (
                  <button
                    key={item.sn}
                    type="button"
                    disabled={isExcluded}
                    onClick={() => onSelect(item)}
                    className={`panel-subtle flex items-center gap-2 rounded-lg p-1.5 text-left transition ${
                      isExcluded
                        ? 'cursor-not-allowed opacity-40'
                        : 'hover:border-sky-400/65 hover:bg-sky-500/8'
                    }`}
                  >
                    <div className="h-10 w-10 shrink-0 overflow-hidden rounded-md border border-[var(--border-hairline)] bg-slate-900">
                      {item.avatar_url ? (
                        <img
                          src={item.avatar_url}
                          alt={item.name}
                          loading="lazy"
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full w-full flex-col items-center justify-center text-[9px] text-sky-300">
                          <span>{item.servant_class.slice(0, 3)}</span>
                          <span className="text-amber-400">★{item.rarity}</span>
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-xs font-bold">{item.name}</span>
                        <span className="shrink-0 text-[10px] font-semibold text-amber-400">
                          ★{item.rarity}
                        </span>
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[10px] text-[var(--text-secondary)]">
                        {item.collection_no ? (
                          <span className="font-mono text-[9px] text-[var(--text-muted)]">
                            #{item.collection_no}
                          </span>
                        ) : null}
                        <span>{item.servant_class}</span>
                        <span>C{item.cost}</span>
                        {item.owned && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-emerald-500/15 px-1 text-[9px] text-emerald-300">
                            <Check className="h-2.5 w-2.5" />
                            绊{item.bond_level}
                            {(item.bond_level >= 15 || item.bond_capped) && '满'}
                          </span>
                        )}
                        {item.owned &&
                          !item.bond_capped &&
                          item.bond_level < 15 &&
                          typeof item.bond_to_next === 'number' &&
                          item.bond_to_next > 0 && (
                            <span
                              title={`距羁绊 ${item.bond_level + 1} 还差 ${item.bond_to_next.toLocaleString()}`}
                              className="rounded bg-rose-500/15 px-1 font-mono text-[9px] text-rose-200"
                            >
                              差{formatCompactBondRemaining(item.bond_to_next)}
                            </span>
                          )}
                        {badge && (
                          <span className={`rounded px-1 text-[8px] font-semibold ${badge.cls}`}>
                            {badge.label}
                          </span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Pagination Footer */}
        <div className="mt-3 flex items-center justify-between border-t border-[var(--border-hairline)] pt-3 text-xs">
          <span className="text-[11px] text-[var(--text-muted)]">
            每页 {PAGE_SIZE} 名，共 {total} 名
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="panel-subtle inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs disabled:opacity-35"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              上一页
            </button>
            <span className="px-2 font-mono text-xs text-[var(--text-secondary)]">
              {page} / {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="panel-subtle inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs disabled:opacity-35"
            >
              下一页
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
