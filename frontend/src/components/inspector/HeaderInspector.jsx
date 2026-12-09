import { useId, useRef } from 'react';
import {
  Calendar,
  Check,
  Plus,
  RotateCcw,
  Save,
  Trash2,
} from 'lucide-react';

const LAYOUT_OPTIONS = [
  {
    id: 'academic_top_margin',
    name: 'Academic Top',
    subtitle: 'Default · 3-zone margin',
  },
  {
    id: 'classic_assignment',
    name: 'Classic Assignment',
    subtitle: '2-col + centered title',
  },
  {
    id: 'top_right_block',
    name: 'Top-Right Block',
    subtitle: 'Corner stack + heading',
  },
  {
    id: 'ruled_margin_header',
    name: 'Top Margin',
    subtitle: 'Above first blue rule',
  },
];

const SCOPE_OPTIONS = [
  { id: 'first_page_only', label: 'Page 1 Only', hint: 'Header on first page only' },
  { id: 'all_pages', label: 'All Pages', hint: 'Full header on every page' },
  {
    id: 'running_minimal',
    label: 'Running Minimal',
    hint: 'Full header on Page 1, compact Title + Page No. on Page 2+',
  },
];

const PAGE_NUMBER_STYLES = [
  { id: 'none', label: 'None' },
  { id: 'bottom_right', label: 'Bottom Right' },
  { id: 'top_right', label: 'Top Right' },
];

const PAGE_NUMBER_FORMATS = [
  { id: 'page_n', label: 'Page 1' },
  { id: 'fraction', label: '1/4' },
  { id: 'dash', label: '— 1 —' },
];

function formatTodayDate() {
  try {
    return new Intl.DateTimeFormat('en-GB', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    }).format(new Date());
  } catch {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, '0');
    const d = String(now.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
  }
}

/**
 * Crisp mini A4 SVG preview depicting each assignment header layout geometry.
 */
function HeaderLayoutThumb({ layoutId }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 84 106"
      className="block w-11 aspect-[84/106] rounded-[2px] border border-black/15 bg-[#fdfcf9] shadow-[0_1px_2px_rgba(16,24,40,0.1)]"
    >
      {/* Subtle ruled lines */}
      {[22, 30, 38, 46, 54, 62, 70, 78, 86, 94].map((y) => (
        <line
          key={y}
          x1="0"
          y1={y}
          x2="84"
          y2={y}
          stroke="#c9daee"
          strokeWidth="0.65"
        />
      ))}
      <line x1="10" y1="0" x2="10" y2="106" stroke="#e4a2a8" strokeWidth="0.7" />

      {layoutId === 'academic_top_margin' && (
        <g>
          {/* Left: custom fields; Center: Course (up) + Assignment Title (down); Right: Name (up) + Reg No (down) — all above y=22 */}
          <g stroke="#2b4c7e" strokeWidth="1.05" strokeLinecap="round">
            <line x1="12.5" y1="9.5" x2="27" y2="9.5" />
            <line x1="12.5" y1="16.5" x2="25" y2="16.5" />
            <line x1="34" y1="9.5" x2="54" y2="9.5" strokeWidth="1.15" />
            <line x1="31" y1="16.5" x2="57" y2="16.5" stroke="#1f3a63" strokeWidth="1.45" />
            <line x1="31" y1="18.8" x2="57" y2="18.8" stroke="#2b4c7e" strokeWidth="0.65" opacity="0.85" />
            <line x1="63" y1="9.5" x2="77.5" y2="9.5" />
            <line x1="63" y1="16.5" x2="77.5" y2="16.5" />
          </g>
          {/* Body starts immediately on first blue rule below top margin */}
          <g stroke="#475569" strokeWidth="0.95" opacity="0.35" strokeLinecap="round">
            <line x1="13" y1="29" x2="72" y2="29" />
            <line x1="13" y1="37" x2="68" y2="37" />
            <line x1="13" y1="45" x2="74" y2="45" />
            <line x1="13" y1="53" x2="62" y2="53" />
          </g>
        </g>
      )}

      {layoutId === 'classic_assignment' && (
        <g>
          {/* Left & right metadata columns */}
          <g stroke="#2b4c7e" strokeWidth="1.2" strokeLinecap="round">
            <line x1="13" y1="12" x2="36" y2="12" />
            <line x1="13" y1="18" x2="33" y2="18" />
            <line x1="52" y1="12" x2="76" y2="12" />
            <line x1="56" y1="18" x2="76" y2="18" />
          </g>
          {/* Hand-drawn separator */}
          <line x1="13" y1="24" x2="76" y2="24" stroke="#2b4c7e" strokeWidth="0.8" opacity="0.65" />
          {/* Centered Course (up) & Assignment Title (down) + underline */}
          <line x1="27" y1="30" x2="62" y2="30" stroke="#2b4c7e" strokeWidth="1.35" strokeLinecap="round" />
          <line x1="21" y1="36" x2="68" y2="36" stroke="#1f3a63" strokeWidth="1.7" strokeLinecap="round" />
          <line x1="21" y1="38.6" x2="68" y2="38.6" stroke="#2b4c7e" strokeWidth="0.75" opacity="0.85" />
          {/* Body lines pushed below */}
          <g stroke="#475569" strokeWidth="0.95" opacity="0.35" strokeLinecap="round">
            <line x1="13" y1="53" x2="72" y2="53" />
            <line x1="13" y1="61" x2="68" y2="61" />
            <line x1="13" y1="69" x2="74" y2="69" />
            <line x1="13" y1="77" x2="58" y2="77" />
          </g>
        </g>
      )}

      {layoutId === 'top_right_block' && (
        <g>
          {/* Compact stacked metadata in top-right corner */}
          <g stroke="#2b4c7e" strokeWidth="1.15" strokeLinecap="round">
            <line x1="48" y1="10" x2="76" y2="10" />
            <line x1="48" y1="15" x2="73" y2="15" />
            <line x1="48" y1="20" x2="71" y2="20" />
          </g>
          {/* Left-aligned underlined heading at start of body */}
          <line x1="13" y1="36" x2="56" y2="36" stroke="#1f3a63" strokeWidth="1.65" strokeLinecap="round" />
          <line x1="13" y1="38.6" x2="56" y2="38.6" stroke="#2b4c7e" strokeWidth="0.75" opacity="0.85" />
          {/* Body lines below */}
          <g stroke="#475569" strokeWidth="0.95" opacity="0.35" strokeLinecap="round">
            <line x1="13" y1="53" x2="73" y2="53" />
            <line x1="13" y1="61" x2="66" y2="61" />
            <line x1="13" y1="69" x2="74" y2="69" />
            <line x1="13" y1="77" x2="60" y2="77" />
          </g>
        </g>
      )}

      {layoutId === 'ruled_margin_header' && (
        <g>
          {/* Packed cleanly inside top header band above first blue rule (y=22) */}
          <g stroke="#2b4c7e" strokeWidth="1.05" strokeLinecap="round">
            <line x1="13" y1="9.5" x2="44" y2="9.5" />
            <line x1="56" y1="9.5" x2="76" y2="9.5" />
            <line x1="13" y1="17" x2="49" y2="17" stroke="#1f3a63" strokeWidth="1.45" />
            <line x1="13" y1="19.2" x2="49" y2="19.2" stroke="#2b4c7e" strokeWidth="0.65" opacity="0.85" />
            <line x1="54" y1="17" x2="76" y2="17" />
          </g>
          {/* Body starts immediately on first blue rule */}
          <g stroke="#475569" strokeWidth="0.95" opacity="0.35" strokeLinecap="round">
            <line x1="13" y1="29" x2="72" y2="29" />
            <line x1="13" y1="37" x2="68" y2="37" />
            <line x1="13" y1="45" x2="74" y2="45" />
            <line x1="13" y1="53" x2="62" y2="53" />
          </g>
        </g>
      )}
    </svg>
  );
}

/**
 * Right-hand inspector tab for configuring customizable handwritten assignment headers.
 */
export default function HeaderInspector({
  headerConfig,
  onChange,
  autoSaveProfile,
  onToggleAutoSaveProfile,
  onClearSavedProfile,
  hasSavedProfile,
  isPerPageMode = false,
  activePage = 1,
}) {
  const enableSwitchId = useId();
  const layoutGroupName = useId();
  const formHeadingId = useId();
  const titleId = useId();
  const nameId = useId();
  const regId = useId();
  const subjectId = useId();
  const dateId = useId();
  const underlineId = useId();
  const autoSaveId = useId();

  const customLabelRefs = useRef([]);

  const fields = headerConfig?.fields || {};
  const customFields = fields.custom_fields || [];
  const enabled = Boolean(headerConfig?.enabled);
  const scope = headerConfig?.scope || 'first_page_only';
  const layout = headerConfig?.layout || 'academic_top_margin';
  const underlineTitle = headerConfig?.underline_title ?? true;
  const pageNumStyle = headerConfig?.page_number_style || 'bottom_right';
  const pageNumFormat = headerConfig?.page_number_format || 'page_n';

  const activeScopeMeta = SCOPE_OPTIONS.find((s) => s.id === scope) || SCOPE_OPTIONS[0];

  const hasAnyContent = Boolean(
    fields.title?.trim() ||
      fields.student_name?.trim() ||
      fields.registration_no?.trim() ||
      fields.subject?.trim() ||
      fields.date?.trim() ||
      customFields.some((cf) => cf.label?.trim() || cf.value?.trim())
  );

  const updateConfig = (patch, immediate = true) => {
    onChange({ ...headerConfig, ...patch }, { immediate });
  };

  const updateField = (key, val, immediate = false) => {
    onChange(
      {
        ...headerConfig,
        fields: {
          ...fields,
          [key]: val,
        },
      },
      { immediate }
    );
  };

  const handleAddCustomField = () => {
    const nextIdx = customFields.length;
    const nextList = [
      ...customFields,
      {
        _uid: `cf_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        label: '',
        value: '',
      },
    ];
    updateField('custom_fields', nextList, false);
    requestAnimationFrame(() => {
      customLabelRefs.current[nextIdx]?.focus();
    });
  };

  const handleCustomFieldChange = (idx, part, val) => {
    const nextList = customFields.map((item, i) =>
      i === idx ? { ...item, [part]: val } : item
    );
    updateField('custom_fields', nextList, false);
  };

  const handleRemoveCustomField = (idx) => {
    const removed = customFields[idx];
    const hadText = Boolean(removed?.label?.trim() || removed?.value?.trim());
    const nextList = customFields.filter((_, i) => i !== idx);
    updateField('custom_fields', nextList, hadText);
  };

  const handleFillToday = () => {
    updateField('date', formatTodayDate(), true);
  };

  return (
    <div className="divide-y divide-paper-200">
      {/* 1. Master Enable Toggle Switch */}
      <section className="space-y-2 p-4">
        <div className="flex items-center justify-between gap-3">
          <label
            htmlFor={enableSwitchId}
            className="flex flex-1 cursor-pointer items-center justify-between gap-3"
          >
            <div>
              <span className="block text-xs font-semibold text-zinc-900">
                Enable Assignment Header
              </span>
              <span className="block text-[11px] text-zinc-500">
                {enabled
                  ? 'Handwritten header active on A4 sheet'
                  : 'Off — body starts at top margin'}
              </span>
            </div>
            <input
              id={enableSwitchId}
              name="header_enabled"
              type="checkbox"
              role="switch"
              {...{ switch: '' }}
              checked={enabled}
              onChange={(e) => updateConfig({ enabled: e.target.checked }, true)}
              className="studio-switch"
            />
          </label>
        </div>

        {enabled && !hasAnyContent && (
          <p className="rounded-lg border border-amber-200 bg-amber-50/80 px-2.5 py-1.5 text-[11px] text-amber-900">
            Enter a Title, Name, Date, or custom detail below to draw your handwritten header.
          </p>
        )}
      </section>

      {/* 2. Visual Layout Picker */}
      <section className="space-y-2.5 p-4">
        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Header Layout
          </legend>
          <div className="grid grid-cols-2 gap-1.5">
            {LAYOUT_OPTIONS.map((opt) => {
              const selected = layout === opt.id;
              return (
                <label
                  key={opt.id}
                  title={opt.subtitle}
                  className="paper-choice-card flex cursor-pointer flex-col overflow-hidden rounded-lg bg-white hover:bg-paper-50/70 active:scale-[0.98]"
                >
                  <input
                    type="radio"
                    name={layoutGroupName}
                    value={opt.id}
                    checked={selected}
                    onChange={() => updateConfig({ layout: opt.id }, true)}
                    className="visually-hidden"
                  />
                  <div className="relative flex items-center justify-center border-b border-paper-200/80 bg-paper-100/70 py-2">
                    <HeaderLayoutThumb layoutId={opt.id} />
                    {selected && (
                      <span
                        aria-hidden="true"
                        className="absolute right-1 top-1 inline-flex h-3.5 w-3.5 items-center justify-center rounded-full bg-ink-600 text-white shadow-sm"
                      >
                        <Check className="h-2.5 w-2.5" />
                      </span>
                    )}
                  </div>
                  <div className="px-1.5 py-1.5 text-center">
                    <span className="block text-[10.5px] font-semibold leading-tight text-zinc-900">
                      {opt.name}
                    </span>
                    <span className="mt-0.5 block text-[9.5px] leading-tight text-zinc-500">
                      {opt.subtitle}
                    </span>
                  </div>
                </label>
              );
            })}
          </div>
        </fieldset>
      </section>

      {/* 3. Assignment & Student Metadata Fields */}
      <section className="p-4">
        <form
          onSubmit={(e) => e.preventDefault()}
          aria-labelledby={formHeadingId}
          className="space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <h3
              id={formHeadingId}
              className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500"
            >
              Header Details
            </h3>
            {hasAnyContent && (
              <button
                type="button"
                onClick={() =>
                  onChange(
                    {
                      ...headerConfig,
                      fields: {
                        title: '',
                        student_name: '',
                        registration_no: '',
                        subject: '',
                        date: '',
                        custom_fields: [],
                      },
                    },
                    { immediate: true }
                  )
                }
                className="inline-flex items-center gap-1 rounded border border-paper-300 bg-white px-2 py-0.5 text-[10px] font-medium text-zinc-600 hover:bg-paper-100"
              >
                <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
                Clear fields
              </button>
            )}
          </div>

          <div className="space-y-2.5">
            {/* Title */}
            <div className="space-y-1">
              <label htmlFor={titleId} className="block text-[11px] font-medium text-zinc-700">
                Assignment Title
              </label>
              <input
                id={titleId}
                name="header_title"
                type="text"
                maxLength={200}
                value={fields.title || ''}
                onChange={(e) => updateField('title', e.target.value, false)}
                placeholder="Cloud Computing Assignment – 2"
                className="w-full rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-xs"
              />
            </div>

            {/* Student Name */}
            <div className="space-y-1">
              <label htmlFor={nameId} className="block text-[11px] font-medium text-zinc-700">
                Name
              </label>
              <input
                id={nameId}
                name="student_name"
                type="text"
                maxLength={120}
                autoComplete="name"
                value={fields.student_name || ''}
                onChange={(e) => updateField('student_name', e.target.value, false)}
                placeholder="Student full name"
                className="w-full rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-xs"
              />
            </div>

            {/* Registration / Roll No. */}
            <div className="space-y-1">
              <label htmlFor={regId} className="block text-[11px] font-medium text-zinc-700">
                Registration / Roll No.
              </label>
              <input
                id={regId}
                name="registration_no"
                type="text"
                maxLength={80}
                autoCorrect="off"
                autoCapitalize="characters"
                spellCheck={false}
                value={fields.registration_no || ''}
                onChange={(e) => updateField('registration_no', e.target.value, false)}
                placeholder="e.g., 22BCE0145"
                className="w-full rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-xs"
              />
            </div>

            {/* Subject / Course */}
            <div className="space-y-1">
              <label htmlFor={subjectId} className="block text-[11px] font-medium text-zinc-700">
                Subject / Course
              </label>
              <input
                id={subjectId}
                name="subject"
                type="text"
                maxLength={140}
                value={fields.subject || ''}
                onChange={(e) => updateField('subject', e.target.value, false)}
                placeholder="e.g., CSE4001 – Cloud Computing"
                className="w-full rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-xs"
              />
            </div>

            {/* Date + Quick Today Auto-Fill */}
            <div className="space-y-1">
              <label htmlFor={dateId} className="block text-[11px] font-medium text-zinc-700">
                Date
              </label>
              <div className="flex items-center gap-1.5">
                <input
                  id={dateId}
                  name="header_date"
                  type="text"
                  maxLength={60}
                  value={fields.date || ''}
                  onChange={(e) => updateField('date', e.target.value, false)}
                  placeholder="e.g., 09 Dec 2026"
                  className="min-w-0 flex-1 rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-xs"
                />
                <button
                  type="button"
                  onClick={handleFillToday}
                  title="Fill today's date"
                  className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-lg border border-paper-300 bg-paper-50 px-2.5 py-1 text-[11px] font-medium text-zinc-700 transition-colors hover:bg-paper-100 active:scale-[0.98]"
                >
                  <Calendar className="h-3 w-3 text-ink-600" aria-hidden="true" />
                  Today
                </button>
              </div>
            </div>
          </div>

          {/* Custom Fields (Slot, Faculty, Batch, Section, etc.) */}
          <div className="space-y-2 border-t border-paper-200 pt-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium text-zinc-700">
                Custom Fields
              </span>
              <button
                type="button"
                disabled={customFields.length >= 12}
                onClick={handleAddCustomField}
                className="inline-flex items-center gap-1 rounded-md border border-ink-200 bg-ink-50 px-2 py-1 text-[11px] font-medium text-ink-800 transition-colors hover:bg-ink-100 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Plus className="h-3 w-3" aria-hidden="true" />
                Add Custom Field
              </button>
            </div>

            {customFields.length === 0 ? (
              <p className="text-[10.5px] text-zinc-500">
                {layout === 'academic_top_margin'
                  ? 'Appears on top-left above the horizontal margin (e.g. Slot, Faculty, Batch).'
                  : 'Optional pairs like Slot, Faculty, Section, or Batch.'}
              </p>
            ) : (
              <div className="space-y-1.5">
                {customFields.map((cf, idx) => {
                  const key = cf._uid || `cf-${idx}`;
                  return (
                    <div key={key} className="flex items-center gap-1.5">
                      <label htmlFor={`${key}-lbl`} className="visually-hidden">
                        Custom field {idx + 1} label
                      </label>
                      <input
                        id={`${key}-lbl`}
                        ref={(el) => {
                          customLabelRefs.current[idx] = el;
                        }}
                        type="text"
                        maxLength={60}
                        value={cf.label || ''}
                        onChange={(e) => handleCustomFieldChange(idx, 'label', e.target.value)}
                        placeholder="Label (e.g. Slot)"
                        className="w-[42%] min-w-0 rounded-md border border-paper-300 bg-white px-2 py-1 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-[11px]"
                      />
                      <label htmlFor={`${key}-val`} className="visually-hidden">
                        Custom field {idx + 1} value
                      </label>
                      <input
                        id={`${key}-val`}
                        type="text"
                        maxLength={160}
                        value={cf.value || ''}
                        onChange={(e) => handleCustomFieldChange(idx, 'value', e.target.value)}
                        placeholder="Value"
                        className="min-w-0 flex-1 rounded-md border border-paper-300 bg-white px-2 py-1 text-base text-zinc-900 placeholder:text-zinc-400 lg:text-[11px]"
                      />
                      <button
                        type="button"
                        onClick={() => handleRemoveCustomField(idx)}
                        aria-label={`Remove custom field ${cf.label || idx + 1}`}
                        title="Remove custom field"
                        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-paper-200 bg-paper-50 text-zinc-500 transition-colors hover:border-red-200 hover:bg-red-50 hover:text-red-700"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </form>
      </section>

      {/* 4. Scope, Title Underline & Page Numbers */}
      <section className="space-y-3 p-4">
        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Page Scope
          </legend>
          <div className="grid grid-cols-2 gap-1.5">
            {SCOPE_OPTIONS.map((opt) => {
              const active = scope === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateConfig({ scope: opt.id }, true)}
                  className={`rounded-lg border px-1.5 py-1.5 text-[10.5px] font-medium transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          <p className="text-[10.5px] text-zinc-500">{activeScopeMeta.hint}</p>
        </fieldset>

        <label
          htmlFor={underlineId}
          className="flex cursor-pointer items-center justify-between rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs text-zinc-700"
        >
          <span>Hand-drawn title underline</span>
          <input
            id={underlineId}
            type="checkbox"
            checked={underlineTitle}
            onChange={(e) => updateConfig({ underline_title: e.target.checked }, true)}
            className="h-4 w-4 rounded border-paper-300"
          />
        </label>

        <fieldset className="space-y-2">
          <legend className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Page Numbering
          </legend>
          <div className="grid grid-cols-2 gap-1.5">
            {PAGE_NUMBER_STYLES.map((opt) => {
              const active = pageNumStyle === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateConfig({ page_number_style: opt.id }, true)}
                  className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-50 text-ink-900'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          {pageNumStyle !== 'none' && (
            <div className="flex items-center justify-between gap-2 pt-0.5">
              <span className="text-[10.5px] font-medium text-zinc-600">Format</span>
              <div className="inline-flex rounded-lg border border-paper-300 bg-paper-50 p-0.5">
                {PAGE_NUMBER_FORMATS.map((fmt) => {
                  const active = pageNumFormat === fmt.id;
                  return (
                    <button
                      key={fmt.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => updateConfig({ page_number_format: fmt.id }, true)}
                      className={`rounded-md px-2 py-0.5 text-[10.5px] font-medium transition-colors ${
                        active
                          ? 'bg-white text-ink-800 shadow-sm'
                          : 'text-zinc-600 hover:text-zinc-900'
                      }`}
                    >
                      {fmt.label}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </fieldset>
      </section>

      {/* 5. Saved Profile Details (localStorage) */}
      <section className="space-y-2 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            <Save className="h-3 w-3 text-ink-600" aria-hidden="true" />
            Default Profile
          </span>
          {hasSavedProfile && (
            <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
              Saved locally
            </span>
          )}
        </div>

        <label
          htmlFor={autoSaveId}
          className="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs text-zinc-700"
        >
          <span>Save as my default details</span>
          <input
            id={autoSaveId}
            type="checkbox"
            checked={autoSaveProfile}
            onChange={(e) => onToggleAutoSaveProfile(e.target.checked)}
            className="h-4 w-4 rounded border-paper-300"
          />
        </label>

        <div className="flex items-center justify-between gap-2 text-[10.5px] text-zinc-500">
          <span>
            {isPerPageMode
              ? `Editing Page ${activePage} only — won't overwrite your saved global default profile.`
              : autoSaveProfile
              ? 'Name, Reg. No., Subject & custom fields auto-save in your browser.'
              : 'Auto-save disabled; details apply to this session only.'}
          </span>
          {hasSavedProfile && (
            <button
              type="button"
              onClick={onClearSavedProfile}
              className="shrink-0 font-medium text-zinc-600 underline decoration-paper-300 underline-offset-2 hover:text-zinc-900"
            >
              Forget
            </button>
          )}
        </div>
      </section>
    </div>
  );
}
