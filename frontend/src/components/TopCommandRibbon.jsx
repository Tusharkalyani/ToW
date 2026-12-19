import { useId, useRef } from 'react';
import {
  Camera,
  Download,
  FileArchive,
  FileEdit,
  FileText,
  ImageDown,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  PenTool,
  Printer,
  Sparkles,
} from 'lucide-react';
import { resolveApiUrl } from '../api/client.js';

export const WORKBENCH_STEPS = [
  { id: 'compose', num: '1', label: 'Compose', icon: FileEdit },
  { id: 'hand_ink', num: '2', label: 'Hand & Ink', icon: PenTool },
  { id: 'paper_header', num: '3', label: 'Paper & Header', icon: FileText },
  { id: 'finish_optics', num: '4', label: 'Finish & Optics', icon: Camera },
];

/**
 * Full-width matte darkroom command ribbon uniting workflow steps, calibration,
 * generation, and exports without wrapping or squeezing the stage.
 */
export default function TopCommandRibbon({
  activeStep,
  onSelectStep,
  workbenchCollapsed,
  onToggleWorkbench,
  health,
  onOpenCalibration,
  onGenerate,
  isGenerating,
  result,
  currentPage,
  safePage,
  scanFilterPreset,
  activePageOverrides = null,
}) {
  const stepTabBaseId = useId();
  const stepRefs = useRef([]);
  const presetSlug = scanFilterPreset || 'original';

  const stepHasOverride = {
    compose: false,
    hand_ink: Boolean(activePageOverrides?.style && Object.keys(activePageOverrides.style).length > 0),
    paper_header: Boolean(
      (activePageOverrides?.paper && Object.keys(activePageOverrides.paper).length > 0) ||
        (activePageOverrides?.header && Object.keys(activePageOverrides.header).length > 0)
    ),
    finish_optics: Boolean(
      (activePageOverrides?.filter && Object.keys(activePageOverrides.filter).length > 0) ||
        (activePageOverrides?.desk_photo && Object.keys(activePageOverrides.desk_photo).length > 0) ||
        activePageOverrides?.paper?.realism_mode !== undefined
    ),
  };

  const handleStepKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % WORKBENCH_STEPS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + WORKBENCH_STEPS.length) % WORKBENCH_STEPS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = WORKBENCH_STEPS.length - 1;

    if (nextIdx !== null) {
      e.preventDefault();
      onSelectStep(WORKBENCH_STEPS[nextIdx].id, { expand: true });
      stepRefs.current[nextIdx]?.focus();
    }
  };

  return (
    <header className="surface-darkroom flex h-[52px] shrink-0 items-center justify-between gap-2 border-b border-darkroom-700 bg-darkroom-850 px-3 text-darkroom-100 lg:px-4">
      {/* Left: Drawer Toggle, Studio Brand & Compute Status */}
      <div className="flex min-w-0 items-center gap-2.5">
        <button
          type="button"
          onClick={onToggleWorkbench}
          aria-label={workbenchCollapsed ? 'Expand workbench panel' : 'Collapse workbench panel'}
          aria-expanded={!workbenchCollapsed}
          title={workbenchCollapsed ? 'Show Workbench' : 'Hide Workbench for full Light Table'}
          className="hidden lg:inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-darkroom-700 bg-darkroom-800 text-darkroom-300 transition-colors hover:border-darkroom-600 hover:bg-darkroom-700 hover:text-darkroom-100 active:scale-[0.96]"
        >
          {workbenchCollapsed ? (
            <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
          ) : (
            <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
          )}
        </button>

        <div className="flex min-w-0 items-center gap-2">
          <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-cobalt-500/35 bg-cobalt-600/20 text-cobalt-300 shadow-sm">
            <PenTool className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h1 className="truncate font-serif text-[15px] font-semibold tracking-tight text-darkroom-100">
              Handwrite A4
            </h1>
          </div>
        </div>

        {health && (
          <span
            title={`Compute backend: ${health.compute?.label || 'Ready'}`}
            className="hidden 2xl:inline-flex items-center gap-1.5 rounded-full border border-darkroom-700 bg-darkroom-900/90 px-2.5 py-0.5 text-[10.5px] font-medium text-darkroom-300"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" aria-hidden="true" />
            {health.compute?.label || 'Ready'}
          </span>
        )}
      </div>

      {/* Center: 4-Step Workflow Switcher (Desktop lg+) */}
      <nav
        aria-label="Studio workflow steps"
        className="hidden lg:flex items-center"
      >
        <div
          role="tablist"
          aria-label="Atelier workflow"
          className="inline-flex items-center gap-1 rounded-xl border border-darkroom-700 bg-darkroom-900/90 p-1"
        >
          {WORKBENCH_STEPS.map((step, idx) => {
            const Icon = step.icon;
            const selected = activeStep === step.id && !workbenchCollapsed;
            const hasDot = stepHasOverride[step.id];
            return (
              <button
                key={step.id}
                ref={(el) => {
                  stepRefs.current[idx] = el;
                }}
                id={`${stepTabBaseId}-tab-${step.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                tabIndex={activeStep === step.id ? 0 : -1}
                onClick={() => onSelectStep(step.id, { expand: true })}
                onKeyDown={(e) => handleStepKeyDown(e, idx)}
                className={`ribbon-step-tab inline-flex min-h-[32px] items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors duration-150 ${
                  selected
                    ? 'bg-darkroom-800 text-darkroom-100 shadow-sm'
                    : 'text-darkroom-400 hover:bg-darkroom-800/60 hover:text-darkroom-100'
                }`}
              >
                <Icon
                  className={`h-3.5 w-3.5 shrink-0 ${selected ? 'text-cobalt-400' : 'text-darkroom-400'}`}
                  aria-hidden="true"
                />
                <span className="hidden xl:inline font-mono text-[10.5px] opacity-65">{step.num}.</span>
                <span>{step.label}</span>
                {hasDot && (
                  <span
                    title="Active page has custom overrides in this step"
                    className="h-1.5 w-1.5 rounded-full bg-amber-400"
                    aria-label="Customized on current page"
                  />
                )}
              </button>
            );
          })}
        </div>
      </nav>

      {/* Right: Calibration, Generate & Exports */}
      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
        <button
          type="button"
          onClick={onOpenCalibration}
          title="Download 2-page calibration sheet or upload filled scans"
          className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-darkroom-700 bg-darkroom-800 px-2.5 py-1 text-xs font-medium text-darkroom-200 transition-colors hover:border-darkroom-600 hover:bg-darkroom-700 hover:text-white active:scale-[0.98]"
        >
          <Printer className="h-3.5 w-3.5 text-cobalt-400" aria-hidden="true" />
          <span className="hidden xl:inline">Calibrate</span>
        </button>

        <button
          type="button"
          disabled={isGenerating}
          onClick={onGenerate}
          title="Generate handwritten A4 notes (Cmd/Ctrl + Enter)"
          className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-cobalt-600 px-3 py-1 text-xs font-semibold text-white shadow-sm transition-all duration-150 hover:bg-cobalt-500 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
        >
          {isGenerating ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          ) : (
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>{isGenerating ? 'Rendering…' : 'Generate'}</span>
        </button>

        <div
          role="group"
          aria-label="Export generated notes"
          className="flex items-center overflow-hidden rounded-lg border border-darkroom-700 bg-darkroom-900"
        >
          {result?.pdf_download_url ? (
            <a
              href={resolveApiUrl(result.pdf_download_url)}
              download="handwritten_notes_a4.pdf"
              title="Download multi-page A4 PDF"
              className="inline-flex min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs font-semibold text-darkroom-100 transition-colors hover:bg-darkroom-800"
            >
              <Download className="h-3.5 w-3.5 text-cobalt-400" aria-hidden="true" />
              <span>PDF</span>
            </a>
          ) : (
            <span
              aria-disabled="true"
              className="inline-flex min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs font-medium text-darkroom-400/50"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>PDF</span>
            </span>
          )}

          <span className="h-4 w-px bg-darkroom-700" aria-hidden="true" />

          {result?.zip_download_url ? (
            <a
              href={resolveApiUrl(result.zip_download_url)}
              download={`handwritten_notes_300dpi_${presetSlug}.zip`}
              title="Download 300 DPI PNG archive (ZIP)"
              className="inline-flex min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs font-medium text-darkroom-200 transition-colors hover:bg-darkroom-800 hover:text-white"
            >
              <FileArchive className="h-3.5 w-3.5 text-darkroom-300" aria-hidden="true" />
              <span className="hidden sm:inline">ZIP</span>
            </a>
          ) : (
            <span
              aria-disabled="true"
              className="inline-flex min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs font-medium text-darkroom-400/50"
            >
              <FileArchive className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">ZIP</span>
            </span>
          )}

          <span className="hidden sm:inline-block h-4 w-px bg-darkroom-700" aria-hidden="true" />

          {currentPage ? (
            <a
              href={resolveApiUrl(currentPage.download_png_url)}
              download={`handwritten_page_${safePage}_${presetSlug}.png`}
              title={`Download Page ${safePage} as single PNG`}
              aria-label={`Download Page ${safePage} PNG`}
              className="hidden sm:inline-flex min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs font-medium text-darkroom-200 transition-colors hover:bg-darkroom-800 hover:text-white"
            >
              <ImageDown className="h-3.5 w-3.5 text-darkroom-300" aria-hidden="true" />
              <span className="hidden xl:inline">PNG</span>
            </a>
          ) : (
            <span
              aria-disabled="true"
              className="hidden sm:inline-flex min-h-[32px] items-center gap-1 px-2.5 py-1 text-xs font-medium text-darkroom-400/50"
            >
              <ImageDown className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden xl:inline">PNG</span>
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
