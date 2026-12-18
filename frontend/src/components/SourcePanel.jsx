import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  Download,
  FileText,
  FileType2,
  Heading1,
  Heading2,
  Image as ImageIcon,
  List,
  ListOrdered,
  Loader2,
  RotateCcw,
  Sigma,
  Sparkles,
  Table2,
  Type,
  Upload,
  Wand2,
} from 'lucide-react';
import { getExportFontUrl } from '../api/client.js';
import { analyzeNotesMarkdown } from '../utils/notesAnalysis.js';
import { cleanAndFormatNotes } from '../utils/notesFormatter.js';
import EquationPalettePopover from './editor/EquationPalettePopover.jsx';
import TableBuilderPopover from './editor/TableBuilderPopover.jsx';

const INPUT_TABS = [
  { id: 'text', label: 'Text', icon: Type },
  { id: 'pdf', label: 'PDF', icon: FileType2 },
  { id: 'image', label: 'Image', icon: ImageIcon },
];

const FALLBACK_STYLES = [
  { id: 'natural_cursive', label: 'Natural Cursive' },
  { id: 'neat_print', label: 'Neat Study Print' },
  { id: 'student_ballpoint', label: 'Everyday Ballpoint' },
  { id: 'architect_caps', label: 'Architectural Notebook' },
];

function getSelectedLineRange(text, selStart, selEnd) {
  const safeStart = Math.max(0, Math.min(selStart ?? 0, text.length));
  const safeEnd = Math.max(safeStart, Math.min(selEnd ?? safeStart, text.length));
  const lineStart = text.lastIndexOf('\n', Math.max(0, safeStart - 1)) + 1;
  let lineEnd = text.indexOf('\n', safeEnd);
  if (lineEnd === -1) lineEnd = text.length;
  return { lineStart, lineEnd, safeStart, safeEnd };
}

/**
 * Left Pane: Smart Notes Editor with formatting toolbar, interactive Table Builder,
 * Math Equation Palette, Clean/Auto-Format, live stats/badges, PDF/Image OCR,
 * and Handwriting Reference Profile selector.
 */
export default function SourcePanel({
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
  styleProfile,
  presetStyle,
  presetOptions,
  onSelectPreset,
  onAnalyzeFile,
  isAnalyzing,
  onOpenCalibration,
}) {
  const [inputTab, setInputTab] = useState('text');
  const [editorDragging, setEditorDragging] = useState(false);
  const [pdfDragging, setPdfDragging] = useState(false);
  const [imageDragging, setImageDragging] = useState(false);
  const [styleDragging, setStyleDragging] = useState(false);
  const [sampleMode, setSampleMode] = useState('auto');
  const [transcript, setTranscript] = useState('');
  const [lastSampleFiles, setLastSampleFiles] = useState([]);

  const [tablePopoverOpen, setTablePopoverOpen] = useState(false);
  const [eqPopoverOpen, setEqPopoverOpen] = useState(false);
  const [editorStatusMsg, setEditorStatusMsg] = useState('');
  const [undoCleanSnapshot, setUndoCleanSnapshot] = useState(null);
  const [selectionRange, setSelectionRange] = useState({ start: 0, end: 0 });

  const tabBaseId = useId();
  const textareaId = useId();
  const tablePopId = useId();
  const eqPopId = useId();
  const ocrSelectId = useId();
  const modeSelectId = useId();
  const transcriptId = useId();

  const tabRefs = useRef([]);
  const toolbarRef = useRef(null);
  const toolbarBtnRefs = useRef([]);
  const tableBtnRef = useRef(null);
  const eqBtnRef = useRef(null);
  const textareaRef = useRef(null);
  const backdropRef = useRef(null);
  const textFileInputRef = useRef(null);
  const pdfFileInputRef = useRef(null);
  const imageFileInputRef = useRef(null);
  const styleFileInputRef = useRef(null);
  const savedInsertRangeRef = useRef({ start: 0, end: 0 });
  const jumpIdxRef = useRef({ table: 0, eq: 0 });

  const analysis = useMemo(
    () => analyzeNotesMarkdown(markdown, globalSettings),
    [markdown, globalSettings]
  );

  // Determine current cursor line formatting state for ARIA pressed toggles
  const activeLineState = useMemo(() => {
    const pos = selectionRange.start ?? 0;
    const lineStart = markdown.lastIndexOf('\n', Math.max(0, pos - 1)) + 1;
    let lineEnd = markdown.indexOf('\n', pos);
    if (lineEnd === -1) lineEnd = markdown.length;
    const line = markdown.slice(lineStart, lineEnd).trimStart();
    return {
      isH1: /^#\s+/.test(line),
      isH2: /^##\s+/.test(line),
      isBullet: /^[-*•]\s+/.test(line),
      isNumbered: /^\d+[.)]\s+/.test(line),
    };
  }, [markdown, selectionRange.start]);

  // Roving-tabindex fallback for browsers lacking native `focusgroup`
  useEffect(() => {
    const bar = toolbarRef.current;
    if (!bar) return undefined;
    const supportsFocusGroup =
      typeof HTMLElement !== 'undefined' && 'focusGroup' in HTMLElement.prototype;
    if (supportsFocusGroup) return undefined;

    const getItems = () =>
      Array.from(bar.querySelectorAll('button:not([hidden])')).filter(
        (el) => el.offsetParent !== null
      );

    const items = getItems();
    items.forEach((btn, idx) => {
      btn.tabIndex = idx === 0 ? 0 : -1;
    });

    const onFocusIn = ({ target }) => {
      const curItems = getItems();
      if (curItems.includes(target)) {
        curItems.forEach((b) => {
          b.tabIndex = b === target ? 0 : -1;
        });
      }
    };

    const onKeyDown = (e) => {
      const curItems = getItems();
      const idx = curItems.indexOf(document.activeElement);
      if (idx === -1) return;
      const isRtl = getComputedStyle(bar).direction === 'rtl';
      let nextIdx = null;
      if (e.key === 'ArrowRight') nextIdx = (idx + (isRtl ? -1 : 1) + curItems.length) % curItems.length;
      else if (e.key === 'ArrowLeft') nextIdx = (idx + (isRtl ? 1 : -1) + curItems.length) % curItems.length;
      else if (e.key === 'Home') nextIdx = 0;
      else if (e.key === 'End') nextIdx = curItems.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        curItems.forEach((b, i) => {
          b.tabIndex = i === nextIdx ? 0 : -1;
        });
        curItems[nextIdx]?.focus();
      }
    };

    bar.addEventListener('focusin', onFocusIn);
    bar.addEventListener('keydown', onKeyDown);
    return () => {
      bar.removeEventListener('focusin', onFocusIn);
      bar.removeEventListener('keydown', onKeyDown);
    };
  }, [undoCleanSnapshot]);

  const syncBackdropScroll = useCallback(() => {
    if (textareaRef.current && backdropRef.current) {
      backdropRef.current.scrollTop = textareaRef.current.scrollTop;
      backdropRef.current.scrollLeft = textareaRef.current.scrollLeft;
    }
  }, []);

  const syncSelection = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    const range = { start: el.selectionStart ?? 0, end: el.selectionEnd ?? 0 };
    savedInsertRangeRef.current = range;
    setSelectionRange(range);
  }, []);

  const applyEditorUpdate = useCallback(
    (nextText, selStart, selEnd, statusText = '') => {
      setUndoCleanSnapshot(null);
      onMarkdownChange(nextText);
      if (statusText) setEditorStatusMsg(statusText);
      requestAnimationFrame(() => {
        const el = textareaRef.current;
        if (!el) return;
        el.focus();
        el.setSelectionRange(selStart, selEnd);
        savedInsertRangeRef.current = { start: selStart, end: selEnd };
        setSelectionRange({ start: selStart, end: selEnd });
        syncBackdropScroll();
      });
    },
    [onMarkdownChange, syncBackdropScroll]
  );

  const toggleHeadingPrefix = (level) => {
    const el = textareaRef.current;
    const sStart = el?.selectionStart ?? savedInsertRangeRef.current.start;
    const sEnd = el?.selectionEnd ?? savedInsertRangeRef.current.end;
    const { lineStart, lineEnd } = getSelectedLineRange(markdown, sStart, sEnd);
    const block = markdown.slice(lineStart, lineEnd);
    const targetPrefix = level === 1 ? '# ' : '## ';
    const lines = block.split('\n');
    const allHaveTarget = lines.every((ln) => ln.trimStart().startsWith(targetPrefix));

    const updatedLines = lines.map((ln) => {
      const stripped = ln.replace(/^\s*#{1,3}\s+/, '').replace(/^\s*([-*•]|\d+[.)])\s+/, '');
      if (allHaveTarget) return stripped;
      return `${targetPrefix}${stripped}`;
    });
    const replacement = updatedLines.join('\n');
    const nextMd = markdown.slice(0, lineStart) + replacement + markdown.slice(lineEnd);
    applyEditorUpdate(
      nextMd,
      lineStart,
      lineStart + replacement.length,
      allHaveTarget ? `Removed H${level} heading.` : `Formatted as Heading ${level}.`
    );
  };

  const toggleListPrefix = (ordered = false) => {
    const el = textareaRef.current;
    const sStart = el?.selectionStart ?? savedInsertRangeRef.current.start;
    const sEnd = el?.selectionEnd ?? savedInsertRangeRef.current.end;
    const { lineStart, lineEnd } = getSelectedLineRange(markdown, sStart, sEnd);
    const block = markdown.slice(lineStart, lineEnd);
    const lines = block.split('\n');
    const checkRe = ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/;
    const nonEmpty = lines.filter((ln) => ln.trim().length > 0);
    const allMatch = nonEmpty.length > 0 && nonEmpty.every((ln) => checkRe.test(ln));

    let num = 1;
    const updatedLines = lines.map((ln) => {
      if (!ln.trim()) return ln;
      const clean = ln.replace(/^\s*(?:#{1,3}|[-*•]|\d+[.)])\s+/, '');
      if (allMatch) return clean;
      if (ordered) {
        const res = `${num}. ${clean}`;
        num += 1;
        return res;
      }
      return `- ${clean}`;
    });
    const replacement = updatedLines.join('\n');
    const nextMd = markdown.slice(0, lineStart) + replacement + markdown.slice(lineEnd);
    applyEditorUpdate(
      nextMd,
      lineStart,
      lineStart + replacement.length,
      allMatch ? 'Removed list formatting.' : ordered ? 'Applied numbered list.' : 'Applied bullet list.'
    );
  };

  const insertSnippetAtSavedCursor = (snippet, isBlock = true, statusMsg = '') => {
    const { start, end } = savedInsertRangeRef.current;
    const s = Math.max(0, Math.min(start, markdown.length));
    const e = Math.max(s, Math.min(end, markdown.length));
    const before = markdown.slice(0, s);
    const after = markdown.slice(e);

    let insertion = snippet;
    if (isBlock) {
      const lead = before.length === 0 ? '' : before.endsWith('\n\n') ? '' : before.endsWith('\n') ? '\n' : '\n\n';
      const trail = after.length === 0 ? '' : after.startsWith('\n\n') ? '' : after.startsWith('\n') ? '\n' : '\n\n';
      insertion = `${lead}${snippet}${trail}`;
    }
    const nextMd = before + insertion + after;
    const caretEnd = before.length + insertion.length;
    applyEditorUpdate(nextMd, before.length, caretEnd, statusMsg);
  };

  const handleInsertTable = (tableMarkdown) => {
    insertSnippetAtSavedCursor(tableMarkdown, true, 'Inserted Markdown table.');
    setTablePopoverOpen(false);
  };

  const handleInsertEquation = (latex, isDisplayMode) => {
    const wrapped = isDisplayMode ? `$$\n${latex}\n$$` : `$${latex}$`;
    insertSnippetAtSavedCursor(
      wrapped,
      isDisplayMode,
      isDisplayMode ? 'Inserted block equation.' : 'Inserted inline math.'
    );
    setEqPopoverOpen(false);
  };

  const handleCleanNotes = () => {
    const { formatted, changed, summary } = cleanAndFormatNotes(markdown);
    if (changed) {
      setUndoCleanSnapshot(markdown);
      onMarkdownChange(formatted);
    }
    setEditorStatusMsg(summary);
  };

  const handleUndoClean = () => {
    if (undoCleanSnapshot === null) return;
    const prev = undoCleanSnapshot;
    setUndoCleanSnapshot(null);
    onMarkdownChange(prev);
    setEditorStatusMsg('Reverted auto-format changes.');
  };

  const handleJumpToStructure = (kind) => {
    const list =
      kind === 'table'
        ? analysis.tables
        : [...analysis.blockEquations, ...analysis.inlineEquations].sort((a, b) => a.start - b.start);
    if (!list.length) return;
    const idx = jumpIdxRef.current[kind] % list.length;
    jumpIdxRef.current[kind] = idx + 1;
    const item = list[idx];
    const el = textareaRef.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(item.start, item.end);
    // Approximate scroll position from line number before item.start
    const lineNum = markdown.slice(0, item.start).split('\n').length - 1;
    const lineHeightPx = 20.3;
    el.scrollTop = Math.max(0, lineNum * lineHeightPx - 36);
    syncBackdropScroll();
    syncSelection();
  };

  const handleInputFile = async (files) => {
    const file = files?.[0];
    if (!file) return;
    await onParseFile(file);
  };

  const handleSampleFile = async (files) => {
    const fileList = Array.from(files || []).filter(Boolean);
    if (!fileList.length) return;
    setLastSampleFiles(fileList);
    try {
      await onAnalyzeFile(fileList, sampleMode, transcript);
    } catch {
      // Error banner is handled in App state
    }
  };

  const handleFileInputChange = (e, handler, multi = false) => {
    const chosen = multi ? Array.from(e.target.files || []) : e.target.files?.[0] ? [e.target.files[0]] : [];
    e.target.value = '';
    if (chosen.length) {
      handler(chosen);
    }
  };

  const handleTabKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % INPUT_TABS.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + INPUT_TABS.length) % INPUT_TABS.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = INPUT_TABS.length - 1;

    if (nextIdx !== null) {
      e.preventDefault();
      const target = INPUT_TABS[nextIdx];
      setInputTab(target.id);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  const totalEqCount = analysis.blockEquations.length + analysis.inlineEquations.length;

  return (
    <div className="divide-y divide-paper-200">
      {/* 1. Smart Notes Editor & Input Source Tabs */}
      <section aria-label="Content input" className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Smart Notes Editor
          </span>
          <span className="font-mono text-[10px] text-zinc-500 tabular-nums">
            {analysis.wordCount} {analysis.wordCount === 1 ? 'word' : 'words'} · ~{analysis.estimatedPages}{' '}
            A4 {analysis.estimatedPages === 1 ? 'pg' : 'pgs'}
          </span>
        </div>

        {/* Input Mode Tabs: Text / PDF / Image */}
        <div
          role="tablist"
          aria-label="Input source format"
          className="grid grid-cols-3 border-b border-paper-200"
        >
          {INPUT_TABS.map((tab, idx) => {
            const Icon = tab.icon;
            const selected = inputTab === tab.id;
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
                onClick={() => setInputTab(tab.id)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className={`studio-tab-horizontal inline-flex min-h-[34px] items-center justify-center gap-1.5 px-2 py-1.5 text-xs font-medium transition-colors duration-150 ${
                  selected ? 'text-ink-700' : 'text-zinc-500 hover:text-zinc-800'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        {/* Tab Panels */}
        <div>
          {/* Text Tab */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-text`}
            hidden={inputTab !== 'text'}
            className="studio-tabpanel"
          >
            <div className="flex flex-wrap items-center justify-between gap-1.5 pt-0.5">
              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  onClick={onLoadStemSample}
                  title="Load sample note with heading, inline math, block integral, and 4x5 table"
                  className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-ink-200 bg-ink-50/70 px-2 py-0.5 text-[10.5px] font-medium text-ink-800 transition-all duration-150 hover:bg-ink-100 active:scale-[0.98]"
                >
                  <Sparkles className="h-3 w-3 text-ink-600" aria-hidden="true" />
                  STEM + Table
                </button>
                <button
                  type="button"
                  onClick={onLoadSampleNote}
                  className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-paper-300 bg-white px-2 py-0.5 text-[10.5px] font-medium text-zinc-700 transition-all duration-150 hover:bg-paper-100 active:scale-[0.98]"
                >
                  English
                </button>
                <button
                  type="button"
                  onClick={onLoadHebrewSample}
                  className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-paper-300 bg-white px-2 py-0.5 text-[10.5px] font-medium text-zinc-700 transition-all duration-150 hover:bg-paper-100 active:scale-[0.98]"
                >
                  Hebrew RTL
                </button>
              </div>

              <button
                type="button"
                disabled={isParsing}
                onClick={() => textFileInputRef.current?.click()}
                className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-paper-300 bg-paper-50 px-2 py-0.5 text-[10.5px] font-medium text-zinc-700 transition-all duration-150 hover:bg-paper-100 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Upload className="h-3 w-3 text-ink-600" aria-hidden="true" />
                <span>.txt / .md</span>
              </button>
              <input
                ref={textFileInputRef}
                type="file"
                accept=".txt,.md,.markdown"
                tabIndex={-1}
                aria-hidden="true"
                className="hidden"
                onChange={(e) => handleFileInputChange(e, handleInputFile)}
              />
            </div>
          </div>

          {/* PDF Tab */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-pdf`}
            hidden={inputTab !== 'pdf'}
            className="studio-tabpanel"
          >
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setPdfDragging(true);
              }}
              onDragLeave={() => setPdfDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setPdfDragging(false);
                handleInputFile(e.dataTransfer.files);
              }}
              className={`rounded-lg border border-dashed p-3 transition-all duration-150 ${
                pdfDragging ? 'border-ink-600 bg-ink-50/70 scale-[0.995]' : 'border-paper-300 bg-paper-50/70'
              }`}
            >
              <div className="flex items-center justify-between gap-2.5">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-zinc-900">Import PDF Document</p>
                  <p className="text-[11px] text-zinc-500">
                    Extracts headings, tables, lists, and paragraphs below.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isParsing}
                  onClick={() => pdfFileInputRef.current?.click()}
                  className="inline-flex min-h-[32px] shrink-0 items-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-1.5 text-[11px] font-medium text-white transition-all duration-150 hover:bg-zinc-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
                >
                  {isParsing ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  <span>{isParsing ? 'Parsing…' : 'Upload PDF'}</span>
                </button>
                <input
                  ref={pdfFileInputRef}
                  type="file"
                  accept=".pdf,application/pdf"
                  tabIndex={-1}
                  aria-hidden="true"
                  className="hidden"
                  onChange={(e) => handleFileInputChange(e, handleInputFile)}
                />
              </div>
            </div>
          </div>

          {/* Image Tab */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-image`}
            hidden={inputTab !== 'image'}
            className="studio-tabpanel"
          >
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setImageDragging(true);
              }}
              onDragLeave={() => setImageDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setImageDragging(false);
                handleInputFile(e.dataTransfer.files);
              }}
              className={`space-y-2.5 rounded-lg border border-dashed p-3 transition-all duration-150 ${
                imageDragging ? 'border-ink-600 bg-ink-50/70 scale-[0.995]' : 'border-paper-300 bg-paper-50/70'
              }`}
            >
              <div className="flex items-center justify-between gap-2.5">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-zinc-900">Extract Notes from Image</p>
                  <p className="text-[11px] text-zinc-500">
                    Runs OCR on printed slides, tables, equations, or photos.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isParsing}
                  onClick={() => imageFileInputRef.current?.click()}
                  className="inline-flex min-h-[32px] shrink-0 items-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-1.5 text-[11px] font-medium text-white transition-all duration-150 hover:bg-zinc-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
                >
                  {isParsing ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  <span>{isParsing ? 'Scanning…' : 'Upload Image'}</span>
                </button>
                <input
                  ref={imageFileInputRef}
                  type="file"
                  accept="image/*"
                  tabIndex={-1}
                  aria-hidden="true"
                  className="hidden"
                  onChange={(e) => handleFileInputChange(e, handleInputFile)}
                />
              </div>

              <div className="flex items-center justify-between gap-2 border-t border-paper-200 pt-2">
                <label htmlFor={ocrSelectId} className="text-[11px] font-medium text-zinc-600">
                  OCR Engine
                </label>
                <select
                  id={ocrSelectId}
                  value={ocrProvider}
                  onChange={(e) => onOcrProviderChange(e.target.value)}
                  className="rounded-md border border-paper-300 bg-white px-2 py-1 text-[11px] text-zinc-800"
                >
                  <option value="auto">Auto (Gemini / Local)</option>
                  <option value="gemini" disabled={ocrBackends && !ocrBackends.gemini}>
                    Gemini Vision {ocrBackends && !ocrBackends.gemini ? '(No API Key)' : ''}
                  </option>
                  <option value="easyocr" disabled={ocrBackends && !ocrBackends.easyocr}>
                    EasyOCR {ocrBackends && !ocrBackends.easyocr ? '(Not installed)' : ''}
                  </option>
                  <option value="tesseract" disabled={ocrBackends && !ocrBackends.tesseract}>
                    Tesseract {ocrBackends && !ocrBackends.tesseract ? '(Not installed)' : ''}
                  </option>
                </select>
              </div>
            </div>
          </div>
        </div>

        {/* Smart Notes Editor Toolbar + Highlighted Editor */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={textareaId} className="text-[11px] font-medium text-zinc-600">
              Notes &amp; Markdown
            </label>
            {parseMeta && (
              <span className="truncate rounded-full border border-paper-300 bg-paper-50 px-2 py-0.5 text-[10px] font-medium text-zinc-600">
                {parseMeta.source_type.toUpperCase()} ({parseMeta.page_count}p · {parseMeta.ocr_engine_used})
              </span>
            )}
          </div>

          {/* Compact Accessible Formatting Toolbar */}
          <div
            ref={toolbarRef}
            role="toolbar"
            focusgroup="toolbar wrap"
            aria-label="Smart notes formatting"
            aria-controls={textareaId}
            className="flex flex-wrap items-center gap-1 rounded-lg border border-paper-300 bg-paper-50/90 p-1"
          >
            <div role="group" aria-label="Headings and lists" className="flex items-center gap-0.5">
              <button
                ref={(el) => {
                  toolbarBtnRefs.current[0] = el;
                }}
                type="button"
                aria-pressed={activeLineState.isH1}
                aria-label="Heading 1"
                title="Heading 1 (# )"
                onClick={() => toggleHeadingPrefix(1)}
                className="editor-toolbar-btn inline-flex items-center justify-center rounded border border-transparent px-1.5 text-[11px] font-semibold text-zinc-700 transition-colors hover:border-paper-300 hover:bg-white"
              >
                <Heading1 className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-pressed={activeLineState.isH2}
                aria-label="Heading 2"
                title="Heading 2 (## )"
                onClick={() => toggleHeadingPrefix(2)}
                className="editor-toolbar-btn inline-flex items-center justify-center rounded border border-transparent px-1.5 text-[11px] font-semibold text-zinc-700 transition-colors hover:border-paper-300 hover:bg-white"
              >
                <Heading2 className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-pressed={activeLineState.isBullet}
                aria-label="Bullet list"
                title="Bullet list (- )"
                onClick={() => toggleListPrefix(false)}
                className="editor-toolbar-btn inline-flex items-center justify-center rounded border border-transparent px-1.5 text-zinc-700 transition-colors hover:border-paper-300 hover:bg-white"
              >
                <List className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-pressed={activeLineState.isNumbered}
                aria-label="Numbered list"
                title="Numbered list (1. )"
                onClick={() => toggleListPrefix(true)}
                className="editor-toolbar-btn inline-flex items-center justify-center rounded border border-transparent px-1.5 text-zinc-700 transition-colors hover:border-paper-300 hover:bg-white"
              >
                <ListOrdered className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>

            <span
              role="separator"
              aria-orientation="vertical"
              className="mx-0.5 h-4 w-px border-r border-paper-300"
            />

            <div role="group" aria-label="Insert structured blocks" className="flex items-center gap-1">
              <button
                ref={tableBtnRef}
                type="button"
                aria-expanded={tablePopoverOpen}
                aria-controls={tablePopId}
                title="Insert Table"
                onClick={() => {
                  syncSelection();
                  setEqPopoverOpen(false);
                  setTablePopoverOpen((v) => !v);
                }}
                className={`editor-toolbar-btn inline-flex items-center gap-1 rounded border px-1.5 text-[11px] font-medium transition-colors ${
                  tablePopoverOpen
                    ? 'border-ink-600 bg-ink-50 text-ink-800'
                    : 'border-paper-300 bg-white text-zinc-700 hover:border-ink-400 hover:text-ink-800'
                }`}
              >
                <Table2 className="h-3 w-3 text-ink-600" aria-hidden="true" />
                <span>+ Table</span>
              </button>

              <button
                ref={eqBtnRef}
                type="button"
                aria-expanded={eqPopoverOpen}
                aria-controls={eqPopId}
                title="Insert Math Equation"
                onClick={() => {
                  syncSelection();
                  setTablePopoverOpen(false);
                  setEqPopoverOpen((v) => !v);
                }}
                className={`editor-toolbar-btn inline-flex items-center gap-1 rounded border px-1.5 text-[11px] font-medium transition-colors ${
                  eqPopoverOpen
                    ? 'border-ink-600 bg-ink-50 text-ink-800'
                    : 'border-paper-300 bg-white text-zinc-700 hover:border-ink-400 hover:text-ink-800'
                }`}
              >
                <Sigma className="h-3 w-3 text-ink-600" aria-hidden="true" />
                <span>+ Eq</span>
              </button>
            </div>

            <span
              role="separator"
              aria-orientation="vertical"
              className="mx-0.5 h-4 w-px border-r border-paper-300"
            />

            <div role="group" aria-label="Clean and format" className="flex items-center gap-1">
              <button
                type="button"
                onClick={handleCleanNotes}
                title="Clean & Auto-Format pasted notes, bullets, and tables"
                className="editor-toolbar-btn inline-flex items-center gap-1 rounded border border-paper-300 bg-white px-1.5 text-[11px] font-medium text-zinc-700 transition-colors hover:border-ink-400 hover:text-ink-800"
              >
                <Wand2 className="h-3 w-3 text-ink-600" aria-hidden="true" />
                <span>Clean</span>
              </button>
              {undoCleanSnapshot !== null && (
                <button
                  type="button"
                  onClick={handleUndoClean}
                  aria-label="Undo clean formatting"
                  title="Undo clean formatting"
                  className="editor-toolbar-btn inline-flex items-center gap-0.5 rounded border border-amber-300 bg-amber-50 px-1.5 text-[10.5px] font-medium text-amber-900 hover:bg-amber-100"
                >
                  <RotateCcw className="h-3 w-3" aria-hidden="true" />
                  <span>Undo</span>
                </button>
              )}
            </div>
          </div>

          {/* Popovers mounted outside toolbar groups */}
          <TableBuilderPopover
            popoverId={tablePopId}
            triggerRef={tableBtnRef}
            open={tablePopoverOpen}
            onOpenChange={setTablePopoverOpen}
            onInsertTable={handleInsertTable}
          />
          <EquationPalettePopover
            popoverId={eqPopId}
            triggerRef={eqBtnRef}
            open={eqPopoverOpen}
            onOpenChange={setEqPopoverOpen}
            onInsertEquation={handleInsertEquation}
            styleProfile={styleProfile}
            presetStyle={presetStyle}
            activeStyleSettings={activeStyleSettings}
          />

          {/* Synchronized Non-Ghosting Syntax-Highlighted Editor */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setEditorDragging(true);
            }}
            onDragLeave={() => setEditorDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setEditorDragging(false);
              handleInputFile(e.dataTransfer.files);
            }}
            className={`relative overflow-hidden rounded-lg border transition-colors duration-150 ${
              editorDragging
                ? 'border-ink-600 bg-ink-50/60'
                : 'border-paper-300 bg-white focus-within:border-ink-600'
            }`}
          >
            {/* Transparent-ink backdrop painting soft tint pills behind detected math, tables & headings */}
            <div
              ref={backdropRef}
              aria-hidden="true"
              className="smart-editor-layer pointer-events-none absolute inset-0 overflow-hidden px-3 py-2.5 text-transparent select-none"
            >
              {analysis.syntaxTokens.map((tok, idx) => {
                if (tok.kind === 'plain') {
                  return <span key={idx}>{tok.text}</span>;
                }
                const pillClass =
                  tok.kind === 'table'
                    ? 'rounded-[3px] bg-emerald-100/75 box-decoration-clone'
                    : tok.kind === 'equation_block'
                    ? 'rounded-[3px] bg-indigo-100/75 box-decoration-clone'
                    : tok.kind === 'equation_inline'
                    ? 'rounded-[3px] bg-sky-100/80 box-decoration-clone'
                    : 'rounded-[3px] bg-amber-100/60 box-decoration-clone';
                return (
                  <span key={idx} className={pillClass}>
                    {tok.text}
                  </span>
                );
              })}
              {markdown.endsWith('\n') ? '\n ' : ''}
            </div>

            <textarea
              ref={textareaRef}
              id={textareaId}
              name="source_markdown"
              value={markdown}
              onChange={(e) => {
                setUndoCleanSnapshot(null);
                onMarkdownChange(e.target.value);
                syncSelection();
              }}
              onScroll={syncBackdropScroll}
              onSelect={syncSelection}
              onKeyUp={syncSelection}
              onClick={syncSelection}
              onKeyDown={(e) => {
                if (
                  (e.metaKey || e.ctrlKey) &&
                  e.key === 'Enter' &&
                  !e.nativeEvent.isComposing &&
                  e.keyCode !== 229
                ) {
                  e.preventDefault();
                  onGenerate?.();
                }
              }}
              rows={10}
              placeholder="Write notes (# Heading, - bullets, | Col | Table |, $E=mc^2$, $$\int_0^\infty...$$), or drop TXT/PDF/Image..."
              className="smart-editor-layer relative z-10 block w-full resize-y rounded-lg bg-transparent px-3 py-2.5 text-zinc-900 placeholder:text-zinc-400 focus:outline-none"
            />
            {isParsing && (
              <div className="relative z-20 flex items-center gap-2 border-t border-paper-200 bg-paper-50 px-3 py-1.5 text-[11px] text-ink-700">
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                <span>Extracting layout-aware Markdown…</span>
              </div>
            )}
          </div>

          {/* Detected Structure Badges + Live Stats / Status */}
          <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10.5px] text-zinc-500">
            <div className="flex flex-wrap items-center gap-1">
              {analysis.tables.length > 0 && (
                <button
                  type="button"
                  onClick={() => handleJumpToStructure('table')}
                  title="Jump to detected table in editor"
                  className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-800 hover:bg-emerald-100"
                >
                  <Table2 className="h-2.5 w-2.5" aria-hidden="true" />
                  <span>
                    {analysis.tables.length} {analysis.tables.length === 1 ? 'Table' : 'Tables'}
                    {analysis.tables.length === 1
                      ? ` (${analysis.tables[0].cols}×${analysis.tables[0].rows + 1})`
                      : ''}
                  </span>
                </button>
              )}
              {totalEqCount > 0 && (
                <button
                  type="button"
                  onClick={() => handleJumpToStructure('eq')}
                  title="Jump to detected equation in editor"
                  className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-800 hover:bg-indigo-100"
                >
                  <Sigma className="h-2.5 w-2.5" aria-hidden="true" />
                  <span>
                    {totalEqCount} {totalEqCount === 1 ? 'Equation' : 'Equations'}
                  </span>
                </button>
              )}
              {analysis.tables.length === 0 && totalEqCount === 0 && (
                <span className="inline-flex items-center gap-1">
                  <FileText className="h-3 w-3 text-zinc-400" aria-hidden="true" />
                  <span>
                    <code className="font-mono text-zinc-700">$math$</code> ·{' '}
                    <code className="font-mono text-zinc-700">| table |</code> ·{' '}
                    <code className="font-mono text-zinc-700">==mark==</code>
                  </span>
                </span>
              )}
            </div>
            <span className="hidden sm:inline font-mono text-[10px] text-zinc-400">⌘↵ Render</span>
          </div>

          <p role="status" className="visually-hidden">
            {editorStatusMsg}
          </p>
          {editorStatusMsg && (
            <p className="text-[10.5px] font-medium text-ink-700">{editorStatusMsg}</p>
          )}

          {parseMeta?.warnings?.length > 0 && (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] text-amber-800">
              {parseMeta.warnings[0]}
            </p>
          )}
        </div>
      </section>

      {/* 2. Handwriting Reference Profile Selector */}
      <section aria-label="Handwriting reference profile" className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Handwriting Profile
          </span>
          <button
            type="button"
            onClick={onOpenCalibration}
            className="text-[11px] font-medium text-ink-600 underline decoration-ink-200 underline-offset-2 transition-colors hover:text-ink-800"
          >
            Calibration Sheet
          </button>
        </div>

        {/* Baseline Preset Selector */}
        <div className="grid grid-cols-2 gap-1.5">
          {(presetOptions?.length ? presetOptions : FALLBACK_STYLES).map((opt) => {
            const active =
              styleProfile?.mode_detected === 'preset' && presetStyle === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                aria-pressed={active}
                onClick={() => onSelectPreset(opt.id)}
                className={`rounded-lg border px-2.5 py-1.5 text-left text-[11px] font-medium transition-all duration-150 active:scale-[0.98] ${
                  active
                    ? 'border-ink-600 bg-ink-50 text-ink-900 shadow-sm'
                    : 'border-paper-300 bg-white text-zinc-700 hover:bg-paper-50'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {/* Handwriting Reference Image Dropzone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setStyleDragging(true);
          }}
          onDragLeave={() => setStyleDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setStyleDragging(false);
            handleSampleFile(e.dataTransfer.files);
          }}
          className={`space-y-2.5 rounded-lg border border-dashed p-3 transition-all duration-150 ${
            styleDragging ? 'border-ink-600 bg-ink-50/70 scale-[0.995]' : 'border-paper-300 bg-paper-50/60'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-zinc-900">
                Clone Personal Handwriting
              </p>
              <p className="text-[11px] text-zinc-500">
                Photo of handwritten notes or calibration sheet
              </p>
            </div>

            <button
              type="button"
              disabled={isAnalyzing}
              onClick={() => styleFileInputRef.current?.click()}
              className="inline-flex min-h-[30px] shrink-0 items-center gap-1.5 rounded-lg bg-zinc-900 px-2.5 py-1 text-[11px] font-medium text-white transition-all duration-150 hover:bg-zinc-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
            >
              {isAnalyzing ? (
                <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
              ) : (
                <Upload className="h-3 w-3" aria-hidden="true" />
              )}
              <span>{isAnalyzing ? 'Analyzing…' : 'Upload'}</span>
            </button>
            <input
              ref={styleFileInputRef}
              type="file"
              multiple
              accept="image/png,image/jpeg,image/webp,application/pdf,.pdf"
              tabIndex={-1}
              aria-hidden="true"
              className="hidden"
              onChange={(e) => handleFileInputChange(e, handleSampleFile, true)}
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor={modeSelectId} className="block text-[10px] font-medium text-zinc-600">
                Detection Mode
              </label>
              <select
                id={modeSelectId}
                value={sampleMode}
                onChange={(e) => setSampleMode(e.target.value)}
                className="mt-0.5 w-full rounded-md border border-paper-300 bg-white px-2 py-1 text-[11px] text-zinc-800"
              >
                <option value="auto">Auto-detect</option>
                <option value="calibration">Calibration Grid</option>
                <option value="freeform">Freeform Note</option>
              </select>
            </div>
            <div>
              <label htmlFor={transcriptId} className="block text-[10px] font-medium text-zinc-600">
                Transcript (Optional)
              </label>
              <input
                id={transcriptId}
                type="text"
                value={transcript}
                onChange={(e) => setTranscript(e.target.value)}
                placeholder="quick brown fox..."
                className="mt-0.5 w-full rounded-md border border-paper-300 bg-white px-2 py-1 text-[11px] text-zinc-900 placeholder:text-zinc-400"
              />
            </div>
          </div>

          {lastSampleFiles.length > 0 && (
            <div className="flex items-center justify-between gap-2 border-t border-paper-200 pt-2">
              <span className="truncate text-[11px] text-zinc-600">
                <strong className="font-medium text-zinc-800">
                  {lastSampleFiles.length === 1
                    ? lastSampleFiles[0].name
                    : `${lastSampleFiles.length} calibration files`}
                </strong>
              </span>
              <button
                type="button"
                disabled={isAnalyzing}
                onClick={async () => {
                  try {
                    await onAnalyzeFile(lastSampleFiles, sampleMode, transcript);
                  } catch {
                    // Error banner is handled in App state
                  }
                }}
                className="shrink-0 rounded-md border border-ink-200 bg-ink-50 px-2 py-0.5 text-[11px] font-medium text-ink-800 transition-all duration-150 hover:bg-ink-100 active:scale-[0.98] disabled:opacity-50"
              >
                {isAnalyzing ? 'Extracting…' : 'Extract Style'}
              </button>
            </div>
          )}
        </div>

        {/* Active Profile Telemetry Summary */}
        {styleProfile && (
          <div className="space-y-2 rounded-lg border border-paper-200 bg-white p-2.5 transition-all duration-200">
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-1.5">
                <span
                  className="inline-block h-3.5 w-3.5 shrink-0 rounded-full border border-zinc-300"
                  style={{ backgroundColor: styleProfile.ink_hex }}
                  title={`Primary ink: ${styleProfile.ink_hex}`}
                  aria-hidden="true"
                />
                {styleProfile.ink_bleed_hex && (
                  <span
                    className="-ml-2 inline-block h-2.5 w-2.5 shrink-0 rounded-full border border-white"
                    style={{ backgroundColor: styleProfile.ink_bleed_hex }}
                    title={`Edge bleed: ${styleProfile.ink_bleed_hex}`}
                    aria-hidden="true"
                  />
                )}
                <span className="truncate text-xs font-semibold text-zinc-900">
                  {styleProfile.name}
                </span>
              </div>

              <div className="flex shrink-0 items-center gap-1.5">
                <span className="rounded-full bg-paper-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-zinc-600">
                  {styleProfile.mode_detected}
                </span>
                <a
                  href={getExportFontUrl(styleProfile.style_id)}
                  download={`handwrite_a4_${styleProfile.style_id}.ttf`}
                  className="inline-flex items-center gap-1 rounded border border-paper-300 bg-paper-50 px-1.5 py-0.5 text-[10px] font-semibold text-ink-700 transition-colors hover:bg-ink-50"
                >
                  <Download className="h-2.5 w-2.5" aria-hidden="true" />
                  .TTF
                </a>
              </div>
            </div>

            <dl className="grid grid-cols-4 gap-1.5 text-center">
              <div className="rounded bg-paper-50 px-1 py-1">
                <dt className="text-[9.5px] text-zinc-500">Slant</dt>
                <dd className="font-mono text-[11px] font-semibold text-zinc-800">
                  {styleProfile.slant_angle_deg}°
                </dd>
              </div>
              <div className="rounded bg-paper-50 px-1 py-1">
                <dt className="text-[9.5px] text-zinc-500">Nib</dt>
                <dd className="font-mono text-[11px] font-semibold text-zinc-800">
                  {styleProfile.stroke_width_px}px
                </dd>
              </div>
              <div className="rounded bg-paper-50 px-1 py-1">
                <dt className="text-[9.5px] text-zinc-500">Cursive</dt>
                <dd className="font-mono text-[11px] font-semibold text-zinc-800">
                  {Math.round(styleProfile.cursive_index * 100)}%
                </dd>
              </div>
              <div className="rounded bg-paper-50 px-1 py-1">
                <dt className="text-[9.5px] text-zinc-500">Glyphs</dt>
                <dd className="font-mono text-[11px] font-semibold text-zinc-800">
                  {styleProfile.extracted_glyph_count}/{styleProfile.total_target_glyphs}
                </dd>
              </div>
            </dl>

            {styleProfile.preview_strip_b64 && (
              <div className="overflow-hidden rounded border border-paper-200 bg-paper-50">
                <img
                  src={styleProfile.preview_strip_b64}
                  alt="Preview strip of extracted handwriting strokes and characters"
                  className="block h-10 w-full object-contain"
                />
              </div>
            )}

            {styleProfile.warnings?.length > 0 && (
              <p className="text-[11px] text-amber-700">{styleProfile.warnings[0]}</p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
