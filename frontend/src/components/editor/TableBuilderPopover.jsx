import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Grid3X3, SlidersHorizontal, X } from 'lucide-react';

const GRID_MAX_ROWS = 6;
const GRID_MAX_COLS = 6;

function buildMarkdownTable(cols, dataRows, customHeaders = null) {
  const safeCols = Math.max(2, Math.min(8, cols));
  const safeDataRows = Math.max(1, Math.min(12, dataRows));
  const headers = Array.from({ length: safeCols }, (_, c) => {
    const val = customHeaders?.[c]?.trim();
    return val || `Header ${c + 1}`;
  });
  const sep = Array.from({ length: safeCols }, () => '---');
  const rows = Array.from({ length: safeDataRows }, (_, r) =>
    Array.from({ length: safeCols }, (__, c) => `R${r + 1}C${c + 1}`)
  );
  return [
    `| ${headers.join(' | ')} |`,
    `| ${sep.join(' | ')} |`,
    ...rows.map((r) => `| ${r.join(' | ')} |`),
  ].join('\n');
}

/**
 * Anchored light-dismiss popover providing both a 6x6 interactive grid picker
 * and a quick custom table builder that inserts clean Markdown table syntax.
 */
export default function TableBuilderPopover({
  popoverId,
  triggerRef,
  open,
  onOpenChange,
  onInsertTable,
}) {
  const popRef = useRef(null);
  const gridCellRefs = useRef([]);
  const [mode, setMode] = useState('grid'); // 'grid' | 'custom'
  const [hoverSize, setHoverSize] = useState({ rows: 3, cols: 3 });
  const [customCols, setCustomCols] = useState(3);
  const [customDataRows, setCustomDataRows] = useState(3);
  const [customHeaders, setCustomHeaders] = useState(['Column 1', 'Column 2', 'Column 3']);
  const headingId = useId();
  const colsInputId = useId();
  const rowsInputId = useId();

  const positionFallback = useCallback(() => {
    const pop = popRef.current;
    const trigger = triggerRef?.current;
    if (!pop || !trigger) return;
    if (typeof CSS !== 'undefined' && CSS.supports?.('position-area', 'block-end')) {
      return;
    }
    const tr = trigger.getBoundingClientRect();
    const pr = pop.getBoundingClientRect();
    const pw = pr.width || 272;
    const ph = pr.height || 260;
    const fitsBelow = tr.bottom + ph + 12 <= window.innerHeight;
    const top = fitsBelow ? tr.bottom + 6 : Math.max(8, tr.top - ph - 6);
    const left = Math.max(8, Math.min(tr.left, window.innerWidth - pw - 8));
    pop.style.top = `${Math.round(top)}px`;
    pop.style.left = `${Math.round(left)}px`;
  }, [triggerRef]);

  useEffect(() => {
    const pop = popRef.current;
    if (!pop) return undefined;
    const onToggle = (e) => {
      const isNowOpen = e.newState === 'open';
      onOpenChange?.(isNowOpen);
      if (isNowOpen) {
        requestAnimationFrame(positionFallback);
      }
    };
    pop.addEventListener('toggle', onToggle);
    return () => pop.removeEventListener('toggle', onToggle);
  }, [onOpenChange, positionFallback]);

  useEffect(() => {
    const pop = popRef.current;
    if (!pop || typeof pop.showPopover !== 'function') return;
    const isOpen = pop.matches(':popover-open');
    if (open && !isOpen) {
      try {
        pop.showPopover();
        requestAnimationFrame(positionFallback);
      } catch {
        // Ignore if already open
      }
    } else if (!open && isOpen) {
      try {
        pop.hidePopover();
      } catch {
        // Ignore if already closed
      }
    }
  }, [open, positionFallback]);

  const handleClose = () => {
    try {
      popRef.current?.hidePopover?.();
    } catch {
      onOpenChange?.(false);
    }
    triggerRef?.current?.focus();
  };

  const handlePickGrid = (totalRows, cols) => {
    const dataRows = Math.max(1, totalRows - 1);
    onInsertTable?.(buildMarkdownTable(cols, dataRows));
    try {
      popRef.current?.hidePopover?.();
    } catch {
      onOpenChange?.(false);
    }
  };

  const handleInsertCustom = (e) => {
    e.preventDefault();
    onInsertTable?.(buildMarkdownTable(customCols, customDataRows, customHeaders));
    try {
      popRef.current?.hidePopover?.();
    } catch {
      onOpenChange?.(false);
    }
  };

  const handleGridKeyDown = (e, rIdx, cIdx) => {
    let nr = rIdx;
    let nc = cIdx;
    if (e.key === 'ArrowRight') nc = Math.min(GRID_MAX_COLS - 1, cIdx + 1);
    else if (e.key === 'ArrowLeft') nc = Math.max(0, cIdx - 1);
    else if (e.key === 'ArrowDown') nr = Math.min(GRID_MAX_ROWS - 1, rIdx + 1);
    else if (e.key === 'ArrowUp') nr = Math.max(0, rIdx - 1);
    else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      handlePickGrid(rIdx + 1, cIdx + 1);
      return;
    } else {
      return;
    }
    e.preventDefault();
    setHoverSize({ rows: nr + 1, cols: nc + 1 });
    gridCellRefs.current[nr * GRID_MAX_COLS + nc]?.focus();
  };

  const syncHeaderCount = (nextCols) => {
    const clamped = Math.max(2, Math.min(6, Number(nextCols) || 2));
    setCustomCols(clamped);
    setCustomHeaders((prev) =>
      Array.from({ length: clamped }, (_, i) => prev[i] || `Column ${i + 1}`)
    );
  };

  return (
    <div
      ref={popRef}
      id={popoverId}
      popover="auto"
      role="dialog"
      aria-labelledby={headingId}
      className="surface-atelier editor-anchored-popover w-[278px] rounded-xl border border-paper-300 bg-white p-3 text-zinc-900 shadow-2xl"
    >
      <div className="flex items-center justify-between gap-2 border-b border-paper-200 pb-2">
        <div className="flex items-center gap-1.5">
          <Grid3X3 className="h-3.5 w-3.5 text-ink-600" aria-hidden="true" />
          <h2 id={headingId} className="text-xs font-semibold text-zinc-900">
            Insert Hand-Drawn Table
          </h2>
        </div>
        <button
          type="button"
          onClick={handleClose}
          aria-label="Close table picker"
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-zinc-500 hover:bg-paper-100 hover:text-zinc-900"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      {/* Mode Switch */}
      <div className="mt-2 grid grid-cols-2 gap-1 rounded-lg bg-paper-100 p-0.5">
        <button
          type="button"
          aria-pressed={mode === 'grid'}
          onClick={() => setMode('grid')}
          className={`inline-flex items-center justify-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            mode === 'grid' ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-600 hover:text-zinc-900'
          }`}
        >
          <Grid3X3 className="h-3 w-3" aria-hidden="true" />
          Grid Picker
        </button>
        <button
          type="button"
          aria-pressed={mode === 'custom'}
          onClick={() => setMode('custom')}
          className={`inline-flex items-center justify-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            mode === 'custom' ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-600 hover:text-zinc-900'
          }`}
        >
          <SlidersHorizontal className="h-3 w-3" aria-hidden="true" />
          Custom Builder
        </button>
      </div>

      {mode === 'grid' ? (
        <div className="mt-2.5 space-y-2">
          <div className="flex items-center justify-between text-[11px]">
            <span className="font-medium text-zinc-700">
              {hoverSize.cols} cols × {hoverSize.rows} rows
            </span>
            <span className="text-[10px] text-zinc-500">
              (1 header + {Math.max(1, hoverSize.rows - 1)} data)
            </span>
          </div>

          <div
            role="grid"
            aria-label="Select table dimensions"
            className="grid gap-1 rounded-lg border border-paper-200 bg-paper-50 p-2"
          >
            {Array.from({ length: GRID_MAX_ROWS }, (_, rIdx) => (
              <div key={rIdx} role="row" className="grid grid-cols-6 gap-1">
                {Array.from({ length: GRID_MAX_COLS }, (__, cIdx) => {
                  const active = rIdx < hoverSize.rows && cIdx < hoverSize.cols;
                  const isFocusedCell = rIdx === hoverSize.rows - 1 && cIdx === hoverSize.cols - 1;
                  return (
                    <button
                      key={cIdx}
                      ref={(el) => {
                        gridCellRefs.current[rIdx * GRID_MAX_COLS + cIdx] = el;
                      }}
                      type="button"
                      role="gridcell"
                      tabIndex={isFocusedCell ? 0 : -1}
                      aria-label={`Insert ${cIdx + 1} by ${rIdx + 1} table`}
                      onMouseEnter={() => setHoverSize({ rows: rIdx + 1, cols: cIdx + 1 })}
                      onFocus={() => setHoverSize({ rows: rIdx + 1, cols: cIdx + 1 })}
                      onKeyDown={(e) => handleGridKeyDown(e, rIdx, cIdx)}
                      onClick={() => handlePickGrid(rIdx + 1, cIdx + 1)}
                      className={`h-7 rounded border transition-colors ${
                        active
                          ? rIdx === 0
                            ? 'border-ink-700 bg-ink-600/85'
                            : 'border-ink-600 bg-ink-100'
                          : 'border-paper-300 bg-white hover:border-ink-300'
                      }`}
                    />
                  );
                })}
              </div>
            ))}
          </div>

          <p className="text-[10px] text-zinc-500">
            Click any cell (or use arrow keys + Enter) to insert Markdown table syntax.
          </p>
        </div>
      ) : (
        <form onSubmit={handleInsertCustom} className="mt-2.5 space-y-2.5">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor={colsInputId} className="block text-[10.5px] font-medium text-zinc-600">
                Columns (2–6)
              </label>
              <input
                id={colsInputId}
                type="number"
                min={2}
                max={6}
                value={customCols}
                onChange={(e) => syncHeaderCount(e.target.value)}
                className="mt-0.5 w-full rounded-md border border-paper-300 bg-white px-2 py-1 text-xs text-zinc-900"
              />
            </div>
            <div>
              <label htmlFor={rowsInputId} className="block text-[10.5px] font-medium text-zinc-600">
                Data Rows (1–10)
              </label>
              <input
                id={rowsInputId}
                type="number"
                min={1}
                max={10}
                value={customDataRows}
                onChange={(e) =>
                  setCustomDataRows(Math.max(1, Math.min(10, Number(e.target.value) || 1)))
                }
                className="mt-0.5 w-full rounded-md border border-paper-300 bg-white px-2 py-1 text-xs text-zinc-900"
              />
            </div>
          </div>

          <div className="space-y-1">
            <span className="block text-[10.5px] font-medium text-zinc-600">
              Column Headers
            </span>
            <div className="grid grid-cols-2 gap-1.5">
              {customHeaders.map((hdr, idx) => (
                <input
                  key={idx}
                  type="text"
                  value={hdr}
                  aria-label={`Column ${idx + 1} header`}
                  onChange={(e) =>
                    setCustomHeaders((prev) =>
                      prev.map((v, i) => (i === idx ? e.target.value : v))
                    )
                  }
                  placeholder={`Col ${idx + 1}`}
                  className="rounded-md border border-paper-300 bg-paper-50 px-2 py-1 text-[11px] text-zinc-900"
                />
              ))}
            </div>
          </div>

          <button
            type="submit"
            className="w-full rounded-lg bg-zinc-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-zinc-800"
          >
            Insert {customCols} × {customDataRows + 1} Table
          </button>
        </form>
      )}
    </div>
  );
}
