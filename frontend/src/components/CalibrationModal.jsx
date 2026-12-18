import { useEffect, useId, useRef, useState } from 'react';
import { Download, FileCheck2, Printer, Upload, X } from 'lucide-react';
import { getCalibrationTemplateUrl } from '../api/client.js';

export default function CalibrationModal({ open, onClose, onUploadCalibrated, isAnalyzing }) {
  const dialogRef = useRef(null);
  const fileInputRef = useRef(null);
  const titleId = useId();
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [modalError, setModalError] = useState('');

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  // Native close handler + Safari fallback for light-dismiss (`closedby="any"`)
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    const handleClose = () => {
      dialog.returnValue = '';
      onClose();
    };
    dialog.addEventListener('close', handleClose);

    let cleanupFallback = () => {};
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      let pressedOutside = false;
      const isOutside = (e) => {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      const onPointerDown = (e) => {
        pressedOutside = isOutside(e);
      };
      const onPointerUp = (e) => {
        if (pressedOutside && isOutside(e)) {
          dialog.close();
        }
        pressedOutside = false;
      };
      dialog.addEventListener('pointerdown', onPointerDown);
      dialog.addEventListener('pointerup', onPointerUp);
      cleanupFallback = () => {
        dialog.removeEventListener('pointerdown', onPointerDown);
        dialog.removeEventListener('pointerup', onPointerUp);
      };
    }

    return () => {
      dialog.removeEventListener('close', handleClose);
      cleanupFallback();
    };
  }, [onClose]);

  const handleUpload = async () => {
    if (!selectedFiles.length) return;
    setModalError('');
    try {
      await onUploadCalibrated(selectedFiles);
      setSelectedFiles([]);
      if (fileInputRef.current) fileInputRef.current.value = '';
      dialogRef.current?.close();
    } catch (err) {
      setModalError(err?.message || 'Could not analyze the uploaded calibration sheet.');
    }
  };

  return (
    <dialog
      ref={dialogRef}
      closedby="any"
      aria-labelledby={titleId}
      className="surface-atelier m-auto w-[min(92vw,720px)] max-h-[88dvh] rounded-2xl border border-paper-300 bg-paper-50 p-0 text-zinc-900 shadow-2xl"
    >
      <div className="flex flex-col max-h-[88dvh]">
        <div className="flex items-center justify-between border-b border-paper-200 bg-white px-6 py-4">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-ink-50 text-ink-700">
              <Printer className="h-4 w-4" aria-hidden="true" />
            </span>
            <h1 id={titleId} className="font-serif text-lg font-semibold tracking-tight text-zinc-900">
              Handwriting Calibration Sheet
            </h1>
          </div>
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            aria-label="Close calibration modal"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-zinc-500 hover:bg-paper-100 hover:text-zinc-900"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="scroll-pane space-y-5 px-6 py-5 text-sm text-zinc-700">
          <p className="leading-relaxed">
            For near-1:1 personal glyph fidelity across every letter, digit, and punctuation mark, download
            our A4 calibration grid, write each character naturally with your favorite pen, and upload a
            flat photo or scan.
          </p>

          <ol className="grid gap-3 sm:grid-cols-3">
            <li className="rounded-xl border border-paper-200 bg-paper-50 p-3.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-ink-700">Step 1</p>
              <p className="mt-1 font-medium text-zinc-900">Download &amp; Print</p>
              <p className="mt-1 text-xs text-zinc-600">
                Print A4 at 100% scale, or open the PNG on a tablet with a stylus.
              </p>
            </li>
            <li className="rounded-xl border border-paper-200 bg-paper-50 p-3.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-ink-700">Step 2</p>
              <p className="mt-1 font-medium text-zinc-900">Write Naturally</p>
              <p className="mt-1 text-xs text-zinc-600">
                Align letters along the blue baseline inside each box using dark blue or black ink.
              </p>
            </li>
            <li className="rounded-xl border border-paper-200 bg-paper-50 p-3.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-ink-700">Step 3</p>
              <p className="mt-1 font-medium text-zinc-900">Snap &amp; Merge</p>
              <p className="mt-1 text-xs text-zinc-600">
                Keep all 4 corner ArUco squares visible; upload Page 1, Page 2, or both together.
              </p>
            </li>
          </ol>

          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-paper-200 bg-paper-50 p-4">
            <div className="flex-1 min-w-[200px]">
              <p className="font-medium text-zinc-900">
                2-Page Coding Calibration Sheet (94 Glyphs + 3 Spacing Strips)
              </p>
              <p className="text-xs text-zinc-600">
                Page 1: A–Z, a–z, 0–9 &amp; common variants. Page 2: Coding syntax &amp; natural sample strips.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <a
                href={getCalibrationTemplateUrl('pdf')}
                download="handwrite_a4_calibration_sheet.pdf"
                className="inline-flex min-h-[40px] items-center gap-2 rounded-lg bg-ink-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-ink-700"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                Download 2-Page PDF
              </a>
              <a
                href={getCalibrationTemplateUrl('png', 1)}
                download="handwrite_a4_calibration_sheet_p1.png"
                className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-paper-300 bg-white px-3 py-2 text-xs font-medium text-zinc-800 hover:bg-paper-100"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                Page 1 PNG
              </a>
              <a
                href={getCalibrationTemplateUrl('png', 2)}
                download="handwrite_a4_calibration_sheet_p2.png"
                className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-paper-300 bg-white px-3 py-2 text-xs font-medium text-zinc-800 hover:bg-paper-100"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                Page 2 PNG
              </a>
            </div>
          </div>

          <div className="rounded-xl border border-dashed border-paper-300 bg-white p-4">
            <label
              htmlFor="calibration-upload-input"
              className="block text-xs font-semibold uppercase tracking-wider text-zinc-600"
            >
              Upload Filled Sheet(s) — 1 or 2 Images or Multi-Page PDF
            </label>
            <div className="mt-2.5 flex flex-wrap items-center gap-3">
              <input
                id="calibration-upload-input"
                ref={fileInputRef}
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp,application/pdf,.pdf"
                onChange={(e) => {
                  setModalError('');
                  setSelectedFiles(Array.from(e.target.files || []));
                }}
                className="block flex-1 min-w-[200px] text-xs text-zinc-700 file:mr-3 file:rounded-lg file:border-0 file:bg-ink-50 file:px-3 file:py-2 file:text-xs file:font-medium file:text-ink-700 hover:file:bg-ink-100"
              />
              <button
                type="button"
                disabled={!selectedFiles.length || isAnalyzing}
                onClick={handleUpload}
                className="inline-flex min-h-[40px] items-center gap-2 rounded-lg bg-zinc-900 px-4 py-2 text-xs font-medium text-white hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {selectedFiles.length ? (
                  <FileCheck2 className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {isAnalyzing
                  ? 'Extracting Glyphs…'
                  : selectedFiles.length > 1
                  ? `Analyze ${selectedFiles.length} Sheets`
                  : 'Analyze Filled Sheet'}
              </button>
            </div>
            {modalError && (
              <p role="alert" className="mt-2.5 text-xs font-medium text-red-700">
                {modalError}
              </p>
            )}
          </div>
        </div>

        <div className="flex justify-end border-t border-paper-200 px-6 py-3.5">
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="min-h-[38px] rounded-lg border border-paper-300 bg-white px-4 py-1.5 text-xs font-medium text-zinc-700 hover:bg-paper-100"
          >
            Done
          </button>
        </div>
      </div>
    </dialog>
  );
}
