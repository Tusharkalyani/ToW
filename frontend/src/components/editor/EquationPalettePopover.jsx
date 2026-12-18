import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Loader2, Sigma, X } from 'lucide-react';
import { previewMathEquation } from '../../api/client.js';

const MATH_SNIPPETS = [
  { id: 'frac', label: 'Fraction', symbol: 'a/b', latex: '\\frac{a}{b}' },
  { id: 'power', label: 'Power', symbol: 'x²', latex: 'x^{2}' },
  { id: 'sub', label: 'Subscript', symbol: 'xᵢ', latex: 'x_{n+1}' },
  { id: 'sqrt', label: 'Sqrt', symbol: '√x', latex: '\\sqrt{x+1}' },
  {
    id: 'int',
    label: 'Integral',
    symbol: '∫',
    latex: '\\int_0^\\infty e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}',
  },
  { id: 'sum', label: 'Sum', symbol: '∑', latex: '\\sum_{i=1}^{n} a_i' },
  { id: 'lim', label: 'Limit', symbol: 'lim', latex: '\\lim_{x \\to \\infty} f(x)' },
  {
    id: 'matrix',
    label: 'Matrix',
    symbol: '[ ]',
    latex: '\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}',
  },
];

const GREEK_AND_OPS = [
  { glyph: 'α', latex: '\\alpha ', title: 'Alpha (\\alpha)' },
  { glyph: 'β', latex: '\\beta ', title: 'Beta (\\beta)' },
  { glyph: 'θ', latex: '\\theta ', title: 'Theta (\\theta)' },
  { glyph: 'π', latex: '\\pi ', title: 'Pi (\\pi)' },
  { glyph: 'λ', latex: '\\lambda ', title: 'Lambda (\\lambda)' },
  { glyph: 'Δ', latex: '\\Delta ', title: 'Delta (\\Delta)' },
  { glyph: 'σ', latex: '\\sigma ', title: 'Sigma (\\sigma)' },
  { glyph: '∞', latex: '\\infty ', title: 'Infinity (\\infty)' },
  { glyph: '≤', latex: '\\le ', title: 'Less or equal (\\le)' },
  { glyph: '≥', latex: '\\ge ', title: 'Greater or equal (\\ge)' },
  { glyph: '≠', latex: '\\neq ', title: 'Not equal (\\neq)' },
  { glyph: '→', latex: '\\to ', title: 'Arrow (\\to)' },
  { glyph: '±', latex: '\\pm ', title: 'Plus/minus (\\pm)' },
  { glyph: '∂', latex: '\\partial ', title: 'Partial (\\partial)' },
];

function formatReadableMathFallback(latex) {
  return (latex || '')
    .replace(/\\frac\{([^}]*)\}\{([^}]*)\}/g, '($1)/($2)')
    .replace(/\\sqrt\{([^}]*)\}/g, '√($1)')
    .replace(/\\alpha/g, 'α')
    .replace(/\\beta/g, 'β')
    .replace(/\\theta/g, 'θ')
    .replace(/\\pi/g, 'π')
    .replace(/\\lambda/g, 'λ')
    .replace(/\\Delta/g, 'Δ')
    .replace(/\\sigma/g, 'σ')
    .replace(/\\infty/g, '∞')
    .replace(/\\int/g, '∫')
    .replace(/\\sum/g, '∑')
    .replace(/\\lim/g, 'lim')
    .replace(/\\le/g, '≤')
    .replace(/\\ge/g, '≥')
    .replace(/\\neq/g, '≠')
    .replace(/\\to/g, '→')
    .replace(/\\pm/g, '±')
    .replace(/\\partial/g, '∂');
}

/**
 * Quick Math Palette popover with STEM snippets, Greek/operator buttons,
 * Inline/Block toggle, instant fallback preview, and live handwritten preview.
 */
export default function EquationPalettePopover({
  popoverId,
  triggerRef,
  open,
  onOpenChange,
  onInsertEquation,
  styleProfile,
  presetStyle,
  activeStyleSettings,
}) {
  const popRef = useRef(null);
  const latexInputRef = useRef(null);
  const headingId = useId();
  const latexInputId = useId();

  const [displayMode, setDisplayMode] = useState(true);
  const [latex, setLatex] = useState('\\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}');
  const [previewImg, setPreviewImg] = useState('');
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);

  const previewAbortRef = useRef(null);
  const previewSeqRef = useRef(0);

  const positionFallback = useCallback(() => {
    const pop = popRef.current;
    const trigger = triggerRef?.current;
    if (!pop || !trigger) return;
    if (typeof CSS !== 'undefined' && CSS.supports?.('position-area', 'block-end')) {
      return;
    }
    const tr = trigger.getBoundingClientRect();
    const pr = pop.getBoundingClientRect();
    const pw = pr.width || 330;
    const ph = pr.height || 380;
    const fitsBelow = tr.bottom + ph + 12 <= window.innerHeight;
    const top = fitsBelow ? tr.bottom + 6 : Math.max(8, tr.top - ph - 6);
    const left = Math.max(8, Math.min(tr.left - 80, window.innerWidth - pw - 8));
    pop.style.top = `${Math.round(top)}px`;
    pop.style.left = `${Math.round(left)}px`;
  }, [triggerRef]);

  useEffect(() => {
    const pop = popRef.current;
    if (!pop) return undefined;
    const onToggle = (e) => {
      const isNowOpen = e.newState === 'open';
      onOpenChange?.(isNowOpen);
      if (isNowOpen) {
        requestAnimationFrame(() => {
          positionFallback();
          latexInputRef.current?.focus();
        });
      }
    };
    pop.addEventListener('toggle', onToggle);
    return () => pop.removeEventListener('toggle', onToggle);
  }, [onOpenChange, positionFallback]);

  useEffect(() => {
    const pop = popRef.current;
    if (!pop || typeof pop.showPopover !== 'function') return;
    const isOpen = pop.matches(':popover-open');
    if (open && !isOpen) {
      try {
        pop.showPopover();
        requestAnimationFrame(positionFallback);
      } catch {
        // Ignore if already open
      }
    } else if (!open && isOpen) {
      try {
        pop.hidePopover();
      } catch {
        // Ignore if already closed
      }
    }
  }, [open, positionFallback]);

  // Debounced live handwritten equation preview via /api/math/preview
  useEffect(() => {
    if (!open) return undefined;
    const trimmed = latex.trim();
    if (!trimmed) {
      setPreviewImg('');
      return undefined;
    }

    const timer = setTimeout(async () => {
      const seq = ++previewSeqRef.current;
      if (previewAbortRef.current) previewAbortRef.current.abort();
      const ctrl = new AbortController();
      previewAbortRef.current = ctrl;
      setIsLoadingPreview(true);
      try {
        const resp = await previewMathEquation(
          {
            latex: trimmed,
            display_mode: displayMode,
            style_id: styleProfile?.style_id || null,
            preset_style: presetStyle || 'natural_cursive',
            ink_mode: activeStyleSettings?.ink_mode || 'sampled',
            ink_color: activeStyleSettings?.ink_color || '#1a3a8a',
            font_size: Number(activeStyleSettings?.font_size || 54),
            stroke_thickness: Number(activeStyleSettings?.stroke_thickness || 1.0),
            slant_override: activeStyleSettings?.slant_override ?? null,
            seed: Number(activeStyleSettings?.seed || 42),
          },
          ctrl.signal
        );
        if (seq === previewSeqRef.current && resp?.image_b64) {
          setPreviewImg(resp.image_b64);
        }
      } catch {
        // Fallback text preview stays visible automatically
      } finally {
        if (seq === previewSeqRef.current) {
          setIsLoadingPreview(false);
        }
      }
    }, 180);

    return () => {
      clearTimeout(timer);
    };
  }, [
    open,
    latex,
    displayMode,
    styleProfile?.style_id,
    presetStyle,
    activeStyleSettings?.ink_mode,
    activeStyleSettings?.ink_color,
    activeStyleSettings?.font_size,
    activeStyleSettings?.stroke_thickness,
    activeStyleSettings?.slant_override,
    activeStyleSettings?.seed,
  ]);

  useEffect(() => {
    return () => {
      if (previewAbortRef.current) previewAbortRef.current.abort();
    };
  }, []);

  const insertIntoLatexField = (snippet, replaceIfDefault = false) => {
    const el = latexInputRef.current;
    if (replaceIfDefault) {
      setLatex(snippet);
      requestAnimationFrame(() => el?.focus());
      return;
    }
    const start = el?.selectionStart ?? latex.length;
    const end = el?.selectionEnd ?? latex.length;
    const next = latex.slice(0, start) + snippet + latex.slice(end);
    setLatex(next);
    requestAnimationFrame(() => {
      if (el) {
        el.focus();
        const caret = start + snippet.length;
        el.setSelectionRange(caret, caret);
      }
    });
  };

  const handleClose = () => {
    try {
      popRef.current?.hidePopover?.();
    } catch {
      onOpenChange?.(false);
    }
    triggerRef?.current?.focus();
  };

  const handleConfirmInsert = (e) => {
    e.preventDefault();
    const cleaned = latex.trim();
    if (!cleaned) return;
    onInsertEquation?.(cleaned, displayMode);
    try {
      popRef.current?.hidePopover?.();
    } catch {
      onOpenChange?.(false);
    }
  };

  return (
    <div
      ref={popRef}
      id={popoverId}
      popover="auto"
      role="dialog"
      aria-labelledby={headingId}
      className="surface-atelier editor-anchored-popover w-[332px] max-w-[92vw] rounded-xl border border-paper-300 bg-white p-3 text-zinc-900 shadow-2xl"
    >
      <div className="flex items-center justify-between gap-2 border-b border-paper-200 pb-2">
        <div className="flex items-center gap-1.5">
          <Sigma className="h-3.5 w-3.5 text-ink-600" aria-hidden="true" />
          <h2 id={headingId} className="text-xs font-semibold text-zinc-900">
            Insert Handwritten Equation
          </h2>
        </div>
        <button
          type="button"
          onClick={handleClose}
          aria-label="Close equation palette"
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-zinc-500 hover:bg-paper-100 hover:text-zinc-900"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      {/* Inline vs Block Math Mode */}
      <div className="mt-2 grid grid-cols-2 gap-1 rounded-lg bg-paper-100 p-0.5">
        <button
          type="button"
          aria-pressed={!displayMode}
          onClick={() => setDisplayMode(false)}
          className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            !displayMode ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-600 hover:text-zinc-900'
          }`}
        >
          Inline <code className="font-mono text-[10px] text-ink-700">$…$</code>
        </button>
        <button
          type="button"
          aria-pressed={displayMode}
          onClick={() => setDisplayMode(true)}
          className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            displayMode ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-600 hover:text-zinc-900'
          }`}
        >
          Block <code className="font-mono text-[10px] text-ink-700">$$…$$</code>
        </button>
      </div>

      {/* Quick STEM Snippets */}
      <div className="mt-2.5">
        <span className="block text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
          STEM Snippets
        </span>
        <div className="mt-1 grid grid-cols-4 gap-1">
          {MATH_SNIPPETS.map((snip) => (
            <button
              key={snip.id}
              type="button"
              onClick={() => insertIntoLatexField(snip.latex, true)}
              title={`Load ${snip.label}: ${snip.latex}`}
              className="flex flex-col items-center rounded-md border border-paper-300 bg-paper-50 px-1.5 py-1 text-center transition-colors hover:border-ink-500 hover:bg-ink-50"
            >
              <span className="font-serif text-xs font-semibold text-ink-800">{snip.symbol}</span>
              <span className="text-[9.5px] text-zinc-600">{snip.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Greek & Operator Symbols */}
      <div className="mt-2">
        <span className="block text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
          Greek &amp; Operators
        </span>
        <div className="mt-1 flex flex-wrap gap-1">
          {GREEK_AND_OPS.map((sym) => (
            <button
              key={sym.title}
              type="button"
              title={sym.title}
              aria-label={sym.title}
              onClick={() => insertIntoLatexField(sym.latex, false)}
              className="inline-flex h-6 min-w-[24px] items-center justify-center rounded border border-paper-300 bg-white px-1.5 font-serif text-xs text-zinc-800 hover:border-ink-500 hover:bg-ink-50"
            >
              {sym.glyph}
            </button>
          ))}
        </div>
      </div>

      {/* LaTeX Expression Editor + Live Handwritten Preview */}
      <form onSubmit={handleConfirmInsert} className="mt-2.5 space-y-2">
        <div>
          <label htmlFor={latexInputId} className="block text-[10.5px] font-medium text-zinc-600">
            LaTeX Expression
          </label>
          <textarea
            id={latexInputId}
            ref={latexInputRef}
            rows={2}
            value={latex}
            onChange={(e) => setLatex(e.target.value)}
            placeholder="e.g. E = mc^2 or \frac{a}{b}"
            className="mt-0.5 w-full resize-none rounded-lg border border-paper-300 bg-paper-50 px-2.5 py-1.5 font-mono text-[11.5px] text-zinc-900 focus:border-ink-600 focus:bg-white focus:outline-none"
          />
        </div>

        {/* Live Rendered Handwritten Preview */}
        <div className="rounded-lg border border-paper-200 bg-[#fdfcf9] p-2">
          <div className="flex items-center justify-between text-[10px] text-zinc-500">
            <span>Live Handwriting Preview</span>
            {isLoadingPreview && (
              <span className="inline-flex items-center gap-1 text-ink-700">
                <Loader2 className="h-2.5 w-2.5 animate-spin" aria-hidden="true" />
                Rendering…
              </span>
            )}
          </div>
          <div className="mt-1 flex min-h-[54px] items-center justify-center overflow-x-auto rounded border border-paper-200/80 bg-white p-2">
            {previewImg ? (
              <img
                src={previewImg}
                alt={`Handwritten preview of ${latex}`}
                className="max-h-[76px] w-auto object-contain"
              />
            ) : (
              <span className="font-serif text-sm text-zinc-700">
                {formatReadableMathFallback(latex) || 'Type an equation above'}
              </span>
            )}
          </div>
        </div>

        <button
          type="submit"
          disabled={!latex.trim()}
          className="w-full rounded-lg bg-zinc-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-45"
        >
          Insert {displayMode ? 'Block Equation ($$…$$)' : 'Inline Math ($…$)'}
        </button>
      </form>
    </div>
  );
}
