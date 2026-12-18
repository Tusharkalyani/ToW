import { useId, useRef, useState } from 'react';
import { Camera, SlidersHorizontal } from 'lucide-react';
import DeskPhotoPanel from '../DeskPhotoPanel.jsx';
import FiltersInspector from '../inspector/FiltersInspector.jsx';

const FALLBACK_REALISM = [
  { id: 'clean', label: 'Clean Digital' },
  { id: 'scanned', label: 'Flatbed Scan' },
  { id: 'desk_photo', label: '3D Desk Photo' },
];

const SUB_TABS = [
  { id: 'filters', label: 'Scan Filters', icon: SlidersHorizontal },
  { id: 'desk_photo', label: '3D Desk Photo', icon: Camera },
];

/**
 * Step 4: Finish & Optics — unified output realism mode selector (`Clean` | `Scan` | `Desk`),
 * 12-preset live scanner suite, and full 3D Desk Photo studio controls.
 */
export default function FinishOpticsStep({
  realismMode,
  onRealismModeSelect,
  presets,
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
  isPerPageMode,
  activePage,
  activeSubTab: controlledSubTab,
  onSubTabChange,
}) {
  const [localSubTab, setLocalSubTab] = useState(
    realismMode === 'desk_photo' ? 'desk_photo' : 'filters'
  );
  const subTab = controlledSubTab || localSubTab;
  const setSubTab = (next) => {
    setLocalSubTab(next);
    onSubTabChange?.(next);
  };
  const tabBaseId = useId();
  const tabRefs = useRef([]);

  const realismModes = presets?.realism_modes || FALLBACK_REALISM;

  const handleSubTabKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % SUB_TABS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + SUB_TABS.length) % SUB_TABS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = SUB_TABS.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      setSubTab(SUB_TABS[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  return (
    <div className="flex flex-col">
      {/* Sticky Output Finish Switcher + Filters / Desk Sub-Tabs */}
      <div className="sticky top-0 z-10 space-y-2.5 border-b border-paper-200 bg-paper-100/95 px-4 py-3 backdrop-blur-sm">
        <fieldset className="space-y-1.5">
          <legend className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-600">
            Output Finish Pipeline
          </legend>
          <div className="grid grid-cols-3 gap-1.5">
            {realismModes.map((rm) => {
              const active = realismMode === rm.id;
              return (
                <button
                  key={rm.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    onRealismModeSelect(rm.id);
                    if (rm.id === 'desk_photo') {
                      setSubTab('desk_photo');
                    }
                  }}
                  className={`rounded-lg border px-2 py-1.5 text-[11px] font-semibold transition-all duration-150 active:scale-[0.98] ${
                    active
                      ? 'border-ink-600 bg-ink-700 text-white shadow-sm'
                      : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                  }`}
                >
                  {rm.label.replace(' Digital', '').replace('Flatbed ', '')}
                </button>
              );
            })}
          </div>
        </fieldset>

        <div
          role="tablist"
          aria-label="Finish and optics tools"
          className="grid grid-cols-2 rounded-xl border border-paper-300 bg-paper-200/75 p-0.5"
        >
          {SUB_TABS.map((tab, idx) => {
            const Icon = tab.icon;
            const selected = subTab === tab.id;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[idx] = el;
                }}
                id={`${tabBaseId}-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                tabIndex={selected ? 0 : -1}
                onClick={() => setSubTab(tab.id)}
                onKeyDown={(e) => handleSubTabKeyDown(e, idx)}
                className={`studio-tab-horizontal inline-flex min-h-[32px] items-center justify-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium transition-colors duration-150 ${
                  selected
                    ? 'bg-white text-ink-800 shadow-sm'
                    : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        role="tabpanel"
        aria-labelledby={`${tabBaseId}-tab-filters`}
        hidden={subTab !== 'filters'}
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

      <div
        role="tabpanel"
        aria-labelledby={`${tabBaseId}-tab-desk_photo`}
        hidden={subTab !== 'desk_photo'}
        className="studio-tabpanel"
      >
        <DeskPhotoPanel
          deskPhoto={deskPhoto}
          onChange={onDeskPhotoChange}
          onShufflePage={onShufflePageShot}
          onShuffleAll={onShuffleAllShots}
          isActive={realismMode === 'desk_photo'}
          onToggleActive={(enabled) =>
            onRealismModeSelect(enabled ? 'desk_photo' : 'scanned')
          }
          isRendering={isDeskRendering}
          renderTimeMs={deskRenderTimeMs}
          isPerPageMode={isPerPageMode}
          activePage={activePage}
        />
      </div>
    </div>
  );
}
