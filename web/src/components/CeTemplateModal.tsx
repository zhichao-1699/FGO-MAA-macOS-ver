import { Camera, Check, Crop, Trash2, Upload, X } from 'lucide-react';
import { useRef, useState } from 'react';
import { api } from '../api';
import type { CeCaptureResponse, CeTemplateItem, DetectedCeBox } from '../types';

interface Props {
  customTemplates: CeTemplateItem[];
  onSaved: (created: CeTemplateItem) => void;
  onDeleted: (name: string) => void;
  onClose: () => void;
  onNotify?: (msg: string, isError?: boolean) => void;
}

interface BoxSelection {
  x: number;
  y: number;
  w: number;
  h: number;
  autoInset: boolean;
  label: string;
}

export function CeTemplateModal({
  customTemplates,
  onSaved,
  onDeleted,
  onClose,
  onNotify,
}: Props) {
  const [capture, setCapture] = useState<CeCaptureResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [ceName, setCeName] = useState('');
  const [selection, setSelection] = useState<BoxSelection | null>(null);
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [errorMsg, setErrorMsg] = useState('');

  const imgRef = useRef<HTMLImageElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleLiveCapture = async () => {
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await api.captureSupportForCe();
      setCapture(res);
      if (res.detected_boxes.length > 0) {
        const first = res.detected_boxes[0];
        setSelection({
          x: first.x,
          y: first.y,
          w: first.w,
          h: first.h,
          autoInset: true,
          label: first.label,
        });
      } else {
        setSelection(null);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setLoading(true);
    setErrorMsg('');
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('读取图片失败'));
        reader.readAsDataURL(file);
      });
      const res = await api.detectUploadForCe(dataUrl);
      setCapture(res);
      if (res.detected_boxes.length > 0) {
        const first = res.detected_boxes[0];
        setSelection({
          x: first.x,
          y: first.y,
          w: first.w,
          h: first.h,
          autoInset: true,
          label: first.label,
        });
      } else {
        setSelection(null);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const toImageCoords = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!imgRef.current || !capture) return null;
    const rect = imgRef.current.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    const sx = capture.width / rect.width;
    const sy = capture.height / rect.height;
    return {
      x: Math.max(0, Math.min(capture.width, Math.round((e.clientX - rect.left) * sx))),
      y: Math.max(0, Math.min(capture.height, Math.round((e.clientY - rect.top) * sy))),
    };
  };

  const handlePickDetected = (box: DetectedCeBox, e: React.MouseEvent) => {
    e.stopPropagation();
    setSelection({
      x: box.x,
      y: box.y,
      w: box.w,
      h: box.h,
      autoInset: true,
      label: box.label,
    });
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    const pt = toImageCoords(e);
    if (!pt) return;
    setDragStart(pt);
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!dragStart) return;
    const pt = toImageCoords(e);
    if (!pt) return;
    const x = Math.min(dragStart.x, pt.x);
    const y = Math.min(dragStart.y, pt.y);
    const w = Math.abs(pt.x - dragStart.x);
    const h = Math.abs(pt.y - dragStart.y);
    if (w >= 16 && h >= 12) {
      setSelection({ x, y, w, h, autoInset: false, label: '自定义框选' });
    }
  };

  const handleMouseUp = () => {
    setDragStart(null);
  };

  const handleSave = async () => {
    if (!capture || !selection) {
      setErrorMsg('请先截取或上传助战界面，并点选/框选目标礼装');
      return;
    }
    const trimmed = ceName.trim();
    if (!trimmed) {
      setErrorMsg('请填写自定义礼装名称');
      return;
    }
    setSaving(true);
    setErrorMsg('');
    try {
      const created = await api.createCustomCeTemplate({
        name: trimmed,
        image_base64: capture.image_base64,
        x: selection.x,
        y: selection.y,
        w: selection.w,
        h: selection.h,
        auto_inset: selection.autoInset,
      });
      onSaved(created);
      onNotify?.(`已生成并保存礼装模板「${created.name}」`);
      setCeName('');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteCustom = async (name: string) => {
    try {
      await api.deleteCustomCeTemplate(name);
      onDeleted(name);
      onNotify?.(`已删除自定义礼装模板「${name}」`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={onClose}
    >
      <div
        className="panel-card flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
          <div className="flex items-center gap-2 text-base font-bold text-amber-300">
            <Crop className="h-4 w-4" />
            手动添加助战礼装识别模板
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-3 flex-1 space-y-3 overflow-y-auto pr-1">
          {/* Guided Steps + Capture/Upload Actions */}
          <div className="panel-subtle flex flex-wrap items-center justify-between gap-3 rounded-xl p-3 text-xs">
            <div className="space-y-1 text-[var(--text-secondary)]">
              <div className="font-semibold text-[var(--text-primary)]">
                操作指引：① 在游戏中停留在「助战选择」页面 → ② 截取画面或上传截图 → ③ 点选自动框出的礼装（或鼠标拖拽框选）并命名保存
              </div>
              <div>自动框选时会自动裁掉外框与满破星标，满破/未满破均可稳定识别；自定义模板保存在个人库 `user_data/`。</div>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                disabled={loading}
                onClick={handleLiveCapture}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-sky-400 disabled:opacity-45"
              >
                <Camera className="h-3.5 w-3.5" />
                {loading ? '截取中...' : '实时截取游戏画面'}
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => fileInputRef.current?.click()}
                className="panel-subtle inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold hover:border-sky-400/50"
              >
                <Upload className="h-3.5 w-3.5" />
                上传截图
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/png,image/jpeg"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleUploadFile(f);
                  e.target.value = '';
                }}
              />
            </div>
          </div>

          {errorMsg && (
            <div className="rounded-lg border border-rose-400/40 bg-rose-500/15 px-3 py-2 text-xs text-rose-200">
              {errorMsg}
            </div>
          )}

          {/* Screenshot Interactive Canvas */}
          {capture ? (
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-[var(--text-secondary)]">
                  已自动检测 <strong className="text-emerald-300">{capture.detected_boxes.length}</strong> 个礼装位（点选绿框，或在图上直接鼠标拖拽框选）
                </span>
                {selection && (
                  <span className="rounded bg-amber-500/20 px-2 py-0.5 text-amber-200">
                    已选：{selection.label}（{selection.w}×{selection.h}）
                  </span>
                )}
              </div>

              <div
                className="relative cursor-crosshair select-none overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-black"
                onMouseDown={handleMouseDown}
                onMouseMove={handleMouseMove}
                onMouseUp={handleMouseUp}
                onMouseLeave={handleMouseUp}
              >
                <img
                  ref={imgRef}
                  src={capture.image_base64}
                  alt="助战截图"
                  draggable={false}
                  className="block w-full"
                />
                {/* Auto-detected CE boxes */}
                {capture.detected_boxes.map((box, idx) => {
                  const isSel =
                    selection &&
                    selection.x === box.x &&
                    selection.y === box.y &&
                    selection.w === box.w &&
                    selection.h === box.h;
                  return (
                    <button
                      key={`${box.row_index}-${box.slot_kind}-${idx}`}
                      type="button"
                      onMouseDown={(e) => e.stopPropagation()}
                      onClick={(e) => handlePickDetected(box, e)}
                      style={{
                        left: `${(box.x / capture.width) * 100}%`,
                        top: `${(box.y / capture.height) * 100}%`,
                        width: `${(box.w / capture.width) * 100}%`,
                        height: `${(box.h / capture.height) * 100}%`,
                      }}
                      className={`absolute rounded border-2 transition ${
                        isSel
                          ? 'border-amber-400 bg-amber-400/20 ring-2 ring-amber-300/60'
                          : 'border-emerald-400/80 bg-emerald-400/10 hover:bg-emerald-400/25'
                      }`}
                      title={box.label}
                    >
                      <span className="absolute -top-5 left-0 whitespace-nowrap rounded bg-slate-950/90 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-200">
                        {box.label}
                      </span>
                    </button>
                  );
                })}
                {/* Manual dragged box */}
                {selection && !selection.autoInset && (
                  <div
                    style={{
                      left: `${(selection.x / capture.width) * 100}%`,
                      top: `${(selection.y / capture.height) * 100}%`,
                      width: `${(selection.w / capture.width) * 100}%`,
                      height: `${(selection.h / capture.height) * 100}%`,
                    }}
                    className="pointer-events-none absolute rounded border-2 border-amber-400 bg-amber-400/20"
                  />
                )}
              </div>

              {/* Name & Save Bar */}
              <div className="panel-subtle flex flex-wrap items-center gap-2.5 rounded-xl p-3">
                <label className="text-xs font-bold text-[var(--text-primary)]">自定义礼装名</label>
                <input
                  value={ceName}
                  onChange={(e) => setCeName(e.target.value)}
                  placeholder="例如：活动倍卡礼装 / 2026圣诞加成"
                  className="chaldea-input min-w-56 flex-1 py-1.5 text-xs"
                />
                <button
                  type="button"
                  disabled={saving || !selection || !ceName.trim()}
                  onClick={handleSave}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-amber-400 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-300 disabled:opacity-40"
                >
                  <Check className="h-3.5 w-3.5" />
                  {saving ? '保存中...' : '生成并保存模板'}
                </button>
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--border-hairline)] py-12 text-center text-xs text-[var(--text-muted)]">
              点击右上「实时截取游戏画面」或「上传截图」开始制作自定义礼装模板
            </div>
          )}

          {/* Existing Custom Templates List */}
          {customTemplates.length > 0 && (
            <div className="border-t border-[var(--border-hairline)] pt-3">
              <div className="mb-2 text-xs font-bold text-[var(--text-secondary)]">
                已保存的自定义礼装模板（{customTemplates.length}）
              </div>
              <div className="flex flex-wrap gap-2">
                {customTemplates.map((tpl) => (
                  <div
                    key={tpl.name}
                    className="panel-subtle flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs"
                  >
                    <img
                      src={tpl.image_url}
                      alt={tpl.name}
                      className="h-7 w-16 rounded object-cover"
                    />
                    <span className="font-medium">{tpl.name}</span>
                    <button
                      type="button"
                      onClick={() => handleDeleteCustom(tpl.name)}
                      className="rounded p-1 text-slate-400 hover:bg-rose-500/20 hover:text-rose-300"
                      title="删除模板"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
