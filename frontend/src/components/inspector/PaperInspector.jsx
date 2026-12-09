import { useId } from 'react';
import { ArrowRight, Check, Eye, EyeOff, RotateCcw } from 'lucide-react';
import RangeField from '../RangeField.jsx';

const LEGACY_PAPER_ALIASES = {
  ruled: 'three_hole_ruled',
  plain: 'plain_a4',
  grid: 'lab_record_grid',
  dotgrid: 'dotted_journal',
};

const FALLBACK_TEMPLATES = [
  {
    id: 'plain_a4',
    name: 'Plain A4',
    category: 'Minimal',
    description: 'Clean unruled white A4 assignment sheet with standard academic margins',
    margins: { top: 25.4, right: 22.0, bottom: 25.4, left: 25.4 },
    min_margins_mm: { top: 10.0, right: 8.0, bottom: 10.0, left: 10.0 },
    line_height_px: 96,
    first_line_y_px: 300,
    ruled: false,
    has_markings: false,
    preview_spec: { paper_hex: '#fdfcf9', pattern: 'plain', holes: 'none' },
  },
  {
    id: 'assignment_ruled',
    name: 'Assignment Ruled',
    category: 'Academic',
    description: 'College assignment sheet with blue lines, double red margin, and header zone',
    margins: { top: 31.0, right: 16.0, bottom: 18.0, left: 28.0 },
    min_margins_mm: { top: 26.5, right: 10.0, bottom: 14.0, left: 26.5 },
    line_height_px: 96,
    first_line_y_px: 386,
    ruled: true,
    has_markings: true,
    preview_spec: {
      paper_hex: '#fcfaf5',
      line_hex: '#b6cee8',
      margin_hex: '#da8690',
      double_margin: true,
      header_zone: true,
      holes: 'none',
      pattern: 'ruled',
    },
  },
  {
    id: 'assignment_bordered',
    name: 'Assignment Bordered',
    category: 'Academic',
    description: 'Formal university sheet with thin rectangular border, margin, and title space',
    margins: { top: 33.0, right: 18.0, bottom: 22.0, left: 29.0 },
    min_margins_mm: { top: 29.5, right: 14.0, bottom: 18.0, left: 27.5 },
    line_height_px: 96,
    first_line_y_px: 416,
    ruled: true,
    has_markings: true,
    preview_spec: {
      paper_hex: '#fcfbf8',
      line_hex: '#bcd0e8',
      margin_hex: '#d68e96',
      border_hex: '#8090a6',
      header_zone: true,
      border: true,
      holes: 'none',
      pattern: 'ruled',
    },
  },
  {
    id: 'three_hole_ruled',
    name: '3-Hole Ruled',
    category: 'Notebook',
    description: 'Classic loose-leaf ruled sheet with 3 binder punch holes on left margin',
    margins: { top: 24.0, right: 16.0, bottom: 18.0, left: 27.5 },
    min_margins_mm: { top: 21.0, right: 10.0, bottom: 14.0, left: 27.3 },
    line_height_px: 96,
    first_line_y_px: 350,
    ruled: true,
    has_markings: true,
    preview_spec: {
      paper_hex: '#fbf9f3',
      line_hex: '#bacee4',
      margin_hex: '#e098a0',
      header_zone: true,
      holes: 'three_hole',
      pattern: 'ruled',
    },
  },
  {
    id: 'spiral_notebook',
    name: 'Spiral Notebook',
    category: 'Notebook',
    description: 'Ruled sheet with metallic punched spiral holes and subtle gutter shadow',
    margins: { top: 24.0, right: 16.0, bottom: 18.0, left: 30.0 },
    min_margins_mm: { top: 21.0, right: 10.0, bottom: 14.0, left: 28.5 },
    line_height_px: 96,
    first_line_y_px: 350,
    ruled: true,
    has_markings: true,
    preview_spec: {
      paper_hex: '#fbf9f4',
      line_hex: '#b8cde5',
      margin_hex: '#de969e',
      header_zone: true,
      holes: 'spiral',
      pattern: 'ruled',
    },
  },
  {
    id: 'lab_record_grid',
    name: 'Lab / Eng Grid',
    category: 'Technical',
    description: 'Engineering/Lab 5mm square graph sheet with subtle thicker major grid lines',
    margins: { top: 29.0, right: 20.0, bottom: 27.0, left: 20.0 },
    min_margins_mm: { top: 26.0, right: 18.0, bottom: 25.5, left: 18.0 },
    line_height_px: 118,
    first_line_y_px: 378,
    ruled: true,
    has_markings: true,
    preview_spec: {
      paper_hex: '#fafbf8',
      line_hex: '#a6c6da',
      border_hex: '#96b8cc',
      holes: 'none',
      pattern: 'grid',
    },
  },
  {
    id: 'dotted_journal',
    name: 'Dotted Journal',
    category: 'Minimal',
    description: 'Clean subtle 5mm dot-grid sheet with faint matte grey dots',
    margins: { top: 22.0, right: 18.0, bottom: 20.0, left: 22.0 },
    min_margins_mm: { top: 10.0, right: 8.0, bottom: 10.0, left: 10.0 },
    line_height_px: 96,
    first_line_y_px: 260,
    ruled: false,
    has_markings: true,
    preview_spec: {
      paper_hex: '#fbfaf6',
      line_hex: '#a6a49e',
      holes: 'none',
      pattern: 'dots',
    },
  },
  {
    id: 'exam_ivory',
    name: 'Exam Ivory',
    category: 'Exam',
    description: 'Warm cream university exam booklet sheet with light rules and fiber grain',
    margins: { top: 25.0, right: 16.0, bottom: 18.0, left: 27.5 },
    min_margins_mm: { top: 21.0, right: 10.0, bottom: 14.0, left: 27.0 },
    line_height_px: 96,
    first_line_y_px: 360,
    ruled: true,
    has_markings: true,
    preview_spec: {
      paper_hex: '#f6efde',
      line_hex: '#c2beb4',
      margin_hex: '#c68a86',
      header_zone: true,
      holes: 'none',
      pattern: 'ruled',
    },
  },
];

const FALLBACK_REALISM = [
  { id: 'clean', label: 'Clean' },
  { id: 'scanned', label: 'Flatbed Scan' },
  { id: 'desk_photo', label: 'Desk Photo' },
];

/**
 * Crisp SVG A4 mini-preview thumbnail dynamically driven by template metadata.
 */
function MiniPaperPreview({ template, lineOpacity }) {
  const uid = useId().replace(/:/g, '');
  const spec = template.preview_spec || { paper_hex: '#fdfcf9', pattern: 'plain', holes: 'none' };
  const margins = template.margins || { top: 24, right: 16, bottom: 18, left: 26 };
  const op = Math.max(0, Math.min(1, lineOpacity));

  const x0 = spec.border ? 4.5 : spec.holes === 'spiral' ? 4.5 : 0;
  const x1 = spec.border ? 79.5 : 84;
  const ruledStartY = template.id === 'assignment_bordered' ? 16 : template.id === 'assignment_ruled' ? 15 : 13;
  const ruledEndY = spec.border ? 111 : 112;
  const ruleYs = [];
  for (let y = ruledStartY; y <= ruledEndY; y += 3.8) {
    ruleYs.push(y);
  }

  // Scaled sample ink guides inside template margins (210mm x 297mm -> 84 x 118)
  const contentX = Math.max(8, (margins.left / 210) * 84);
  const contentW = Math.max(18, 84 - contentX - (margins.right / 210) * 84);
  const contentY = Math.max(11, (margins.top / 297) * 118);

  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 84 118"
      className="block w-11 aspect-[210/297] rounded-[2px] border border-black/15 bg-white shadow-[0_1px_3px_rgba(16,24,40,0.12)]"
    >
      <defs>
        {spec.holes === 'spiral' && (
          <linearGradient id={`${uid}-gutter`} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#000000" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#000000" stopOpacity="0" />
          </linearGradient>
        )}
        {spec.pattern === 'dots' && (
          <pattern id={`${uid}-dots`} width="3.2" height="3.2" patternUnits="userSpaceOnUse">
            <circle cx="1.6" cy="1.6" r="0.45" fill={spec.line_hex || '#a6a49e'} />
          </pattern>
        )}
      </defs>

      {/* Paper Sheet Base */}
      <rect x="0" y="0" width="84" height="118" fill={spec.paper_hex || '#fdfcf9'} />

      {/* Spiral Gutter Shadow */}
      {spec.holes === 'spiral' && (
        <rect x="0" y="0" width="6.5" height="118" fill={`url(#${uid}-gutter)`} />
      )}

      {/* Ruled Pattern */}
      {spec.pattern === 'ruled' && op > 0.01 && (
        <g opacity={op}>
          {spec.header_zone && !spec.border && (
            <>
              <line
                x1={x0}
                y1={ruledStartY - 3.6}
                x2={x1}
                y2={ruledStartY - 3.6}
                stroke={spec.line_hex || '#bacee4'}
                strokeWidth="0.7"
              />
              {template.id === 'assignment_ruled' && (
                <line
                  x1={x0}
                  y1={ruledStartY - 2.6}
                  x2={x1}
                  y2={ruledStartY - 2.6}
                  stroke={spec.line_hex || '#bacee4'}
                  strokeWidth="0.6"
                />
              )}
            </>
          )}
          {ruleYs.map((y) => (
            <line
              key={y}
              x1={x0}
              y1={y}
              x2={x1}
              y2={y}
              stroke={spec.line_hex || '#bacee4'}
              strokeWidth="0.65"
            />
          ))}
        </g>
      )}

      {/* Lab / Engineering 5mm Grid */}
      {spec.pattern === 'grid' && op > 0.01 && (
        <g opacity={op}>
          {Array.from({ length: 15 }, (_, idx) => {
            const gx = 7 + idx * 5;
            const major = idx % 5 === 0;
            return (
              <line
                key={`gx-${idx}`}
                x1={gx}
                y1="9"
                x2={gx}
                y2="109"
                stroke={spec.line_hex || '#a6c6da'}
                strokeWidth={major ? '0.65' : '0.35'}
                opacity={major ? 0.95 : 0.65}
              />
            );
          })}
          {Array.from({ length: 21 }, (_, idx) => {
            const gy = 9 + idx * 5;
            const major = idx % 5 === 0;
            return (
              <line
                key={`gy-${idx}`}
                x1="7"
                y1={gy}
                x2="77"
                y2={gy}
                stroke={spec.line_hex || '#a6c6da'}
                strokeWidth={major ? '0.65' : '0.35'}
                opacity={major ? 0.95 : 0.65}
              />
            );
          })}
        </g>
      )}

      {/* Dotted Journal Grid */}
      {spec.pattern === 'dots' && op > 0.01 && (
        <rect x="6" y="7" width="72" height="104" fill={`url(#${uid}-dots)`} opacity={op * 0.85} />
      )}

      {/* Vertical Margin Rule(s) */}
      {spec.margin_hex && (
        <g opacity={spec.border ? 0.32 + 0.52 * op : op}>
          <line
            x1={spec.holes === 'spiral' ? 10.6 : spec.border ? 10.5 : 9.4}
            y1={spec.border ? 11.5 : 0}
            x2={spec.holes === 'spiral' ? 10.6 : spec.border ? 10.5 : 9.4}
            y2={spec.border ? 113.5 : 118}
            stroke={spec.margin_hex}
            strokeWidth="0.7"
          />
          {spec.double_margin && (
            <line
              x1="10.8"
              y1="0"
              x2="10.8"
              y2="118"
              stroke={spec.margin_hex}
              strokeWidth="0.7"
            />
          )}
        </g>
      )}

      {/* Bordered Assignment Frame & Title Box */}
      {spec.border && (
        <>
          <rect
            x="4.5"
            y="4.5"
            width="75"
            height="109"
            fill="none"
            stroke={spec.border_hex || '#8090a6'}
            strokeWidth="0.95"
          />
          <line
            x1="4.5"
            y1="11.5"
            x2="79.5"
            y2="11.5"
            stroke={spec.border_hex || '#8090a6'}
            strokeWidth="0.75"
          />
        </>
      )}

      {/* 3-Hole Binder Punches */}
      {spec.holes === 'three_hole' &&
        [18, 59, 100].map((py) => (
          <circle
            key={py}
            cx="3.5"
            cy={py}
            r="1.4"
            fill="#e4e2dc"
            stroke="#bab6ae"
            strokeWidth="0.4"
          />
        ))}

      {/* Spiral Edge Holes & Metallic Loops */}
      {spec.holes === 'spiral' &&
        Array.from({ length: 13 }, (_, idx) => {
          const py = 7 + idx * 8.6;
          return (
            <g key={py}>
              <circle cx="2.7" cy={py} r="1.05" fill="#3a3d45" />
              <line
                x1="0"
                y1={py - 0.5}
                x2="2.6"
                y2={py}
                stroke="#5c626d"
                strokeWidth="0.75"
                strokeLinecap="round"
              />
            </g>
          );
        })}

      {/* Subtle Writing Margin Footprint */}
      <g opacity="0.24" stroke="#314a70" strokeWidth="0.85" strokeLinecap="round">
        <line x1={contentX} y1={contentY} x2={contentX + contentW * 0.62} y2={contentY} />
        <line x1={contentX} y1={contentY + 4} x2={contentX + contentW * 0.92} y2={contentY + 4} />
        <line x1={contentX} y1={contentY + 8} x2={contentX + contentW * 0.84} y2={contentY + 8} />
        <line x1={contentX} y1={contentY + 12} x2={contentX + contentW * 0.72} y2={contentY + 12} />
      </g>
    </svg>
  );
}

/**
 * Right-hand inspector tab for A4 paper templates, line opacity, margins, spacing, and realism mode.
 */
export default function PaperInspector({
  settings,
  onChange,
  onRealismModeSelect,
  onOpenDeskPhoto,
  presets,
  paperTemplates,
}) {
  const pageNumCheckId = useId();
  const showLinesId = useId();
  const templateGroupName = useId();

  const templates = paperTemplates?.templates?.length
    ? paperTemplates.templates
    : FALLBACK_TEMPLATES;
  const realismModes = presets?.realism_modes || FALLBACK_REALISM;

  const activePaperId = LEGACY_PAPER_ALIASES[settings.paper_type] || settings.paper_type;
  const activeTemplate =
    templates.find((tpl) => tpl.id === activePaperId) ||
    templates.find((tpl) => tpl.id === 'three_hole_ruled') ||
    templates[0];

  const showLines = settings.show_paper_lines ?? true;
  const lineOpacity = settings.line_opacity ?? 1.0;
  const effectiveOpacity = showLines ? lineOpacity : 0.0;

  const update = (key, val, immediate = false) => {
    onChange({ ...settings, [key]: val }, { immediate });
  };

  const handleSelectTemplate = (tpl) => {
    const m = tpl.margins || { top: 24.0, right: 16.0, bottom: 18.0, left: 26.0 };
    onChange(
      {
        ...settings,
        paper_type: tpl.id,
        margin_top_mm: m.top,
        margin_right_mm: m.right,
        margin_bottom_mm: m.bottom,
        margin_left_mm: m.left,
      },
      { immediate: true }
    );
  };

  const tplDefaults = activeTemplate?.margins || {
    top: 24.0,
    right: 16.0,
    bottom: 18.0,
    left: 27.5,
  };

  const marginsModified =
    Math.abs(settings.margin_top_mm - tplDefaults.top) > 0.05 ||
    Math.abs(settings.margin_bottom_mm - tplDefaults.bottom) > 0.05 ||
    Math.abs(settings.margin_left_mm - tplDefaults.left) > 0.05 ||
    Math.abs(settings.margin_right_mm - tplDefaults.right) > 0.05;

  const resetMargins = () => {
    onChange(
      {
        ...settings,
        margin_top_mm: tplDefaults.top,
        margin_bottom_mm: tplDefaults.bottom,
        margin_left_mm: tplDefaults.left,
        margin_right_mm: tplDefaults.right,
      },
      { immediate: true }
    );
  };

  return (
    <div className="divide-y divide-paper-200">
      {/* Paper Templates Library (8 Visual Mini-Preview Cards) */}
      <section className="space-y-2.5 p-4">
        <fieldset className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
              Paper Templates
            </legend>
            <span className="rounded-full bg-paper-100 px-2 py-0.5 text-[10px] font-medium text-zinc-600">
              {templates.length} sheets
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            {templates.map((tpl) => {
              const selected = activePaperId === tpl.id;
              return (
                <label
                  key={tpl.id}
                  title={tpl.description}
                  className="paper-choice-card flex cursor-pointer flex-col overflow-hidden rounded-lg bg-white hover:bg-paper-50/70 active:scale-[0.99]"
                >
                  <input
                    type="radio"
                    name={templateGroupName}
                    value={tpl.id}
                    checked={selected}
                    onChange={() => handleSelectTemplate(tpl)}
                    className="visually-hidden"
                  />

                  <div className="relative flex items-center justify-center border-b border-paper-200/80 bg-paper-100/70 py-2">
                    <MiniPaperPreview
                      template={tpl}
                      lineOpacity={tpl.has_markings ? effectiveOpacity : 1}
                    />
                    <span className="absolute left-1.5 top-1.5 rounded bg-white/90 px-1.5 py-0.5 text-[9px] font-medium text-zinc-600 shadow-sm">
                      {tpl.category}
                    </span>
                    {selected && (
                      <span
                        aria-hidden="true"
                        className="absolute right-1.5 top-1.5 inline-flex h-4 w-4 items-center justify-center rounded-full bg-ink-600 text-white shadow-sm"
                      >
                        <Check className="h-2.5 w-2.5" />
                      </span>
                    )}
                  </div>

                  <div className="flex flex-col gap-0.5 px-2 py-1.5">
                    <span className="text-[11px] font-medium leading-tight text-zinc-900">
                      {tpl.name}
                    </span>
                    <span className="text-[10px] text-zinc-500">
                      {tpl.ruled ? 'Baseline aligned' : 'Free spacing'}
                    </span>
                  </div>
                </label>
              );
            })}
          </div>
        </fieldset>
      </section>

      {/* Guide Lines Visibility & Opacity */}
      <section className="space-y-2.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Guide Lines
          </span>
          <span className="text-[10px] font-medium text-zinc-500">
            {activeTemplate?.has_markings
              ? activeTemplate.ruled
                ? 'Ruled snap on'
                : 'Dot guide'
              : 'Unruled'}
          </span>
        </div>

        <label
          htmlFor={showLinesId}
          className={`flex items-center justify-between rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs text-zinc-700 ${
            activeTemplate?.has_markings ? 'cursor-pointer' : 'cursor-not-allowed opacity-60'
          }`}
        >
          <span className="inline-flex items-center gap-1.5">
            {showLines ? (
              <Eye className="h-3.5 w-3.5 text-ink-600" aria-hidden="true" />
            ) : (
              <EyeOff className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
            )}
            <span>Show lines / grid</span>
          </span>
          <input
            id={showLinesId}
            type="checkbox"
            disabled={!activeTemplate?.has_markings}
            checked={showLines}
            onChange={(e) => update('show_paper_lines', e.target.checked, true)}
            className="h-4 w-4 rounded border-paper-300"
          />
        </label>

        <RangeField
          label="Line Opacity"
          value={lineOpacity}
          min={0}
          max={1}
          step={0.05}
          disabled={!activeTemplate?.has_markings || !showLines}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('line_opacity', v)}
          compact
        />
      </section>

      {/* Line Spacing */}
      <section className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Line Pitch
          </span>
          {activeTemplate?.ruled && (
            <span className="text-[10px] text-zinc-500">
              {activeTemplate.line_height_px}px rule
            </span>
          )}
        </div>
        <RangeField
          label="Line Spacing"
          value={settings.line_spacing}
          min={0.8}
          max={1.6}
          step={0.05}
          formatValue={(v) => `${v.toFixed(2)}×`}
          onChange={(v) => update('line_spacing', v)}
          compact
        />
      </section>

      {/* Page Margins */}
      <section className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Margins (mm)
          </span>
          {marginsModified && (
            <button
              type="button"
              onClick={resetMargins}
              className="inline-flex items-center gap-1 rounded-md border border-paper-300 bg-white px-2 py-0.5 text-[10px] font-medium text-zinc-600 hover:bg-paper-100"
            >
              <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
              Reset
            </button>
          )}
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
          <RangeField
            label="Top"
            value={settings.margin_top_mm}
            min={10}
            max={45}
            step={0.5}
            unit=" mm"
            onChange={(v) => update('margin_top_mm', v)}
            compact
          />
          <RangeField
            label="Bottom"
            value={settings.margin_bottom_mm}
            min={10}
            max={40}
            step={0.5}
            unit=" mm"
            onChange={(v) => update('margin_bottom_mm', v)}
            compact
          />
          <RangeField
            label="Left"
            value={settings.margin_left_mm}
            min={10}
            max={45}
            step={0.5}
            unit=" mm"
            onChange={(v) => update('margin_left_mm', v)}
            compact
          />
          <RangeField
            label="Right"
            value={settings.margin_right_mm}
            min={8}
            max={40}
            step={0.5}
            unit=" mm"
            onChange={(v) => update('margin_right_mm', v)}
            compact
          />
        </div>
      </section>

      {/* Page Realism & Page Numbers */}
      <section className="space-y-3 p-4">
        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Page Finish
          </legend>
          <div className="grid grid-cols-3 gap-1.5">
            {realismModes.map((rm) => {
              const active = settings.realism_mode === rm.id;
              return (
                <button
                  key={rm.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onRealismModeSelect(rm.id)}
                  className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  {rm.label.replace(' Digital', '').replace('Flatbed ', '')}
                </button>
              );
            })}
          </div>
        </fieldset>

        {settings.realism_mode === 'desk_photo' && onOpenDeskPhoto && (
          <button
            type="button"
            onClick={onOpenDeskPhoto}
            className="flex w-full items-center justify-between rounded-lg border border-ink-200 bg-ink-50/70 px-3 py-1.5 text-[11px] font-medium text-ink-800 hover:bg-ink-100/70"
          >
            <span>Configure 3D Desk Photo</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}

        <label
          htmlFor={pageNumCheckId}
          className="flex cursor-pointer items-center justify-between rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs text-zinc-700"
        >
          <span>Show page numbers</span>
          <input
            id={pageNumCheckId}
            type="checkbox"
            checked={settings.show_page_numbers}
            onChange={(e) => update('show_page_numbers', e.target.checked, true)}
            className="h-4 w-4 rounded border-paper-300"
          />
        </label>

        <p className="text-[11px] leading-relaxed text-zinc-500">
          Paper sheet, line opacity, and margins update the live A4 preview automatically.
        </p>
      </section>
    </div>
  );
}
