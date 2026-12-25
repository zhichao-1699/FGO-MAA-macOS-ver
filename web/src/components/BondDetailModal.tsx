import { Flame, Heart, Sparkles, X } from 'lucide-react';
import type { OwnedServantRecord } from '../types';

interface Props {
  servant: OwnedServantRecord;
  onClose: () => void;
}

export function computeServantBondToNext(s: OwnedServantRecord): number | null {
  if (s.bond_level >= 15) return 0;
  const bg = s.bond_growth ?? [];
  if (bg.length === 0 || s.bond_level < 0 || s.bond_level >= bg.length) return null;
  const pts = s.bond_points ?? 0;
  if (s.bond_level > 0 && pts <= 0) return null;
  return Math.max(0, bg[s.bond_level] - pts);
}

export function BondDetailModal({ servant, onClose }: Props) {
  const growth = servant.bond_growth ?? [];
  const curLv = servant.bond_level;
  const curLimit = Math.max(10, servant.bond_limit ?? Math.max(10, curLv));
  const rawPts = servant.bond_points ?? 0;
  const hasExactPoints = curLv === 0 || rawPts > 0;
  // Fallback baseline cumulative points when only integer bond_level is known (Chaldea import)
  const basePts = hasExactPoints
    ? rawPts
    : curLv > 0 && curLv - 1 < growth.length
      ? growth[curLv - 1]
      : 0;

  const isMax15 = curLv >= 15;
  const isAtCurrentCap = !isMax15 && (servant.bond_capped || (curLv >= 10 && curLv >= curLimit));

  const curLevelFloor = curLv > 0 && curLv - 1 < growth.length ? growth[curLv - 1] : 0;
  const nextLevelTarget = !isMax15 && curLv < growth.length ? growth[curLv] : null;
  const stepTotalForCurrent =
    nextLevelTarget !== null ? Math.max(1, nextLevelTarget - curLevelFloor) : null;
  const nextRemainingExact =
    nextLevelTarget !== null && hasExactPoints ? Math.max(0, nextLevelTarget - rawPts) : null;
  const currentProgressPct =
    nextLevelTarget !== null && stepTotalForCurrent !== null && hasExactPoints
      ? Math.max(
          0,
          Math.min(100, ((rawPts - curLevelFloor) / stepTotalForCurrent) * 100)
        )
      : isMax15
        ? 100
        : 0;

  // Build level-by-level progression from (curLv + 1) up to 15
  const rows: {
    targetLv: number;
    stepCost: number;
    cumulativeTarget: number;
    remainingFromNow: number;
    needsDreamfire: boolean;
    sqReward: number;
    isNext: boolean;
  }[] = [];

  if (growth.length >= 15 && !isMax15) {
    for (let lv = curLv + 1; lv <= 15; lv += 1) {
      const cumTarget = growth[lv - 1];
      const prevTarget = lv >= 2 ? growth[lv - 2] : 0;
      const stepCost = Math.max(0, cumTarget - prevTarget);
      const remainingFromNow = Math.max(0, cumTarget - basePts);
      rows.push({
        targetLv: lv,
        stepCost,
        cumulativeTarget: cumTarget,
        remainingFromNow,
        needsDreamfire: lv > curLimit,
        sqReward: lv >= 11 ? 30 : 0,
        isNext: lv === curLv + 1,
      });
    }
  }

  const totalTo15 = growth.length >= 15 ? Math.max(0, growth[14] - basePts) : null;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-4"
      onClick={onClose}
    >
      <div
        className="panel-card flex max-h-[86vh] w-full max-w-2xl flex-col rounded-2xl border-rose-400/35 p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[var(--border-hairline)] pb-3">
          <div className="flex items-center gap-3">
            {servant.avatar_url ? (
              <img
                src={servant.avatar_url}
                alt={servant.name}
                className="h-12 w-12 shrink-0 rounded-xl border border-[var(--border-hairline)] object-cover"
              />
            ) : (
              <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-[var(--border-hairline)] bg-slate-900 text-xs font-bold text-sky-300">
                {servant.servant_class.slice(0, 3)}
              </div>
            )}
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-base font-bold">{servant.name}</h3>
                <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-[11px] font-semibold text-sky-200">
                  {servant.servant_class} · ★{servant.rarity}
                </span>
                <span className="rounded bg-rose-500/20 px-2 py-0.5 text-xs font-bold text-rose-200">
                  <Heart className="mr-1 inline h-3 w-3" />
                  羁绊 {curLv} / {curLimit}
                  {isMax15 ? '（已满15）' : isAtCurrentCap ? '（达当前上限）' : ''}
                </span>
              </div>
              <div className="mt-1 text-xs text-[var(--text-secondary)]">
                {hasExactPoints ? (
                  <>
                    当前累计羁绊值：<strong className="font-mono text-sky-200">{rawPts.toLocaleString()}</strong>
                    {growth.length >= 15 && (
                      <span className="ml-2 text-[var(--text-muted)]">
                        （满 15 绊总需 {growth[14].toLocaleString()}）
                      </span>
                    )}
                  </>
                ) : (
                  <span className="text-amber-300">
                    尚未导入抓包精确点数，当前按 Lv.{curLv} 起始阈值（{basePts.toLocaleString()}）推算；导入抓包响应后可精确到个位数
                  </span>
                )}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-slate-400 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Highlight Summary Cards */}
        <div className="mt-3.5 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          <div className="rounded-xl border border-rose-400/35 bg-rose-950/20 p-3">
            <div className="text-[11px] text-rose-200/80">
              {isMax15 ? '当前状态' : `升至羁绊 ${curLv + 1} 所需`}
            </div>
            <div className="mt-1 font-mono text-lg font-black text-rose-200">
              {isMax15
                ? '已达 15 绊上限'
                : nextRemainingExact !== null
                  ? nextRemainingExact.toLocaleString()
                  : stepTotalForCurrent !== null
                    ? `≤ ${stepTotalForCurrent.toLocaleString()}`
                    : '—'}
            </div>
            {!isMax15 && isAtCurrentCap && (
              <div className="mt-0.5 flex items-center gap-1 text-[10px] text-amber-300">
                <Flame className="h-3 w-3" />
                需先喂梦火解锁至 {curLimit + 1} 绊
              </div>
            )}
          </div>

          <div className="rounded-xl border border-sky-400/30 bg-sky-950/20 p-3">
            <div className="text-[11px] text-sky-200/80">距满 15 绊总计还差</div>
            <div className="mt-1 font-mono text-lg font-black text-sky-200">
              {isMax15 ? '0' : totalTo15 !== null ? totalTo15.toLocaleString() : '—'}
            </div>
            {!isMax15 && curLimit < 15 && (
              <div className="mt-0.5 text-[10px] text-[var(--text-secondary)]">
                满 15 绊还需 <strong>{15 - curLimit}</strong> 颗梦火
              </div>
            )}
          </div>

          <div className="rounded-xl border border-amber-400/30 bg-amber-950/20 p-3">
            <div className="text-[11px] text-amber-200/80">剩余梦火圣晶石收益</div>
            <div className="mt-1 flex items-baseline gap-1 font-mono text-lg font-black text-amber-200">
              <Sparkles className="h-4 w-4 text-amber-300" />
              {Math.max(0, 15 - Math.max(10, curLv)) * 30} 石
            </div>
            <div className="mt-0.5 text-[10px] text-[var(--text-secondary)]">
              11~15 绊每级 +30 圣晶石
            </div>
          </div>
        </div>

        {/* Current Level Progress Bar */}
        {!isMax15 && nextLevelTarget !== null && stepTotalForCurrent !== null && (
          <div className="mt-3 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-subtle)]/50 p-3">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-semibold text-[var(--text-primary)]">
                Lv.{curLv} → Lv.{curLv + 1} 进度
              </span>
              <span className="font-mono text-[var(--text-secondary)]">
                {hasExactPoints
                  ? `${Math.max(0, rawPts - curLevelFloor).toLocaleString()} / ${stepTotalForCurrent.toLocaleString()} (${currentProgressPct.toFixed(1)}%)`
                  : `本级满额 ${stepTotalForCurrent.toLocaleString()}（待导入抓包点数）`}
              </span>
            </div>
            <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-rose-500 to-amber-400 transition-all"
                style={{ width: `${currentProgressPct}%` }}
              />
            </div>
          </div>
        )}

        {/* Full Table up to Bond 15 */}
        <div className="mt-3.5 flex-1 overflow-y-auto rounded-xl border border-[var(--border-hairline)]">
          {growth.length < 15 ? (
            <div className="p-6 text-center text-xs text-[var(--text-muted)]">
              暂无该从者的离线羁绊成长表，请点击从者仓库右上角「同步 Atlas CN」补全基础数据。
            </div>
          ) : isMax15 ? (
            <div className="p-6 text-center text-xs font-semibold text-emerald-300">
              该从者已达到最高 15 绊（累计阈值 {growth[14].toLocaleString()}），出战时可为全队提供「梦火的引导」+25% 羁绊加成。
            </div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-slate-900/95 text-[11px] text-[var(--text-secondary)]">
                <tr className="border-b border-[var(--border-hairline)]">
                  <th className="px-3 py-2 font-semibold">目标等级</th>
                  <th className="px-3 py-2 text-right font-semibold">本级单段所需</th>
                  <th className="px-3 py-2 text-right font-semibold">
                    {hasExactPoints ? '距当前还差' : '预计累计还差'}
                  </th>
                  <th className="px-3 py-2 text-right font-semibold">累计总阈值</th>
                  <th className="px-3 py-2 font-semibold">备注</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)]/50">
                {rows.map((r) => (
                  <tr
                    key={r.targetLv}
                    className={
                      r.isNext
                        ? 'bg-rose-500/12 font-semibold text-rose-100'
                        : 'hover:bg-slate-800/35'
                    }
                  >
                    <td className="px-3 py-2">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="font-bold">羁绊 {r.targetLv}</span>
                        {r.isNext && (
                          <span className="rounded bg-rose-500/30 px-1.5 py-0.5 text-[10px] text-rose-200">
                            下一级
                          </span>
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[var(--text-secondary)]">
                      {r.stepCost.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono font-bold text-emerald-300">
                      {r.remainingFromNow.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[var(--text-muted)]">
                      {r.cumulativeTarget.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-[11px]">
                      <div className="flex flex-wrap items-center gap-1">
                        {r.sqReward > 0 && (
                          <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                            +{r.sqReward} 石
                          </span>
                        )}
                        {r.needsDreamfire && (
                          <span className="rounded bg-orange-500/15 px-1.5 py-0.5 text-[10px] text-orange-300">
                            需梦火
                          </span>
                        )}
                        {r.targetLv === 10 && (
                          <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-200">
                            羁绊礼装
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
