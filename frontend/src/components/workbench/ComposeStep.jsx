import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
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
import { analyzeNotesMarkdown } from '../../utils/notesAnalysis.js';
import { cleanAndFormatNotes } from '../../utils/notesFormatter.js';
import EquationPalettePopover from '../editor/EquationPalettePopover.jsx';
import TableBuilderPopover from '../editor/TableBuilderPopover.jsx';

const SOURCE_MODES = [
  { id: 'text', label: 'Write & Samples', icon: Type },
  { id: 'pdf', label: 'Import PDF', icon: FileType2 },
  { id: 'image', label: 'Image OCR', icon: ImageIcon },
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
 * Step 1: Compose Notes — spacious Smart Notes Editor with formatting toolbar,
 * anchored Table Builder & Math Palette popovers, Clean/Auto-Format + Undo,
 * clickable Table/Equation badges, quick sample starters, and PDF/Image OCR import.
 */
export default function ComposeStep({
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
}) {
  const [inputTab, setInputTab] = useState('text');
  const [editorDragging, setEditorDragging] = useState(false);
  const [pdfDragging, setPdfDragging] = useState(false);
  const [imageDragging, setImageDragging] = useState(false);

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

  const tabRefs = useRef([]);
  const toolbarRef = useRef(null);
  const tableBtnRef = useRef(null);
  const eqBtnRef = useRef(null);
  const textareaRef = useRef(null);
  const backdropRef = useRef(null);
  const textFileInputRef = useRef(null);
  const pdfFileInputRef = useRef(null);
  const imageFileInputRef = useRef(null);
  const savedInsertRangeRef = useRef({ start: 0, end: 0 });
  const jumpIdxRef = useRef({ table: 0, eq: 0 });

  const analysis = useMemo(
    () => analyzeNotesMarkdown(markdown, globalSettings),
    [markdown, globalSettings]
  );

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
    const lineNum = markdown.slice(0, item.start).split('\n').length - 1;
    const lineHeightPx = 21.1;
    el.scrollTop = Math.max(0, lineNum * lineHeightPx - 48);
    syncBackdropScroll();
    syncSelection();
  };

  const handleInputFile = async (files) => {
    const file = files?.[0];
    if (!file) return;
    await onParseFile(file);
  };

  const handleFileInputChange = (e, handler) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) handler([file]);
  };

  const handleTabKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % SOURCE_MODES.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + SOURCE_MODES.length) % SOURCE_MODES.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = SOURCE_MODES.length - 1;

    if (nextIdx !== null) {
      e.preventDefault();
      setInputTab(SOURCE_MODES[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  const totalEqCount = analysis.blockEquations.length + analysis.inlineEquations.length;

  return (
    <div className="flex flex-1 min-h-0 flex-col gap-3 p-4">
      {/* Input Mode Selector + Live Counts */}
      <div className="shrink-0 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-600">
            Source &amp; Import
          </span>
          <span className="rounded-full border border-paper-300 bg-white px-2.5 py-0.5 font-mono text-[10.5px] font-medium text-zinc-700 tabular-nums">
            {analysis.wordCount} {analysis.wordCount === 1 ? 'word' : 'words'} · ~{analysis.estimatedPages}{' '}
            A4 {analysis.estimatedPages === 1 ? 'pg' : 'pgs'}
          </span>
        </div>

        <div
          role="tablist"
          aria-label="Input source format"
          className="grid grid-cols-3 rounded-xl border border-paper-300 bg-paper-200/75 p-0.5"
        >
          {SOURCE_MODES.map((tab, idx) => {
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
                className={`studio-tab-horizontal inline-flex min-h-[32px] items-center justify-center gap-1.5 rounded-lg px-2 py-1 text-[11.5px] font-medium transition-colors duration-150 ${
                  selected
                    ? 'bg-white text-ink-800 shadow-sm'
                    : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate">{tab.label}</span>
              </button>
            );
          })}
        </div>

        {/* Context Bar for Samples / PDF / Image OCR */}
        <div>
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-text`}
            hidden={inputTab !== 'text'}
            className="studio-tabpanel"
          >
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  onClick={onLoadStemSample}
                  title="Load sample note with heading, inline math, block integral, and 4x5 table"
                  className="inline-flex min-h-[28px] items-center gap-1 rounded-lg border border-ink-200 bg-ink-50 px-2.5 py-1 text-[11px] font-semibold text-ink-800 transition-colors hover:bg-ink-100 active:scale-[0.98]"
                >
                  <Sparkles className="h-3 w-3 text-ink-600" aria-hidden="true" />
                  STEM + Table
                </button>
                <button
                  type="button"
                  onClick={onLoadSampleNote}
                  className="inline-flex min-h-[28px] items-center gap-1 rounded-lg border border-paper-300 bg-white px-2.5 py-1 text-[11px] font-medium text-zinc-700 transition-colors hover:bg-paper-50 active:scale-[0.98]"
                >
                  English
                </button>
                <button
                  type="button"
                  onClick={onLoadHebrewSample}
                  className="inline-flex min-h-[28px] items-center gap-1 rounded-lg border border-paper-300 bg-white px-2.5 py-1 text-[11px] font-medium text-zinc-700 transition-colors hover:bg-paper-50 active:scale-[0.98]"
                >
                  Hebrew RTL
                </button>
              </div>

              <button
                type="button"
                disabled={isParsing}
                onClick={() => textFileInputRef.current?.click()}
                className="inline-flex min-h-[28px] items-center gap-1 rounded-lg border border-paper-300 bg-white px-2.5 py-1 text-[11px] font-medium text-zinc-700 transition-colors hover:bg-paper-50 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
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
              className={`rounded-xl border border-dashed p-3 transition-all duration-150 ${
                pdfDragging ? 'border-ink-600 bg-ink-50 scale-[0.995]' : 'border-paper-300 bg-white'
              }`}
            >
              <div className="flex items-center justify-between gap-2.5">
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-zinc-900">Import PDF Document</p>
                  <p className="text-[11px] text-zinc-600">
                    Extracts headings, tables, lists, and prose into the editor below.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isParsing}
                  onClick={() => pdfFileInputRef.current?.click()}
                  className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-lg bg-ink-700 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-ink-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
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
              className={`space-y-2.5 rounded-xl border border-dashed p-3 transition-all duration-150 ${
                imageDragging ? 'border-ink-600 bg-ink-50 scale-[0.995]' : 'border-paper-300 bg-white'
              }`}
            >
              <div className="flex items-center justify-between gap-2.5">
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-zinc-900">Extract Notes from Image</p>
                  <p className="text-[11px] text-zinc-600">
                    Runs OCR on printed slides, tables, equations, or photos.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isParsing}
                  onClick={() => imageFileInputRef.current?.click()}
                  className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-lg bg-ink-700 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-ink-800 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55"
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
                <label htmlFor={ocrSelectId} className="text-[11px] font-medium text-zinc-700">
                  OCR Engine
                </label>
                <select
                  id={ocrSelectId}
                  value={ocrProvider}
                  onChange={(e) => onOcrProviderChange(e.target.value)}
                  className="rounded-lg border border-paper-300 bg-paper-50 px-2.5 py-1 text-[11px] text-zinc-800"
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
      </div>

      {/* Full-Height Smart Notes Editor */}
      <div className="flex min-h-[280px] flex-1 flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor={textareaId} className="text-[11px] font-semibold uppercase tracking-wider text-zinc-600">
            Notes &amp; Markdown
          </label>
          {parseMeta && (
            <span className="truncate rounded-full border border-paper-300 bg-white px-2.5 py-0.5 text-[10.5px] font-medium text-zinc-700">
              {parseMeta.source_type.toUpperCase()} ({parseMeta.page_count}p · {parseMeta.ocr_engine_used})
            </span>
          )}
        </div>

        {/* Accessible Formatting Toolbar */}
        <div
          ref={toolbarRef}
          role="toolbar"
          focusgroup="toolbar wrap"
          aria-label="Smart notes formatting"
          aria-controls={textareaId}
          className="flex flex-wrap items-center gap-1 rounded-xl border border-paper-300 bg-white p-1 shadow-2xs"
        >
          <div role="group" aria-label="Headings and lists" className="flex items-center gap-0.5">
            <button
              type="button"
              aria-pressed={activeLineState.isH1}
              aria-label="Heading 1"
              title="Heading 1 (# )"
              onClick={() => toggleHeadingPrefix(1)}
              className="editor-toolbar-btn inline-flex items-center justify-center rounded-md border border-transparent px-1.5 text-zinc-700 transition-colors hover:border-paper-300 hover:bg-paper-50"
            >
              <Heading1 className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-pressed={activeLineState.isH2}
              aria-label="Heading 2"
              title="Heading 2 (## )"
              onClick={() => toggleHeadingPrefix(2)}
              className="editor-toolbar-btn inline-flex items-center justify-center rounded-md border border-transparent px-1.5 text-zinc-700 transition-colors hover:border-paper-300 hover:bg-paper-50"
            >
              <Heading2 className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-pressed={activeLineState.isBullet}
              aria-label="Bullet list"
              title="Bullet list (- )"
              onClick={() => toggleListPrefix(false)}
              className="editor-toolbar-btn inline-flex items-center justify-center rounded-md border border-transparent px-1.5 text-zinc-700 transition-colors hover:border-paper-300 hover:bg-paper-50"
            >
              <List className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-pressed={activeLineState.isNumbered}
              aria-label="Numbered list"
              title="Numbered list (1. )"
              onClick={() => toggleListPrefix(true)}
              className="editor-toolbar-btn inline-flex items-center justify-center rounded-md border border-transparent px-1.5 text-zinc-700 transition-colors hover:border-paper-300 hover:bg-paper-50"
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
              className={`editor-toolbar-btn inline-flex items-center gap-1 rounded-md border px-2 text-[11px] font-medium transition-colors ${
                tablePopoverOpen
                  ? 'border-ink-600 bg-ink-50 text-ink-800'
                  : 'border-paper-300 bg-paper-50 text-zinc-700 hover:border-ink-400 hover:text-ink-800'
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
              className={`editor-toolbar-btn inline-flex items-center gap-1 rounded-md border px-2 text-[11px] font-medium transition-colors ${
                eqPopoverOpen
                  ? 'border-ink-600 bg-ink-50 text-ink-800'
                  : 'border-paper-300 bg-paper-50 text-zinc-700 hover:border-ink-400 hover:text-ink-800'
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
              className="editor-toolbar-btn inline-flex items-center gap-1 rounded-md border border-paper-300 bg-paper-50 px-2 text-[11px] font-medium text-zinc-700 transition-colors hover:border-ink-400 hover:text-ink-800"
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
                className="editor-toolbar-btn inline-flex items-center gap-1 rounded-md border border-vermilion-200 bg-vermilion-50 px-2 text-[11px] font-medium text-vermilion-700 hover:bg-vermilion-100"
              >
                <RotateCcw className="h-3 w-3" aria-hidden="true" />
                <span>Undo</span>
              </button>
            )}
          </div>
        </div>

        {/* Top-Layer Anchored Popovers */}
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

        {/* Synchronized Non-Ghosting Highlighted Editor Container */}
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
          className={`relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border transition-colors duration-150 ${
            editorDragging
              ? 'border-ink-600 bg-ink-50/70'
              : 'border-paper-300 bg-white focus-within:border-ink-600'
          }`}
        >
          <div className="relative flex-1 min-h-0">
            <div
              ref={backdropRef}
              aria-hidden="true"
              className="smart-editor-layer pointer-events-none absolute inset-0 overflow-hidden px-3.5 py-3 text-transparent select-none"
            >
              {analysis.syntaxTokens.map((tok, idx) => {
                if (tok.kind === 'plain') {
                  return <span key={idx}>{tok.text}</span>;
                }
                const pillClass =
                  tok.kind === 'table'
                    ? 'rounded-[3px] bg-emerald-100/80 box-decoration-clone'
                    : tok.kind === 'equation_block'
                    ? 'rounded-[3px] bg-indigo-100/80 box-decoration-clone'
                    : tok.kind === 'equation_inline'
                    ? 'rounded-[3px] bg-sky-100/80 box-decoration-clone'
                    : 'rounded-[3px] bg-amber-100/65 box-decoration-clone';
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
              placeholder="Write notes (# Heading, - bullets, | Col | Table |, $E=mc^2$, $$\int_0^\infty...$$), or drop TXT/PDF/Image..."
              className="smart-editor-layer relative z-10 block h-full w-full resize-none bg-transparent px-3.5 py-3 text-zinc-900 placeholder:text-zinc-400 focus:outline-none"
            />
          </div>

          {isParsing && (
            <div className="relative z-20 flex shrink-0 items-center gap-2 border-t border-paper-200 bg-paper-50 px-3 py-1.5 text-[11px] text-ink-700">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              <span>Extracting layout-aware Markdown…</span>
            </div>
          )}
        </div>

        {/* Detected Structure Badges + Shortcut Footer */}
        <div className="shrink-0 space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px] text-zinc-600">
            <div className="flex flex-wrap items-center gap-1.5">
              {analysis.tables.length > 0 && (
                <button
                  type="button"
                  onClick={() => handleJumpToStructure('table')}
                  title="Jump to detected table in editor"
                  className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[10.5px] font-medium text-emerald-800 hover:bg-emerald-100"
                >
                  <Table2 className="h-3 w-3" aria-hidden="true" />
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
                  className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-[10.5px] font-medium text-indigo-800 hover:bg-indigo-100"
                >
                  <Sigma className="h-3 w-3" aria-hidden="true" />
                  <span>
                    {totalEqCount} {totalEqCount === 1 ? 'Equation' : 'Equations'}
                  </span>
                </button>
              )}
              {analysis.tables.length === 0 && totalEqCount === 0 && (
                <span className="inline-flex items-center gap-1 text-[10.5px] text-zinc-500">
                  <FileText className="h-3 w-3 text-zinc-400" aria-hidden="true" />
                  <span>
                    <code className="font-mono text-zinc-700">$math$</code> ·{' '}
                    <code className="font-mono text-zinc-700">| table |</code> ·{' '}
                    <code className="font-mono text-zinc-700">==mark==</code>
                  </span>
                </span>
              )}
            </div>
            <span className="font-mono text-[10.5px] text-zinc-500">⌘↵ Render</span>
          </div>

          <p role="status" className="visually-hidden">
            {editorStatusMsg}
          </p>
          {editorStatusMsg && (
            <p className="text-[11px] font-medium text-ink-700">{editorStatusMsg}</p>
          )}

          {parseMeta?.warnings?.length > 0 && (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
              {parseMeta.warnings[0]}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
