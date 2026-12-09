import { useId } from 'react';
import { Check, Dices, Layers, Shuffle, Smartphone, Sparkles, Sun } from 'lucide-react';
import RangeField from './RangeField.jsx';

const SURFACES = [
  {
    id: 'study_desk_wood',
    label: 'Wood Desk',
    thumbStyle: {
      background:
        'repeating-linear-gradient(90deg, #9d6f44 0px, #9d6f44 10px, #855a34 10px, #855a34 12px, #ad7c4f 12px, #ad7c4f 22px)',
    },
  },
  {
    id: 'bedsheet_fabric',
    label: 'Bed Sheet',
    thumbStyle: {
      backgroundColor: '#cfc8bc',
      backgroundImage:
        'linear-gradient(135deg, rgba(255,255,255,0.45) 0%, rgba(160,152,140,0.28) 52%, rgba(255,255,255,0.35) 100%)',
    },
  },
  {
    id: 'hostel_table_matte',
    label: 'Hostel Table',
    thumbStyle: {
      backgroundColor: '#d2cdc2',
      backgroundImage: 'radial-gradient(rgba(85,80,72,0.18) 1px, transparent 1px)',
      backgroundSize: '6px 6px',
    },
  },
  {
    id: 'dark_desk_mat',
    label: 'Dark Mat',
    thumbStyle: {
      backgroundColor: '#31363f',
      backgroundImage: 'radial-gradient(rgba(255,255,255,0.14) 0.8px, transparent 0.8px)',
      backgroundSize: '5px 5px',
    },
  },
];

const POSTURES = [
  { id: 'natural_wave', label: 'Wavy', iconPath: 'M3 14c3-4 6 4 9 0s6-4 9 0' },
  { id: 'bed_soft', label: 'Bed Sag', iconPath: 'M3 10c4 6 14 6 18 0M4 16c5-2 11-2 16 0' },
  { id: 'curled_edges', label: 'Curled', iconPath: 'M4 5h12l4 4v10H4z M16 5v4h4' },
  { id: 'notebook_curve', label: 'Notebook', iconPath: 'M4 6c4 0 6 4 8 4s4-4 8-4v12c-4 0-6 3-8 3s-4-3-8-3z' },
  { id: 'folded_sheet', label: 'Folded', iconPath: 'M4 6l8 3 8-3v12l-8 3-8-3z M4 12h16' },
];

const LIGHTINGS = [
  {
    id: 'study_lamp',
    label: 'Study Lamp',
    dotBg: 'radial-gradient(circle at 30% 30%, #fff0c2 0%, #e4b668 70%, #8a6432 100%)',
  },
  {
    id: 'overhead_tube',
    label: 'Tubelight',
    dotBg: 'linear-gradient(180deg, #f5f9ff 0%, #dbe5f2 100%)',
  },
  {
    id: 'window_daylight',
    label: 'Daylight',
    dotBg: 'linear-gradient(120deg, #e8f2ff 0%, #bfd9f7 65%, #8ba7cc 100%)',
  },
  {
    id: 'dim_room',
    label: 'Dim Room',
    dotBg: 'radial-gradient(circle at 65% 25%, #caa374 0%, #5b4838 72%, #29221c 100%)',
  },
];

const AMBIENT_REALISM_OPTIONS = [
  {
    id: 'none',
    label: 'Clean Surface',
    hint: 'Pure desk or bedsheet backdrop only',
  },
  {
    id: 'subtle',
    label: 'Subtle Real Clutter',
    hint: 'Occasional peeking sheet edge, pen tip, or soft cue',
  },
  {
    id: 'natural',
    label: 'Natural Student Desk',
    hint: 'Richer desk margins with stacked sheet, pen & hand shadow',
  },
];

/**
 * Right-hand inspector tab for 3D Desk Photo rendering, surface, lighting, and camera realism.
 */
export default function DeskPhotoPanel({
  deskPhoto,
  onChange,
  onShuffle,
  onShufflePage,
  onShuffleAll,
  isActive,
  onToggleActive,
  isRendering,
  renderTimeMs,
  isPerPageMode = false,
  activePage = 1,
}) {
  const applyAllId = useId();
  const phoneShadowId = useId();
  const uniqueShotId = useId();
  const deskModeToggleId = useId();

  const updateField = (key, val, immediate = false) => {
    onChange({ ...deskPhoto, [key]: val }, { immediate, forceActivate: true });
  };

  const uniqueShotEnabled = deskPhoto.unique_shot_per_page ?? true;
  const ambientMode = deskPhoto.ambient_details || 'none';
  const handleShuffleThisPage = onShufflePage || onShuffle;
  const handleShuffleAllPages = onShuffleAll || onShuffle;

  return (
    <div className="divide-y divide-paper-200">
      {/* Mode Status, Unique Per-Page Shot Toggle & Shuffle Actions */}
      <section className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor={deskModeToggleId}
            className="flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-800"
          >
            <input
              id={deskModeToggleId}
              type="checkbox"
              checked={isActive}
              onChange={(e) => onToggleActive?.(e.target.checked)}
              className="h-4 w-4 rounded border-paper-300"
            />
            <span>Enable 3D Desk Photo</span>
          </label>

          {isRendering ? (
            <span className="rounded-full bg-ink-50 px-2 py-0.5 text-[10px] font-medium text-ink-700">
              Rendering…
            </span>
          ) : (
            renderTimeMs != null && (
              <span className="rounded-full bg-paper-100 px-2 py-0.5 font-mono text-[10px] text-zinc-600">
                {renderTimeMs} ms
              </span>
            )
          )}
        </div>

        <label
          htmlFor={uniqueShotId}
          className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-paper-200 bg-paper-50/90 px-3 py-2"
        >
          <div className="min-w-0">
            <span className="block text-[11.5px] font-semibold text-zinc-900">
              Unique Natural Shot per Page
            </span>
            <span className="block text-[10.5px] leading-snug text-zinc-500">
              {uniqueShotEnabled
                ? 'Distinct tilt, curl, desk crop & light per page'
                : 'Same locked camera angle & curl across pages'}
            </span>
          </div>
          <input
            id={uniqueShotId}
            name="unique_shot_per_page"
            type="checkbox"
            role="switch"
            {...{ switch: '' }}
            checked={uniqueShotEnabled}
            onChange={(e) => updateField('unique_shot_per_page', e.target.checked, true)}
            className="studio-switch"
          />
        </label>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={handleShuffleThisPage}
            title={`Re-roll Page ${activePage}'s camera angle, curl & surface crop`}
            className="inline-flex min-h-[34px] items-center justify-center gap-1.5 rounded-lg border border-paper-300 bg-paper-50 px-2 py-1.5 text-[11px] font-medium text-zinc-800 transition-all duration-150 hover:bg-paper-100 active:scale-[0.98]"
          >
            <Dices className="h-3.5 w-3.5 shrink-0 text-ink-600" aria-hidden="true" />
            <span>Shuffle This Page</span>
          </button>

          <button
            type="button"
            onClick={handleShuffleAllPages}
            title="Re-roll unique shots across all pages in one click"
            className="inline-flex min-h-[34px] items-center justify-center gap-1.5 rounded-lg border border-ink-200 bg-ink-50/75 px-2 py-1.5 text-[11px] font-medium text-ink-900 transition-all duration-150 hover:bg-ink-100/80 active:scale-[0.98]"
          >
            <Shuffle className="h-3.5 w-3.5 shrink-0 text-ink-600" aria-hidden="true" />
            <span>Shuffle All Pages</span>
          </button>
        </div>
      </section>

      {/* Surface Backdrop */}
      <section className="space-y-2 p-4">
        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Surface Backdrop
          </legend>
          <div className="grid grid-cols-2 gap-1.5">
            {SURFACES.map((s) => {
              const active = deskPhoto.surface === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateField('surface', s.id, true)}
                  className={`flex flex-col items-start gap-1.5 rounded-lg border p-2 text-left transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="block h-4 w-full rounded border border-black/15"
                    style={s.thumbStyle}
                  />
                  <span className="text-[11px] font-medium leading-tight">{s.label}</span>
                </button>
              );
            })}
          </div>
        </fieldset>
      </section>

      {/* Paper Feel / 3D Posture */}
      <section className="space-y-2 p-4">
        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Paper Feel &amp; Curl
          </legend>
          <div className="grid grid-cols-3 gap-1.5">
            {POSTURES.map((p) => {
              const active = deskPhoto.posture === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateField('posture', p.id, true)}
                  className={`flex flex-col items-center gap-1 rounded-lg border px-1.5 py-2 text-center transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  <svg
                    viewBox="0 0 24 24"
                    className="h-4 w-4 stroke-current"
                    fill="none"
                    strokeWidth="1.75"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d={p.iconPath} />
                  </svg>
                  <span className="text-[10.5px] font-medium leading-tight">{p.label}</span>
                </button>
              );
            })}
          </div>
        </fieldset>
      </section>

      {/* Room Lighting */}
      <section className="space-y-2 p-4">
        <fieldset className="space-y-2">
          <legend className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            <Sun className="h-3 w-3 text-amber-600" aria-hidden="true" />
            <span>Room Lighting</span>
          </legend>
          <div className="grid grid-cols-2 gap-1.5">
            {LIGHTINGS.map((l) => {
              const active = deskPhoto.lighting === l.id;
              return (
                <button
                  key={l.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateField('lighting', l.id, true)}
                  className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="inline-block h-3.5 w-3.5 shrink-0 rounded-full border border-black/15"
                    style={{ background: l.dotBg }}
                  />
                  <span className="truncate">{l.label}</span>
                </button>
              );
            })}
          </div>
        </fieldset>
      </section>

      {/* Physics & Camera Optics Sliders */}
      <section className="space-y-2.5 p-4">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
          Optics &amp; Shadows
        </span>
        <RangeField
          label="Waviness / Curl"
          value={deskPhoto.waviness}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => updateField('waviness', v, false)}
          compact
        />
        <RangeField
          label="Camera Tilt"
          value={deskPhoto.camera_angle}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => updateField('camera_angle', v, false)}
          compact
        />
        <RangeField
          label="Shadow Depth"
          value={deskPhoto.shadow_strength}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => updateField('shadow_strength', v, false)}
          compact
        />
        <RangeField
          label="Camera Realism"
          value={deskPhoto.camera_realism}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => updateField('camera_realism', v, false)}
          compact
        />
        <RangeField
          label="Backside Ghosting"
          value={deskPhoto.backside_ghosting ?? 0.35}
          min={0}
          max={1}
          step={0.05}
          formatValue={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => updateField('backside_ghosting', v, false)}
          compact
        />
      </section>

      {/* Page Scope & Phone Shadow Toggles */}
      <section className="space-y-2 p-4 text-xs">
        {isPerPageMode ? (
          <div className="flex items-center justify-between rounded-lg border border-amber-200/80 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900">
            <span className="inline-flex items-center gap-2">
              <Layers className="h-3.5 w-3.5 text-amber-700" aria-hidden="true" />
              <span>Scoped to Page {activePage} only</span>
            </span>
          </div>
        ) : (
          <label
            htmlFor={applyAllId}
            className="flex cursor-pointer items-center justify-between rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-zinc-700"
          >
            <span className="inline-flex items-center gap-2">
              <Layers className="h-3.5 w-3.5 text-zinc-500" aria-hidden="true" />
              <span>Apply to all pages</span>
            </span>
            <input
              id={applyAllId}
              type="checkbox"
              checked={deskPhoto.apply_to_all_pages ?? true}
              onChange={(e) => updateField('apply_to_all_pages', e.target.checked, true)}
              className="h-4 w-4 rounded border-paper-300"
            />
          </label>
        )}

        <label
          htmlFor={phoneShadowId}
          className="flex cursor-pointer items-center justify-between rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-zinc-700"
        >
          <span className="inline-flex items-center gap-2">
            <Smartphone className="h-3.5 w-3.5 text-zinc-500" aria-hidden="true" />
            <span>Phone shadow</span>
          </span>
          <input
            id={phoneShadowId}
            type="checkbox"
            checked={Boolean(deskPhoto.phone_shadow)}
            onChange={(e) => updateField('phone_shadow', e.target.checked, true)}
            className="h-4 w-4 rounded border-paper-300"
          />
        </label>
      </section>

      {/* Ambient Desk Realism Selector */}
      <section className="space-y-2 p-4">
        <fieldset className="space-y-1.5">
          <legend className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            <Sparkles className="h-3 w-3 text-ink-600" aria-hidden="true" />
            <span>Ambient Desk Realism</span>
          </legend>
          <div className="space-y-1.5">
            {AMBIENT_REALISM_OPTIONS.map((opt) => {
              const active = ambientMode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateField('ambient_details', opt.id, true)}
                  className={`flex w-full items-start justify-between gap-2 rounded-lg border px-2.5 py-2 text-left transition-all duration-150 active:scale-[0.99] ${
                    active
                      ? 'border-ink-600 bg-ink-50/90 text-ink-950 shadow-2xs'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  <div className="min-w-0">
                    <span className="block text-[11.5px] font-semibold leading-tight">
                      {opt.label}
                    </span>
                    <span
                      className={`mt-0.5 block text-[10px] leading-snug ${
                        active ? 'text-ink-800/90' : 'text-zinc-500'
                      }`}
                    >
                      {opt.hint}
                    </span>
                  </div>
                  <span
                    aria-hidden="true"
                    className={`mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                      active
                        ? 'border-ink-600 bg-ink-600 text-white'
                        : 'border-paper-300 bg-paper-50 text-transparent'
                    }`}
                  >
                    <Check className="h-2.5 w-2.5" strokeWidth={3} />
                  </span>
                </button>
              );
            })}
          </div>
        </fieldset>
      </section>
    </div>
  );
}
