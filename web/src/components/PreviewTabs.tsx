import { Calculator, Crown, Database, Download, ScanLine, Sparkles, Upload } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { ServantCatalogItem } from '../types';

export function RosterPreviewTab() {
  const [servants, setServants] = useState<ServantCatalogItem[]>([]);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    api
      .searchServants(filter, 24)
      .then(setServants)
      .catch(() => {});
  }, [filter]);

  return (
    <div className="space-y-5">
      <div className="panel-card flex flex-wrap items-center justify-between gap-4 rounded-xl p-5">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-amber-400/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
            M5.3 规划视图 · REQ-14 个人从者仓库
          </div>
          <h2 className="mt-2 flex items-center gap-2 text-base font-semibold">
            <Database className="h-4 w-4 text-sky-400" />
            个人从者仓库与练度档案
          </h2>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            支持一键导入 Chaldea 个人练度 JSON、游戏内灵基一览自动翻页扫描，以及刷本结算羁绊升级自动实时回写
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-400/40 bg-sky-500/15 px-3.5 py-2 text-xs font-medium text-sky-300 opacity-75"
          >
            <Upload className="h-3.5 w-3.5" />
            导入 Chaldea JSON（M5.3）
          </button>
          <button
            type="button"
            disabled
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-500/15 px-3.5 py-2 text-xs font-medium text-amber-300 opacity-75"
          >
            <ScanLine className="h-3.5 w-3.5" />
            扫描游戏内灵基一览（M5.3）
          </button>
          <button
            type="button"
            disabled
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3.5 py-2 text-xs text-[var(--text-secondary)] opacity-75"
          >
            <Download className="h-3.5 w-3.5" />
            同步 Atlas CN 图鉴
          </button>
        </div>
      </div>

      <div className="panel-card rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="预览本地已接入的从者图鉴数据（输入中文名/别名筛选）..."
            className="chaldea-input w-full max-w-md text-xs"
          />
          <span className="text-xs text-[var(--text-muted)]">
            已连通本地 GameDataCatalog（当前展示 {servants.length} 名）
          </span>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
          {servants.map((svt, i) => {
            const sampleOwned = i < 4;
            return (
              <div
                key={`${svt.sn}-${svt.name}`}
                className={`rounded-xl border p-3 transition ${
                  sampleOwned
                    ? 'border-sky-400/45 bg-sky-500/10'
                    : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] opacity-60'
                }`}
              >
                <div className="flex items-center justify-between text-[10px]">
                  <span className="font-mono text-[var(--text-muted)]">{svt.servant_class}</span>
                  <span className="text-amber-400">{'★'.repeat(Math.min(5, svt.rarity))}</span>
                </div>
                <div className="mt-1.5 truncate text-xs font-semibold">{svt.name}</div>
                <div className="mt-2 flex flex-wrap gap-1 text-[10px]">
                  {sampleOwned ? (
                    <>
                      <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-emerald-300">
                        Lv.120
                      </span>
                      <span className="rounded bg-pink-500/20 px-1.5 py-0.5 text-pink-300">
                        绊10
                      </span>
                      <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-amber-300">
                        10/10/10
                      </span>
                    </>
                  ) : (
                    <span className="text-[var(--text-muted)]">待同步拥有状态</span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function BondOptimizerPreviewTab() {
  return (
    <div className="space-y-5">
      <div className="panel-card rounded-xl p-5">
        <div className="inline-flex items-center gap-1.5 rounded-full bg-amber-400/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
          M5.3 规划视图 · REQ-15 羁绊最大化自动配队器
        </div>
        <h2 className="mt-2 flex items-center gap-2 text-base font-semibold">
          <Calculator className="h-4 w-4 text-amber-400" />
          羁绊最大化自动配队器（交互蓝图预览）
        </h2>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">
          结合个人从者仓库与已拥有羁绊礼装（特性/阵营/职阶映射），按 Cost、冠位战、必上打手与羁绊上限毫秒级求解 Top-5 最优蹭绊编队。
        </p>

        <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-3">
          <div className="panel-subtle rounded-xl p-4 text-xs">
            <div className="font-semibold text-sky-300">1. 关卡与 Cost 约束</div>
            <ul className="mt-2 space-y-1.5 text-[var(--text-secondary)]">
              <li>• 总 Cost 上限（如 113 / 117）</li>
              <li>• 关卡基础羁绊（用于换算 +50 固定值 vs +20% 礼装）</li>
              <li className="flex items-center gap-1 text-amber-300">
                <Crown className="h-3.5 w-3.5" /> 冠位战模式（3 礼装位与专属加成）
              </li>
              <li>• 限定职阶 / 排除已满绊从者 / 仅选 &lt;9 绊</li>
            </ul>
          </div>

          <div className="panel-subtle rounded-xl p-4 text-xs">
            <div className="font-semibold text-amber-300">2. 固定打手 & 个人加成礼装</div>
            <ul className="mt-2 space-y-1.5 text-[var(--text-secondary)]">
              <li>• 锁定 1–3 名必上速刷核心（如摩根 + 奥伯龙）</li>
              <li>• 勾选已拥有的特性羁绊礼装（午餐 / TT / 肖像 / 特性 +20%）</li>
              <li>• 自动匹配 Atlas Academy 全特性列表</li>
            </ul>
          </div>

          <div className="panel-subtle rounded-xl p-4 text-xs">
            <div className="flex items-center gap-1 font-semibold text-emerald-300">
              <Sparkles className="h-3.5 w-3.5" /> 3. 分支定界 Top-K 推荐输出
            </div>
            <ul className="mt-2 space-y-1.5 text-[var(--text-secondary)]">
              <li>• 毫秒级输出前 5 套总羁绊最高编队</li>
              <li>• 逐槽展示 Cost、触发特性礼装与单局羁绊明细</li>
              <li>• 一键关联回「控制台」作为当前编队预设</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
