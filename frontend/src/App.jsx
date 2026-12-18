import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Eye,
  FileEdit,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  PenTool,
  Printer,
  Sliders,
} from 'lucide-react';
import {
  analyzeStyleReference,
  fetchHealth,
  fetchPaperTemplates,
  fetchPresets,
  generateA4Notes,
  parseInputSource,
  previewScanFilter,
  renderDeskPhoto,
  selectPresetStyle,
  switchJobRealism,
} from './api/client.js';
import A4Preview from './components/A4Preview.jsx';
import CalibrationModal from './components/CalibrationModal.jsx';
import { DEFAULT_FILTER_LIST } from './components/inspector/FiltersInspector.jsx';
import InspectorSidebar from './components/InspectorSidebar.jsx';
import SourcePanel from './components/SourcePanel.jsx';
import {
  DEFAULT_DESK_PHOTO,
  DEFAULT_GLOBAL_SETTINGS,
  DEFAULT_HEADER_CONFIG,
  DEFAULT_SCAN_FILTER,
  applyPageToGlobal,
  duplicatePageOverrideToNext,
  effectivePageConfig,
  hasPageOverrides,
  isFilterModified,
  pruneOverridesAgainstGlobal,
  resetPageOverride,
  serializeGlobalForApi,
  serializePageOverridesForApi,
  updatePageSectionOverride,
} from './utils/pageConfig.js';

const SAMPLE_MARKDOWN = `# Quantum Mechanics & Wave-Particle Duality

## Core Postulates
- **State Vector:** Every isolated physical system is described by a normalized state vector in Hilbert space.
- **Superposition:** Linear combinations of valid eigenstates remain ==physically valid states==.
- **Measurement:** Observing an operator collapses the system into one of its eigenvalues.

## Key Relationships
1. de Broglie wavelength: lambda = h / p
2. Heisenberg uncertainty: dx * dp >= h / (4 * pi)
3. Time evolution follows Schrodinger's differential equation.

> Remember: Always check boundary conditions before normalizing wavefunctions across discrete energy wells.`;

const SAMPLE_HEBREW_MARKDOWN = `# סיכום שיעור: פיזיקה ומכניקה קוונטית

## עקרונות מרכזיים
- וקטור המצב מתאר את המערכת הפיזיקלית במרחב הילברט.
- עיקרון הסופרפוזיציה מאפשר שילוב של מצבים עצמיים.
- מדידה מקריסה את פונקציית הגל לאחד הערכים העצמיים.

> שים לב: יש לבדוק תמיד את תנאי השפה לפני נירמול פונקציית הגל.`;

const SAMPLE_STEM_TABLE_MARKDOWN = `# Relativistic Energy & Gaussian Integrals

Einstein's mass-energy equivalence $E = mc^2$ connects rest mass directly to energy. For continuous wavefunctions across infinite bounds, the Gaussian integral evaluates to:

$$
\\int_0^\\infty e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}
$$

## Physical Constants & Wave Relations

| Quantity | Symbol | Expression | SI Unit |
| :--- | :---: | :--- | :--- |
| Rest Energy | $E$ | $E = mc^2$ | J |
| Wavelength | $\\lambda$ | $\\lambda = \\frac{h}{p}$ | m |
| Uncertainty | $\\Delta x$ | $\\Delta x \\cdot \\Delta p \\ge \\frac{\\hbar}{2}$ | m |
| Decay Rate | $\\alpha$ | $N(t) = N_0 e^{-\\lambda t}$ | s^{-1} |
| Phase Speed | $v_p$ | $v_p = \\frac{\\omega}{k}$ | m/s |

- Check boundary conditions whenever $\\psi(x) \\to 0$ as $x \\to \\pm\\infty$.`;

const HEADER_PROFILE_STORAGE_KEY = 'handwrite_a4_header_profile_v1';

function sanitizeCustomFields(list) {
  if (!Array.isArray(list)) return [];
  return list.slice(0, 12).map((item, idx) => ({
    _uid: item?._uid || `cf_saved_${idx}`,
    label: typeof item?.label === 'string' ? item.label : '',
    value: typeof item?.value === 'string' ? item.value : '',
  }));
}

function loadInitialHeaderState() {
  try {
    const raw = window.localStorage.getItem(HEADER_PROFILE_STORAGE_KEY);
    if (!raw) {
      return {
        config: DEFAULT_HEADER_CONFIG,
        autoSave: true,
        hasSaved: false,
      };
    }
    const parsed = JSON.parse(raw);
    const autoSave = parsed?.autoSave !== false;
    const prof = parsed?.profile || {};
    const savedCustom = sanitizeCustomFields(prof.custom_fields);
    const hasSaved = Boolean(
      prof.student_name ||
        prof.registration_no ||
        prof.subject ||
        savedCustom.length > 0
    );
    return {
      config: {
        ...DEFAULT_HEADER_CONFIG,
        scope: prof.scope || DEFAULT_HEADER_CONFIG.scope,
        layout: prof.layout || DEFAULT_HEADER_CONFIG.layout,
        underline_title:
          typeof prof.underline_title === 'boolean'
            ? prof.underline_title
            : DEFAULT_HEADER_CONFIG.underline_title,
        page_number_style:
          prof.page_number_style || DEFAULT_HEADER_CONFIG.page_number_style,
        page_number_format:
          prof.page_number_format || DEFAULT_HEADER_CONFIG.page_number_format,
        fields: {
          ...DEFAULT_HEADER_CONFIG.fields,
          student_name: typeof prof.student_name === 'string' ? prof.student_name : '',
          registration_no:
            typeof prof.registration_no === 'string' ? prof.registration_no : '',
          subject: typeof prof.subject === 'string' ? prof.subject : '',
          custom_fields: savedCustom,
        },
      },
      autoSave,
      hasSaved,
    };
  } catch {
    return {
      config: DEFAULT_HEADER_CONFIG,
      autoSave: true,
      hasSaved: false,
    };
  }
}

function persistHeaderProfile(headerCfg, autoSave) {
  try {
    if (!autoSave) {
      window.localStorage.setItem(
        HEADER_PROFILE_STORAGE_KEY,
        JSON.stringify({ autoSave: false, profile: null })
      );
      return false;
    }
    const f = headerCfg?.fields || {};
    const custom = (f.custom_fields || [])
      .filter((item) => item?.label?.trim() || item?.value?.trim())
      .map(({ label, value }) => ({
        label: (label || '').trim(),
        value: (value || '').trim(),
      }));
    const profile = {
      student_name: f.student_name || '',
      registration_no: f.registration_no || '',
      subject: f.subject || '',
      custom_fields: custom,
      layout: headerCfg.layout || DEFAULT_HEADER_CONFIG.layout,
      scope: headerCfg.scope || DEFAULT_HEADER_CONFIG.scope,
      underline_title: headerCfg.underline_title ?? true,
      page_number_style:
        headerCfg.page_number_style || DEFAULT_HEADER_CONFIG.page_number_style,
      page_number_format:
        headerCfg.page_number_format || DEFAULT_HEADER_CONFIG.page_number_format,
    };
    window.localStorage.setItem(
      HEADER_PROFILE_STORAGE_KEY,
      JSON.stringify({ autoSave: true, profile })
    );
    return Boolean(
      profile.student_name ||
        profile.registration_no ||
        profile.subject ||
        profile.custom_fields.length > 0
    );
  } catch {
    return false;
  }
}

function rollDistinctSeed(currentSeed) {
  const base = Number.isFinite(Number(currentSeed)) ? Number(currentSeed) : 42;
  let next = (base + 137 + Math.floor(Math.random() * 899)) % 999999;
  if (next === base) {
    next = (base + 271) % 999999;
  }
  return next;
}

function mergeResultUrls(prev, resp, targetJobId) {
  if (!prev || prev.job_id !== targetJobId) return prev;
  return {
    ...prev,
    pages: prev.pages.map((p, idx) => ({
      ...p,
      preview_url: resp.pages?.[idx]?.preview_url || p.preview_url,
      download_png_url: resp.pages?.[idx]?.download_png_url || p.download_png_url,
      raw_preview_url: resp.pages?.[idx]?.raw_preview_url || p.raw_preview_url,
    })),
    pdf_download_url: resp.pdf_download_url || prev.pdf_download_url,
    zip_download_url: resp.zip_download_url || prev.zip_download_url,
  };
}

export default function App() {
  const initialHeaderStateRef = useRef(null);
  if (initialHeaderStateRef.current === null) {
    initialHeaderStateRef.current = loadInitialHeaderState();
  }

  const [health, setHealth] = useState(null);
  const [presets, setPresets] = useState(null);
  const [paperTemplates, setPaperTemplates] = useState(null);
  const [markdown, setMarkdown] = useState(SAMPLE_MARKDOWN);
  const [parseMeta, setParseMeta] = useState(null);
  const [ocrProvider, setOcrProvider] = useState('auto');

  const [presetStyle, setPresetStyle] = useState('natural_cursive');
  const [styleProfile, setStyleProfile] = useState(null);

  // Hierarchical Settings State: global defaults + selective 0-based pageOverrides
  const [globalSettings, setGlobalSettings] = useState(() => ({
    ...DEFAULT_GLOBAL_SETTINGS,
    header: initialHeaderStateRef.current.config,
  }));
  const [pageOverrides, setPageOverrides] = useState({});
  const [editScope, setEditScope] = useState('all'); // 'all' | 'page'

  const [autoSaveHeaderProfile, setAutoSaveHeaderProfile] = useState(
    initialHeaderStateRef.current.autoSave
  );
  const [hasSavedHeaderProfile, setHasSavedHeaderProfile] = useState(
    initialHeaderStateRef.current.hasSaved
  );

  const [result, setResult] = useState(null);
  const [activePage, setActivePage] = useState(1);
  const [filterMeta, setFilterMeta] = useState(null);
  const [filterPreviewOverride, setFilterPreviewOverride] = useState(null);
  const [filterThumbnails, setFilterThumbnails] = useState({});
  const [isLoadingThumbnails, setIsLoadingThumbnails] = useState(false);
  const [isFiltering, setIsFiltering] = useState(false);
  const [isDeskRendering, setIsDeskRendering] = useState(false);
  const [deskRenderTimeMs, setDeskRenderTimeMs] = useState(null);
  const [isParsing, setIsParsing] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [statusAnnouncement, setStatusAnnouncement] = useState('');
  const [calibrationOpen, setCalibrationOpen] = useState(false);

  // 3-Pane Workspace & Inspector state
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [activeInspectorTab, setActiveInspectorTab] = useState('paper');
  const [mobilePane, setMobilePane] = useState('preview'); // 'source' | 'preview' | 'inspector'

  const deskTimerRef = useRef(null);
  const deskAbortRef = useRef(null);
  const deskSeqRef = useRef(0);

  const genTimerRef = useRef(null);
  const genAbortRef = useRef(null);
  const genSeqRef = useRef(0);

  const filterTimerRef = useRef(null);
  const filterAbortRef = useRef(null);
  const filterSeqRef = useRef(0);

  const thumbTimerRef = useRef(null);
  const thumbAbortRef = useRef(null);
  const thumbSeqRef = useRef(0);

  const activePageIndex = Math.max(0, activePage - 1);
  const activeEffectiveConfig = effectivePageConfig(
    globalSettings,
    pageOverrides,
    activePageIndex
  );
  const inspectorConfig =
    editScope === 'page' ? activeEffectiveConfig : globalSettings;

  const latestRef = useRef({
    markdown,
    styleProfile,
    presetStyle,
    globalSettings,
    pageOverrides,
    editScope,
    autoSaveHeaderProfile,
    presets,
    activePage,
    result,
  });
  latestRef.current = {
    markdown,
    styleProfile,
    presetStyle,
    globalSettings,
    pageOverrides,
    editScope,
    autoSaveHeaderProfile,
    presets,
    activePage,
    result,
  };

  useEffect(() => {
    return () => {
      if (deskTimerRef.current) clearTimeout(deskTimerRef.current);
      if (deskAbortRef.current) deskAbortRef.current.abort();
      if (genTimerRef.current) clearTimeout(genTimerRef.current);
      if (genAbortRef.current) genAbortRef.current.abort();
      if (filterTimerRef.current) clearTimeout(filterTimerRef.current);
      if (filterAbortRef.current) filterAbortRef.current.abort();
      if (thumbTimerRef.current) clearTimeout(thumbTimerRef.current);
      if (thumbAbortRef.current) thumbAbortRef.current.abort();
    };
  }, []);

  const triggerDeskPhotoRender = useCallback(
    async (
      dpCfg,
      {
        targetJob = null,
        pageIndexOverride = null,
        pageOverridesMap = null,
        globalCfg = null,
        isPerPage = false,
      } = {}
    ) => {
      const snap = latestRef.current;
      const baseRes = targetJob ?? snap.result;
      if (!baseRes?.job_id) return;

      const reqSeq = ++deskSeqRef.current;
      if (deskAbortRef.current) deskAbortRef.current.abort();
      const ctrl = new AbortController();
      deskAbortRef.current = ctrl;

      setIsDeskRendering(true);
      try {
        const gCfg = globalCfg ?? snap.globalSettings;
        const ovMap = pageOverridesMap ?? snap.pageOverrides;
        const pgIdx = Math.min(
          Math.max(0, pageIndexOverride ?? snap.activePage - 1),
          Math.max(0, (baseRes.page_count || 1) - 1)
        );
        const effCfg = effectivePageConfig(gCfg, ovMap, pgIdx);
        const payload = {
          job_id: baseRes.job_id,
          page_number: pgIdx + 1,
          ...dpCfg,
          preview: true,
          filter: effCfg.filter,
          page_overrides: serializePageOverridesForApi(ovMap) ?? {},
        };
        if (isPerPage) {
          payload.page_index = pgIdx;
        }
        const resp = await renderDeskPhoto(payload, ctrl.signal);
        if (reqSeq !== deskSeqRef.current) return;
        setDeskRenderTimeMs(resp.render_time_ms ?? null);
        setFilterPreviewOverride(null);
        setResult((prev) => mergeResultUrls(prev, resp, baseRes.job_id));
      } catch (err) {
        if (err?.name !== 'AbortError') {
          setErrorMsg(err.message || 'Desk Photo render failed.');
        }
      } finally {
        if (reqSeq === deskSeqRef.current) {
          setIsDeskRendering(false);
        }
      }
    },
    []
  );

  const handleApplyFilter = useCallback(
    async (
      filterCfg,
      {
        targetResult = null,
        pageIndexOverride = null,
        pageOverridesMap = null,
        globalCfg = null,
        isPerPage = false,
      } = {}
    ) => {
      if (filterTimerRef.current) clearTimeout(filterTimerRef.current);
      const snap = latestRef.current;
      const baseRes = targetResult ?? snap.result;
      if (!baseRes?.job_id) return;

      const reqSeq = ++filterSeqRef.current;
      if (filterAbortRef.current) filterAbortRef.current.abort();
      const ctrl = new AbortController();
      filterAbortRef.current = ctrl;

      setIsFiltering(true);
      try {
        const gCfg = globalCfg ?? snap.globalSettings;
        const ovMap = pageOverridesMap ?? snap.pageOverrides;
        const pgIdx = Math.min(
          Math.max(0, pageIndexOverride ?? snap.activePage - 1),
          Math.max(0, (baseRes.page_count || 1) - 1)
        );
        const effCfg = effectivePageConfig(gCfg, ovMap, pgIdx);
        const payload = {
          job_id: baseRes.job_id,
          page_number: pgIdx + 1,
          ...filterCfg,
          max_edge: 1240,
          realism_mode: isPerPage ? effCfg.paper.realism_mode : gCfg.paper.realism_mode,
          global_filter: gCfg.filter,
          page_overrides: serializePageOverridesForApi(ovMap) ?? {},
        };
        if (isPerPage) {
          payload.page_index = pgIdx;
        }

        const filtered = await previewScanFilter(payload, ctrl.signal);
        if (reqSeq !== filterSeqRef.current) return;
        setFilterMeta(filtered);
        setFilterPreviewOverride(
          isFilterModified(filterCfg) && filtered.image_b64
            ? { jobId: baseRes.job_id, pageNumber: pgIdx + 1, imageB64: filtered.image_b64 }
            : null
        );
        setResult((prev) => mergeResultUrls(prev, filtered, baseRes.job_id));
        setStatusAnnouncement(`Applied ${filterCfg.preset.replace(/_/g, ' ')} scan filter.`);
      } catch (err) {
        if (err?.name !== 'AbortError' && reqSeq === filterSeqRef.current) {
          setErrorMsg(err.message || 'Could not apply scan filter.');
        }
      } finally {
        if (reqSeq === filterSeqRef.current) {
          setIsFiltering(false);
        }
      }
    },
    []
  );

  const runGenerate = useCallback(
    async ({
      markdown: overrideMarkdown,
      styleProfile: overrideProfile,
      presetStyle: overridePreset,
      globalSettings: overrideGlobal,
      pageOverrides: overridePageOverrides,
      pageIndex = null,
      forceNewJob = false,
    } = {}) => {
      const snap = latestRef.current;
      const md = overrideMarkdown ?? snap.markdown;
      if (!md || !md.trim()) {
        setErrorMsg('Enter or upload some text/notes before generating.');
        return;
      }

      const reqSeq = ++genSeqRef.current;
      if (genAbortRef.current) genAbortRef.current.abort();
      const ctrl = new AbortController();
      genAbortRef.current = ctrl;

      setErrorMsg('');
      setIsGenerating(true);
      try {
        const prof = overrideProfile !== undefined ? overrideProfile : snap.styleProfile;
        const pStyle = overridePreset ?? snap.presetStyle;
        const gCfg = overrideGlobal ?? snap.globalSettings;
        const ovMap = overridePageOverrides ?? snap.pageOverrides;
        const { settings, headerConfig, filter } = serializeGlobalForApi(gCfg);

        const data = await generateA4Notes(
          {
            markdown: md,
            styleId: prof?.style_id || null,
            presetStyle: pStyle,
            settings,
            headerConfig,
            filter,
            jobId: forceNewJob ? null : snap.result?.job_id || null,
            pageIndex,
            pageOverrides: serializePageOverridesForApi(ovMap),
          },
          ctrl.signal
        );
        if (reqSeq !== genSeqRef.current) return;
        setResult(data);
        setFilterMeta(null);
        setFilterPreviewOverride(null);
        if (data.page_count > 0 && snap.activePage > data.page_count) {
          setActivePage(data.page_count);
        }
        setStatusAnnouncement(
          pageIndex !== null && pageIndex !== undefined
            ? `Updated Page ${pageIndex + 1} in ${data.render_time_ms} milliseconds.`
            : `Generated ${data.page_count} A4 handwritten ${
                data.page_count === 1 ? 'page' : 'pages'
              } in ${data.render_time_ms} milliseconds.`
        );
      } catch (err) {
        if (err?.name !== 'AbortError' && reqSeq === genSeqRef.current) {
          setErrorMsg(err.message || 'Failed to generate A4 notes.');
        }
      } finally {
        if (reqSeq === genSeqRef.current) {
          setIsGenerating(false);
        }
      }
    },
    []
  );

  const refreshFilterThumbnails = useCallback(async () => {
    const snap = latestRef.current;
    const presetIds = (snap.presets?.scan_filters || DEFAULT_FILTER_LIST).map((f) => f.id);
    const reqSeq = ++thumbSeqRef.current;
    if (thumbAbortRef.current) thumbAbortRef.current.abort();
    const ctrl = new AbortController();
    thumbAbortRef.current = ctrl;

    setIsLoadingThumbnails(true);
    try {
      const job = snap.result;
      const pgIdx = job?.job_id
        ? Math.min(Math.max(0, (snap.activePage || 1) - 1), Math.max(0, (job.page_count || 1) - 1))
        : 0;
      const effCfg = effectivePageConfig(snap.globalSettings, snap.pageOverrides, pgIdx);
      const resp = await previewScanFilter(
        {
          job_id: job?.job_id || null,
          page_number: pgIdx + 1,
          page_index: pgIdx,
          presets: presetIds,
          max_edge: 240,
          realism_mode: effCfg.paper.realism_mode,
          page_overrides: serializePageOverridesForApi(snap.pageOverrides) ?? {},
        },
        ctrl.signal
      );
      if (reqSeq !== thumbSeqRef.current) return;
      if (resp?.thumbnails) {
        setFilterThumbnails(resp.thumbnails);
      }
    } catch (err) {
      if (err?.name !== 'AbortError') {
        // Non-fatal: placeholder cards remain usable
      }
    } finally {
      if (reqSeq === thumbSeqRef.current) {
        setIsLoadingThumbnails(false);
      }
    }
  }, []);

  useEffect(() => {
    if (activeInspectorTab !== 'filters') return undefined;
    if (thumbTimerRef.current) clearTimeout(thumbTimerRef.current);
    thumbTimerRef.current = setTimeout(() => {
      refreshFilterThumbnails();
    }, 120);
    return () => {
      if (thumbTimerRef.current) clearTimeout(thumbTimerRef.current);
    };
  }, [
    activeInspectorTab,
    result?.job_id,
    activePage,
    activeEffectiveConfig.paper.paper_type,
    activeEffectiveConfig.paper.realism_mode,
    deskRenderTimeMs,
    refreshFilterThumbnails,
  ]);

  const handleDeskPhotoChange = useCallback(
    (nextDp, { immediate = false, forceActivate = false } = {}) => {
      const snap = latestRef.current;
      const pgIdx = Math.max(0, snap.activePage - 1);

      if (snap.editScope === 'page') {
        const curEff = effectivePageConfig(snap.globalSettings, snap.pageOverrides, pgIdx);
        const prevMode = curEff.paper.realism_mode;
        let nextOv = updatePageSectionOverride(
          snap.globalSettings,
          snap.pageOverrides,
          pgIdx,
          'desk_photo',
          nextDp
        );
        if (forceActivate && prevMode !== 'desk_photo') {
          nextOv = updatePageSectionOverride(snap.globalSettings, nextOv, pgIdx, 'paper', {
            ...curEff.paper,
            realism_mode: 'desk_photo',
          });
        }
        setPageOverrides(nextOv);
        if (!snap.result?.job_id || (prevMode !== 'desk_photo' && !forceActivate)) return;

        if (deskTimerRef.current) clearTimeout(deskTimerRef.current);
        const opts = {
          targetJob: snap.result,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: snap.globalSettings,
          isPerPage: true,
        };
        if (immediate) {
          triggerDeskPhotoRender(nextDp, opts);
        } else {
          deskTimerRef.current = setTimeout(() => {
            triggerDeskPhotoRender(nextDp, {
              ...opts,
              targetJob: latestRef.current.result,
            });
          }, 300);
        }
        return;
      }

      const prevMode = snap.globalSettings.paper.realism_mode;
      const nextGlobal = {
        ...snap.globalSettings,
        paper: {
          ...snap.globalSettings.paper,
          realism_mode: forceActivate ? 'desk_photo' : prevMode,
        },
        desk_photo: nextDp,
      };
      const nextOv = pruneOverridesAgainstGlobal(nextGlobal, snap.pageOverrides);
      setGlobalSettings(nextGlobal);
      setPageOverrides(nextOv);

      if (!snap.result?.job_id || (prevMode !== 'desk_photo' && !forceActivate)) return;

      if (deskTimerRef.current) clearTimeout(deskTimerRef.current);
      const opts = {
        targetJob: snap.result,
        pageIndexOverride: pgIdx,
        pageOverridesMap: nextOv,
        globalCfg: nextGlobal,
        isPerPage: false,
      };
      if (immediate) {
        triggerDeskPhotoRender(nextDp, opts);
      } else {
        deskTimerRef.current = setTimeout(() => {
          triggerDeskPhotoRender(nextDp, {
            ...opts,
            targetJob: latestRef.current.result,
          });
        }, 300);
      }
    },
    [triggerDeskPhotoRender]
  );

  const handleShuffleThisPage = useCallback(() => {
    const snap = latestRef.current;
    const pgIdx = Math.max(0, snap.activePage - 1);
    const curEff = effectivePageConfig(snap.globalSettings, snap.pageOverrides, pgIdx);
    const curDp = curEff.desk_photo || DEFAULT_DESK_PHOTO;
    const nextSeed = rollDistinctSeed(curDp.seed);
    const nextDp = { ...curDp, seed: nextSeed };

    let nextOv = updatePageSectionOverride(
      snap.globalSettings,
      snap.pageOverrides,
      pgIdx,
      'desk_photo',
      nextDp
    );
    if (curEff.paper.realism_mode !== 'desk_photo') {
      nextOv = updatePageSectionOverride(snap.globalSettings, nextOv, pgIdx, 'paper', {
        ...curEff.paper,
        realism_mode: 'desk_photo',
      });
    }
    setPageOverrides(nextOv);
    setStatusAnnouncement(
      `Shuffled Page ${pgIdx + 1} Desk Photo shot (seed ${nextSeed}).`
    );

    if (!snap.result?.job_id) return;
    if (deskTimerRef.current) clearTimeout(deskTimerRef.current);
    triggerDeskPhotoRender(nextDp, {
      targetJob: snap.result,
      pageIndexOverride: pgIdx,
      pageOverridesMap: nextOv,
      globalCfg: snap.globalSettings,
      isPerPage: true,
    });
  }, [triggerDeskPhotoRender]);

  const handleShuffleAllPages = useCallback(() => {
    const snap = latestRef.current;
    const pgIdx = Math.max(0, snap.activePage - 1);
    const curGlobalDp = snap.globalSettings.desk_photo || DEFAULT_DESK_PHOTO;
    const nextSeed = rollDistinctSeed(curGlobalDp.seed);
    const nextGlobalDp = { ...curGlobalDp, seed: nextSeed };
    const nextGlobal = {
      ...snap.globalSettings,
      paper: {
        ...snap.globalSettings.paper,
        realism_mode: 'desk_photo',
      },
      desk_photo: nextGlobalDp,
    };

    const strippedOverrides = {};
    for (const [k, pageOv] of Object.entries(snap.pageOverrides || {})) {
      if (!pageOv || typeof pageOv !== 'object') continue;
      if (pageOv.desk_photo && typeof pageOv.desk_photo === 'object') {
        const { seed: _dropSeed, ...restDesk } = pageOv.desk_photo;
        const nextPageOv = { ...pageOv };
        if (Object.keys(restDesk).length > 0) {
          nextPageOv.desk_photo = restDesk;
        } else {
          delete nextPageOv.desk_photo;
        }
        if (Object.keys(nextPageOv).length > 0) {
          strippedOverrides[k] = nextPageOv;
        }
      } else {
        strippedOverrides[k] = pageOv;
      }
    }

    const nextOv = pruneOverridesAgainstGlobal(nextGlobal, strippedOverrides);
    setGlobalSettings(nextGlobal);
    setPageOverrides(nextOv);
    setStatusAnnouncement(
      `Shuffled Desk Photo shots across all pages (session seed ${nextSeed}).`
    );

    if (!snap.result?.job_id) return;
    if (deskTimerRef.current) clearTimeout(deskTimerRef.current);
    triggerDeskPhotoRender(nextGlobalDp, {
      targetJob: snap.result,
      pageIndexOverride: pgIdx,
      pageOverridesMap: nextOv,
      globalCfg: nextGlobal,
      isPerPage: false,
    });
  }, [triggerDeskPhotoRender]);

  const handleRealismModeSelect = useCallback(
    async (modeId) => {
      const snap = latestRef.current;
      const pgIdx = Math.max(0, snap.activePage - 1);
      if (deskTimerRef.current) clearTimeout(deskTimerRef.current);

      if (snap.editScope === 'page') {
        const curEff = effectivePageConfig(snap.globalSettings, snap.pageOverrides, pgIdx);
        const nextPaper = { ...curEff.paper, realism_mode: modeId };
        const nextOv = updatePageSectionOverride(
          snap.globalSettings,
          snap.pageOverrides,
          pgIdx,
          'paper',
          nextPaper
        );
        setPageOverrides(nextOv);
        if (!snap.result?.job_id) return;

        if (modeId === 'desk_photo') {
          await triggerDeskPhotoRender(curEff.desk_photo || DEFAULT_DESK_PHOTO, {
            targetJob: snap.result,
            pageIndexOverride: pgIdx,
            pageOverridesMap: nextOv,
            globalCfg: snap.globalSettings,
            isPerPage: true,
          });
          return;
        }

        await handleApplyFilter(curEff.filter, {
          targetResult: snap.result,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: snap.globalSettings,
          isPerPage: true,
        });
        setStatusAnnouncement(`Set Page ${pgIdx + 1} finish to ${modeId.replace('_', ' ')}.`);
        return;
      }

      const nextGlobal = {
        ...snap.globalSettings,
        paper: { ...snap.globalSettings.paper, realism_mode: modeId },
      };
      const nextOv = pruneOverridesAgainstGlobal(nextGlobal, snap.pageOverrides);
      setGlobalSettings(nextGlobal);
      setPageOverrides(nextOv);

      const curResult = snap.result;
      if (!curResult?.job_id) return;

      if (modeId === 'desk_photo') {
        await triggerDeskPhotoRender(nextGlobal.desk_photo || DEFAULT_DESK_PHOTO, {
          targetJob: curResult,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: nextGlobal,
          isPerPage: false,
        });
        return;
      }

      try {
        const updated = await switchJobRealism(
          curResult.job_id,
          modeId,
          nextGlobal.filter.preset
        );
        setFilterPreviewOverride(null);
        const mergedResult = mergeResultUrls(curResult, updated, curResult.job_id);
        setResult(mergedResult);
        if (isFilterModified(nextGlobal.filter) || Object.keys(nextOv).length > 0) {
          await handleApplyFilter(nextGlobal.filter, {
            targetResult: mergedResult,
            pageIndexOverride: pgIdx,
            pageOverridesMap: nextOv,
            globalCfg: nextGlobal,
            isPerPage: false,
          });
        }
        setStatusAnnouncement(`Switched page realism mode to ${modeId.replace('_', ' ')}.`);
      } catch (err) {
        setErrorMsg(err.message || 'Could not switch page realism mode.');
      }
    },
    [triggerDeskPhotoRender, handleApplyFilter]
  );

  const handleScanFilterChange = useCallback(
    (nextFilter, { autoApply = false } = {}) => {
      const snap = latestRef.current;
      const pgIdx = Math.max(0, snap.activePage - 1);

      if (snap.editScope === 'page') {
        const nextOv = updatePageSectionOverride(
          snap.globalSettings,
          snap.pageOverrides,
          pgIdx,
          'filter',
          nextFilter
        );
        setPageOverrides(nextOv);
        if (filterTimerRef.current) clearTimeout(filterTimerRef.current);
        if (!autoApply || !snap.result?.job_id) return;
        filterTimerRef.current = setTimeout(() => {
          handleApplyFilter(nextFilter, {
            targetResult: latestRef.current.result,
            pageIndexOverride: pgIdx,
            pageOverridesMap: nextOv,
            globalCfg: latestRef.current.globalSettings,
            isPerPage: true,
          });
        }, 260);
        return;
      }

      const nextGlobal = { ...snap.globalSettings, filter: nextFilter };
      const nextOv = pruneOverridesAgainstGlobal(nextGlobal, snap.pageOverrides);
      setGlobalSettings(nextGlobal);
      setPageOverrides(nextOv);
      if (filterTimerRef.current) clearTimeout(filterTimerRef.current);
      if (!autoApply || !snap.result?.job_id) return;
      filterTimerRef.current = setTimeout(() => {
        handleApplyFilter(nextFilter, {
          targetResult: latestRef.current.result,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: nextGlobal,
          isPerPage: false,
        });
      }, 260);
    },
    [handleApplyFilter]
  );

  const handleResetFilters = useCallback(() => {
    if (filterTimerRef.current) clearTimeout(filterTimerRef.current);
    const snap = latestRef.current;
    const pgIdx = Math.max(0, snap.activePage - 1);

    if (snap.editScope === 'page') {
      const nextOv = updatePageSectionOverride(
        snap.globalSettings,
        snap.pageOverrides,
        pgIdx,
        'filter',
        DEFAULT_SCAN_FILTER
      );
      setPageOverrides(nextOv);
      setFilterPreviewOverride(null);
      if (snap.result?.job_id) {
        handleApplyFilter(DEFAULT_SCAN_FILTER, {
          targetResult: snap.result,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: snap.globalSettings,
          isPerPage: true,
        });
      }
      return;
    }

    const nextGlobal = { ...snap.globalSettings, filter: DEFAULT_SCAN_FILTER };
    const nextOv = pruneOverridesAgainstGlobal(nextGlobal, snap.pageOverrides);
    setGlobalSettings(nextGlobal);
    setPageOverrides(nextOv);
    setFilterPreviewOverride(null);
    if (snap.result?.job_id) {
      handleApplyFilter(DEFAULT_SCAN_FILTER, {
        targetResult: snap.result,
        pageIndexOverride: pgIdx,
        pageOverridesMap: nextOv,
        globalCfg: nextGlobal,
        isPerPage: false,
      });
    }
  }, [handleApplyFilter]);

  // Instant or debounced live A4 preview updates whenever Paper / Style settings change
  const handleSettingsChange = useCallback(
    (nextSectionVal, { immediate = false } = {}, section = 'paper') => {
      const snap = latestRef.current;
      const pgIdx = Math.max(0, snap.activePage - 1);
      if (genTimerRef.current) clearTimeout(genTimerRef.current);

      if (snap.editScope === 'page') {
        const nextOv = updatePageSectionOverride(
          snap.globalSettings,
          snap.pageOverrides,
          pgIdx,
          section,
          nextSectionVal
        );
        setPageOverrides(nextOv);
        if (!snap.markdown || !snap.markdown.trim()) return;
        if (immediate) {
          runGenerate({ pageOverrides: nextOv, pageIndex: pgIdx });
        } else {
          genTimerRef.current = setTimeout(() => {
            runGenerate({
              pageOverrides: nextOv,
              pageIndex: pgIdx,
            });
          }, 450);
        }
        return;
      }

      const nextGlobal = {
        ...snap.globalSettings,
        [section]: nextSectionVal,
      };
      const nextOv = pruneOverridesAgainstGlobal(nextGlobal, snap.pageOverrides);
      setGlobalSettings(nextGlobal);
      setPageOverrides(nextOv);

      if (!snap.markdown || !snap.markdown.trim()) return;
      if (immediate) {
        runGenerate({ globalSettings: nextGlobal, pageOverrides: nextOv });
      } else {
        genTimerRef.current = setTimeout(() => {
          runGenerate({ globalSettings: nextGlobal, pageOverrides: nextOv });
        }, 450);
      }
    },
    [runGenerate]
  );

  // Instant or debounced live A4 preview updates whenever Header settings change
  const handleHeaderConfigChange = useCallback(
    (nextHeader, { immediate = false } = {}) => {
      const snap = latestRef.current;
      const pgIdx = Math.max(0, snap.activePage - 1);

      if (snap.editScope === 'page') {
        const curEff = effectivePageConfig(snap.globalSettings, snap.pageOverrides, pgIdx);
        const prevEnabled = Boolean(curEff.header?.enabled);
        const nextOv = updatePageSectionOverride(
          snap.globalSettings,
          snap.pageOverrides,
          pgIdx,
          'header',
          nextHeader
        );
        setPageOverrides(nextOv);
        if (!prevEnabled && !nextHeader?.enabled) return;

        if (genTimerRef.current) clearTimeout(genTimerRef.current);
        if (!snap.markdown || !snap.markdown.trim()) return;

        if (immediate) {
          runGenerate({ pageOverrides: nextOv, pageIndex: pgIdx });
        } else {
          genTimerRef.current = setTimeout(() => {
            runGenerate({ pageOverrides: nextOv, pageIndex: pgIdx });
          }, 450);
        }
        return;
      }

      const prevEnabled = Boolean(snap.globalSettings.header?.enabled);
      const nextGlobal = { ...snap.globalSettings, header: nextHeader };
      const nextOv = pruneOverridesAgainstGlobal(nextGlobal, snap.pageOverrides);
      setGlobalSettings(nextGlobal);
      setPageOverrides(nextOv);

      if (snap.autoSaveHeaderProfile) {
        setHasSavedHeaderProfile(persistHeaderProfile(nextHeader, true));
      }

      const anyPageHeaderEnabled = Object.values(nextOv).some((ov) =>
        Boolean(ov?.header?.enabled)
      );
      if (!prevEnabled && !nextHeader?.enabled && !anyPageHeaderEnabled) {
        return;
      }

      if (genTimerRef.current) clearTimeout(genTimerRef.current);
      if (!snap.markdown || !snap.markdown.trim()) return;

      if (immediate) {
        runGenerate({ globalSettings: nextGlobal, pageOverrides: nextOv });
      } else {
        genTimerRef.current = setTimeout(() => {
          runGenerate({ globalSettings: nextGlobal, pageOverrides: nextOv });
        }, 450);
      }
    },
    [runGenerate]
  );

  // Page Strip & Scope Switcher Quick Actions
  const handleDuplicatePageToNext = useCallback(
    async (fromPageIndex) => {
      const snap = latestRef.current;
      const pageCount = snap.result?.page_count || 1;
      const targetIndex = fromPageIndex + 1;
      if (targetIndex >= pageCount) return;

      const nextOv = duplicatePageOverrideToNext(
        snap.globalSettings,
        snap.pageOverrides,
        fromPageIndex,
        pageCount
      );
      setPageOverrides(nextOv);
      setStatusAnnouncement(
        `Duplicated Page ${fromPageIndex + 1} settings to Page ${targetIndex + 1}.`
      );
      await runGenerate({ pageOverrides: nextOv, pageIndex: targetIndex });
    },
    [runGenerate]
  );

  const handleResetPageOverrides = useCallback(
    async (pgIdx) => {
      const snap = latestRef.current;
      const prevOv = snap.pageOverrides?.[pgIdx];
      if (!prevOv) return;
      const nextOv = resetPageOverride(snap.pageOverrides, pgIdx);
      setPageOverrides(nextOv);
      setFilterPreviewOverride(null);

      const touchedSynthesis = Boolean(
        prevOv.paper &&
          Object.keys(prevOv.paper).some((k) => k !== 'realism_mode')
      ) || Boolean(prevOv.style) || Boolean(prevOv.header);

      setStatusAnnouncement(`Reset Page ${pgIdx + 1} to global defaults.`);
      if (touchedSynthesis || !snap.result?.job_id) {
        await runGenerate({ pageOverrides: nextOv, pageIndex: pgIdx });
        return;
      }

      const effCfg = effectivePageConfig(snap.globalSettings, nextOv, pgIdx);
      if (effCfg.paper.realism_mode === 'desk_photo') {
        await triggerDeskPhotoRender(effCfg.desk_photo, {
          targetJob: snap.result,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: snap.globalSettings,
          isPerPage: true,
        });
      } else {
        await handleApplyFilter(effCfg.filter, {
          targetResult: snap.result,
          pageIndexOverride: pgIdx,
          pageOverridesMap: nextOv,
          globalCfg: snap.globalSettings,
          isPerPage: true,
        });
      }
    },
    [runGenerate, triggerDeskPhotoRender, handleApplyFilter]
  );

  const handleRerollPageVariation = useCallback(
    async (pgIdx) => {
      const snap = latestRef.current;
      const effCfg = effectivePageConfig(snap.globalSettings, snap.pageOverrides, pgIdx);
      const nextSeed = Math.floor(Math.random() * 90000) + 100;
      let nextOv = updatePageSectionOverride(
        snap.globalSettings,
        snap.pageOverrides,
        pgIdx,
        'style',
        { ...effCfg.style, seed: nextSeed }
      );
      if (effCfg.paper.realism_mode === 'desk_photo') {
        const nextDeskSeed =
          ((effCfg.desk_photo?.seed ?? 42) + 137 + Math.floor(Math.random() * 50)) %
          999999;
        nextOv = updatePageSectionOverride(
          snap.globalSettings,
          nextOv,
          pgIdx,
          'desk_photo',
          { ...effCfg.desk_photo, seed: nextDeskSeed }
        );
      }
      setPageOverrides(nextOv);
      setStatusAnnouncement(
        `Re-rolled Page ${pgIdx + 1} handwriting variation (seed #${nextSeed}).`
      );
      await runGenerate({ pageOverrides: nextOv, pageIndex: pgIdx });
    },
    [runGenerate]
  );

  const handleApplyPageToAll = useCallback(
    async (pgIdx) => {
      const snap = latestRef.current;
      const { nextGlobal, nextOverrides } = applyPageToGlobal(
        snap.globalSettings,
        snap.pageOverrides,
        pgIdx
      );
      setGlobalSettings(nextGlobal);
      setPageOverrides(nextOverrides);
      setEditScope('all');
      setFilterPreviewOverride(null);
      setStatusAnnouncement(`Applied Page ${pgIdx + 1} settings to all pages.`);
      await runGenerate({
        globalSettings: nextGlobal,
        pageOverrides: nextOverrides,
      });
    },
    [runGenerate]
  );

  const handleResetAllOverrides = useCallback(async () => {
    const snap = latestRef.current;
    if (Object.keys(snap.pageOverrides || {}).length === 0) return;
    setPageOverrides({});
    setFilterPreviewOverride(null);
    setStatusAnnouncement('Cleared all per-page overrides.');
    await runGenerate({ pageOverrides: {} });
  }, [runGenerate]);

  const handleToggleAutoSaveHeaderProfile = useCallback((checked) => {
    setAutoSaveHeaderProfile(checked);
    const saved = persistHeaderProfile(
      latestRef.current.globalSettings.header,
      checked
    );
    setHasSavedHeaderProfile(saved);
    setStatusAnnouncement(
      checked
        ? 'Default assignment header details saved locally.'
        : 'Auto-save disabled for assignment header details.'
    );
  }, []);

  const handleClearSavedHeaderProfile = useCallback(() => {
    try {
      window.localStorage.removeItem(HEADER_PROFILE_STORAGE_KEY);
    } catch {
      // Ignore storage access errors
    }
    setHasSavedHeaderProfile(false);
    setStatusAnnouncement('Cleared saved assignment header profile from browser storage.');
  }, []);

  // Bootstrap health, presets, default style & initial preview render
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [hData, pData, ptData, sData] = await Promise.all([
          fetchHealth(),
          fetchPresets(),
          fetchPaperTemplates(),
          selectPresetStyle('natural_cursive'),
        ]);
        if (!active) return;
        setHealth(hData);
        setPresets(pData);
        setPaperTemplates(ptData);
        setStyleProfile(sData);
        await runGenerate({
          markdown: SAMPLE_MARKDOWN,
          styleProfile: sData,
          presetStyle: 'natural_cursive',
          globalSettings: latestRef.current.globalSettings,
          pageOverrides: {},
          forceNewJob: true,
        });
      } catch (err) {
        if (!active) return;
        setErrorMsg(
          `Backend unreachable (${err.message}). Start FastAPI server on port 8000.`
        );
      }
    })();
    return () => {
      active = false;
    };
  }, [runGenerate]);

  const handleParseFile = async (file) => {
    setErrorMsg('');
    setIsParsing(true);
    try {
      const parsed = await parseInputSource({ file, ocrProvider });
      const nextMd = parsed.markdown || '';
      setMarkdown(nextMd);
      setParseMeta(parsed);
      setStatusAnnouncement(`Extracted notes from ${file.name} via ${parsed.ocr_engine_used}.`);
      if (nextMd.trim()) {
        await runGenerate({ markdown: nextMd, forceNewJob: true });
      }
    } catch (err) {
      setErrorMsg(err.message || 'Could not parse uploaded file.');
    } finally {
      setIsParsing(false);
    }
  };

  const handleAnalyzeStyle = async (fileOrFiles, mode = 'auto', transcript = '') => {
    setErrorMsg('');
    setIsAnalyzing(true);
    try {
      const filesList = Array.isArray(fileOrFiles)
        ? fileOrFiles
        : fileOrFiles && typeof fileOrFiles.length === 'number' && !fileOrFiles.name
        ? Array.from(fileOrFiles)
        : [fileOrFiles];
      const prof = await analyzeStyleReference({ files: filesList, mode, transcript });
      setStyleProfile(prof);
      const nextGlobal = {
        ...latestRef.current.globalSettings,
        style: {
          ...latestRef.current.globalSettings.style,
          ink_mode: 'sampled',
          slant_override: null,
        },
      };
      setGlobalSettings(nextGlobal);
      setStatusAnnouncement(
        `Analyzed handwriting sample (${prof.mode_detected}, ${prof.extracted_glyph_count} glyphs extracted).`
      );
      await runGenerate({
        styleProfile: prof,
        globalSettings: nextGlobal,
        forceNewJob: true,
      });
    } catch (err) {
      setErrorMsg(err.message || 'Handwriting analysis failed.');
      throw err;
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleSelectPreset = async (presetId) => {
    setErrorMsg('');
    setPresetStyle(presetId);
    try {
      const prof = await selectPresetStyle(presetId);
      setStyleProfile(prof);
      const nextGlobal = {
        ...latestRef.current.globalSettings,
        style: {
          ...latestRef.current.globalSettings.style,
          slant_override: null,
        },
      };
      setGlobalSettings(nextGlobal);
      await runGenerate({
        styleProfile: prof,
        presetStyle: presetId,
        globalSettings: nextGlobal,
        forceNewJob: true,
      });
    } catch (err) {
      setErrorMsg(err.message || 'Failed to switch handwriting preset.');
    }
  };

  const handleSelectInspectorTab = (tabId, { expand = false } = {}) => {
    setActiveInspectorTab(tabId);
    if (expand) {
      setRightCollapsed(false);
    }
  };

  const isSourceVisibleMobile = mobilePane === 'source';
  const isPreviewVisibleMobile = mobilePane === 'preview';
  const isInspectorVisibleMobile = mobilePane === 'inspector';

  const activeScanFilter = inspectorConfig.filter || DEFAULT_SCAN_FILTER;
  const activeStageFilter = activeEffectiveConfig.filter || DEFAULT_SCAN_FILTER;

  return (
    <div className="flex h-[100dvh] flex-col overflow-hidden bg-paper-100 text-zinc-900">
      {/* Screen-reader live region */}
      <div className="visually-hidden" aria-live="polite" aria-atomic="true">
        {statusAnnouncement}
      </div>

      {/* Minimalist Top Studio Bar */}
      <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-paper-300 bg-white px-4">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={() => setLeftCollapsed((v) => !v)}
            aria-label={leftCollapsed ? 'Expand source panel' : 'Collapse source panel'}
            aria-expanded={!leftCollapsed}
            title={leftCollapsed ? 'Show Source & Writing Panel' : 'Hide Source & Writing Panel'}
            className="hidden lg:inline-flex h-8 w-8 items-center justify-center rounded-lg border border-paper-300 bg-paper-50 text-zinc-600 transition-all duration-150 hover:bg-paper-100 hover:text-zinc-900 active:scale-[0.96]"
          >
            {leftCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ink-600 text-white shadow-sm">
            <PenTool className="h-3.5 w-3.5" aria-hidden="true" />
          </span>

          <div className="min-w-0">
            <h1 className="truncate text-sm font-bold tracking-tight text-zinc-900">
              Handwrite A4 Studio
            </h1>
          </div>

          {health && (
            <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-paper-300 bg-paper-50 px-2.5 py-0.5 text-[11px] font-medium text-zinc-600">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
              {health.compute?.label || 'Ready'}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setCalibrationOpen(true)}
            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-paper-300 bg-white px-3 py-1 text-xs font-medium text-zinc-800 transition-all duration-150 hover:bg-paper-100 active:scale-[0.97]"
          >
            <Printer className="h-3.5 w-3.5 text-ink-600" aria-hidden="true" />
            <span className="hidden sm:inline">Calibration Sheet</span>
            <span className="sm:hidden">Calibrate</span>
          </button>

          <button
            type="button"
            onClick={() => setRightCollapsed((v) => !v)}
            aria-label={rightCollapsed ? 'Expand inspector sidebar' : 'Collapse inspector sidebar'}
            aria-expanded={!rightCollapsed}
            title={rightCollapsed ? 'Expand Inspector' : 'Collapse Inspector'}
            className="hidden lg:inline-flex h-8 w-8 items-center justify-center rounded-lg border border-paper-300 bg-paper-50 text-zinc-600 transition-all duration-150 hover:bg-paper-100 hover:text-zinc-900 active:scale-[0.96]"
          >
            {rightCollapsed ? (
              <PanelRightOpen className="h-4 w-4" aria-hidden="true" />
            ) : (
              <PanelRightClose className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </header>

      {/* Mobile / Narrow Viewport Pane Switcher (< lg) */}
      <nav
        aria-label="Workspace views"
        className="grid shrink-0 grid-cols-3 border-b border-paper-300 bg-paper-50 lg:hidden"
      >
        <button
          type="button"
          aria-current={isSourceVisibleMobile ? 'page' : undefined}
          onClick={() => setMobilePane('source')}
          className={`inline-flex min-h-[40px] items-center justify-center gap-1.5 border-b-2 text-xs font-medium transition-colors ${
            isSourceVisibleMobile
              ? 'border-ink-600 bg-white text-ink-700'
              : 'border-transparent text-zinc-600'
          }`}
        >
          <FileEdit className="h-3.5 w-3.5" aria-hidden="true" />
          Source
        </button>
        <button
          type="button"
          aria-current={isPreviewVisibleMobile ? 'page' : undefined}
          onClick={() => setMobilePane('preview')}
          className={`inline-flex min-h-[40px] items-center justify-center gap-1.5 border-b-2 text-xs font-medium transition-colors ${
            isPreviewVisibleMobile
              ? 'border-ink-600 bg-white text-ink-700'
              : 'border-transparent text-zinc-600'
          }`}
        >
          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
          A4 Preview
        </button>
        <button
          type="button"
          aria-current={isInspectorVisibleMobile ? 'page' : undefined}
          onClick={() => setMobilePane('inspector')}
          className={`inline-flex min-h-[40px] items-center justify-center gap-1.5 border-b-2 text-xs font-medium transition-colors ${
            isInspectorVisibleMobile
              ? 'border-ink-600 bg-white text-ink-700'
              : 'border-transparent text-zinc-600'
          }`}
        >
          <Sliders className="h-3.5 w-3.5" aria-hidden="true" />
          Inspector
        </button>
      </nav>

      {/* 3-Pane Studio Workspace */}
      <div className="flex flex-1 min-h-0 flex-col lg:flex-row overflow-hidden">
        {/* Left Pane: Source & Writing Panel (~376px, collapsible) */}
        <aside
          aria-label="Source content and handwriting profile"
          inert={leftCollapsed && !isSourceVisibleMobile ? true : undefined}
          aria-hidden={(leftCollapsed && !isSourceVisibleMobile) || undefined}
          className={`studio-drawer ${
            isSourceVisibleMobile ? 'flex flex-1 min-h-0' : 'hidden'
          } lg:flex lg:flex-none lg:min-h-0 flex-col bg-paper-50 ${
            leftCollapsed
              ? 'lg:w-0 lg:overflow-hidden lg:border-r-0 lg:opacity-0'
              : 'lg:w-[335px] xl:w-[376px] lg:border-r lg:border-paper-300 lg:opacity-100'
          }`}
        >
          <div className="scroll-pane h-full w-full lg:w-[335px] xl:w-[376px]">
            <SourcePanel
              markdown={markdown}
              onMarkdownChange={setMarkdown}
              onParseFile={handleParseFile}
              isParsing={isParsing}
              parseMeta={parseMeta}
              ocrProvider={ocrProvider}
              onOcrProviderChange={setOcrProvider}
              ocrBackends={health?.ocr_backends}
              onLoadSampleNote={() => {
                setMarkdown(SAMPLE_MARKDOWN);
                setParseMeta(null);
                runGenerate({ markdown: SAMPLE_MARKDOWN, forceNewJob: true });
              }}
              onLoadHebrewSample={() => {
                setMarkdown(SAMPLE_HEBREW_MARKDOWN);
                setParseMeta(null);
                runGenerate({ markdown: SAMPLE_HEBREW_MARKDOWN, forceNewJob: true });
              }}
              onLoadStemSample={() => {
                setMarkdown(SAMPLE_STEM_TABLE_MARKDOWN);
                setParseMeta(null);
                runGenerate({ markdown: SAMPLE_STEM_TABLE_MARKDOWN, forceNewJob: true });
              }}
              onGenerate={() => runGenerate({ forceNewJob: true })}
              globalSettings={globalSettings}
              activeStyleSettings={activeEffectiveConfig.style}
              styleProfile={styleProfile}
              presetStyle={presetStyle}
              presetOptions={presets?.styles}
              onSelectPreset={handleSelectPreset}
              onAnalyzeFile={handleAnalyzeStyle}
              isAnalyzing={isAnalyzing}
              onOpenCalibration={() => setCalibrationOpen(true)}
            />
          </div>
        </aside>

        {/* Center Pane: Live A4 Preview Stage (flexible width) */}
        <div
          className={`${
            isPreviewVisibleMobile ? 'flex flex-1 min-h-0 min-w-0' : 'hidden'
          } lg:flex lg:flex-1 lg:min-h-0 lg:min-w-0`}
        >
          <A4Preview
            result={result}
            markdown={markdown}
            activePage={activePage}
            pageOverrides={pageOverrides}
            isGenerating={isGenerating}
            isFiltering={isFiltering}
            isDeskRendering={isDeskRendering}
            scanFilterPreset={activeStageFilter.preset}
            isFilterActive={isFilterModified(activeStageFilter)}
            activeFilterLabel={
              (presets?.scan_filters || DEFAULT_FILTER_LIST).find(
                (f) => f.id === activeStageFilter.preset
              )?.label || activeStageFilter.preset
            }
            filterPreviewOverride={filterPreviewOverride}
            onGenerate={() => runGenerate({ forceNewJob: true })}
            onActivePageChange={setActivePage}
            onDuplicatePageToNext={handleDuplicatePageToNext}
            onResetPageOverrides={handleResetPageOverrides}
            onRerollPageVariation={handleRerollPageVariation}
            errorMsg={errorMsg}
            onDismissError={() => setErrorMsg('')}
          />
        </div>

        {/* Right Pane: Contextual Feature Inspector (~320px, collapsible) + Far-Right Rail */}
        <InspectorSidebar
          activeTab={activeInspectorTab}
          onSelectTab={handleSelectInspectorTab}
          collapsed={rightCollapsed}
          onToggleCollapse={() => setRightCollapsed((v) => !v)}
          mobileVisible={isInspectorVisibleMobile}
          editScope={editScope}
          onEditScopeChange={setEditScope}
          activePage={activePage}
          pageCount={result?.page_count || 1}
          pageOverrides={pageOverrides}
          onResetActivePage={() => handleResetPageOverrides(activePageIndex)}
          onApplyActivePageToAll={() => handleApplyPageToAll(activePageIndex)}
          onResetAllOverrides={handleResetAllOverrides}
          settings={inspectorConfig}
          onSettingsChange={handleSettingsChange}
          onRealismModeSelect={handleRealismModeSelect}
          presets={presets}
          paperTemplates={paperTemplates}
          health={health}
          sampledInkHex={styleProfile?.ink_hex}
          sampledSlantDeg={styleProfile?.slant_angle_deg}
          scanFilter={activeScanFilter}
          onScanFilterChange={handleScanFilterChange}
          onApplyFilter={(cfg) =>
            handleApplyFilter(cfg, {
              targetResult: result,
              pageIndexOverride: activePageIndex,
              pageOverridesMap:
                editScope === 'page'
                  ? updatePageSectionOverride(
                      globalSettings,
                      pageOverrides,
                      activePageIndex,
                      'filter',
                      cfg
                    )
                  : pageOverrides,
              globalCfg:
                editScope === 'all'
                  ? { ...globalSettings, filter: cfg }
                  : globalSettings,
              isPerPage: editScope === 'page',
            })
          }
          onResetFilters={handleResetFilters}
          isFiltering={isFiltering}
          filterMeta={filterMeta}
          filterThumbnails={filterThumbnails}
          isLoadingThumbnails={isLoadingThumbnails}
          onRefreshThumbnails={refreshFilterThumbnails}
          hasJob={Boolean(result?.job_id)}
          deskPhoto={inspectorConfig.desk_photo || DEFAULT_DESK_PHOTO}
          onDeskPhotoChange={handleDeskPhotoChange}
          onShufflePageShot={handleShuffleThisPage}
          onShuffleAllShots={handleShuffleAllPages}
          isDeskRendering={isDeskRendering}
          deskRenderTimeMs={deskRenderTimeMs}
          headerConfig={inspectorConfig.header || DEFAULT_HEADER_CONFIG}
          onHeaderConfigChange={handleHeaderConfigChange}
          autoSaveHeaderProfile={autoSaveHeaderProfile}
          onToggleAutoSaveHeaderProfile={handleToggleAutoSaveHeaderProfile}
          onClearSavedHeaderProfile={handleClearSavedHeaderProfile}
          hasSavedHeaderProfile={hasSavedHeaderProfile}
        />
      </div>

      <CalibrationModal
        open={calibrationOpen}
        onClose={() => setCalibrationOpen(false)}
        onUploadCalibrated={(files) => handleAnalyzeStyle(files, 'calibration', '')}
        isAnalyzing={isAnalyzing}
      />
    </div>
  );
}
