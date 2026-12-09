import { useEffect, useId, useRef } from 'react';

/**
 * Shared accessible range slider bound to `.studio-slider` track progress styles.
 */
export default function RangeField({
  label,
  value,
  min,
  max,
  step,
  unit = '',
  formatValue,
  ariaValueText,
  headerAction = null,
  onChange,
  compact = false,
  disabled = false,
}) {
  const id = useId();
  const ref = useRef(null);
  const display = formatValue ? formatValue(value) : `${value}${unit}`;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.setProperty('--attr-min', String(min));
    el.style.setProperty('--attr-max', String(max));
    el.style.setProperty('--control-value', String(value));
  }, [value, min, max]);

  return (
    <div className={`space-y-1 ${disabled ? 'opacity-50' : ''}`}>
      <div className={`flex items-center justify-between gap-2 ${compact ? 'text-[11px]' : 'text-xs'}`}>
        <label htmlFor={id} className="font-medium text-zinc-700">
          {label}
        </label>
        <div className="flex items-center gap-1.5 shrink-0">
          {headerAction}
          <span className={`font-mono text-zinc-500 ${compact ? 'text-[10px]' : 'text-[11px]'}`}>
            {display}
          </span>
        </div>
      </div>
      <input
        ref={ref}
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        aria-valuetext={ariaValueText || display}
        style={{
          '--attr-min': String(min),
          '--attr-max': String(max),
          '--control-value': String(value),
        }}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        className="studio-slider disabled:cursor-not-allowed"
      />
    </div>
  );
}
