import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Columns2,
  Copy,
  Dices,
  Download,
  Eye,
  FileArchive,
  FileText,
  ImageDown,
  Loader2,
  RotateCcw,
  Sparkles,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { resolveApiUrl } from '../api/client.js';
import { getPageOverrideTags, hasPageOverrides } from '../utils/pageConfig.js';

/**
 * Center Pane: Live A4 Preview Stage with clean top action bar, neutral backdrop,
 * page navigation, zoom controls, Compare toggle, Generate Notes, PDF/PNG exports,
 * and docked Horizontal Page Thumbnail Strip.
 */
export default function A4Preview({
  result,
  markdown,
  activePage: controlledActivePage,
  pageOverrides = {},
  isGenerating,
  isFiltering,
  isDeskRendering,
  scanFilterPreset,
  isFilterActive = false,
  activeFilterLabel = 'Filtered',
  filterPreviewOverride = null,
  onGenerate,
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
  const presetSlug = scanFilterPreset || 'original';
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

  const zoomWidthClass =
    zoom === 'fit'
      ? 'w-full max-w-[540px]'
      : zoom === '100'
      ? 'w-[794px]'
      : 'w-[1060px]';

  return (
    <main
      aria-label="Live A4 preview stage"
      className="flex flex-1 min-w-0 min-h-0 flex-col bg-[#eae6dc]"
    >
      {/* Clean Top Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-300 bg-white px-4 py-2">
        {/* Left Action Group: Page Navigation, Zoom & Compare */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Page X of N Navigation */}
          <div className="inline-flex items-center rounded-lg border border-paper-300 bg-paper-50 p-0.5">
            <button
              type="button"
              disabled={!pages.length || safePage <= 1}
              onClick={() => setActivePage((p) => Math.max(1, p - 1))}
              aria-label="Previous page"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-700 transition-colors hover:bg-white disabled:opacity-35"
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className="px-2 text-xs font-medium text-zinc-700 tabular-nums">
              {pages.length > 0 ? `Page ${safePage} of ${pages.length}` : 'No pages'}
            </span>
            <button
              type="button"
              disabled={!pages.length || safePage >= pages.length}
              onClick={() => setActivePage((p) => Math.min(pages.length, p + 1))}
              aria-label="Next page"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-700 transition-colors hover:bg-white disabled:opacity-35"
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {/* Zoom Controls */}
          <div
            role="group"
            aria-label="Preview zoom"
            className="inline-flex items-center rounded-lg border border-paper-300 bg-paper-50 p-0.5"
          >
            <button
              type="button"
              aria-pressed={zoom === 'fit'}
              onClick={() => setZoom('fit')}
              className={`min-h-[28px] rounded-md px-2.5 py-1 text-[11px] font-medium transition-all duration-150 ${
                zoom === 'fit'
                  ? 'bg-white text-zinc-900 shadow-sm'
                  : 'text-zinc-600 hover:text-zinc-900'
              }`}
            >
              Fit
            </button>
            <button
              type="button"
              aria-pressed={zoom === '100'}
              onClick={() => setZoom('100')}
              className={`inline-flex min-h-[28px] items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-all duration-150 ${
                zoom === '100'
                  ? 'bg-white text-zinc-900 shadow-sm'
                  : 'text-zinc-600 hover:text-zinc-900'
              }`}
            >
              <ZoomOut className="h-3 w-3" aria-hidden="true" />
              100%
            </button>
            <button
              type="button"
              aria-pressed={zoom === '135'}
              onClick={() => setZoom('135')}
              className={`inline-flex min-h-[28px] items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-all duration-150 ${
                zoom === '135'
                  ? 'bg-white text-zinc-900 shadow-sm'
                  : 'text-zinc-600 hover:text-zinc-900'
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
            className={`inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-all duration-150 active:scale-[0.98] ${
              compareMode
                ? 'border-ink-600 bg-ink-50 text-ink-800'
                : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-100'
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
            className={`inline-flex min-h-[30px] select-none touch-none items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-all duration-150 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-45 ${
              showBefore
                ? 'border-amber-600 bg-amber-50 text-amber-900 shadow-sm'
                : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-100'
            }`}
          >
            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">
              {showBefore ? 'Before (Raw)' : 'Before / After'}
            </span>
          </button>

          {/* Compact Render Status */}
          {result && (
            <div className="hidden xl:flex items-center gap-1.5">
              <span className="hidden 2xl:inline rounded-full bg-paper-100 px-2.5 py-0.5 font-mono text-[10.5px] text-zinc-600">
                {result.render_time_ms} ms · {result.engine_used}
              </span>
              {result.script_detected && result.script_detected !== 'latin' && (
                <span className="rounded-full border border-ink-200 bg-ink-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-ink-800">
                  {result.script_detected === 'hebrew' ? 'Hebrew RTL' : 'Mixed RTL/LTR'}
                </span>
              )}
            </div>
          )}
        </div>

        {/* Right Action Group: Generate & Exports */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isGenerating}
            onClick={onGenerate}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-zinc-900 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-150 hover:bg-zinc-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
          >
            {isGenerating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{isGenerating ? 'Generating…' : 'Generate Notes'}</span>
          </button>

          {result?.pdf_download_url ? (
            <a
              href={resolveApiUrl(result.pdf_download_url)}
              download="handwritten_notes_a4.pdf"
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-ink-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-150 hover:bg-ink-700 active:scale-[0.98]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Download PDF</span>
            </a>
          ) : (
            <span
              aria-disabled="true"
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-paper-300 bg-paper-50 px-3 py-1.5 text-xs font-medium text-zinc-400"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Download PDF</span>
            </span>
          )}

          {result?.zip_download_url ? (
            <a
              href={resolveApiUrl(result.zip_download_url)}
              download={`handwritten_notes_300dpi_${presetSlug}.zip`}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-paper-300 bg-white px-3 py-1.5 text-xs font-medium text-zinc-800 transition-all duration-150 hover:bg-paper-100 active:scale-[0.98]"
            >
              <FileArchive className="h-3.5 w-3.5 text-ink-600" aria-hidden="true" />
              <span>Download PNGs</span>
            </a>
          ) : (
            <span
              aria-disabled="true"
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-paper-300 bg-paper-50 px-3 py-1.5 text-xs font-medium text-zinc-400"
            >
              <FileArchive className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Download PNGs</span>
            </span>
          )}

          {current && (
            <a
              href={resolveApiUrl(current.download_png_url)}
              download={`handwritten_page_${safePage}_${presetSlug}.png`}
              title={`Download Page ${safePage} as single PNG`}
              aria-label={`Download Page ${safePage} PNG`}
              className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-paper-300 bg-white px-2.5 py-1.5 text-xs font-medium text-zinc-700 transition-all duration-150 hover:bg-paper-100 active:scale-[0.98]"
            >
              <ImageDown className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden xl:inline">Page PNG</span>
            </a>
          )}
        </div>
      </div>

      {/* Stage Viewport */}
      <div className="scroll-pane relative flex-1 p-5 sm:p-8">
        {/* Non-jumping floating render status overlay */}
        <div
          aria-live="off"
          className={`pointer-events-none sticky top-2 z-20 flex h-0 justify-center transition-opacity duration-200 ${
            isUpdating ? 'opacity-100' : 'opacity-0'
          }`}
        >
          <div className="inline-flex h-8 items-center gap-2 rounded-full border border-paper-300 bg-white/95 px-3.5 text-xs font-medium text-ink-800 shadow-md backdrop-blur-sm">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-ink-600" aria-hidden="true" />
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
            className="mx-auto mb-4 flex max-w-2xl items-start justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-800 shadow-sm"
          >
            <div className="flex items-start gap-2">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
            {onDismissError && (
              <button
                type="button"
                onClick={onDismissError}
                className="shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium text-red-700 hover:bg-red-100"
              >
                Dismiss
              </button>
            )}
          </div>
        )}

        {!current ? (
          <div className="mx-auto flex max-w-[540px] flex-col items-center justify-center rounded-2xl border border-dashed border-paper-300 bg-white/85 p-10 text-center shadow-sm">
            <span className="inline-flex h-12 w-12 items-center justify-center rounded-xl bg-ink-50 text-ink-600">
              <FileText className="h-6 w-6" aria-hidden="true" />
            </span>
            <h2 className="mt-4 text-base font-semibold text-zinc-900">
              Ready to Compose A4 Handwritten Notes
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-600">
              Add or import notes in the left panel, choose a handwriting profile, and click{' '}
              <strong>Generate Notes</strong>.
            </p>
          </div>
        ) : (
          <div
            className={`mx-auto flex ${
              compareMode ? 'max-w-[1200px] flex-col gap-6 xl:flex-row' : 'justify-center'
            }`}
          >
            {compareMode && (
              <div className="w-full shrink-0 rounded-xl border border-paper-300 bg-white p-4 shadow-sm xl:w-[360px]">
                <h2 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
                  Source Markdown
                </h2>
                <pre className="mt-2 max-h-[72dvh] overflow-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-zinc-800">
                  {markdown}
                </pre>
              </div>
            )}

            <div className="flex flex-1 flex-col items-center overflow-x-auto pb-4">
              <div
                className={`a4-sheet-frame relative ${zoomWidthClass} aspect-[210/297] overflow-hidden rounded border border-black/10 bg-white shadow-[0_14px_40px_rgba(16,24,40,0.16)] transition-[width,opacity] duration-200 ease-out motion-reduce:transition-none ${
                  isUpdating ? 'opacity-80' : 'opacity-100'
                }`}
              >
                <img
                  src={filteredSrc}
                  alt={`Handwritten A4 note page ${safePage} of ${pages.length}${isFilterActive ? ` (${activeFilterLabel})` : ''}`}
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
                  <span className="pointer-events-none absolute left-3 top-3 z-10 rounded-full border border-amber-300 bg-amber-50/95 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900 shadow-sm">
                    BEFORE · Original
                  </span>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Docked Horizontal Page Thumbnail Filmstrip */}
      {pages.length > 0 && (
        <section
          aria-label="Page filmstrip manager"
          className="shrink-0 border-t border-paper-300 bg-[#f6f3eb]/95 px-3 py-2 backdrop-blur-sm sm:px-4"
        >
          <div className="flex items-center gap-3">
            <div className="hidden sm:flex shrink-0 flex-col gap-0.5 border-r border-paper-300/80 pr-3">
              <span className="text-[11px] font-semibold text-zinc-800 tabular-nums">
                {pages.length} {pages.length === 1 ? 'Page' : 'Pages'}
              </span>
              {(() => {
                const customCount = pages.filter((_, i) =>
                  hasPageOverrides(pageOverrides, i)
                ).length;
                return customCount > 0 ? (
                  <span className="inline-flex items-center gap-1 text-[10px] font-medium text-ink-700">
                    <span className="h-1.5 w-1.5 rounded-full bg-ink-600" aria-hidden="true" />
                    {customCount} custom
                  </span>
                ) : (
                  <span className="text-[10px] text-zinc-500">Global defaults</span>
                );
              })()}
            </div>

            <nav aria-label="Page thumbnails" className="min-w-0 flex-1">
              <ul
                role="list"
                className="page-filmstrip flex w-full flex-nowrap items-end gap-2 overflow-x-auto px-1 pb-1.5 pt-2.5"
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
                      className="page-thumb-card group relative w-[60px] shrink-0 snap-start hover:z-30 focus-within:z-30"
                    >
                      {/* Quick Hover / Focus-Within Actions (sibling controls, never nested in thumbnail button) */}
                      <div className="page-thumb-actions absolute -top-2 left-1/2 z-20 flex -translate-x-1/2 items-center gap-0.5 rounded-full border border-paper-300 bg-white/95 p-0.5 shadow-md backdrop-blur-sm">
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
                          className="inline-flex h-6 w-6 items-center justify-center rounded-full text-zinc-600 transition-colors hover:bg-ink-50 hover:text-ink-700 disabled:cursor-not-allowed disabled:opacity-35"
                        >
                          <Copy className="h-3 w-3" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onRerollPageVariation?.(idx)}
                          title={`Re-roll Page ${pg.page_number} handwriting variation`}
                          aria-label={`Re-roll Page ${pg.page_number} variation`}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-full text-zinc-600 transition-colors hover:bg-ink-50 hover:text-ink-700"
                        >
                          <Dices className="h-3 w-3" aria-hidden="true" />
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
                          className="inline-flex h-6 w-6 items-center justify-center rounded-full text-zinc-600 transition-colors hover:bg-amber-50 hover:text-amber-800 disabled:cursor-not-allowed disabled:opacity-35"
                        >
                          <RotateCcw className="h-3 w-3" aria-hidden="true" />
                        </button>
                      </div>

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
                        className={`relative flex w-full flex-col items-center rounded-lg border p-1 transition-all duration-150 active:scale-[0.97] ${
                          active
                            ? 'border-ink-600 bg-white shadow-md ring-2 ring-ink-600/35'
                            : 'border-paper-300 bg-white/85 hover:border-zinc-400 hover:bg-white'
                        }`}
                      >
                        <div className="relative h-[68px] w-[48px] shrink-0 overflow-hidden rounded-[3px] border border-black/10 bg-white">
                          <img
                            src={thumbSrc}
                            alt=""
                            width={48}
                            height={68}
                            decoding="async"
                            draggable={false}
                            className="block h-[68px] w-[48px] max-w-none select-none object-cover"
                          />
                          {isCustom && (
                            <span
                              aria-hidden="true"
                              className="absolute bottom-1 left-1/2 inline-flex -translate-x-1/2 items-center gap-1 rounded-full bg-ink-700/90 px-1.5 py-[1px] text-[8.5px] font-semibold tracking-wide text-white shadow-sm"
                            >
                              <span className="h-1 w-1 rounded-full bg-amber-300" />
                              Custom
                            </span>
                          )}
                        </div>
                        <span
                          className={`mt-1 whitespace-nowrap text-[10.5px] tabular-nums ${
                            active ? 'font-bold text-ink-800' : 'font-medium text-zinc-700'
                          }`}
                        >
                          Page {pg.page_number}
                        </span>
                      </button>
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
