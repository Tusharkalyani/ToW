import { Check, RefreshCw, RotateCcw } from 'lucide-react';
import RangeField from '../RangeField.jsx';

export const DEFAULT_FILTER_LIST = [
  { id: 'original', label: 'Original', description: 'Unmodified rendered sheet', category: 'Natural' },
  { id: 'auto_color', label: 'Auto-Color', description: 'White balance & gentle shadow leveling with crisp ink', category: 'Color' },
  { id: 'magic_color', label: 'Magic Color', description: 'CamScanner vivid clarity, bright paper & sharp edges', category: 'Color' },
  { id: 'bw_crisp', label: 'B&W Document', description: 'Adaptive thresholding & despeckled black-on-white scan', category: 'Monochrome' },
  { id: 'bw_soft', label: 'B&W Eco', description: 'Tonal office photocopy preserving faint stroke pressure', category: 'Monochrome' },
  { id: 'grayscale_clean', label: 'Grayscale', description: 'Clean luminance conversion with gentle S-curve contrast', category: 'Monochrome' },
  { id: 'whiteboard', label: 'Whiteboard', description: 'Bright-white cleanup keeping colored ink vivid', category: 'Color' },
  { id: 'lighten_ink', label: 'Light Text Boost', description: 'CLAHE local contrast & thickening for faint pencil/ink', category: 'Enhance' },
  { id: 'vintage_paper', label: 'Vintage', description: 'Warm aged paper, gentle sepia, vignette & paper grain', category: 'Tone' },
  { id: 'warm_indoor', label: 'Warm Lamp', description: 'Soft tungsten indoor amber shift', category: 'Tone' },
  { id: 'cool_daylight', label: 'Cool Daylight', description: 'Crisp fluorescent & window daylight balance', category: 'Tone' },
  { id: 'high_contrast_xerox', label: 'Xerox Scan', description: 'High-contrast scanner texture with subtle micro-speckle', category: 'Monochrome' },
];

const PLACEHOLDER_SWATCH = {
  original: '#fbf9f3',
  auto_color: '#fdfcf9',
  magic_color: '#ffffff',
  bw_crisp: '#fcfcfc',
  bw_soft: '#f2f2f0',
  grayscale_clean: '#f5f5f4',
  whiteboard: '#ffffff',
  lighten_ink: '#faf9f5',
  vintage_paper: '#efe3c6',
  warm_indoor: '#fcf0d8',
  cool_daylight: '#eef4fc',
  high_contrast_xerox: '#ededeb',
};

const toNeutralPct = (val) => Math.round((Number(val || 0) + 0.5) * 100);
const fromNeutralPct = (pct) => Number(((pct - 50) / 100).toFixed(2));

/**
 * Right-hand inspector tab for non-destructive scanner presets (live 3-column thumbnails)
 * and fine-tuning sliders (Brightness, Contrast, Sharpness, Shadow Cleanup).
 */
export default function FiltersInspector({
  scanFilter,
  onScanFilterChange,
  onApplyFilter,
  onResetFilters,
  isFiltering,
  filterPresets,
  filterThumbnails,
  isLoadingThumbnails,
  onRefreshThumbnails,
  filterMeta,
  hasJob,
}) {
  const filters = filterPresets?.length ? filterPresets : DEFAULT_FILTER_LIST;
  const activeFilterMeta = filters.find((f) => f.id === scanFilter.preset) || filters[0];

  const handlePresetClick = (presetId) => {
    const next = { ...scanFilter, preset: presetId };
    onScanFilterChange(next, { autoApply: false });
    if (hasJob) {
      onApplyFilter(next);
    }
  };

  const updateSlider = (patch) => {
    const next = { ...scanFilter, ...patch };
    onScanFilterChange(next, { autoApply: true });
  };

  const brightnessPct = toNeutralPct(scanFilter.brightness);
  const contrastPct = toNeutralPct(scanFilter.contrast);
  const sharpnessPct = Math.round((scanFilter.sharpness ?? 0) * 100);
  const shadowCleanupPct = Math.round((scanFilter.shadow_cleanup ?? 0) * 100);
  const intensityPct = Math.round((scanFilter.intensity ?? 1) * 100);

  const isDefault =
    scanFilter.preset === 'original' &&
    Math.abs((scanFilter.intensity ?? 1.0) - 1.0) < 0.01 &&
    Math.abs(scanFilter.contrast ?? 0.0) < 0.01 &&
    Math.abs(scanFilter.brightness ?? 0.0) < 0.01 &&
    (scanFilter.sharpness ?? 0.0) <= 0.01 &&
    (scanFilter.shadow_cleanup ?? 0.0) <= 0.01;

  const latencyMs = filterMeta?.render_time_ms ?? filterMeta?.filter_time_ms;

  return (
    <div className="divide-y divide-paper-200">
      {/* Scanner Filter Presets (3-column Live Visual Thumbnail Grid) */}
      <section className="space-y-2.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Scanner Presets
          </span>
          <div className="flex items-center gap-1.5">
            {latencyMs != null && (
              <span className="rounded-full bg-paper-100 px-2 py-0.5 font-mono text-[10px] text-zinc-600">
                {isFiltering ? 'Filtering…' : `${latencyMs} ms`}
              </span>
            )}
            <button
              type="button"
              onClick={onRefreshThumbnails}
              disabled={isLoadingThumbnails}
              title="Refresh live filter preview thumbnails"
              aria-label="Refresh filter thumbnails"
              className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-paper-300 bg-white text-zinc-500 transition-colors hover:bg-paper-100 hover:text-zinc-800 disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3 w-3 ${isLoadingThumbnails ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
            </button>
          </div>
        </div>

        <fieldset className="space-y-2">
          <legend className="visually-hidden">Photo scanner filter presets</legend>
          <div role="group" aria-label="Filter presets" className="grid grid-cols-3 gap-2 sm:grid-cols-4">
            {filters.map((flt) => {
              const active = scanFilter.preset === flt.id;
              const thumbSrc = filterThumbnails?.[flt.id];
              return (
                <button
                  key={flt.id}
                  type="button"
                  aria-pressed={active}
                  title={flt.description}
                  onClick={() => handlePresetClick(flt.id)}
                  className={`group flex flex-col overflow-hidden rounded-xl border text-left transition-all duration-150 active:scale-[0.97] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900 ring-1 ring-ink-600 shadow-sm'
                      : 'border-paper-300 bg-white text-zinc-700 hover:border-zinc-400 hover:bg-paper-50'
                  }`}
                >
                  <div
                    className="relative aspect-[4/5] w-full overflow-hidden border-b border-paper-200/80"
                    style={{ backgroundColor: PLACEHOLDER_SWATCH[flt.id] || '#faf8f2' }}
                  >
                    {thumbSrc ? (
                      <img
                        src={thumbSrc}
                        alt=""
                        draggable={false}
                        className="block h-full w-full select-none object-cover object-top transition-transform duration-150 group-hover:scale-[1.03]"
                      />
                    ) : (
                      <div className="flex h-full w-full flex-col justify-start gap-1 p-2 opacity-40">
                        <span className="h-1.5 w-3/4 rounded-full bg-zinc-400" />
                        <span className="h-1 w-full rounded-full bg-zinc-400/80" />
                        <span className="h-1 w-5/6 rounded-full bg-zinc-400/80" />
                        <span className="h-1 w-2/3 rounded-full bg-zinc-400/80" />
                      </div>
                    )}

                    {active && (
                      <span
                        aria-hidden="true"
                        className="absolute right-1 top-1 inline-flex h-4 w-4 items-center justify-center rounded-full bg-ink-600 text-white shadow-sm"
                      >
                        <Check className="h-2.5 w-2.5" />
                      </span>
                    )}
                  </div>

                  <div className="px-1.5 py-1.5">
                    <span className="block truncate text-[10.5px] font-medium leading-tight">
                      {flt.label}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </fieldset>

        {activeFilterMeta?.description && (
          <p className="rounded-md bg-paper-50 px-2.5 py-1.5 text-[11px] leading-snug text-zinc-600">
            <span className="font-semibold text-zinc-800">{activeFilterMeta.label}:</span>{' '}
            {activeFilterMeta.description}
          </p>
        )}
      </section>

      {/* Non-Destructive Fine-Tuning Sliders */}
      <section className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Fine-Tuning
          </span>
          {!isDefault && (
            <button
              type="button"
              onClick={onResetFilters}
              className="inline-flex items-center gap-1 rounded-md border border-paper-300 bg-white px-2 py-0.5 text-[10px] font-medium text-zinc-600 transition-colors hover:bg-paper-100"
            >
              <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
              Reset
            </button>
          )}
        </div>

        <RangeField
          label="Brightness"
          value={brightnessPct}
          min={0}
          max={100}
          step={2}
          formatValue={(v) => `${v}%`}
          ariaValueText={`${brightnessPct}% (${brightnessPct === 50 ? 'neutral' : brightnessPct > 50 ? 'brighter' : 'darker'})`}
          onChange={(pct) => updateSlider({ brightness: fromNeutralPct(pct) })}
          compact
        />
        <RangeField
          label="Contrast"
          value={contrastPct}
          min={0}
          max={100}
          step={2}
          formatValue={(v) => `${v}%`}
          ariaValueText={`${contrastPct}% (${contrastPct === 50 ? 'neutral' : contrastPct > 50 ? 'higher' : 'softer'})`}
          onChange={(pct) => updateSlider({ contrast: fromNeutralPct(pct) })}
          compact
        />
        <RangeField
          label="Sharpness"
          value={sharpnessPct}
          min={0}
          max={100}
          step={5}
          formatValue={(v) => `${v}%`}
          onChange={(pct) => updateSlider({ sharpness: Number((pct / 100).toFixed(2)) })}
          compact
        />
        <RangeField
          label="Shadow Cleanup"
          value={shadowCleanupPct}
          min={0}
          max={100}
          step={5}
          formatValue={(v) => `${v}%`}
          onChange={(pct) => updateSlider({ shadow_cleanup: Number((pct / 100).toFixed(2)) })}
          compact
        />

        {scanFilter.preset !== 'original' && (
          <RangeField
            label="Filter Strength"
            value={intensityPct}
            min={0}
            max={100}
            step={5}
            formatValue={(v) => `${v}%`}
            onChange={(pct) => updateSlider({ intensity: Number((pct / 100).toFixed(2)) })}
            compact
          />
        )}

        <p className="text-[11px] leading-relaxed text-zinc-500">
          {hasJob
            ? 'Adjustments preview live and apply identically to 300 DPI PNG & PDF exports.'
            : 'Generate notes first, or pick a filter preset to apply automatically after generation.'}
        </p>
      </section>
    </div>
  );
}
