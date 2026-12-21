import { ArrowRight, FileText, PenLine } from 'lucide-react';

/**
 * Compact darkroom hero band designed so headline, transformation visual, and
 * the interactive Convert Card sit comfortably above the fold on laptop screens.
 */
export default function Hero() {
  return (
    <section
      aria-labelledby="hero-heading"
      className="landing-hero-surface surface-darkroom relative overflow-hidden border-b border-darkroom-700/80 pb-16 pt-8 text-darkroom-100 sm:pb-20 sm:pt-10 lg:pb-20 lg:pt-11"
    >
      <div className="mx-auto grid max-w-6xl items-center gap-7 px-4 sm:px-6 lg:grid-cols-[1.12fr_0.88fr] lg:gap-10 lg:px-8">
        {/* Left: Copy */}
        <div className="min-w-0 max-w-xl">
          <h1
            id="hero-heading"
            className="font-serif text-[34px] font-semibold leading-[1.06] tracking-tight text-white sm:text-5xl lg:text-[52px]"
          >
            Turn your notes into handwriting
          </h1>
          <p className="mt-3.5 text-[15px] leading-relaxed text-darkroom-300 sm:text-[17px]">
            Drop in text, a PDF or a photo of notes and get A4 pages in a handwriting style
            based on yours, ready to download as PDF or PNG.
          </p>
        </div>

        {/* Right: TYPED -> HANDWRITTEN visual tiles with subtle concentric rings */}
        <div className="relative mx-auto flex w-full min-w-0 max-w-lg items-center justify-center py-2 sm:py-3 lg:mr-0">
          {/* Concentric rings with restrained ambient breathing */}
          <svg
            aria-hidden="true"
            viewBox="0 0 440 240"
            className="tow-ring-breathe pointer-events-none absolute inset-0 h-full w-full text-cobalt-400/25"
          >
            <circle cx="220" cy="120" r="78" fill="none" stroke="currentColor" strokeWidth="1" />
            <circle
              cx="220"
              cy="120"
              r="122"
              fill="none"
              stroke="currentColor"
              strokeWidth="1"
              strokeDasharray="3 6"
            />
            <circle
              cx="220"
              cy="120"
              r="168"
              fill="none"
              stroke="currentColor"
              strokeWidth="0.75"
              opacity="0.65"
            />
          </svg>

          <div className="relative flex w-full items-center justify-center gap-2.5 sm:gap-5">
            {/* Tile 1: TYPED */}
            <div className="flex min-w-0 flex-1 max-w-[176px] flex-col items-center rounded-2xl border border-darkroom-600/80 bg-darkroom-800/95 px-2.5 py-4 shadow-xl backdrop-blur sm:px-4 sm:py-5">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-darkroom-600 bg-darkroom-900 text-darkroom-100 sm:h-11 sm:w-11">
                <FileText className="h-5 w-5" aria-hidden="true" />
              </span>
              {/* Subtle mini typed lines */}
              <div className="mt-3 w-full space-y-1.5 px-1 sm:px-2" aria-hidden="true">
                <div className="h-1.5 w-3/4 rounded-full bg-darkroom-400/50" />
                <div className="h-1.5 w-full rounded-full bg-darkroom-400/35" />
                <div className="h-1.5 w-5/6 rounded-full bg-darkroom-400/35" />
              </div>
              <span className="mt-3.5 font-mono text-[11px] font-semibold tracking-[0.12em] text-white sm:text-xs">
                TYPED
              </span>
              <span className="mt-0.5 truncate text-[10px] text-darkroom-400 sm:text-[11px]">TXT · MD · PDF</span>
            </div>

            {/* Arrow connector */}
            <div className="flex shrink-0 flex-col items-center gap-1" aria-hidden="true">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-cobalt-500/45 bg-cobalt-600/20 text-cobalt-300 shadow-lg sm:h-10 sm:w-10">
                <ArrowRight className="tow-arrow-glide h-3.5 w-3.5 sm:h-4 sm:w-4" />
              </span>
              <span className="font-mono text-[9.5px] font-medium uppercase tracking-[0.16em] text-darkroom-400 sm:text-[10px]">
                to
              </span>
            </div>

            {/* Tile 2: HANDWRITTEN */}
            <div className="flex min-w-0 flex-1 max-w-[176px] flex-col items-center rounded-2xl border border-cobalt-500/55 bg-darkroom-800/95 px-2.5 py-4 shadow-[0_14px_42px_-12px_rgba(37,99,235,0.42)] backdrop-blur sm:px-4 sm:py-5">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-cobalt-500/40 bg-cobalt-600/20 text-cobalt-300 sm:h-11 sm:w-11">
                <PenLine className="h-5 w-5" aria-hidden="true" />
              </span>
              {/* Subtle mini handwritten ink wave preview */}
              <svg
                viewBox="0 0 110 24"
                fill="none"
                aria-hidden="true"
                className="mt-3 h-5 w-full px-0.5 text-cobalt-300 sm:px-1"
              >
                <path
                  d="M4 7c8-4 14 2 22-1s14-3 22 0 13 3 22-1 14-1 22 0M4 17c10 2 18-3 28 0s16 2 26-1 16-2 24 0"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  opacity="0.88"
                />
              </svg>
              <span className="mt-3.5 font-mono text-[10px] font-semibold tracking-[0.06em] text-white sm:text-xs sm:tracking-[0.1em]">
                HANDWRITTEN
              </span>
              <span className="mt-0.5 truncate text-[10px] text-darkroom-400 sm:text-[11px]">300 DPI A4</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
