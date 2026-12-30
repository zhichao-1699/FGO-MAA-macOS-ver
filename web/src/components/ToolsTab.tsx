import {
  AlertTriangle,
  Box,
  CloudDownload,
  Database,
  FolderGit2,
  Gift,
  HardDrive,
  ListChecks,
  Sparkles,
  UserCheck,
  Wrench,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { StorageInfo, TaskPluginInfo } from '../types';

interface Props {
  tasks: TaskPluginInfo[];
  onNotify: (msg: string, isError?: boolean) => void;
}

export function ToolsTab({ tasks, onNotify }: Props) {
  const [storage, setStorage] = useState<StorageInfo | null>(null);
  const [syncingMaster, setSyncingMaster] = useState(false);

  // Lottery quick planner state
  const [lotteryBoxes, setLotteryBoxes] = useState(10);
  const [lotteryResetGrand, setLotteryResetGrand] = useState(false);
  const [lotteryGiftBox, setLotteryGiftBox] = useState(true);
  const [lotteryPreview, setLotteryPreview] = useState<string | null>(null);

  // Skill upgrade quick planner state
  const [skillSpecs, setSkillSpecs] = useState('normal:1:1->10, normal:2:1->10, append:2:1->10');
  const [skillPreview, setSkillPreview] = useState<string | null>(null);

  const loadStorage = () => {
    api
      .getStorageInfo()
      .then(setStorage)
      .catch(() => {});
  };

  useEffect(() => {
    loadStorage();
  }, []);

  const handlePreviewLottery = async () => {
    try {
      const res = await api.dryRunTask('lottery', {
        target_boxes: lotteryBoxes,
        reset_when_grand_prize_obtained: lotteryResetGrand,
        auto_open_gift_box: lotteryGiftBox,
      });
      setLotteryPreview(JSON.stringify(res.metrics ?? res, null, 2));
      onNotify(`无限池抽箱计划校验通过（目标 ${lotteryBoxes} 箱）`);
    } catch (err) {
      onNotify(`无限池预览失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handlePreviewSkills = async () => {
    const specs = skillSpecs
      .split(/[,，\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const res = await api.dryRunTask('skill_upgrade', { targets: specs });
      setSkillPreview(JSON.stringify(res.metrics ?? res, null, 2));
      onNotify(`技能升级计划校验通过（共 ${specs.length} 项目标）`);
    } catch (err) {
      onNotify(`技能计划校验失败：${err instanceof Error ? err.message : String(err)}`, true);
    }
  };

  const handleRebuildMasterDb = async () => {
    setSyncingMaster(true);
    try {
      const res = await api.syncAtlasCatalog();
      loadStorage();
      onNotify(`总数据库已联网同步并重建：${res.synced_count} 名从者`);
    } catch (err) {
      onNotify(`联网更新总数据库失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setSyncingMaster(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Untested Warning Banner */}
      <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/45 bg-rose-950/35 px-4 py-3 text-sm text-rose-200">
        <AlertTriangle className="mt-0.5 h-4.5 w-4.5 shrink-0 text-rose-400" />
        <div>
          <strong className="font-bold text-rose-100">注意：小工具页面尚未经过实机测试，请勿使用。</strong>
          <span className="ml-1 text-xs text-rose-200/85">
            以下模块目前仅包含规划骨架与界面预览，暂未接入实机验证流程。
          </span>
        </div>
      </div>

      {/* Header */}
      <div className="panel-card rounded-xl p-5">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <Wrench className="h-4 w-4 text-sky-400" />
          迦勒底实用小工具箱
        </h2>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">
          汇总无限池抽箱、礼物盒筛选、批量技能升级等低频实用任务，以及后续扩展（自动喂从者 / 搓丸子 / 好友管理）和三层数据隔离状态管理。
        </p>
      </div>

      {/* Active Tool Modules */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Lottery Box Tool */}
        <div className="panel-card flex flex-col justify-between rounded-xl p-5">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-amber-300">
                <Box className="h-4 w-4" />
                无限池自动抽箱（Lottery）
              </h3>
              <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-300">
                状态机已内置
              </span>
            </div>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              支持设定目标箱数、抽到大奖自动重置奖池，以及自动衔接礼物盒筛选清理。
            </p>

            <div className="mt-3 space-y-2.5 text-xs">
              <div className="flex items-center gap-2">
                <span className="text-[var(--text-secondary)]">目标抽箱数</span>
                <input
                  type="number"
                  min={1}
                  max={999}
                  value={lotteryBoxes}
                  onChange={(e) => setLotteryBoxes(Math.max(1, Number(e.target.value) || 1))}
                  className="chaldea-input w-20 py-1 text-center text-xs"
                />
                <span className="text-[var(--text-muted)]">箱</span>
              </div>
              <div className="flex flex-wrap gap-4">
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={lotteryResetGrand}
                    onChange={(e) => setLotteryResetGrand(e.target.checked)}
                  />
                  中大奖后立即重置（前 10 箱）
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={lotteryGiftBox}
                    onChange={(e) => setLotteryGiftBox(e.target.checked)}
                  />
                  爆仓自动转入礼物盒清理
                </label>
              </div>
            </div>

            {lotteryPreview && (
              <pre className="mt-3 max-h-28 overflow-auto rounded-lg bg-slate-950/80 p-2.5 font-mono text-[11px] text-sky-200">
                {lotteryPreview}
              </pre>
            )}
          </div>

          <div className="mt-4 flex items-center justify-between border-t border-[var(--border-hairline)] pt-3 text-xs">
            <span className="text-[11px] text-[var(--text-muted)]">
              CLI：<code>fgo-maa task plan-lottery --boxes {lotteryBoxes}</code>
            </span>
            <button
              type="button"
              onClick={handlePreviewLottery}
              className="inline-flex items-center gap-1 rounded-lg bg-amber-400 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-300"
            >
              <Sparkles className="h-3.5 w-3.5" />
              校验抽箱计划
            </button>
          </div>
        </div>

        {/* Skill Upgrade Tool */}
        <div className="panel-card flex flex-col justify-between rounded-xl p-5">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-sky-300">
                <ListChecks className="h-4 w-4" />
                普通 + 附加技能批量升级
              </h3>
              <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-300">
                状态机已内置
              </span>
            </div>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              按 <code>normal:槽位:起点-&gt;终点</code> 或 <code>append:槽位:起点-&gt;终点</code> 编排连续强化队列。
            </p>

            <textarea
              value={skillSpecs}
              onChange={(e) => setSkillSpecs(e.target.value)}
              rows={2}
              className="chaldea-input mt-3 w-full font-mono text-xs"
            />

            {skillPreview && (
              <pre className="mt-3 max-h-28 overflow-auto rounded-lg bg-slate-950/80 p-2.5 font-mono text-[11px] text-sky-200">
                {skillPreview}
              </pre>
            )}
          </div>

          <div className="mt-4 flex items-center justify-between border-t border-[var(--border-hairline)] pt-3 text-xs">
            <span className="text-[11px] text-[var(--text-muted)]">支持主动 1–3 与追加 1–5</span>
            <button
              type="button"
              onClick={handlePreviewSkills}
              className="inline-flex items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-sky-400"
            >
              <Sparkles className="h-3.5 w-3.5" />
              校验升级队列
            </button>
          </div>
        </div>
      </div>

      {/* Upcoming / Extensible Utility Slots */}
      <div className="panel-card rounded-xl p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold">扩展小工具槽位（TaskRegistry 插件化架构）</h3>
          <span className="text-xs text-[var(--text-muted)]">已注册 {tasks.length} 个核心插件</span>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div className="panel-subtle rounded-xl p-3.5 text-xs">
            <div className="flex items-center gap-2 font-semibold text-emerald-300">
              <Gift className="h-4 w-4" />
              礼物盒 OCR 智能筛选领取
            </div>
            <p className="mt-1 text-[11px] text-[var(--text-secondary)]">
              已注册插件 <code>gift_box</code>：支持按种火堆叠数量与道具类型筛选领取。
            </p>
          </div>
          <div className="panel-subtle rounded-xl border-dashed p-3.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 font-semibold text-[var(--text-primary)]">
                <UserCheck className="h-4 w-4 text-violet-400" />
                自动喂从者 / 种火强化
              </span>
              <span className="rounded bg-slate-700/60 px-1.5 py-0.5 text-[10px] text-slate-300">
                预留扩展
              </span>
            </div>
            <p className="mt-1 text-[11px] text-[var(--text-muted)]">
              后续接入 100→120 圣杯喂养、自动选种火与大成功期间连续强化。
            </p>
          </div>
          <div className="panel-subtle rounded-xl border-dashed p-3.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 font-semibold text-[var(--text-primary)]">
                <Sparkles className="h-4 w-4 text-amber-400" />
                自动搓礼装经验丸 / 友情池
              </span>
              <span className="rounded bg-slate-700/60 px-1.5 py-0.5 text-[10px] text-slate-300">
                预留扩展
              </span>
            </div>
            <p className="mt-1 text-[11px] text-[var(--text-muted)]">
              后续接入批量友情池抽取与低星礼装自动合成经验丸。
            </p>
          </div>
        </div>
      </div>

      {/* Three-Layer Data Isolation & Sharing Panel (Item #10) */}
      <div className="panel-card rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <HardDrive className="h-4 w-4 text-cyan-400" />
              三层数据隔离架构（分享与离线免更新管理）
            </h3>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              基础运行框架、共享总数据库（可随包离线分享）与个人数据库（已加入 <code>.gitignore</code>，他人解包后自动独立建库）完全隔离。
            </p>
          </div>
          <button
            type="button"
            disabled={syncingMaster}
            onClick={handleRebuildMasterDb}
            className="panel-subtle inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-cyan-300 hover:border-cyan-400/50 disabled:opacity-50"
          >
            <CloudDownload className="h-3.5 w-3.5" />
            {syncingMaster ? '正在联网更新总库...' : '联网更新总数据库 (Atlas CN)'}
          </button>
        </div>

        {storage && (
          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3 text-xs">
            <div className="panel-subtle rounded-xl p-3.5">
              <div className="flex items-center gap-1.5 font-semibold text-sky-300">
                <FolderGit2 className="h-4 w-4" />
                1. 基础框架（代码与模板）
              </div>
              <div className="mt-1.5 break-all font-mono text-[10px] text-[var(--text-secondary)]">
                {storage.framework_root}
              </div>
              <div className="mt-1 text-[10px] text-[var(--text-muted)]">
                仅包含 <code>src/</code>、<code>web/</code>、<code>assets/</code>，无任何个人隐私。
              </div>
            </div>

            <div className="panel-subtle rounded-xl border-cyan-400/35 p-3.5">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 font-semibold text-cyan-300">
                  <Database className="h-4 w-4" />
                  2. 共享总数据库（离线可分享）
                </span>
                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                  {storage.master_db_ready ? '离线就绪' : '未构建'}
                </span>
              </div>
              <div className="mt-1.5 break-all font-mono text-[10px] text-[var(--text-secondary)]">
                {storage.master_db_dir}
              </div>
              <div className="mt-1.5 text-[11px] text-[var(--text-secondary)]">
                从者 <strong>{storage.master_meta.servant_count ?? 0}</strong> · 御主礼装{' '}
                <strong>{storage.master_meta.master_equip_count ?? 0}</strong> · 纹章{' '}
                <strong>{storage.master_meta.command_code_count ?? 0}</strong> · 多形态{' '}
                <strong>{storage.master_meta.multi_form_profile_count ?? 0}</strong>
              </div>
              <div className="mt-1 text-[10px] text-[var(--text-muted)]">
                体积仅 ~380 KB，打包分享后对方无需联网即可使用全部图鉴与多形态分类。
              </div>
            </div>

            <div className="panel-subtle rounded-xl border-amber-400/35 p-3.5">
              <div className="flex items-center gap-1.5 font-semibold text-amber-300">
                <HardDrive className="h-4 w-4" />
                3. 个人数据库（本地隔离）
              </div>
              <div className="mt-1.5 break-all font-mono text-[10px] text-[var(--text-secondary)]">
                {storage.user_data_dir}
              </div>
              <div className="mt-1.5 space-y-0.5 text-[10px] text-[var(--text-muted)]">
                <div>• <code>roster.db</code>：个人从者与羁绊礼装仓库</div>
                <div>• <code>presets.json</code>：纯编队/助战/剧本预设</div>
                <div>• <code>run_settings.json</code>：独立刷本统筹配置</div>
                <div>• <code>telemetry.db</code> &amp; <code>logs/</code>：刷本记录与留证</div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
