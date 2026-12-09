import { useId, useRef } from 'react';
import {
  Camera,
  CheckCheck,
  FileText,
  Layers,
  PanelRightClose,
  PanelTop,
  PenTool,
  RotateCcw,
  SlidersHorizontal,
} from 'lucide-react';
import DeskPhotoPanel from './DeskPhotoPanel.jsx';
import FiltersInspector from './inspector/FiltersInspector.jsx';
import HeaderInspector from './inspector/HeaderInspector.jsx';
import PaperInspector from './inspector/PaperInspector.jsx';
import StyleInspector from './inspector/StyleInspector.jsx';
import { getPageOverrideTags, hasPageOverrides } from '../utils/pageConfig.js';

export const INSPECTOR_TABS = [
  { id: 'paper', label: 'Paper', title: 'Paper & Margins', icon: FileText },
  { id: 'header', label: 'Header', title: 'Assignment Header', icon: PanelTop },
  { id: 'style', label: 'Style', title: 'Ink & Style', icon: PenTool },
  { id: 'filters', label: 'Filters', title: 'Scan Filters', icon: SlidersHorizontal },
  { id: 'desk_photo', label: 'Desk', title: 'Desk Photo Studio', icon: Camera },
];

/**
 * Right Pane: Collapsible contextual feature inspector drawer + far-right vertical icon rail.
 */
export default function InspectorSidebar({
  activeTab,
  onSelectTab,
  collapsed,
  onToggleCollapse,
  mobileVisible,
  editScope = 'all',
  onEditScopeChange,
  activePage = 1,
  pageCount = 1,
  pageOverrides = {},
  onResetActivePage,
  onApplyActivePageToAll,
  onResetAllOverrides,
  settings,
  onSettingsChange,
  onRealismModeSelect,
  presets,
  paperTemplates,
  health,
  sampledInkHex,
  sampledSlantDeg,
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
  headerConfig,
  onHeaderConfigChange,
  autoSaveHeaderProfile,
  onToggleAutoSaveHeaderProfile,
  onClearSavedHeaderProfile,
  hasSavedHeaderProfile,
}) {
  const railBaseId = useId();
  const railRefs = useRef([]);
  const activeMeta = INSPECTOR_TABS.find((t) => t.id === activeTab) || INSPECTOR_TABS[0];
  const ActiveIcon = activeMeta.icon;
  const activePageIdx = Math.max(0, activePage - 1);
  const activePageHasOverrides = hasPageOverrides(pageOverrides, activePageIdx);
  const activePageTags = activePageHasOverrides
    ? getPageOverrideTags(pageOverrides, activePageIdx)
    : [];
  const customizedPageCount = Object.keys(pageOverrides || {}).filter((k) =>
    hasPageOverrides(pageOverrides, Number(k))
  ).length;

  const handleRailKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
      nextIdx = (idx + 1) % INSPECTOR_TABS.length;
    } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
      nextIdx = (idx - 1 + INSPECTOR_TABS.length) % INSPECTOR_TABS.length;
    } else if (e.key === 'Home') {
      nextIdx = 0;
    } else if (e.key === 'End') {
      nextIdx = INSPECTOR_TABS.length - 1;
    }

    if (nextIdx !== null) {
      e.preventDefault();
      onSelectTab(INSPECTOR_TABS[nextIdx].id, { expand: true });
      railRefs.current[nextIdx]?.focus();
    }
  };

  const handleRailClick = (tabId) => {
    if (collapsed) {
      onSelectTab(tabId, { expand: true });
    } else if (activeTab === tabId) {
      onToggleCollapse();
    } else {
      onSelectTab(tabId, { expand: true });
    }
  };

  return (
    <aside
      aria-label="Contextual feature inspector"
      className={`${
        mobileVisible ? 'flex flex-1 min-h-0 flex-col' : 'hidden'
      } lg:flex lg:flex-row lg:shrink-0 lg:min-h-0`}
    >
      {/* Mobile / Tablet horizontal inspector tab strip */}
      <div
        role="tablist"
        aria-label="Inspector sections"
        className="grid grid-cols-5 border-b border-paper-300 bg-paper-50 lg:hidden"
      >
        {INSPECTOR_TABS.map((tab, idx) => {
          const Icon = tab.icon;
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              tabIndex={selected ? 0 : -1}
              onClick={() => onSelectTab(tab.id, { expand: true })}
              onKeyDown={(e) => handleRailKeyDown(e, idx)}
              className={`studio-tab-horizontal flex min-h-[44px] flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[10px] font-medium transition-colors ${
                selected ? 'bg-white text-ink-700' : 'text-zinc-500 hover:text-zinc-800'
              }`}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Collapsible Inspector Drawer (~320px on xl, 292px on lg) */}
      <div
        inert={collapsed && !mobileVisible ? true : undefined}
        aria-hidden={(collapsed && !mobileVisible) || undefined}
        className={`studio-drawer flex min-h-0 flex-col bg-white ${
          collapsed
            ? 'w-full flex-1 lg:flex-none lg:w-0 lg:overflow-hidden lg:border-l-0 lg:opacity-0'
            : 'w-full flex-1 lg:flex-none lg:w-[292px] xl:w-[320px] lg:border-l lg:border-paper-300 lg:opacity-100'
        }`}
      >
        <div className="flex h-full min-h-0 w-full flex-col lg:w-[292px] xl:w-[320px]">
          <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-paper-200 px-4">
            <div className="flex min-w-0 items-center gap-2">
              <ActiveIcon className="h-4 w-4 shrink-0 text-ink-600" aria-hidden="true" />
              <h2 className="truncate text-xs font-semibold uppercase tracking-wider text-zinc-800">
                {activeMeta.title}
              </h2>
            </div>

            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Collapse inspector sidebar"
              aria-expanded={!collapsed}
              className="hidden lg:inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-500 hover:bg-paper-100 hover:text-zinc-900"
            >
              <PanelRightClose className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {/* Scope Switcher & Helper Banner */}
          <div className="shrink-0 space-y-2 border-b border-paper-200 bg-paper-50/80 px-3 py-2.5">
            <div
              role="group"
              aria-label="Customization scope"
              className="grid grid-cols-[1.3fr_1fr] gap-1 rounded-lg border border-paper-300 bg-paper-100/90 p-0.5"
            >
              <button
                type="button"
                aria-pressed={editScope === 'page'}
                onClick={() => onEditScopeChange?.('page')}
                className={`min-h-[28px] truncate rounded-md px-2 py-1 text-[11px] transition-all duration-150 ${
                  editScope === 'page'
                    ? 'bg-white font-semibold text-ink-800 shadow-sm'
                    : 'font-medium text-zinc-600 hover:text-zinc-900'
                }`}
              >
                This Page Only (Page {activePage})
              </button>
              <button
                type="button"
                aria-pressed={editScope === 'all'}
                onClick={() => onEditScopeChange?.('all')}
                className={`min-h-[28px] truncate rounded-md px-2 py-1 text-[11px] transition-all duration-150 ${
                  editScope === 'all'
                    ? 'bg-white font-semibold text-ink-800 shadow-sm'
                    : 'font-medium text-zinc-600 hover:text-zinc-900'
                }`}
              >
                All Pages
              </button>
            </div>

            {editScope === 'page' && (
              <div className="space-y-1.5 rounded-lg border border-amber-200/90 bg-amber-50/75 px-2.5 py-2 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-amber-950">
                    Editing Page {activePage} only
                    {activePageTags.length > 0 && (
                      <span className="ml-1 font-normal text-amber-800">
                        ({activePageTags.join(', ')})
                      </span>
                    )}
                  </span>
                  {activePageHasOverrides ? (
                    <button
                      type="button"
                      onClick={() => onResetActivePage?.()}
                      className="inline-flex shrink-0 items-center gap-1 font-semibold text-ink-700 underline decoration-ink-300 underline-offset-2 hover:text-ink-900"
                    >
                      <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
                      Reset to Global
                    </button>
                  ) : (
                    <span className="shrink-0 text-[10px] text-amber-800/80">
                      Global defaults
                    </span>
                  )}
                </div>

                {pageCount > 1 && (
                  <button
                    type="button"
                    onClick={() => onApplyActivePageToAll?.()}
                    className="inline-flex min-h-[26px] w-full items-center justify-center gap-1.5 rounded-md border border-amber-300/80 bg-white px-2 py-1 text-[10.5px] font-semibold text-zinc-800 shadow-2xs transition-colors hover:bg-amber-50 active:scale-[0.99]"
                  >
                    <CheckCheck className="h-3 w-3 text-ink-600" aria-hidden="true" />
                    Apply Page {activePage} settings to all pages
                  </button>
                )}
              </div>
            )}

            {editScope === 'all' && customizedPageCount > 0 && (
              <div className="flex items-center justify-between gap-2 rounded-lg border border-ink-200/80 bg-ink-50/65 px-2.5 py-1.5 text-[10.5px] text-ink-900">
                <span className="inline-flex min-w-0 items-center gap-1.5 truncate">
                  <Layers className="h-3 w-3 shrink-0 text-ink-600" aria-hidden="true" />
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
                    className="font-medium text-zinc-600 underline underline-offset-2 hover:text-zinc-900"
                  >
                    Reset all
                  </button>
                </div>
              </div>
            )}
          </div>

          <div className="scroll-pane flex-1 min-h-0">
            {/* Paper Panel */}
            <div
              role="tabpanel"
              aria-labelledby={`${railBaseId}-tab-paper`}
              hidden={activeTab !== 'paper'}
              className="studio-tabpanel"
            >
              <PaperInspector
                settings={settings?.paper || settings}
                onChange={(nextPaper, opts) => onSettingsChange?.(nextPaper, opts, 'paper')}
                onRealismModeSelect={onRealismModeSelect}
                onOpenDeskPhoto={() => onSelectTab('desk_photo', { expand: true })}
                presets={presets}
                paperTemplates={paperTemplates}
              />
            </div>

            {/* Header Panel */}
            <div
              role="tabpanel"
              aria-labelledby={`${railBaseId}-tab-header`}
              hidden={activeTab !== 'header'}
              className="studio-tabpanel"
            >
              <HeaderInspector
                headerConfig={headerConfig}
                onChange={onHeaderConfigChange}
                autoSaveProfile={autoSaveHeaderProfile}
                onToggleAutoSaveProfile={onToggleAutoSaveHeaderProfile}
                onClearSavedProfile={onClearSavedHeaderProfile}
                hasSavedProfile={hasSavedHeaderProfile}
                isPerPageMode={editScope === 'page'}
                activePage={activePage}
              />
            </div>

            {/* Style Panel */}
            <div
              role="tabpanel"
              aria-labelledby={`${railBaseId}-tab-style`}
              hidden={activeTab !== 'style'}
              className="studio-tabpanel"
            >
              <StyleInspector
                settings={settings?.style || settings}
                onChange={(nextStyle, opts) => onSettingsChange?.(nextStyle, opts, 'style')}
                presets={presets}
                health={health}
                sampledInkHex={sampledInkHex}
                sampledSlantDeg={sampledSlantDeg}
              />
            </div>

            {/* Filters Panel */}
            <div
              role="tabpanel"
              aria-labelledby={`${railBaseId}-tab-filters`}
              hidden={activeTab !== 'filters'}
              className="studio-tabpanel"
            >
              <FiltersInspector
                scanFilter={scanFilter}
                onScanFilterChange={onScanFilterChange}
                onApplyFilter={onApplyFilter}
                onResetFilters={onResetFilters}
                isFiltering={isFiltering}
                filterPresets={presets?.scan_filters}
                filterThumbnails={filterThumbnails}
                isLoadingThumbnails={isLoadingThumbnails}
                onRefreshThumbnails={onRefreshThumbnails}
                filterMeta={filterMeta}
                hasJob={hasJob}
              />
            </div>

            {/* Desk Photo Panel */}
            <div
              role="tabpanel"
              aria-labelledby={`${railBaseId}-tab-desk_photo`}
              hidden={activeTab !== 'desk_photo'}
              className="studio-tabpanel"
            >
              <DeskPhotoPanel
                deskPhoto={deskPhoto}
                onChange={onDeskPhotoChange}
                onShufflePage={onShufflePageShot}
                onShuffleAll={onShuffleAllShots}
                isActive={(settings?.paper?.realism_mode ?? settings?.realism_mode) === 'desk_photo'}
                onToggleActive={(enabled) =>
                  onRealismModeSelect(enabled ? 'desk_photo' : 'scanned')
                }
                isRendering={isDeskRendering}
                renderTimeMs={deskRenderTimeMs}
                isPerPageMode={editScope === 'page'}
                activePage={activePage}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Far-Right Sleek Vertical Icon Rail (Desktop) */}
      <div
        role="tablist"
        aria-orientation="vertical"
        aria-label="Feature inspector rail"
        className="hidden lg:flex w-[54px] shrink-0 flex-col items-center gap-1 border-l border-paper-300 bg-paper-50 py-2"
      >
        {INSPECTOR_TABS.map((tab, idx) => {
          const Icon = tab.icon;
          const selected = !collapsed && activeTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                railRefs.current[idx] = el;
              }}
              id={`${railBaseId}-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              tabIndex={activeTab === tab.id ? 0 : -1}
              title={tab.title}
              onClick={() => handleRailClick(tab.id)}
              onKeyDown={(e) => handleRailKeyDown(e, idx)}
              className={`studio-rail-tab flex w-[46px] min-h-[48px] flex-col items-center justify-center gap-1 rounded-lg px-1 py-1.5 text-[10px] font-medium transition-all duration-150 active:scale-[0.95] ${
                selected
                  ? 'bg-white text-ink-700 shadow-sm'
                  : 'text-zinc-500 hover:bg-white/70 hover:text-zinc-900'
              }`}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span className="leading-none">{tab.label}</span>
            </button>
          );
        })}
      </div>
    </aside>
  );
}
