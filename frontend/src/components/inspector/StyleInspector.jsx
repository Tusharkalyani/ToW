import { useId } from 'react';
import { RefreshCw } from 'lucide-react';
import RangeField from '../RangeField.jsx';

const FALLBACK_INKS = [
  { id: 'sampled', label: 'Match Sample', hex: '#183a92' },
  { id: 'ballpoint_blue', label: 'Ballpoint Blue', hex: '#183a92' },
  { id: 'gel_black', label: 'Gel Black', hex: '#16181e' },
  { id: 'fountain_indigo', label: 'Fountain Indigo', hex: '#202660' },
  { id: 'pencil_graphite', label: 'Graphite', hex: '#4a4e54' },
  { id: 'custom', label: 'Custom', hex: '#1a3a8a' },
];

/**
 * Right-hand inspector tab for pen ink, typography, humanization jitter, and synthesis engine.
 */
export default function StyleInspector({
  settings,
  onChange,
  presets,
  health,
  sampledInkHex,
  sampledSlantDeg,
}) {
  const customColorId = useId();
  const engineSelectId = useId();
  const datasetVarId = useId();
  const rtlAutoId = useId();

  const update = (key, val, immediate = false) => {
    onChange({ ...settings, [key]: val }, { immediate });
  };

  const inks = presets?.inks || FALLBACK_INKS;

  return (
    <div className="divide-y divide-paper-200">
      {/* Pen Ink Palette */}
      <section className="space-y-2.5 p-4">
        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Pen Ink
          </legend>
          <div className="flex flex-wrap items-center gap-1.5">
            {inks.map((ink) => {
              const swatch =
                ink.id === 'sampled'
                  ? sampledInkHex || '#183a92'
                  : ink.id === 'custom'
                  ? settings.ink_color
                  : ink.hex;
              const active = settings.ink_mode === ink.id;
              return (
                <button
                  key={ink.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => update('ink_mode', ink.id, true)}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition-all duration-150 active:scale-[0.97] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  <span
                    className="inline-block h-3 w-3 rounded-full border border-black/15"
                    style={{ backgroundColor: swatch }}
                    aria-hidden="true"
                  />
                  {ink.label.replace(' Reference Sample', '').replace(' Pencil', '').replace(' Color', '')}
                </button>
              );
            })}

            {settings.ink_mode === 'custom' && (
              <div className="flex items-center gap-1.5">
                <label htmlFor={customColorId} className="visually-hidden">
                  Custom ink color
                </label>
                <input
                  id={customColorId}
                  type="color"
                  value={settings.ink_color}
                  onChange={(e) => update('ink_color', e.target.value)}
                  className="h-7 w-9 cursor-pointer rounded border border-paper-300 bg-white p-0.5"
                />
              </div>
            )}
          </div>
        </fieldset>
      </section>

      {/* Size, Nib & Slant */}
      <section className="space-y-3 p-4">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
          Size &amp; Nib Geometry
        </span>
        <RangeField
          label="Font Size"
          value={settings.font_size}
          min={34}
          max={80}
          step={1}
          unit="px"
          onChange={(v) => update('font_size', v)}
          compact
        />
        <RangeField
          label="Nib Thickness"
          value={settings.stroke_thickness}
          min={0.65}
          max={1.55}
          step={0.05}
          formatValue={(v) => `${v.toFixed(2)}×`}
          onChange={(v) => update('stroke_thickness', v)}
          compact
        />
        <RangeField
          label="Slant Override"
          value={settings.slant_override ?? sampledSlantDeg ?? 0}
          min={-18}
          max={18}
          step={0.5}
          formatValue={(v) =>
            settings.slant_override === null
              ? `Auto (${(sampledSlantDeg ?? 0).toFixed(1)}°)`
              : `${v}°`
          }
          ariaValueText={
            settings.slant_override === null
              ? `Auto ${(sampledSlantDeg ?? 0).toFixed(1)} degrees`
              : `${settings.slant_override} degrees`
          }
          headerAction={
            settings.slant_override !== null ? (
              <button
                type="button"
                onClick={() => update('slant_override', null, true)}
                className="rounded border border-paper-300 bg-white px-1.5 py-0.5 text-[10px] font-medium text-zinc-600 hover:bg-paper-100"
              >
                Auto
              </button>
            ) : null
          }
          onChange={(v) => update('slant_override', v)}
          compact
        />
      </section>

      {/* Messiness & Natural Jitter */}
      <section className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Messiness &amp; Flow
          </span>
          <button
            type="button"
            onClick={() => update('seed', Math.floor(Math.random() * 90000) + 100, true)}
            title="Randomize handwriting variation seed"
            className="inline-flex items-center gap-1 rounded-md border border-paper-300 bg-white px-2 py-0.5 text-[10px] font-medium text-zinc-700 hover:bg-paper-100"
          >
            <RefreshCw className="h-2.5 w-2.5" aria-hidden="true" />
            Seed #{settings.seed}
          </button>
        </div>

        <RangeField
          label="Baseline Jitter"
          value={settings.baseline_jitter}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('baseline_jitter', v)}
          compact
        />
        <RangeField
          label="Line Drift"
          value={settings.line_drift}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('line_drift', v)}
          compact
        />
        <RangeField
          label="Kerning Jitter"
          value={settings.kerning_jitter ?? 0.4}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('kerning_jitter', v)}
          compact
        />
        <RangeField
          label="Pressure Variance"
          value={settings.pressure_variance}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('pressure_variance', v)}
          compact
        />
        <RangeField
          label="Cursive Flow"
          value={settings.cursive_connect}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('cursive_connect', v)}
          compact
        />
        <RangeField
          label="Margin Naturalness"
          value={settings.margin_realism ?? 0.5}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => update('margin_realism', v)}
          compact
        />
      </section>

      {/* Engine & Language Priors */}
      <section className="space-y-2.5 p-4 text-xs">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
          Synthesis Engine
        </span>

        <div className="grid grid-cols-2 gap-2">
          <label
            htmlFor={datasetVarId}
            className="flex cursor-pointer items-center gap-2 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-[11px] text-zinc-700"
          >
            <input
              id={datasetVarId}
              type="checkbox"
              checked={settings.use_dataset_variants ?? true}
              onChange={(e) => update('use_dataset_variants', e.target.checked, true)}
              className="h-3.5 w-3.5 rounded border-paper-300"
            />
            <span>Dataset priors</span>
          </label>

          <label
            htmlFor={rtlAutoId}
            className="flex cursor-pointer items-center gap-2 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-[11px] text-zinc-700"
          >
            <input
              id={rtlAutoId}
              type="checkbox"
              checked={settings.hebrew_rtl_auto ?? true}
              onChange={(e) => update('hebrew_rtl_auto', e.target.checked, true)}
              className="h-3.5 w-3.5 rounded border-paper-300"
            />
            <span>Auto RTL</span>
          </label>
        </div>

        <div className="space-y-1">
          <label htmlFor={engineSelectId} className="block text-[11px] font-medium text-zinc-600">
            Render Backend
          </label>
          <select
            id={engineSelectId}
            value={settings.engine}
            onChange={(e) => update('engine', e.target.value, true)}
            className="w-full rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-xs text-zinc-800"
          >
            <option value="hybrid">Hybrid Human Engine (Fast)</option>
            <option value="fewshot_torch">
              Few-Shot Torch{' '}
              {health?.compute?.mps_available
                ? '(MPS)'
                : health?.compute?.cuda_available
                ? '(CUDA)'
                : '(CPU)'}
            </option>
            <option value="external_api" disabled={!health?.synthesis_engines?.external_api}>
              External Inference API {!health?.synthesis_engines?.external_api ? '(Unconfigured)' : ''}
            </option>
          </select>
        </div>

        <p className="text-[11px] leading-relaxed text-zinc-500">
          Ink, sizing, and humanization adjustments update the live A4 preview automatically.
        </p>
      </section>
    </div>
  );
}
