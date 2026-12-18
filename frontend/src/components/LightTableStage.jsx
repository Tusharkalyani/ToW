import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Columns2,
  Copy,
  Dices,
  Eye,
  FileText,
  Layers,
  Loader2,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { resolveApiUrl } from '../api/client.js';
import { getPageOverrideTags, hasPageOverrides } from '../utils/pageConfig.js';

/**
 * Right Stage: Calibrated Darkroom Light Table with optical contrast behind A4 sheets,
 * non-clipping Fit zoom, Compare Source Markdown folio, Before/After hold lens,
 * per-page override halo, and smoked-glass Contact Sheet filmstrip.
 */
export default function LightTableStage({
  result,
  markdown,
  activePage: controlledActivePage,
  pageOverrides = {},
  editScope = 'all',
  isGenerating,
  isFiltering,
  isDeskRendering,
  isFilterActive = false,
  activeFilterLabel = 'Filtered',
  filterPreviewOverride = null,
  onActivePageChange,
  onDuplicatePageToNext,
  onResetPageOverrides,
  onRerollPageVariation,
  errorMsg,
  onDismissError,
}) {
  const [localActivePage, setLocalActivePage] = useState(1);
  const [zoom, setZoom] = useState('fit'); // 'fit' | '100' | '135'
  const [compareMode, setCompareMode] = useState(false);
  const [isHoldingBefore, setIsHoldingBefore] = useState(false);
  const thumbRefs = useRef([]);

  const activePage = controlledActivePage ?? localActivePage;
  const setActivePage = (next) => {
    const resolved = typeof next === 'function' ? next(activePage) : next;
    setLocalActivePage(resolved);
    onActivePageChange?.(resolved);
  };

  const pages = result?.pages || [];
  const safePage = Math.min(Math.max(1, activePage), Math.max(1, pages.length));
  const activePageIdx = Math.max(0, safePage - 1);
  const activePageHasOv = hasPageOverrides(pageOverrides, activePageIdx);
  const activePageTags = activePageHasOv ? getPageOverrideTags(pageOverrides, activePageIdx) : [];

  useEffect(() => {
    if (safePage !== activePage) {
      onActivePageChange?.(safePage);
    }
  }, [safePage, activePage, onActivePageChange]);

  useEffect(() => {
    const el = thumbRefs.current[safePage - 1];
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ behavior: 'smooth', inline: 'nearest', block: 'nearest' });
    }
  }, [safePage, pages.length]);

  useEffect(() => {
    const release = () => setIsHoldingBefore(false);
    window.addEventListener('blur', release);
    window.addEventListener('pointerup', release);
    window.addEventListener('pointercancel', release);
    return () => {
      window.removeEventListener('blur', release);
      window.removeEventListener('pointerup', release);
      window.removeEventListener('pointercancel', release);
    };
  }, []);

  useEffect(() => {
    if (!isFilterActive) {
      setIsHoldingBefore(false);
    }
  }, [isFilterActive]);

  const current = pages[safePage - 1] || null;
  const isUpdating = isGenerating || isFiltering || isDeskRendering;

  const useInlinePreview = Boolean(
    filterPreviewOverride &&
      filterPreviewOverride.jobId === result?.job_id &&
      filterPreviewOverride.pageNumber === safePage &&
      filterPreviewOverride.imageB64
  );
  const filteredSrc = current
    ? useInlinePreview
      ? filterPreviewOverride.imageB64
      : resolveApiUrl(current.preview_url)
    : '';
  const rawSrc = current
    ? resolveApiUrl(current.raw_preview_url || current.preview_url)
    : '';
  const showBefore = Boolean(isHoldingBefore && isFilterActive && rawSrc);

  // Fit mode adapts to available viewport height so an entire A4 sheet fits cleanly at 1280x800 & 1440x900
  const fitSheetStyle =
    zoom === 'fit'
      ? {
          width:
            pages.length > 0
              ? 'max(260px, min(100%, calc((100dvh - 236px) * 210 / 297), 600px))'
              : 'max(260px, min(100%, calc((100dvh - 160px) * 210 / 297), 600px))',
        }
      : undefined;

  const zoomWidthClass =
    zoom === 'fit'
      ? 'w-full'
      : zoom === '100'
      ? 'w-[794px]'
      : 'w-[1060px]';

  return (
    <main
      aria-label="Live A4 light-table stage"
      className="surface-darkroom light-table-canvas flex flex-1 min-w-0 min-h-0 flex-col text-darkroom-100"
    >
      {/* Slim Darkroom Stage HUD */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-darkroom-700/80 bg-darkroom-850/90 px-3 py-1.5 backdrop-blur-sm sm:px-4">
        <div className="flex flex-wrap items-center gap-2">
          {/* Page X of N Navigation */}
          <div className="inline-flex items-center rounded-lg border border-darkroom-700 bg-darkroom-900 p-0.5">
            <button
              type="button"
              disabled={!pages.length || safePage <= 1}
              onClick={() => setActivePage((p) => Math.max(1, p - 1))}
              aria-label="Previous page"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-darkroom-300 transition-colors hover:bg-darkroom-800 hover:text-white disabled:opacity-35"
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className="px-2.5 text-xs font-medium text-darkroom-100 tabular-nums">
              {pages.length > 0 ? `Page ${safePage} of ${pages.length}` : 'No pages'}
            </span>
            <button
              type="button"
              disabled={!pages.length || safePage >= pages.length}
              onClick={() => setActivePage((p) => Math.min(pages.length, p + 1))}
              aria-label="Next page"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-darkroom-300 transition-colors hover:bg-darkroom-800 hover:text-white disabled:opacity-35"
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {/* Zoom Controls */}
          <div
            role="group"
            aria-label="Preview zoom"
            className="inline-flex items-center rounded-lg border border-darkroom-700 bg-darkroom-900 p-0.5"
          >
            <button
              type="button"
              aria-pressed={zoom === 'fit'}
              onClick={() => setZoom('fit')}
              className={`min-h-[28px] rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
                zoom === 'fit'
                  ? 'bg-darkroom-700 text-white shadow-sm'
                  : 'text-darkroom-400 hover:text-darkroom-100'
              }`}
            >
              Fit
            </button>
            <button
              type="button"
              aria-pressed={zoom === '100'}
              onClick={() => setZoom('100')}
              className={`inline-flex min-h-[28px] items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                zoom === '100'
                  ? 'bg-darkroom-700 text-white shadow-sm'
                  : 'text-darkroom-400 hover:text-darkroom-100'
              }`}
            >
              <ZoomOut className="h-3 w-3" aria-hidden="true" />
              100%
            </button>
            <button
              type="button"
              aria-pressed={zoom === '135'}
              onClick={() => setZoom('135')}
              className={`inline-flex min-h-[28px] items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                zoom === '135'
                  ? 'bg-darkroom-700 text-white shadow-sm'
                  : 'text-darkroom-400 hover:text-darkroom-100'
              }`}
            >
              <ZoomIn className="h-3 w-3" aria-hidden="true" />
              135%
            </button>
          </div>

          {/* Compare Source Toggle */}
          <button
            type="button"
            aria-pressed={compareMode}
            onClick={() => setCompareMode((v) => !v)}
            className={`inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors active:scale-[0.98] ${
              compareMode
                ? 'border-cobalt-500/70 bg-cobalt-600/20 text-cobalt-300'
                : 'border-darkroom-700 bg-darkroom-800 text-darkroom-200 hover:border-darkroom-600 hover:text-white'
            }`}
          >
            <Columns2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Compare</span>
          </button>

          {/* Before / After Press-and-Hold Compare */}
          <button
            type="button"
            disabled={!current || !isFilterActive}
            aria-pressed={showBefore}
            aria-label="Before and After compare: press and hold to view unfiltered sheet"
            title={
              !isFilterActive
                ? 'Apply a scanner filter or tone adjustment to compare Before / After'
                : 'Press and hold (or hold Space/Enter) to peek at the raw unfiltered sheet'
            }
            onPointerDown={(e) => {
              if (!current || !isFilterActive) return;
              if (e.pointerType === 'mouse' && e.button !== 0) return;
              setIsHoldingBefore(true);
            }}
            onPointerUp={() => setIsHoldingBefore(false)}
            onPointerLeave={() => setIsHoldingBefore(false)}
            onPointerCancel={() => setIsHoldingBefore(false)}
            onKeyDown={(e) => {
              if (!current || !isFilterActive) return;
              if (e.key === ' ' || e.key === 'Enter') {
                e.preventDefault();
                setIsHoldingBefore(true);
              }
            }}
            onKeyUp={(e) => {
              if (e.key === ' ' || e.key === 'Enter') {
                e.preventDefault();
                setIsHoldingBefore(false);
              }
            }}
            onBlur={() => setIsHoldingBefore(false)}
            className={`inline-flex min-h-[30px] select-none touch-none items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-all duration-150 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-40 ${
              showBefore
                ? 'border-amber-400 bg-amber-500/20 text-amber-200 shadow-sm'
                : 'border-darkroom-700 bg-darkroom-800 text-darkroom-200 hover:border-darkroom-600 hover:text-white'
            }`}
          >
            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">
              {showBefore ? 'Before (Raw)' : 'Before / After'}
            </span>
          </button>
        </div>

        {/* Right Telemetry & Scope Halo Chip */}
        <div className="flex items-center gap-2">
          {(editScope === 'page' || activePageHasOv) && pages.length > 0 && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[10.5px] font-semibold text-amber-200">
              <Layers className="h-3 w-3 text-amber-300" aria-hidden="true" />
              <span>
                Page {safePage}
                {activePageTags.length > 0 ? ` · ${activePageTags.join(', ')}` : ' Scope'}
              </span>
            </span>
          )}

          {result?.script_detected && result.script_detected !== 'latin' && (
            <span className="rounded-full border border-cobalt-500/40 bg-cobalt-600/20 px-2.5 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-cobalt-300">
              {result.script_detected === 'hebrew' ? 'Hebrew RTL' : 'Mixed RTL/LTR'}
            </span>
          )}

          {result && (
            <span className="hidden xl:inline-flex rounded-full border border-darkroom-700 bg-darkroom-900 px-2.5 py-0.5 font-mono text-[10.5px] text-darkroom-300">
              {result.render_time_ms} ms · {result.engine_used}
            </span>
          )}
        </div>
      </div>

      {/* Light-Table Canvas Viewport */}
      <div className="scroll-pane-dark relative flex-1 p-4 sm:p-5">
        {/* Non-jumping floating render status indicator */}
        <div
          aria-live="off"
          className={`pointer-events-none sticky top-2 z-20 flex h-0 justify-center transition-opacity duration-200 ${
            isUpdating ? 'opacity-100' : 'opacity-0'
          }`}
        >
          <div className="inline-flex h-8 items-center gap-2 rounded-full border border-darkroom-600 bg-darkroom-850/95 px-3.5 text-xs font-medium text-darkroom-100 shadow-lg backdrop-blur-sm">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-cobalt-400" aria-hidden="true" />
            <span>
              {isGenerating
                ? 'Updating live A4 preview…'
                : isDeskRendering
                ? 'Rendering 3D Desk Photo…'
                : 'Applying scan filter…'}
            </span>
          </div>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="mx-auto mb-4 flex max-w-2xl items-start justify-between gap-3 rounded-xl border border-red-500/40 bg-red-950/90 px-4 py-2.5 text-xs text-red-100 shadow-lg"
          >
            <div className="flex items-start gap-2">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
            {onDismissError && (
              <button
                type="button"
                onClick={onDismissError}
                className="shrink-0 rounded px-2 py-0.5 text-[11px] font-medium text-red-200 hover:bg-red-900"
              >
                Dismiss
              </button>
            )}
          </div>
        )}

        {!current ? (
          <div className="mx-auto mt-6 flex max-w-[520px] flex-col items-center justify-center rounded-2xl border border-dashed border-darkroom-700 bg-darkroom-850/85 p-10 text-center shadow-2xl">
            <span className="inline-flex h-12 w-12 items-center justify-center rounded-xl border border-cobalt-500/30 bg-cobalt-600/15 text-cobalt-300">
              <FileText className="h-6 w-6" aria-hidden="true" />
            </span>
            <h2 className="mt-4 font-serif text-lg font-semibold text-darkroom-100">
              Light Table Ready for A4 Composition
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-darkroom-300">
              Write or import notes in the Atelier Workbench on the left, then click{' '}
              <strong className="text-white">Generate</strong> (or press{' '}
              <code className="font-mono text-cobalt-300">⌘↵</code>).
            </p>
          </div>
        ) : (
          <div
            className={`mx-auto flex h-full items-start ${
              compareMode
                ? 'max-w-[1260px] flex-col gap-5 xl:flex-row xl:items-stretch'
                : 'justify-center'
            }`}
          >
            {compareMode && (
              <div className="flex w-full shrink-0 flex-col rounded-xl border border-darkroom-700 bg-darkroom-850/95 p-4 shadow-xl xl:w-[320px]">
                <div className="flex items-center justify-between border-b border-darkroom-700 pb-2">
                  <h2 className="text-[11px] font-semibold uppercase tracking-wider text-darkroom-300">
                    Source Markdown
                  </h2>
                  <span className="font-mono text-[10px] text-darkroom-400">Reference</span>
                </div>
                <pre className="scroll-pane-dark mt-2.5 max-h-[65dvh] flex-1 overflow-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-darkroom-100">
                  {markdown}
                </pre>
              </div>
            )}

            <div className="flex flex-1 min-w-0 flex-col items-center justify-center overflow-x-auto pb-2">
              <div
                style={fitSheetStyle}
                className={`a4-sheet-frame relative ${zoomWidthClass} aspect-[210/297] overflow-hidden rounded-[3px] bg-white shadow-[0_22px_60px_rgba(0,0,0,0.65),0_2px_10px_rgba(0,0,0,0.4)] transition-[width,opacity,box-shadow] duration-200 ease-out motion-reduce:transition-none ${
                  editScope === 'page'
                    ? 'ring-2 ring-amber-400/80'
                    : 'ring-1 ring-white/15'
                } ${isUpdating ? 'opacity-80' : 'opacity-100'}`}
              >
                <img
                  src={filteredSrc}
                  alt={`Handwritten A4 note page ${safePage} of ${pages.length}${
                    isFilterActive ? ` (${activeFilterLabel})` : ''
                  }`}
                  draggable={false}
                  className="block h-full w-full select-none object-contain transition-opacity duration-200"
                />
                {isFilterActive && rawSrc && (
                  <img
                    src={rawSrc}
                    alt=""
                    aria-hidden="true"
                    draggable={false}
                    className={`pointer-events-none absolute inset-0 block h-full w-full select-none object-contain transition-opacity duration-75 ${
                      showBefore ? 'opacity-100' : 'opacity-0'
                    }`}
                  />
                )}
                {showBefore && (
                  <span className="pointer-events-none absolute left-3 top-3 z-10 rounded-full border border-amber-400 bg-darkroom-950/90 px-3 py-0.5 text-[11px] font-semibold text-amber-200 shadow-md">
                    BEFORE · Original
                  </span>
                )}
                {editScope === 'page' && !showBefore && (
                  <span className="pointer-events-none absolute right-2.5 top-2.5 z-10 rounded-full border border-amber-400/70 bg-darkroom-950/85 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-amber-200 shadow-sm backdrop-blur-sm">
                    PAGE {safePage} SCOPE
                  </span>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Darkroom Contact Sheet Filmstrip */}
      {pages.length > 0 && (
        <section
          aria-label="Page contact sheet"
          className="shrink-0 border-t border-darkroom-700 bg-darkroom-850/95 px-3 py-2 backdrop-blur-sm sm:px-4"
        >
          <div className="flex items-center gap-3">
            <div className="hidden sm:flex shrink-0 flex-col gap-0.5 border-r border-darkroom-700 pr-3">
              <span className="text-[11px] font-semibold text-darkroom-100 tabular-nums">
                {pages.length} {pages.length === 1 ? 'Page' : 'Pages'}
              </span>
              {(() => {
                const customCount = pages.filter((_, i) =>
                  hasPageOverrides(pageOverrides, i)
                ).length;
                return customCount > 0 ? (
                  <span className="inline-flex items-center gap-1 text-[10px] font-medium text-amber-300">
                    <span className="h-1.5 w-1.5 rounded-full bg-amber-400" aria-hidden="true" />
                    {customCount} custom
                  </span>
                ) : (
                  <span className="text-[10px] text-darkroom-400">Global defaults</span>
                );
              })()}
            </div>

            <nav aria-label="Page thumbnails" className="min-w-0 flex-1">
              <ul
                role="list"
                className="contact-filmstrip flex w-full flex-nowrap items-center gap-2.5 overflow-x-auto px-1 py-1"
              >
                {pages.map((pg, idx) => {
                  const active = pg.page_number === safePage;
                  const isCustom = hasPageOverrides(pageOverrides, idx);
                  const customTags = isCustom ? getPageOverrideTags(pageOverrides, idx) : [];
                  const isLast = idx >= pages.length - 1;
                  const thumbSrc =
                    filterPreviewOverride &&
                    filterPreviewOverride.jobId === result?.job_id &&
                    filterPreviewOverride.pageNumber === pg.page_number &&
                    filterPreviewOverride.imageB64
                      ? filterPreviewOverride.imageB64
                      : resolveApiUrl(pg.preview_url);

                  return (
                    <li
                      key={pg.page_number}
                      className={`contact-thumb-card group relative shrink-0 snap-start rounded-xl border p-1.5 transition-all duration-150 ${
                        active
                          ? 'border-cobalt-400 bg-darkroom-800 shadow-md ring-1 ring-cobalt-400/50'
                          : 'border-darkroom-700 bg-darkroom-900/90 hover:border-darkroom-600 hover:bg-darkroom-800'
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <button
                          ref={(el) => {
                            thumbRefs.current[idx] = el;
                          }}
                          type="button"
                          onClick={() => setActivePage(pg.page_number)}
                          aria-current={active ? 'page' : undefined}
                          aria-label={`Select Page ${pg.page_number}${
                            isCustom ? ` (Custom: ${customTags.join(', ')})` : ''
                          }`}
                          title={
                            isCustom
                              ? `Page ${pg.page_number} · Custom (${customTags.join(', ')})`
                              : `Page ${pg.page_number}`
                          }
                          className="flex items-center gap-2 rounded-lg text-left focus:outline-none"
                        >
                          <div className="relative h-[60px] w-[42px] shrink-0 overflow-hidden rounded-[2px] border border-white/15 bg-white">
                            <img
                              src={thumbSrc}
                              alt=""
                              width={42}
                              height={60}
                              decoding="async"
                              draggable={false}
                              className="block h-[60px] w-[42px] max-w-none select-none object-cover"
                            />
                            {isCustom && (
                              <span
                                aria-hidden="true"
                                className="absolute bottom-0.5 left-1/2 -translate-x-1/2 rounded-full bg-amber-500 px-1 py-[0.5px] text-[8px] font-bold uppercase tracking-tight text-darkroom-950 shadow-sm"
                              >
                                Custom
                              </span>
                            )}
                          </div>

                          <div className="flex flex-col pr-0.5">
                            <span
                              className={`whitespace-nowrap text-[11px] tabular-nums ${
                                active ? 'font-bold text-white' : 'font-medium text-darkroom-200'
                              }`}
                            >
                              Pg {pg.page_number}
                            </span>
                            <span className="text-[9.5px] text-darkroom-400">
                              {isCustom ? 'Custom' : 'Global'}
                            </span>
                          </div>
                        </button>

                        {/* Quick Actions tucked cleanly inside card (zero scroll clipping) */}
                        <div className="contact-thumb-actions flex flex-col gap-0.5 border-l border-darkroom-700 pl-1.5">
                          <button
                            type="button"
                            disabled={isLast}
                            onClick={() => onDuplicatePageToNext?.(idx)}
                            title={
                              isLast
                                ? 'Last page'
                                : `Duplicate Page ${pg.page_number} settings to Page ${pg.page_number + 1}`
                            }
                            aria-label={`Duplicate Page ${pg.page_number} settings to Page ${pg.page_number + 1}`}
                            className="inline-flex h-5 w-5 items-center justify-center rounded text-darkroom-300 transition-colors hover:bg-darkroom-700 hover:text-white disabled:cursor-not-allowed disabled:opacity-30"
                          >
                            <Copy className="h-2.5 w-2.5" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            onClick={() => onRerollPageVariation?.(idx)}
                            title={`Re-roll Page ${pg.page_number} handwriting variation`}
                            aria-label={`Re-roll Page ${pg.page_number} variation`}
                            className="inline-flex h-5 w-5 items-center justify-center rounded text-darkroom-300 transition-colors hover:bg-darkroom-700 hover:text-white"
                          >
                            <Dices className="h-2.5 w-2.5" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            disabled={!isCustom}
                            onClick={() => onResetPageOverrides?.(idx)}
                            title={
                              isCustom
                                ? `Reset Page ${pg.page_number} to global defaults`
                                : 'Using global defaults'
                            }
                            aria-label={`Reset Page ${pg.page_number} to global defaults`}
                            className="inline-flex h-5 w-5 items-center justify-center rounded text-darkroom-300 transition-colors hover:bg-amber-500/20 hover:text-amber-300 disabled:cursor-not-allowed disabled:opacity-30"
                          >
                            <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </nav>
          </div>
        </section>
      )}
    </main>
  );
}
