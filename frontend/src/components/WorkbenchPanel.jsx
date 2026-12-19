import { CheckCheck, Layers, RotateCcw } from 'lucide-react';
import { getPageOverrideTags, hasPageOverrides } from '../utils/pageConfig.js';
import { WORKBENCH_STEPS } from './TopCommandRibbon.jsx';
import ComposeStep from './workbench/ComposeStep.jsx';
import FinishOpticsStep from './workbench/FinishOpticsStep.jsx';
import HandInkStep from './workbench/HandInkStep.jsx';
import PaperHeaderStep from './workbench/PaperHeaderStep.jsx';

const STEP_META = {
  compose: {
    title: 'Compose & Import',
    subtitle: 'Write Markdown, insert tables or LaTeX math, or import PDF/Image OCR.',
  },
  hand_ink: {
    title: 'Handwriting & Ink',
    subtitle: 'Clone your handwriting, export .TTF fonts, and dial ink, nib & jitter.',
  },
  paper_header: {
    title: 'Paper & Header',
    subtitle: 'Pick A4 paper stock, adjust margins, and style assignment headers.',
  },
  finish_optics: {
    title: 'Finish & Optics',
    subtitle: 'Apply 12 non-destructive scan filters or realistic 3D desk lighting.',
  },
};

/**
 * Left Atelier Workbench (`surface-atelier`): warm archival stationery drafting host
 * with mobile step strip, contextual per-page Scope Bar, and 4 unified studio steps.
 */
export default function WorkbenchPanel({
  activeStep,
  onSelectStep,
  collapsed,
  mobileVisible,
  editScope = 'all',
  onEditScopeChange,
  activePage = 1,
  pageCount = 1,
  pageOverrides = {},
  onResetActivePage,
  onApplyActivePageToAll,
  onResetAllOverrides,
  // Compose props
  markdown,
  onMarkdownChange,
  onParseFile,
  isParsing,
  parseMeta,
  ocrProvider,
  onOcrProviderChange,
  ocrBackends,
  onLoadSampleNote,
  onLoadHebrewSample,
  onLoadStemSample,
  onGenerate,
  globalSettings,
  activeStyleSettings,
  // Hand & Ink props
  styleProfile,
  presetStyle,
  presetOptions,
  onSelectPreset,
  onAnalyzeFile,
  isAnalyzing,
  onOpenCalibration,
  settings,
  onSettingsChange,
  presets,
  health,
  sampledInkHex,
  sampledSlantDeg,
  // Paper & Header props
  paperTemplates,
  onRealismModeSelect,
  onOpenDeskPhotoStep,
  headerConfig,
  onHeaderConfigChange,
  autoSaveHeaderProfile,
  onToggleAutoSaveHeaderProfile,
  onClearSavedHeaderProfile,
  hasSavedHeaderProfile,
  // Finish & Optics props
  scanFilter,
  onScanFilterChange,
  onApplyFilter,
  onResetFilters,
  isFiltering,
  filterMeta,
  filterThumbnails,
  isLoadingThumbnails,
  onRefreshThumbnails,
  hasJob,
  deskPhoto,
  onDeskPhotoChange,
  onShufflePageShot,
  onShuffleAllShots,
  isDeskRendering,
  deskRenderTimeMs,
  finishSubTab,
  onFinishSubTabChange,
}) {
  const meta = STEP_META[activeStep] || STEP_META.compose;
  const activePageIdx = Math.max(0, activePage - 1);
  const activePageHasOverrides = hasPageOverrides(pageOverrides, activePageIdx);
  const activePageTags = activePageHasOverrides
    ? getPageOverrideTags(pageOverrides, activePageIdx)
    : [];
  const customizedPageCount = Object.keys(pageOverrides || {}).filter((k) =>
    hasPageOverrides(pageOverrides, Number(k))
  ).length;

  const showScopeSwitcher = activeStep !== 'compose';

  return (
    <aside
      aria-label="Atelier drafting workbench"
      inert={collapsed && !mobileVisible ? true : undefined}
      aria-hidden={(collapsed && !mobileVisible) || undefined}
      className={`surface-atelier studio-drawer ${
        mobileVisible ? 'flex flex-1 min-h-0' : 'hidden'
      } lg:flex lg:flex-none lg:min-h-0 flex-col bg-paper-100 ${
        collapsed
          ? 'lg:w-0 lg:overflow-hidden lg:border-r-0 lg:opacity-0'
          : 'lg:w-[416px] xl:w-[456px] lg:border-r lg:border-paper-300 lg:opacity-100'
      }`}
    >
      <div className="flex h-full min-h-0 w-full flex-col lg:w-[416px] xl:w-[456px]">
        {/* Mobile / Narrow (< lg) 4-Step Quick Switcher */}
        <div
          role="tablist"
          aria-label="Workbench steps"
          className="grid shrink-0 grid-cols-4 border-b border-paper-300 bg-paper-50 lg:hidden"
        >
          {WORKBENCH_STEPS.map((step) => {
            const Icon = step.icon;
            const selected = activeStep === step.id;
            return (
              <button
                key={step.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => onSelectStep(step.id)}
                className={`studio-tab-horizontal flex min-h-[42px] flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[10px] font-medium transition-colors ${
                  selected ? 'bg-white text-ink-800' : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="truncate">{step.label}</span>
              </button>
            );
          })}
        </div>

        {/* Step Title Header */}
        <div className="shrink-0 border-b border-paper-200 bg-paper-50/90 px-4 py-2.5">
          <div className="flex items-baseline justify-between gap-2">
            <h2 className="font-serif text-[16px] font-semibold tracking-tight text-zinc-900">
              {meta.title}
            </h2>
            <span className="font-mono text-[10px] font-medium uppercase tracking-wider text-zinc-500">
              Step {WORKBENCH_STEPS.find((s) => s.id === activeStep)?.num || '1'} / 4
            </span>
          </div>
          <p className="mt-0.5 text-[11px] leading-snug text-zinc-600">{meta.subtitle}</p>
        </div>

        {/* Contextual Scope Switcher (Steps 2–4) */}
        {showScopeSwitcher && (
          <div className="shrink-0 space-y-2 border-b border-paper-200 bg-paper-50/75 px-4 py-2.5">
            <div
              role="group"
              aria-label="Customization scope"
              className="grid grid-cols-[1fr_1.2fr] gap-1 rounded-xl border border-paper-300 bg-paper-200/75 p-0.5"
            >
              <button
                type="button"
                aria-pressed={editScope === 'all'}
                onClick={() => onEditScopeChange?.('all')}
                className={`min-h-[28px] truncate rounded-lg px-2 py-1 text-[11px] transition-all duration-150 ${
                  editScope === 'all'
                    ? 'bg-white font-semibold text-ink-800 shadow-sm'
                    : 'font-medium text-zinc-600 hover:text-zinc-900'
                }`}
              >
                All Pages
              </button>
              <button
                type="button"
                aria-pressed={editScope === 'page'}
                onClick={() => onEditScopeChange?.('page')}
                className={`min-h-[28px] truncate rounded-lg px-2 py-1 text-[11px] transition-all duration-150 ${
                  editScope === 'page'
                    ? 'bg-white font-semibold text-vermilion-700 shadow-sm ring-1 ring-vermilion-200'
                    : 'font-medium text-zinc-600 hover:text-zinc-900'
                }`}
              >
                This Page Only (Pg {activePage})
              </button>
            </div>

            {editScope === 'page' && (
              <div className="space-y-1.5 rounded-xl border border-vermilion-200 bg-vermilion-50 px-3 py-2 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-vermilion-700">
                    Editing Page {activePage} only
                    {activePageTags.length > 0 && (
                      <span className="ml-1 font-normal text-vermilion-600">
                        ({activePageTags.join(', ')})
                      </span>
                    )}
                  </span>
                  {activePageHasOverrides ? (
                    <button
                      type="button"
                      onClick={() => onResetActivePage?.()}
                      className="inline-flex shrink-0 items-center gap-1 font-semibold text-ink-700 underline decoration-ink-200 underline-offset-2 hover:text-ink-900"
                    >
                      <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
                      Reset to Global
                    </button>
                  ) : (
                    <span className="shrink-0 text-[10px] text-vermilion-600/90">
                      Global defaults
                    </span>
                  )}
                </div>

                {pageCount > 1 && (
                  <button
                    type="button"
                    onClick={() => onApplyActivePageToAll?.()}
                    className="inline-flex min-h-[28px] w-full items-center justify-center gap-1.5 rounded-lg border border-vermilion-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-zinc-800 shadow-2xs transition-colors hover:bg-vermilion-50 active:scale-[0.99]"
                  >
                    <CheckCheck className="h-3.5 w-3.5 text-ink-600" aria-hidden="true" />
                    Apply Page {activePage} settings to all pages
                  </button>
                )}
              </div>
            )}

            {editScope === 'all' && customizedPageCount > 0 && (
              <div className="flex items-center justify-between gap-2 rounded-xl border border-ink-200 bg-ink-50 px-3 py-1.5 text-[11px] text-ink-900">
                <span className="inline-flex min-w-0 items-center gap-1.5 truncate">
                  <Layers className="h-3.5 w-3.5 shrink-0 text-ink-600" aria-hidden="true" />
                  <span className="truncate">
                    {activePageHasOverrides
                      ? `Page ${activePage} has custom overrides`
                      : `${customizedPageCount} ${
                          customizedPageCount === 1 ? 'page has' : 'pages have'
                        } custom overrides`}
                  </span>
                </span>
                <div className="flex shrink-0 items-center gap-2">
                  {activePageHasOverrides && (
                    <button
                      type="button"
                      onClick={() => onEditScopeChange?.('page')}
                      className="font-semibold text-ink-700 underline underline-offset-2 hover:text-ink-900"
                    >
                      Edit Pg {activePage}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onResetAllOverrides?.()}
                    className="font-medium text-zinc-700 underline underline-offset-2 hover:text-zinc-950"
                  >
                    Reset all
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Active Step Scrollable Content (all 4 steps stay mounted to preserve local state) */}
        <div
          className={
            activeStep === 'compose'
              ? 'scroll-pane flex flex-1 min-h-0 flex-col lg:overflow-hidden'
              : 'scroll-pane flex-1 min-h-0'
          }
        >
          <div
            hidden={activeStep !== 'compose'}
            className={activeStep === 'compose' ? 'studio-tabpanel flex flex-1 min-h-0 flex-col' : 'hidden'}
          >
            <ComposeStep
              markdown={markdown}
              onMarkdownChange={onMarkdownChange}
              onParseFile={onParseFile}
              isParsing={isParsing}
              parseMeta={parseMeta}
              ocrProvider={ocrProvider}
              onOcrProviderChange={onOcrProviderChange}
              ocrBackends={ocrBackends}
              onLoadSampleNote={onLoadSampleNote}
              onLoadHebrewSample={onLoadHebrewSample}
              onLoadStemSample={onLoadStemSample}
              onGenerate={onGenerate}
              globalSettings={globalSettings}
              activeStyleSettings={activeStyleSettings}
              styleProfile={styleProfile}
              presetStyle={presetStyle}
            />
          </div>

          <div hidden={activeStep !== 'hand_ink'} className="studio-tabpanel">
            <HandInkStep
              styleProfile={styleProfile}
              presetStyle={presetStyle}
              presetOptions={presetOptions}
              onSelectPreset={onSelectPreset}
              onAnalyzeFile={onAnalyzeFile}
              isAnalyzing={isAnalyzing}
              onOpenCalibration={onOpenCalibration}
              styleSettings={settings?.style || settings}
              onStyleChange={(nextStyle, opts) => onSettingsChange?.(nextStyle, opts, 'style')}
              presets={presets}
              health={health}
              sampledInkHex={sampledInkHex}
              sampledSlantDeg={sampledSlantDeg}
            />
          </div>

          <div hidden={activeStep !== 'paper_header'} className="studio-tabpanel">
            <PaperHeaderStep
              paperSettings={settings?.paper || settings}
              onPaperChange={(nextPaper, opts) => onSettingsChange?.(nextPaper, opts, 'paper')}
              onRealismModeSelect={onRealismModeSelect}
              onOpenDeskPhotoStep={onOpenDeskPhotoStep}
              presets={presets}
              paperTemplates={paperTemplates}
              headerConfig={headerConfig}
              onHeaderConfigChange={onHeaderConfigChange}
              autoSaveHeaderProfile={autoSaveHeaderProfile}
              onToggleAutoSaveHeaderProfile={onToggleAutoSaveHeaderProfile}
              onClearSavedHeaderProfile={onClearSavedHeaderProfile}
              hasSavedHeaderProfile={hasSavedHeaderProfile}
              isPerPageMode={editScope === 'page'}
              activePage={activePage}
            />
          </div>

          <div hidden={activeStep !== 'finish_optics'} className="studio-tabpanel">
            <FinishOpticsStep
              realismMode={settings?.paper?.realism_mode ?? settings?.realism_mode ?? 'scanned'}
              onRealismModeSelect={onRealismModeSelect}
              presets={presets}
              scanFilter={scanFilter}
              onScanFilterChange={onScanFilterChange}
              onApplyFilter={onApplyFilter}
              onResetFilters={onResetFilters}
              isFiltering={isFiltering}
              filterMeta={filterMeta}
              filterThumbnails={filterThumbnails}
              isLoadingThumbnails={isLoadingThumbnails}
              onRefreshThumbnails={onRefreshThumbnails}
              hasJob={hasJob}
              deskPhoto={deskPhoto}
              onDeskPhotoChange={onDeskPhotoChange}
              onShufflePageShot={onShufflePageShot}
              onShuffleAllShots={onShuffleAllShots}
              isDeskRendering={isDeskRendering}
              deskRenderTimeMs={deskRenderTimeMs}
              isPerPageMode={editScope === 'page'}
              activePage={activePage}
              activeSubTab={finishSubTab}
              onSubTabChange={onFinishSubTabChange}
            />
          </div>
        </div>
      </div>
    </aside>
  );
}
