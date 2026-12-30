import {
  AlertCircle,
  CheckCircle2,
  FolderInput,
  FolderOpen,
  HardDrive,
  Loader2,
  X,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { StorageInfo, StorageMigrateResponse } from '../types';

interface Props {
  open: boolean;
  mode: 'first_launch' | 'migrate';
  storage: StorageInfo;
  isRunBusy?: boolean;
  onClose: () => void;
  onCompleted: (res: StorageMigrateResponse) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export function StorageSetupModal({
  open,
  mode,
  storage,
  isRunBusy = false,
  onClose,
  onCompleted,
  onNotify,
}: Props) {
  const defaultDir = storage.default_user_data_dir || storage.user_data_dir;
  const isCurrentlyDefault =
    storage.user_data_dir.replace(/\/+$/, '') === defaultDir.replace(/\/+$/, '');

  const [choice, setChoice] = useState<'default' | 'custom'>(
    mode === 'first_launch' ? 'default' : isCurrentlyDefault ? 'custom' : 'default'
  );
  const [customPath, setCustomPath] = useState<string>('');
  const [resolvedPreview, setResolvedPreview] = useState<string>('');
  const [switchOnly, setSwitchOnly] = useState(false);
  const [picking, setPicking] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (!open) return;
    setErrorMsg('');
    setSwitchOnly(false);
    setPicking(false);
    setSubmitting(false);
    if (mode === 'first_launch') {
      setChoice('default');
      setCustomPath('');
      setResolvedPreview('');
    } else {
      setChoice(isCurrentlyDefault ? 'custom' : 'default');
      setCustomPath('');
      setResolvedPreview('');
    }
  }, [open, mode, isCurrentlyDefault]);

  if (!open) return null;

  const computeLocalPreview = (raw: string): string => {
    const trimmed = raw.trim().replace(/\/+$/, '');
    if (!trimmed) return '';
    if (trimmed.endsWith('/user_data') || trimmed === 'user_data') return trimmed;
    return `${trimmed}/user_data`;
  };

  const handlePickFolder = async () => {
    setErrorMsg('');
    setPicking(true);
    try {
      const res = await api.pickStorageFolder();
      if (!res.cancelled && res.path) {
        setChoice('custom');
        setCustomPath(res.path);
        setResolvedPreview(res.resolved_user_data_dir || computeLocalPreview(res.path));
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setPicking(false);
    }
  };

  const handleConfirm = async () => {
    if (isRunBusy) {
      setErrorMsg('自动刷本运行中，请先停机后再修改或迁移个人数据目录');
      return;
    }
    if (choice === 'custom' && !customPath.trim()) {
      setErrorMsg('请先选择或输入目标文件夹路径');
      return;
    }
    setErrorMsg('');
    setSubmitting(true);
    try {
      const res = await api.migrateStorage({
        mode: choice,
        target_dir: choice === 'custom' ? customPath.trim() : '',
        strategy: mode === 'migrate' && switchOnly ? 'switch_only' : 'auto',
      });
      if (res.migrated) {
        const extra = res.backup_dir
          ? `（目标原有文件已备份至 ${res.backup_dir.split('/').pop()}）`
          : '';
        onNotify(
          `个人数据已迁移至 ${res.target_dir}（同步 ${res.copied_files} 个文件，原目录已保留备份）${extra}`
        );
      } else if (res.adopted_existing) {
        onNotify(`已切换并加载目标目录已有数据：${res.target_dir}`);
      } else {
        onNotify(`个人数据目录已设置为：${res.target_dir}`);
      }
      onCompleted(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const effectivePreview =
    choice === 'default'
      ? defaultDir
      : resolvedPreview || computeLocalPreview(customPath) || '（尚未选择目标文件夹）';

  const title =
    mode === 'first_launch' ? '首次启动：选择个人数据存放位置' : '迁移 / 调整个人数据存放位置';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={() => {
        if (mode === 'migrate' && !submitting) onClose();
      }}
    >
      <div
        className="panel-card w-full max-w-xl rounded-2xl p-6 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            {mode === 'first_launch' ? (
              <HardDrive className="h-5 w-5 shrink-0 text-sky-400" />
            ) : (
              <FolderInput className="h-5 w-5 shrink-0 text-amber-400" />
            )}
            <div>
              <h3 className="text-base font-bold text-[var(--text-primary)]">{title}</h3>
              <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                {mode === 'first_launch'
                  ? '用于独立保存你的从者仓库、编队预设、刷本配置与自建礼装模板，升级替换 App 时不会丢失。后续也可随时在「使用须知」底部迁移。'
                  : '调整 user_data 的存放目录后会自动同步数据并实时热切换连接，无需重启 App。'}
              </p>
            </div>
          </div>
          {mode === 'migrate' && (
            <button
              type="button"
              disabled={submitting}
              onClick={onClose}
              className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-white/10 hover:text-[var(--text-primary)] disabled:opacity-40"
              aria-label="关闭"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        {mode === 'migrate' && (
          <div className="mt-4 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2.5 text-xs">
            <div className="text-[var(--text-muted)]">当前正在使用的个人数据目录</div>
            <div className="mt-1 break-all font-mono text-amber-300">{storage.user_data_dir}</div>
          </div>
        )}

        <div className="mt-4 space-y-3">
          {/* Option 1: Default App sibling directory */}
          <label
            className={`block cursor-pointer rounded-xl border p-4 transition ${
              choice === 'default'
                ? 'border-sky-400/70 bg-sky-500/10'
                : 'border-white/10 bg-white/[0.02] hover:border-white/25'
            }`}
          >
            <div className="flex items-start gap-3">
              <input
                type="radio"
                name="storage-mode"
                checked={choice === 'default'}
                onChange={() => {
                  setChoice('default');
                  setErrorMsg('');
                }}
                className="mt-1 accent-sky-400"
              />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-[var(--text-primary)]">
                    默认保存在 App 所在目录
                  </span>
                  <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-[11px] font-medium text-sky-300">
                    推荐
                  </span>
                  {storage.has_existing_default_data && (
                    <span className="inline-flex items-center gap-1 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[11px] font-medium text-emerald-300">
                      <CheckCircle2 className="h-3 w-3" />
                      检测到已有数据
                    </span>
                  )}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-[var(--text-secondary)]">
                  与 <code className="text-[var(--text-primary)]">FGO-MAA.app</code>{' '}
                  并排存放，方便日常查看与随身备份。
                </p>
                <div className="mt-1.5 break-all font-mono text-xs text-sky-300">{defaultDir}</div>
              </div>
            </div>
          </label>

          {/* Option 2: Custom directory */}
          <label
            className={`block cursor-pointer rounded-xl border p-4 transition ${
              choice === 'custom'
                ? 'border-amber-400/70 bg-amber-500/10'
                : 'border-white/10 bg-white/[0.02] hover:border-white/25'
            }`}
          >
            <div className="flex items-start gap-3">
              <input
                type="radio"
                name="storage-mode"
                checked={choice === 'custom'}
                onChange={() => {
                  setChoice('custom');
                  setErrorMsg('');
                }}
                className="mt-1 accent-amber-400"
              />
              <div className="min-w-0 flex-1 space-y-2.5">
                <div>
                  <div className="text-sm font-semibold text-[var(--text-primary)]">
                    自行指定其他目录
                  </div>
                  <p className="mt-0.5 text-xs leading-relaxed text-[var(--text-secondary)]">
                    可存放在文稿、外接硬盘或 iCloud 云盘同步文件夹中；若所选文件夹本身不是{' '}
                    <code>user_data</code> 且尚未包含数据，将自动在其下创建{' '}
                    <code>user_data/</code> 子目录。
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={picking || submitting}
                    onClick={(e) => {
                      e.preventDefault();
                      void handlePickFolder();
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/30 disabled:opacity-50"
                  >
                    {picking ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <FolderOpen className="h-3.5 w-3.5" />
                    )}
                    {picking ? '等待访达选择...' : '在访达中选择文件夹...'}
                  </button>
                  <input
                    type="text"
                    value={customPath}
                    onFocus={() => setChoice('custom')}
                    onChange={(e) => {
                      setChoice('custom');
                      setCustomPath(e.target.value);
                      setResolvedPreview('');
                      setErrorMsg('');
                    }}
                    placeholder="或直接粘贴文件夹路径，如 ~/Documents/FGO-MAA"
                    className="chaldea-input min-w-[200px] flex-1 px-2.5 py-1.5 font-mono text-xs"
                  />
                </div>

                {choice === 'custom' && customPath.trim() && (
                  <div className="rounded-lg bg-black/30 px-2.5 py-1.5 text-xs">
                    <span className="text-[var(--text-muted)]">实际数据路径：</span>
                    <span className="break-all font-mono text-amber-300">{effectivePreview}</span>
                  </div>
                )}
              </div>
            </div>
          </label>
        </div>

        {mode === 'migrate' && (
          <div className="mt-3.5 space-y-2 rounded-xl border border-white/10 bg-white/[0.02] px-3.5 py-2.5 text-xs text-[var(--text-secondary)]">
            <p className="leading-relaxed">
              安全迁移说明：会将当前目录中的数据库、预设、刷本配置与自建礼装模板完整拷贝到目标路径并自动更新链接；
              <strong className="text-[var(--text-primary)]">原目录文件会完整保留作为备份</strong>
              ，不会静默删除。
            </p>
            <label className="flex cursor-pointer items-center gap-2 pt-0.5 text-[var(--text-primary)]">
              <input
                type="checkbox"
                checked={switchOnly}
                onChange={(e) => setSwitchOnly(e.target.checked)}
                className="accent-sky-400"
              />
              <span>仅切换路径不复制当前文件（适合直接加载目标位置已有的历史数据）</span>
            </label>
          </div>
        )}

        {errorMsg && (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-950/50 px-3.5 py-2.5 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="mt-5 flex items-center justify-end gap-2.5">
          {mode === 'migrate' && (
            <button
              type="button"
              disabled={submitting}
              onClick={onClose}
              className="panel-subtle rounded-lg px-4 py-2 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] disabled:opacity-50"
            >
              取消
            </button>
          )}
          <button
            type="button"
            disabled={submitting || picking || isRunBusy}
            onClick={() => void handleConfirm()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-bold text-slate-950 transition hover:bg-sky-400 disabled:opacity-50"
          >
            {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {mode === 'first_launch'
              ? submitting
                ? '正在初始化...'
                : '确认并开始使用'
              : submitting
                ? '正在迁移并热切换...'
                : switchOnly
                  ? '确认切换数据目录'
                  : '确认迁移并自动切换'}
          </button>
        </div>
      </div>
    </div>
  );
}
