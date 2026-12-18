import { useId, useRef, useState } from 'react';
import { FileText, PanelTop } from 'lucide-react';
import HeaderInspector from '../inspector/HeaderInspector.jsx';
import PaperInspector from '../inspector/PaperInspector.jsx';

const SUB_TABS = [
  { id: 'paper', label: 'Paper & Margins', icon: FileText },
  { id: 'header', label: 'Assignment Header', icon: PanelTop },
];

/**
 * Step 3: Paper & Header — clean tabbed union of 8 curated A4 paper sheets,
 * guide rules, margins, and customizable handwritten assignment headers.
 */
export default function PaperHeaderStep({
  paperSettings,
  onPaperChange,
  onRealismModeSelect,
  onOpenDeskPhotoStep,
  presets,
  paperTemplates,
  headerConfig,
  onHeaderConfigChange,
  autoSaveHeaderProfile,
  onToggleAutoSaveHeaderProfile,
  onClearSavedHeaderProfile,
  hasSavedHeaderProfile,
  isPerPageMode,
  activePage,
}) {
  const [subTab, setSubTab] = useState('paper');
  const tabBaseId = useId();
  const tabRefs = useRef([]);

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
      <div className="sticky top-0 z-10 border-b border-paper-200 bg-paper-100/95 px-4 py-2.5 backdrop-blur-sm">
        <div
          role="tablist"
          aria-label="Paper and header sections"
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
        aria-labelledby={`${tabBaseId}-tab-paper`}
        hidden={subTab !== 'paper'}
        className="studio-tabpanel"
      >
        <PaperInspector
          settings={paperSettings}
          onChange={onPaperChange}
          onRealismModeSelect={onRealismModeSelect}
          onOpenDeskPhoto={onOpenDeskPhotoStep}
          presets={presets}
          paperTemplates={paperTemplates}
        />
      </div>

      <div
        role="tabpanel"
        aria-labelledby={`${tabBaseId}-tab-header`}
        hidden={subTab !== 'header'}
        className="studio-tabpanel"
      >
        <HeaderInspector
          headerConfig={headerConfig}
          onChange={onHeaderConfigChange}
          autoSaveProfile={autoSaveHeaderProfile}
          onToggleAutoSaveProfile={onToggleAutoSaveHeaderProfile}
          onClearSavedProfile={onClearSavedHeaderProfile}
          hasSavedProfile={hasSavedHeaderProfile}
          isPerPageMode={isPerPageMode}
          activePage={activePage}
        />
      </div>
    </div>
  );
}
