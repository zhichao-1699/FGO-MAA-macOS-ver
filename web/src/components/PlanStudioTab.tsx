import { ArrowRight, CheckCircle2, FileCode2, Link2, Sparkles, Swords, Users, Wand2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { loadPersisted, savePersisted } from '../utils/persist';

const PLAN_STUDIO_KEY = 'fgo_maa_ui_v1_plan_studio';
import type {
  BattleAction,
  BattlePlan,
  ImportedTeamServant,
  PlanImportResponse,
  PresetConfig,
  TeamSlotConfig,
} from '../types';

interface Props {
  preset: PresetConfig;
  onChange: (next: PresetConfig) => void;
  onApplyAndGoHome: (next: PresetConfig) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

const SAMPLE_FGA = 'b2gh25,#,ef5,#,ai14';
const SAMPLE_YAML = `name: 摩根公主奥伯龙-3T
fga_command: b2gh25,#,ef5,#,ai14
default_card_priority: WB,WA,WQ,B,A,Q,RB,RA,RQ
`;

function formatAction(action: BattleAction): { label: string; tone: string } {
  const kind = action.kind ?? '';
  if (kind === 'servant_skill' || (action.servant && action.skill)) {
    const tgt =
      action.targets && action.targets.length > 0
        ? ` → ${action.targets.join(', ').replace(/servant_/g, '从者')}`
        : '';
    return {
      label: `从者${action.servant} 技能${action.skill}${tgt}`,
      tone: 'bg-sky-500/15 text-sky-300 border-sky-400/30',
    };
  }
  if (kind === 'master_skill') {
    const tgt = action.target ? ` → ${action.target.replace(/servant_/g, '从者')}` : '';
    return {
      label: `御主技能${action.skill}${tgt}`,
      tone: 'bg-violet-500/15 text-violet-300 border-violet-400/30',
    };
  }
  if (kind === 'order_change') {
    return {
      label: `换人 前排${action.starting} ⇄ 后排${action.sub}`,
      tone: 'bg-amber-500/15 text-amber-300 border-amber-400/30',
    };
  }
  if (kind === 'attack' || action.nps) {
    const nps = (action.nps ?? []).map((n) => `从者${n}宝具`).join(' + ');
    return {
      label: nps ? `释放 ${nps}` : '普通攻击选卡',
      tone: 'bg-rose-500/15 text-rose-300 border-rose-400/35 font-semibold',
    };
  }
  if (kind === 'target_enemy') {
    return {
      label: `锁定敌方 ${action.enemy} 号位`,
      tone: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/30',
    };
  }
  return {
    label: JSON.stringify(action),
    tone: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
  };
}

function mergeImportedTeam(
  currentSlots: TeamSlotConfig[],
  imported?: ImportedTeamServant[]
): TeamSlotConfig[] {
  if (!imported || imported.length === 0) return currentSlots;
  const hasSupport = imported.some((m) => m.is_support);
  return currentSlots.map((slot, idx) => {
    const found = imported[idx];
    if (!found) return slot;
    return {
      ...slot,
      sn: found.sn || slot.sn,
      name: found.name || slot.name,
      servant_class: found.servant_class || slot.servant_class,
      rarity: found.rarity ?? slot.rarity,
      np_color: found.np_color ?? slot.np_color,
      is_support: hasSupport ? found.is_support : slot.is_support,
    };
  });
}

export function PlanStudioTab({ preset, onChange, onApplyAndGoHome, onNotify }: Props) {
  const savedStudio = useMemo(
    () =>
      loadPersisted<{
        sourceType?: 'auto' | 'chaldea_url' | 'fga_cmd' | 'yaml' | 'json';
        rawInput?: string;
      }>(PLAN_STUDIO_KEY, {}),
    []
  );
  const [sourceType, setSourceType] = useState<'auto' | 'chaldea_url' | 'fga_cmd' | 'yaml' | 'json'>(
    savedStudio.sourceType ?? 'auto'
  );
  const [rawInput, setRawInput] = useState(
    savedStudio.rawInput !== undefined ? savedStudio.rawInput : preset.plan_source || SAMPLE_FGA
  );
  const [importing, setImporting] = useState(false);
  const [lastImport, setLastImport] = useState<PlanImportResponse | null>(null);

  useEffect(() => {
    savePersisted(PLAN_STUDIO_KEY, { sourceType, rawInput });
  }, [sourceType, rawInput]);

  const runImport = async (jumpHome: boolean) => {
    if (!rawInput.trim()) return;
    setImporting(true);
    try {
      const res = await api.importPlan(sourceType, rawInput.trim());
      setLastImport(res);
      const detected =
        res.detected_format === 'chaldea_url' ||
        res.detected_format === 'yaml' ||
        res.detected_format === 'json'
          ? res.detected_format
          : 'fga_cmd';
      const nextSlots = mergeImportedTeam(preset.team_slots, res.team_servants);
      const supportMember = nextSlots.find((s) => s.is_support && s.name);
      const nextPreset: PresetConfig = {
        ...preset,
        plan_source_type: detected,
        plan_source: rawInput.trim(),
        plan: res.plan,
        team_slots: nextSlots,
        master_equip_name: res.master_equip?.name || preset.master_equip_name,
        support: supportMember
          ? { ...preset.support, servant_names: [supportMember.name] }
          : preset.support,
      };
      if (jumpHome) {
        onApplyAndGoHome(nextPreset);
      } else {
        onChange(nextPreset);
      }
      const teamHint =
        res.team_servants && res.team_servants.length > 0
          ? `，并同步 ${res.team_servants.length} 名编队从者`
          : '';
      onNotify(
        `解析完成：${res.summary.name}（${res.summary.wave_count} 波 / ${res.summary.action_count} 动作${teamHint}）已输出至编队执行页`
      );
    } catch (err) {
      onNotify(`剧本解析失败：${err instanceof Error ? err.message : String(err)}`, true);
    } finally {
      setImporting(false);
    }
  };

  const activePlan: BattlePlan | null = lastImport?.plan ?? preset.plan;

  return (
    <div className="space-y-5">
      {/* Importer Panel */}
      <div className="panel-card rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Wand2 className="h-4 w-4 text-sky-400" />
              剧本工坊（Chaldea Laplace 分享链接 / FGA / YAML 自动转换）
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              转换完成后自动将标准化波次剧本与 Chaldea 编队从者直接输出到「编队与执行」首页，并可在首页继续可视化微调
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => {
                setSourceType('fga_cmd');
                setRawInput(SAMPLE_FGA);
              }}
              className="panel-subtle rounded-md px-2.5 py-1 hover:border-sky-400/50"
            >
              填入 3T 示例串
            </button>
            <button
              type="button"
              onClick={() => {
                setSourceType('yaml');
                setRawInput(SAMPLE_YAML);
              }}
              className="panel-subtle rounded-md px-2.5 py-1 hover:border-sky-400/50"
            >
              填入 YAML 示例
            </button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {(
            [
              ['auto', '自动识别'],
              ['chaldea_url', 'Chaldea 分享链接'],
              ['fga_cmd', 'FGA 命令串'],
              ['yaml', 'YAML 剧本'],
              ['json', 'Chaldea / FGA JSON'],
            ] as const
          ).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              onClick={() => setSourceType(val)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                sourceType === val
                  ? 'border-sky-400/60 bg-sky-500/20 text-sky-300'
                  : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>

        <textarea
          value={rawInput}
          onChange={(e) => setRawInput(e.target.value)}
          rows={4}
          placeholder="粘贴 https://link.chaldea.center/laplace/share?data=... 或 FGA 指令串（如 b2gh25,#,ef5,#,ai14）或 YAML / JSON..."
          className="chaldea-input mt-3 w-full font-mono text-xs"
        />

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
            <Link2 className="h-3.5 w-3.5 text-sky-400" />
            提示：Chaldea 链接会自动解包 Gzip + 识别编队从者 + 过滤非单体技能多余目标
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={importing}
              onClick={() => runImport(false)}
              className="panel-subtle inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium hover:border-sky-400/50 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5 text-sky-400" />
              仅解析并同步
            </button>
            <button
              type="button"
              disabled={importing}
              onClick={() => runImport(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
            >
              {importing ? '转换中...' : '转换并输出到编队执行页'}
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Detected Chaldea Team Preview */}
      {lastImport?.team_servants && lastImport.team_servants.length > 0 && (
        <div className="panel-card rounded-xl p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
            <Users className="h-4 w-4" />
            已从 Chaldea 链接提取并同步至执行页的编队成员
            {lastImport.master_equip?.name && (
              <span className="ml-2 rounded bg-violet-500/20 px-2 py-0.5 text-[11px] text-violet-200">
                御主礼装：{lastImport.master_equip.name}
              </span>
            )}
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {lastImport.team_servants.map((svt) => (
              <span
                key={svt.slot}
                className="panel-subtle rounded-lg px-3 py-1.5 text-xs"
              >
                <span className="mr-1.5 text-[10px] text-sky-400">#{svt.slot}</span>
                <span className="font-semibold">{svt.name || svt.sn}</span>
                {svt.is_support && (
                  <span className="ml-1.5 rounded bg-emerald-500/20 px-1 text-[10px] text-emerald-300">
                    助战
                  </span>
                )}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Visual Wave Timeline */}
      <div className="panel-card rounded-xl p-5">
        <div className="flex items-center justify-between">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Swords className="h-4 w-4 text-amber-400" />
            战斗波次转换预览
          </h3>
          {activePlan && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {activePlan.name} · {activePlan.waves.length} 波次
            </span>
          )}
        </div>

        {!activePlan ? (
          <div className="mt-4 rounded-xl border border-dashed border-[var(--border-hairline)] p-8 text-center text-xs text-[var(--text-muted)]">
            点击上方「转换并输出到编队执行页」即可自动解析并同步至执行页
          </div>
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
            {activePlan.waves.map((wave, wIdx) => (
              <div key={wIdx} className="panel-subtle rounded-xl p-4">
                <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-2">
                  <span className="text-xs font-bold tracking-wider text-amber-400 uppercase">
                    WAVE {wIdx + 1} / {activePlan.waves.length}
                  </span>
                  <span className="text-[11px] text-[var(--text-muted)]">
                    {wave.turns.length} 回合
                  </span>
                </div>
                <div className="mt-3 space-y-3">
                  {wave.turns.map((turn, tIdx) => (
                    <div key={tIdx}>
                      <div className="mb-1.5 text-[11px] font-medium text-[var(--text-secondary)]">
                        Turn {tIdx + 1}
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {turn.actions.length === 0 ? (
                          <span className="text-[11px] text-[var(--text-muted)]">
                            无预设动作（按出卡优先级普攻）
                          </span>
                        ) : (
                          turn.actions.map((act, aIdx) => {
                            const fmt = formatAction(act);
                            return (
                              <span
                                key={aIdx}
                                className={`rounded-md border px-2 py-1 text-[11px] ${fmt.tone}`}
                              >
                                {fmt.label}
                              </span>
                            );
                          })
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        {lastImport && (
          <details className="mt-4 text-xs">
            <summary className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--text-muted)] hover:text-[var(--text-primary)]">
              <FileCode2 className="h-3.5 w-3.5" />
              查看标准 BattlePlan IR JSON
            </summary>
            <pre className="mt-2 max-h-60 overflow-auto rounded-lg bg-slate-950/80 p-3 font-mono text-[11px] text-slate-300">
              {JSON.stringify(lastImport.plan, null, 2)}
            </pre>
          </details>
        )}
      </div>
    </div>
  );
}
