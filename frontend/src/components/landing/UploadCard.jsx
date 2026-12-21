import { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileCode2,
  FileText,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Trash2,
  Type,
  UploadCloud,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { resolveApiUrl } from '../../api/client.js';
import {
  ACCEPT_ATTR,
  ACCEPTED_EXTENSIONS,
  MAX_UPLOAD_BYTES,
  MAX_UPLOAD_MB,
} from '../../content/landing.js';
import { useStudioHandoff } from '../../context/StudioHandoffContext.jsx';

const IMAGE_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp']);
const TEXT_EXTENSIONS = new Set(['.txt', '.md', '.markdown']);

const TEXT_PLACEHOLDER = `# Lecture 4: Wave Optics

- Snell's law: n1 sin(theta_1) = n2 sin(theta_2)
- Constructive interference occurs when path difference = m * lambda.

> Remember to show units in the final answer.`;

function getFileExtension(name = '') {
  const idx = name.lastIndexOf('.');
  return idx >= 0 ? name.slice(idx).toLowerCase() : '';
}

function getFileKind(name = '') {
  const ext = getFileExtension(name);
  if (IMAGE_EXTENSIONS.has(ext)) return 'image';
  if (TEXT_EXTENSIONS.has(ext)) return 'text';
  if (ext === '.pdf') return 'pdf';
  return 'unknown';
}

function formatFileSize(bytes) {
  if (!Number.isFinite(bytes)) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function countWords(text = '') {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

/**
 * Interactive "Convert Your Notes" card overlapping the Hero's bottom edge.
 * Supports two modes (Upload Document & Type / Paste Text), client-side staged
 * file previews (image thumbnail, text snippet, structured PDF card), explicit
 * Submit handoff to /studio, and inline validation/retry states.
 */
export default function UploadCard() {
  const navigate = useNavigate();
  const { queueFile, queueText } = useStudioHandoff();

  const fileInputRef = useRef(null);
  const uploadTabRef = useRef(null);
  const textTabRef = useRef(null);
  const titleId = useId();
  const uploadTabId = useId();
  const textTabId = useId();
  const uploadPanelId = useId();
  const textPanelId = useId();
  const textareaId = useId();
  const statusId = useId();

  const [mode, setMode] = useState('upload'); // 'upload' | 'text'
  const [dragging, setDragging] = useState(false);

  const [stagedFile, setStagedFile] = useState(null);
  const [imagePreviewUrl, setImagePreviewUrl] = useState(null);
  const [imageDims, setImageDims] = useState(null);
  const [textPreview, setTextPreview] = useState(null); // { lines, extraLines, wordCount, totalLines }
  const [textReadError, setTextReadError] = useState('');

  const [typedText, setTypedText] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorState, setErrorState] = useState(null); // { kind: 'wrong_type' | 'too_large' | 'unreachable', message }

  const stagedKind = stagedFile ? getFileKind(stagedFile.name) : null;
  const stagedExtLabel = stagedFile
    ? getFileExtension(stagedFile.name).replace('.', '').toUpperCase() || 'FILE'
    : '';

  const typedStats = useMemo(
    () => ({
      words: countWords(typedText),
      chars: typedText.length,
    }),
    [typedText]
  );

  // Build and revoke client-side image preview URL safely
  useEffect(() => {
    setImageDims(null);
    if (!stagedFile || getFileKind(stagedFile.name) !== 'image') {
      setImagePreviewUrl(null);
      return undefined;
    }
    const url = URL.createObjectURL(stagedFile);
    setImagePreviewUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [stagedFile]);

  // Read client-side text/Markdown preview (first 7 lines + word count)
  useEffect(() => {
    setTextReadError('');
    if (!stagedFile || getFileKind(stagedFile.name) !== 'text') {
      setTextPreview(null);
      return undefined;
    }
    let active = true;
    stagedFile
      .text()
      .then((content) => {
        if (!active) return;
        const normalized = content.replace(/\r\n/g, '\n');
        const allLines = normalized.split('\n');
        const previewLimit = 7;
        const lines = allLines.slice(0, previewLimit);
        const extraLines = Math.max(0, allLines.length - previewLimit);
        setTextPreview({
          lines,
          extraLines,
          totalLines: allLines.length,
          wordCount: countWords(normalized),
          isEmpty: !normalized.trim(),
        });
      })
      .catch(() => {
        if (!active) return;
        setTextPreview(null);
        setTextReadError('Could not read a local text preview, but the file is still ready to submit.');
      });
    return () => {
      active = false;
    };
  }, [stagedFile]);

  const handleFileSelection = (file) => {
    if (!file) return;
    const ext = getFileExtension(file.name);
    if (!ACCEPTED_EXTENSIONS.includes(ext)) {
      setErrorState({
        kind: 'wrong_type',
        message: `Unsupported file type${ext ? ` (${ext})` : ''}. Upload .txt, .md, .markdown, .pdf, .png, .jpg, .jpeg, or .webp.`,
      });
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setErrorState({
        kind: 'too_large',
        message: `${file.name} is ${formatFileSize(file.size)}, which exceeds the ${MAX_UPLOAD_MB} MB limit.`,
      });
      return;
    }
    setErrorState(null);
    setStagedFile(file);
  };

  const handleRemoveFile = () => {
    setStagedFile(null);
    setErrorState(null);
    setImageDims(null);
    setTextPreview(null);
    setTextReadError('');
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer?.files?.[0];
    if (file) {
      setMode('upload');
      handleFileSelection(file);
    }
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    if (!isSubmitting && !dragging) {
      setDragging(true);
    }
  };

  const handleDragLeave = (e) => {
    if (!e.currentTarget.contains(e.relatedTarget)) {
      setDragging(false);
    }
  };

  const handleInputChange = (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) handleFileSelection(file);
  };

  const handleTabKeyDown = (e) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const nextMode = mode === 'upload' ? 'text' : 'upload';
      setMode(nextMode);
      setErrorState(null);
      (nextMode === 'upload' ? uploadTabRef : textTabRef).current?.focus();
    } else if (e.key === 'Home') {
      e.preventDefault();
      setMode('upload');
      setErrorState(null);
      uploadTabRef.current?.focus();
    } else if (e.key === 'End') {
      e.preventDefault();
      setMode('text');
      setErrorState(null);
      textTabRef.current?.focus();
    }
  };

  const submitStagedFile = async () => {
    if (!stagedFile || isSubmitting) return;
    setIsSubmitting(true);
    setErrorState(null);

    const ctrl = new AbortController();
    const timeoutId = setTimeout(() => ctrl.abort(), 6000);
    try {
      const res = await fetch(resolveApiUrl('/api/health'), { signal: ctrl.signal });
      if (!res.ok) {
        throw new Error(`Health check returned status ${res.status}`);
      }
      queueFile(stagedFile);
      navigate('/studio');
    } catch (err) {
      setErrorState({
        kind: 'unreachable',
        message:
          err?.name === 'AbortError'
            ? 'The backend server timed out before responding.'
            : 'Could not reach the backend server to parse your file.',
      });
    } finally {
      clearTimeout(timeoutId);
      setIsSubmitting(false);
    }
  };

  const handleSubmit = () => {
    if (mode === 'text') {
      if (!typedText.trim() || isSubmitting) return;
      queueText(typedText);
      navigate('/studio');
      return;
    }
    submitStagedFile();
  };

  const canSubmit =
    !isSubmitting && (mode === 'upload' ? Boolean(stagedFile) : Boolean(typedText.trim()));

  return (
    <div className="relative z-10 -mt-12 px-4 sm:-mt-14 sm:px-6 lg:px-8">
      <div
        role="region"
        aria-labelledby={titleId}
        className="surface-darkroom mx-auto max-w-3xl rounded-2xl border border-darkroom-700 bg-darkroom-850 p-4 text-darkroom-100 shadow-[0_24px_60px_-20px_rgba(8,11,18,0.72)] sm:p-6"
      >
        {/* Top Header & Dual-Mode Segmented Toggle */}
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <h2
              id={titleId}
              className="font-serif text-xl font-semibold tracking-tight text-white sm:text-2xl"
            >
              Convert your notes
            </h2>
            <p className="mt-0.5 text-sm text-darkroom-400">
              Preview your file or draft text here, then submit to the Studio.
            </p>
          </div>

          <div
            role="tablist"
            aria-label="Input method"
            className="relative grid w-full shrink-0 grid-cols-2 rounded-xl border border-darkroom-700 bg-darkroom-900 p-1 sm:w-auto sm:min-w-[304px]"
          >
            {/* Animated sliding active pill */}
            <span
              aria-hidden="true"
              className={`pointer-events-none absolute inset-y-1 left-1 w-[calc(50%-4px)] rounded-lg bg-cobalt-600 shadow-sm transition-transform duration-200 ease-out ${
                mode === 'text' ? 'translate-x-full' : 'translate-x-0'
              }`}
            />

            <button
              ref={uploadTabRef}
              id={uploadTabId}
              type="button"
              role="tab"
              aria-selected={mode === 'upload'}
              aria-controls={uploadPanelId}
              tabIndex={mode === 'upload' ? 0 : -1}
              onClick={() => {
                setMode('upload');
                setErrorState(null);
              }}
              onKeyDown={handleTabKeyDown}
              className={`relative z-10 inline-flex min-h-[36px] items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-xs font-semibold transition-colors duration-200 ${
                mode === 'upload' ? 'text-white' : 'text-darkroom-300 hover:text-white'
              }`}
            >
              <UploadCloud className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>Upload Document</span>
            </button>

            <button
              ref={textTabRef}
              id={textTabId}
              type="button"
              role="tab"
              aria-selected={mode === 'text'}
              aria-controls={textPanelId}
              tabIndex={mode === 'text' ? 0 : -1}
              onClick={() => {
                setMode('text');
                setErrorState(null);
              }}
              onKeyDown={handleTabKeyDown}
              className={`relative z-10 inline-flex min-h-[36px] items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-xs font-semibold transition-colors duration-200 ${
                mode === 'text' ? 'text-white' : 'text-darkroom-300 hover:text-white'
              }`}
            >
              <Type className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>Type / Paste Text</span>
            </button>
          </div>
        </div>

        {/* Hidden shared file input */}
        <input
          ref={fileInputRef}
          type="file"
          accept={ACCEPT_ATTR}
          tabIndex={-1}
          aria-hidden="true"
          className="hidden"
          onChange={handleInputChange}
        />

        {/* Panel 1: Upload Document (Dropzone or Staged Preview) */}
        <div
          id={uploadPanelId}
          role="tabpanel"
          aria-labelledby={uploadTabId}
          hidden={mode !== 'upload'}
          className="mt-5"
        >
          {!stagedFile ? (
            <div
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              className={`tow-card-fade flex min-h-[164px] flex-col items-center justify-center rounded-xl border-2 border-dashed px-5 py-5 text-center transition-[border-color,background-color,transform] duration-200 ease-out ${
                dragging
                  ? 'scale-[1.006] border-cobalt-400 bg-cobalt-600/10 ring-2 ring-cobalt-500/30'
                  : 'border-darkroom-600 bg-darkroom-900/70 hover:border-cobalt-500/60'
              }`}
            >
              <span className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-cobalt-500/35 bg-cobalt-600/15 text-cobalt-300">
                <UploadCloud className="h-5 w-5" aria-hidden="true" />
              </span>
              <p className="mt-3 text-sm font-semibold text-white">
                {dragging ? 'Drop your file to preview it' : 'Drag & drop your notes here'}
              </p>
              <p className="mt-1 text-xs text-darkroom-400">
                or choose a file from your device
              </p>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => fileInputRef.current?.click()}
                className="mt-4 inline-flex min-h-[38px] items-center justify-center gap-2 rounded-lg border border-darkroom-600 bg-darkroom-800 px-4 py-2 text-xs font-semibold text-darkroom-100 transition-[background-color,border-color,transform] duration-150 hover:border-cobalt-400/70 hover:bg-darkroom-700 hover:text-white active:scale-[0.98]"
              >
                <UploadCloud className="h-3.5 w-3.5 text-cobalt-300" aria-hidden="true" />
                <span>Select File</span>
              </button>
              <p className="mt-4 font-mono text-[11px] text-darkroom-400">
                .txt · .md · .markdown · .pdf · .png · .jpg · .jpeg · .webp — Max {MAX_UPLOAD_MB} MB
              </p>
            </div>
          ) : (
            <div
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              className={`tow-card-fade rounded-xl border bg-darkroom-900/80 p-4 transition-[border-color,background-color] duration-200 sm:p-5 ${
                dragging ? 'border-cobalt-400 bg-cobalt-600/10' : 'border-darkroom-700'
              }`}
            >
              {/* Preview Body by File Type */}
              {stagedKind === 'image' && (
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                  <div className="flex h-36 w-full shrink-0 items-center justify-center overflow-hidden rounded-lg border border-darkroom-700 bg-darkroom-950/90 p-2 sm:w-44">
                    {imagePreviewUrl ? (
                      <img
                        src={imagePreviewUrl}
                        alt={`Preview of ${stagedFile.name}`}
                        onLoad={(e) => {
                          setImageDims({
                            width: e.currentTarget.naturalWidth,
                            height: e.currentTarget.naturalHeight,
                          });
                        }}
                        className="max-h-full max-w-full rounded object-contain"
                      />
                    ) : (
                      <ImageIcon className="h-8 w-8 text-darkroom-400" aria-hidden="true" />
                    )}
                  </div>
                  <div className="min-w-0 flex-1 space-y-2 text-left">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1 rounded-md border border-cobalt-500/35 bg-cobalt-600/15 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-cobalt-300">
                        <ImageIcon className="h-3 w-3" aria-hidden="true" />
                        {stagedExtLabel}
                      </span>
                      <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10.5px] font-medium text-emerald-300">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        Ready for OCR
                      </span>
                    </div>
                    <p className="truncate text-sm font-semibold text-white" title={stagedFile.name}>
                      {stagedFile.name}
                    </p>
                    <p className="font-mono text-xs text-darkroom-400">
                      {formatFileSize(stagedFile.size)}
                      {imageDims ? ` · ${imageDims.width} × ${imageDims.height} px` : ''}
                    </p>
                  </div>
                </div>
              )}

              {stagedKind === 'text' && (
                <div className="space-y-3 text-left">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-cobalt-500/35 bg-cobalt-600/15 text-cobalt-300">
                        <FileCode2 className="h-4 w-4" aria-hidden="true" />
                      </span>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-white" title={stagedFile.name}>
                          {stagedFile.name}
                        </p>
                        <p className="font-mono text-[11px] text-darkroom-400">
                          {stagedExtLabel} · {formatFileSize(stagedFile.size)}
                          {textPreview
                            ? ` · ${textPreview.wordCount} ${textPreview.wordCount === 1 ? 'word' : 'words'} · ${textPreview.totalLines} ${textPreview.totalLines === 1 ? 'line' : 'lines'}`
                            : ''}
                        </p>
                      </div>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10.5px] font-medium text-emerald-300">
                      <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                      Ready
                    </span>
                  </div>

                  {textReadError ? (
                    <p className="rounded-lg border border-darkroom-700 bg-darkroom-950/70 px-3 py-2 text-xs text-darkroom-300">
                      {textReadError}
                    </p>
                  ) : (
                    <div className="rounded-lg border border-darkroom-700 bg-darkroom-950/85 px-3.5 py-2.5 font-mono text-[12px] leading-relaxed text-darkroom-200">
                      {textPreview?.isEmpty ? (
                        <span className="italic text-darkroom-400">(File is empty)</span>
                      ) : (
                        <>
                          <pre className="whitespace-pre-wrap break-words font-mono">
                            {textPreview ? textPreview.lines.join('\n') : 'Loading preview…'}
                          </pre>
                          {textPreview?.extraLines > 0 && (
                            <p className="mt-1.5 border-t border-darkroom-700/80 pt-1 text-[11px] text-darkroom-400">
                              + {textPreview.extraLines} more {textPreview.extraLines === 1 ? 'line' : 'lines'}
                            </p>
                          )}
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}

              {stagedKind === 'pdf' && (
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                  <div className="flex h-24 w-20 shrink-0 flex-col items-center justify-center rounded-lg border border-rose-500/30 bg-rose-500/10 text-rose-300">
                    <FileText className="h-7 w-7" aria-hidden="true" />
                    <span className="mt-1 font-mono text-[10px] font-bold tracking-wider">PDF</span>
                  </div>
                  <div className="min-w-0 flex-1 space-y-2 text-left">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center rounded-md border border-darkroom-600 bg-darkroom-800 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-darkroom-200">
                        PDF Document
                      </span>
                      <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10.5px] font-medium text-emerald-300">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        Ready to parse
                      </span>
                    </div>
                    <p className="truncate text-sm font-semibold text-white" title={stagedFile.name}>
                      {stagedFile.name}
                    </p>
                    <p className="font-mono text-xs text-darkroom-400">
                      {formatFileSize(stagedFile.size)} · Digital text/tables or OCR on scanned pages
                    </p>
                  </div>
                </div>
              )}

              {/* Preview Secondary Actions */}
              <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-darkroom-700/80 pt-3">
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-darkroom-600 bg-darkroom-800 px-3 py-1.5 text-xs font-medium text-darkroom-200 transition-colors hover:border-cobalt-400/60 hover:bg-darkroom-700 hover:text-white disabled:opacity-50"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Change File</span>
                </button>
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={handleRemoveFile}
                  className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-darkroom-700 bg-darkroom-900 px-3 py-1.5 text-xs font-medium text-rose-300 transition-colors hover:border-rose-500/45 hover:bg-rose-500/10 hover:text-rose-200 disabled:opacity-50"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Remove</span>
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Panel 2: Type / Paste Text */}
        <div
          id={textPanelId}
          role="tabpanel"
          aria-labelledby={textTabId}
          hidden={mode !== 'text'}
          className="mt-5"
        >
          <div className="tow-card-fade space-y-2">
            <label htmlFor={textareaId} className="visually-hidden">
              Type or paste your notes
            </label>
            <textarea
              id={textareaId}
              value={typedText}
              onChange={(e) => {
                setTypedText(e.target.value);
                if (errorState) setErrorState(null);
              }}
              placeholder={TEXT_PLACEHOLDER}
              rows={7}
              className="block min-h-[172px] w-full resize-y rounded-xl border border-darkroom-600 bg-darkroom-900 px-4 py-3 font-mono text-[13px] leading-relaxed text-darkroom-100 placeholder:text-darkroom-400/80 transition-colors focus:border-cobalt-400 focus:outline-none focus:ring-2 focus:ring-cobalt-500/30"
            />
            <div className="flex items-center justify-between gap-2 text-xs text-darkroom-400">
              <span className="font-mono tabular-nums">
                {typedStats.words} {typedStats.words === 1 ? 'word' : 'words'} · {typedStats.chars}{' '}
                {typedStats.chars === 1 ? 'char' : 'chars'}
              </span>
              <button
                type="button"
                disabled={!typedText}
                onClick={() => setTypedText('')}
                className="inline-flex min-h-[28px] items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-darkroom-300 transition-colors hover:bg-darkroom-800 hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
                <span>Clear</span>
              </button>
            </div>
          </div>
        </div>

        {/* Inline Error State */}
        <div
          id={statusId}
          aria-live="polite"
          aria-atomic="true"
          className={errorState ? 'mt-4' : 'visually-hidden'}
        >
          {errorState && (
            <div className="tow-card-fade flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-left text-xs text-rose-100">
              <p className="flex min-w-0 flex-1 items-start gap-2 leading-relaxed">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
                <span>
                  <strong className="font-semibold text-white">
                    {errorState.kind === 'wrong_type'
                      ? 'Unsupported file type: '
                      : errorState.kind === 'too_large'
                      ? 'File is too large: '
                      : 'Backend unreachable: '}
                  </strong>
                  {errorState.message}
                </span>
              </p>
              {errorState.kind === 'unreachable' && stagedFile && (
                <button
                  type="button"
                  onClick={submitStagedFile}
                  className="inline-flex min-h-[32px] shrink-0 items-center gap-1.5 rounded-lg border border-rose-400/45 bg-rose-500/15 px-3 py-1 text-xs font-semibold text-white transition-colors hover:bg-rose-500/25"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Retry</span>
                </button>
              )}
            </div>
          )}
        </div>

        {/* Explicit Primary Submit Row */}
        <div className="mt-5 flex flex-col gap-3 border-t border-darkroom-700/80 pt-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-darkroom-400">
            {mode === 'upload'
              ? stagedFile
                ? 'Ready — click submit to parse this file inside the Studio.'
                : 'Select a valid document or image to enable Submit.'
              : typedText.trim()
              ? 'Notes will open directly in the Compose editor.'
              : 'Enter or paste text above to enable Submit.'}
          </p>

          <button
            type="button"
            disabled={!canSubmit}
            onClick={handleSubmit}
            className="group inline-flex min-h-[42px] shrink-0 items-center justify-center gap-2 rounded-lg bg-cobalt-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-[background-color,box-shadow,transform,opacity] duration-200 ease-out hover:bg-cobalt-700 hover:shadow-[0_8px_22px_-8px_rgba(37,99,235,0.65)] active:scale-[0.98] disabled:cursor-not-allowed disabled:bg-darkroom-700 disabled:text-darkroom-400 disabled:shadow-none disabled:hover:bg-darkroom-700 disabled:active:scale-100"
          >
            {isSubmitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                <span>Connecting…</span>
              </>
            ) : (
              <>
                <span>Submit &amp; Open in Studio</span>
                <ArrowRight
                  className="h-4 w-4 transition-transform duration-200 ease-out group-hover:translate-x-0.5 group-disabled:translate-x-0"
                  aria-hidden="true"
                />
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
