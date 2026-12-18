import { useId, useRef, useState } from 'react';
import { Download, Loader2, PenTool, Sliders, Upload } from 'lucide-react';
import { getExportFontUrl } from '../../api/client.js';
import StyleInspector from '../inspector/StyleInspector.jsx';

const FALLBACK_STYLES = [
  { id: 'natural_cursive', label: 'Natural Cursive' },
  { id: 'neat_print', label: 'Neat Study Print' },
  { id: 'student_ballpoint', label: 'Everyday Ballpoint' },
  { id: 'architect_caps', label: 'Architectural Notebook' },
];

const SUB_TABS = [
  { id: 'profile', label: 'Profile & Clone', icon: PenTool },
  { id: 'geometry', label: 'Ink & Flow', icon: Sliders },
];

/**
 * Step 2: Hand & Ink Studio — unites Handwriting Profile cloning / presets / .TTF
 * export with Pen Ink, Geometry, Humanization Jitter, and Synthesis Engine controls.
 */
export default function HandInkStep({
  styleProfile,
  presetStyle,
  presetOptions,
  onSelectPreset,
  onAnalyzeFile,
  isAnalyzing,
  onOpenCalibration,
  styleSettings,
  onStyleChange,
  presets,
  health,
  sampledInkHex,
  sampledSlantDeg,
  initialSubTab = 'profile',
}) {
  const [subTab, setSubTab] = useState(initialSubTab);
  const [styleDragging, setStyleDragging] = useState(false);
  const [sampleMode, setSampleMode] = useState('auto');
  const [transcript, setTranscript] = useState('');
  const [lastSampleFiles, setLastSampleFiles] = useState([]);

  const tabBaseId = useId();
  const modeSelectId = useId();
  const transcriptId = useId();
  const tabRefs = useRef([]);
  const styleFileInputRef = useRef(null);

  const handleSampleFile = async (files) => {
    const fileList = Array.from(files || []).filter(Boolean);
    if (!fileList.length) return;
    setLastSampleFiles(fileList);
    try {
      await onAnalyzeFile(fileList, sampleMode, transcript);
    } catch {
      // Error banner handled in App state
    }
  };

  const handleFileInputChange = (e) => {
    const chosen = Array.from(e.target.files || []);
    e.target.value = '';
    if (chosen.length) {
      handleSampleFile(chosen);
    }
  };

  const handleSubTabKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % SUB_TABS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + SUB_TABS.length) % SUB_TABS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = SUB_TABS.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      setSubTab(SUB_TABS[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  return (
    <div className="flex flex-col">
      {/* Sub-navigation between Profile/Cloning and Ink/Flow */}
      <div className="sticky top-0 z-10 border-b border-paper-200 bg-paper-100/95 px-4 py-2.5 backdrop-blur-sm">
        <div
          role="tablist"
          aria-label="Handwriting and ink controls"
          className="grid grid-cols-2 rounded-xl border border-paper-300 bg-paper-200/75 p-0.5"
        >
          {SUB_TABS.map((tab, idx) => {
            const Icon = tab.icon;
            const selected = subTab === tab.id;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[idx] = el;
                }}
                id={`${tabBaseId}-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                tabIndex={selected ? 0 : -1}
                onClick={() => setSubTab(tab.id)}
                onKeyDown={(e) => handleSubTabKeyDown(e, idx)}
                className={`studio-tab-horizontal inline-flex min-h-[32px] items-center justify-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium transition-colors duration-150 ${
                  selected
                    ? 'bg-white text-ink-800 shadow-sm'
                    : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Tab 1: Handwriting Profile, Presets & Sample Cloning */}
      <div
        role="tabpanel"
        aria-labelledby={`${tabBaseId}-tab-profile`}
        hidden={subTab !== 'profile'}
        className="studio-tabpanel divide-y divide-paper-200"
      >
        <section aria-label="Handwriting presets" className="space-y-3 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-600">
              Baseline Style Presets
            </span>
            <button
              type="button"
              onClick={onOpenCalibration}
              className="text-[11.5px] font-semibold text-ink-700 underline decoration-ink-200 underline-offset-2 transition-colors hover:text-ink-900"
            >
              Calibration Sheet
            </button>
          </div>

          <div className="grid grid-cols-2 gap-2">
            {(presetOptions?.length ? presetOptions : FALLBACK_STYLES).map((opt) => {
              const active =
                styleProfile?.mode_detected === 'preset' && presetStyle === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onSelectPreset(opt.id)}
                  className={`rounded-xl border px-3 py-2 text-left text-xs font-medium transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900 shadow-sm ring-1 ring-ink-600/20'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </section>

        {/* Clone Personal Handwriting Dropzone */}
        <section aria-label="Personal handwriting sample upload" className="space-y-3 p-4">
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-zinc-600">
            Clone Personal Handwriting
          </span>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setStyleDragging(true);
            }}
            onDragLeave={() => setStyleDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setStyleDragging(false);
              handleSampleFile(e.dataTransfer.files);
            }}
            className={`space-y-3 rounded-xl border border-dashed p-3.5 transition-all duration-150 ${
              styleDragging
                ? 'border-ink-600 bg-ink-50/80 scale-[0.995]'
                : 'border-paper-300 bg-white'
            }`}
          >
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-zinc-900">
                  Upload Sample Photo or PDF
                </p>
                <p className="text-[11px] text-zinc-600">
                  Freeform notes or filled 2-page ArUco calibration sheet
                </p>
              </div>

              <button
                type="button"
                disabled={isAnalyzing}
                onClick={() => styleFileInputRef.current?.click()}
                className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-lg bg-ink-700 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-ink-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
              >
                {isAnalyzing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                <span>{isAnalyzing ? 'Analyzing…' : 'Upload'}</span>
              </button>
              <input
                ref={styleFileInputRef}
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp,application/pdf,.pdf"
                tabIndex={-1}
                aria-hidden="true"
                className="hidden"
                onChange={handleFileInputChange}
              />
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label htmlFor={modeSelectId} className="block text-[11px] font-medium text-zinc-700">
                  Detection Mode
                </label>
                <select
                  id={modeSelectId}
                  value={sampleMode}
                  onChange={(e) => setSampleMode(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-paper-300 bg-paper-50 px-2.5 py-1.5 text-xs text-zinc-800"
                >
                  <option value="auto">Auto-detect</option>
                  <option value="calibration">Calibration Grid</option>
                  <option value="freeform">Freeform Note</option>
                </select>
              </div>
              <div>
                <label htmlFor={transcriptId} className="block text-[11px] font-medium text-zinc-700">
                  Transcript (Optional)
                </label>
                <input
                  id={transcriptId}
                  type="text"
                  value={transcript}
                  onChange={(e) => setTranscript(e.target.value)}
                  placeholder="quick brown fox..."
                  className="mt-1 w-full rounded-lg border border-paper-300 bg-paper-50 px-2.5 py-1.5 text-xs text-zinc-900 placeholder:text-zinc-400"
                />
              </div>
            </div>

            {lastSampleFiles.length > 0 && (
              <div className="flex items-center justify-between gap-2 border-t border-paper-200 pt-2.5">
                <span className="truncate text-[11px] text-zinc-600">
                  <strong className="font-semibold text-zinc-900">
                    {lastSampleFiles.length === 1
                      ? lastSampleFiles[0].name
                      : `${lastSampleFiles.length} calibration files`}
                  </strong>
                </span>
                <button
                  type="button"
                  disabled={isAnalyzing}
                  onClick={async () => {
                    try {
                      await onAnalyzeFile(lastSampleFiles, sampleMode, transcript);
                    } catch {
                      // Error banner handled in App state
                    }
                  }}
                  className="shrink-0 rounded-lg border border-ink-200 bg-ink-50 px-2.5 py-1 text-[11px] font-semibold text-ink-800 transition-colors hover:bg-ink-100 active:scale-[0.98] disabled:opacity-50"
                >
                  {isAnalyzing ? 'Extracting…' : 'Extract Style'}
                </button>
              </div>
            )}
          </div>
        </section>

        {/* Active Profile Telemetry Summary */}
        {styleProfile && (
          <section aria-label="Active handwriting profile telemetry" className="p-4">
            <div className="space-y-3 rounded-xl border border-paper-300 bg-white p-3.5 shadow-2xs">
              <div className="flex items-center justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className="inline-block h-4 w-4 shrink-0 rounded-full border border-zinc-300"
                    style={{ backgroundColor: styleProfile.ink_hex }}
                    title={`Primary ink: ${styleProfile.ink_hex}`}
                    aria-hidden="true"
                  />
                  {styleProfile.ink_bleed_hex && (
                    <span
                      className="-ml-3 inline-block h-3 w-3 shrink-0 rounded-full border border-white"
                      style={{ backgroundColor: styleProfile.ink_bleed_hex }}
                      title={`Edge bleed: ${styleProfile.ink_bleed_hex}`}
                      aria-hidden="true"
                    />
                  )}
                  <span className="truncate text-xs font-semibold text-zinc-900">
                    {styleProfile.name}
                  </span>
                </div>

                <div className="flex shrink-0 items-center gap-1.5">
                  <span className="rounded-full bg-paper-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-zinc-700">
                    {styleProfile.mode_detected}
                  </span>
                  <a
                    href={getExportFontUrl(styleProfile.style_id)}
                    download={`handwrite_a4_${styleProfile.style_id}.ttf`}
                    className="inline-flex items-center gap-1 rounded-md border border-paper-300 bg-paper-50 px-2 py-0.5 text-[10.5px] font-semibold text-ink-700 transition-colors hover:bg-ink-50"
                  >
                    <Download className="h-3 w-3" aria-hidden="true" />
                    .TTF
                  </a>
                </div>
              </div>

              <dl className="grid grid-cols-4 gap-2 text-center">
                <div className="rounded-lg bg-paper-50 px-1.5 py-1.5">
                  <dt className="text-[10px] text-zinc-500">Slant</dt>
                  <dd className="font-mono text-xs font-semibold text-zinc-900">
                    {styleProfile.slant_angle_deg}°
                  </dd>
                </div>
                <div className="rounded-lg bg-paper-50 px-1.5 py-1.5">
                  <dt className="text-[10px] text-zinc-500">Nib</dt>
                  <dd className="font-mono text-xs font-semibold text-zinc-900">
                    {styleProfile.stroke_width_px}px
                  </dd>
                </div>
                <div className="rounded-lg bg-paper-50 px-1.5 py-1.5">
                  <dt className="text-[10px] text-zinc-500">Cursive</dt>
                  <dd className="font-mono text-xs font-semibold text-zinc-900">
                    {Math.round(styleProfile.cursive_index * 100)}%
                  </dd>
                </div>
                <div className="rounded-lg bg-paper-50 px-1.5 py-1.5">
                  <dt className="text-[10px] text-zinc-500">Glyphs</dt>
                  <dd className="font-mono text-xs font-semibold text-zinc-900">
                    {styleProfile.extracted_glyph_count}/{styleProfile.total_target_glyphs}
                  </dd>
                </div>
              </dl>

              {styleProfile.preview_strip_b64 && (
                <div className="overflow-hidden rounded-lg border border-paper-200 bg-paper-50 p-1">
                  <img
                    src={styleProfile.preview_strip_b64}
                    alt="Preview strip of extracted handwriting strokes and characters"
                    className="block h-11 w-full object-contain"
                  />
                </div>
              )}

              {styleProfile.warnings?.length > 0 && (
                <p className="text-[11px] text-amber-800">{styleProfile.warnings[0]}</p>
              )}
            </div>
          </section>
        )}
      </div>

      {/* Tab 2: Pen Ink, Size, Geometry, Humanization & Engine */}
      <div
        role="tabpanel"
        aria-labelledby={`${tabBaseId}-tab-geometry`}
        hidden={subTab !== 'geometry'}
        className="studio-tabpanel"
      >
        <StyleInspector
          settings={styleSettings}
          onChange={onStyleChange}
          presets={presets}
          health={health}
          sampledInkHex={sampledInkHex}
          sampledSlantDeg={sampledSlantDeg}
        />
      </div>
    </div>
  );
}
