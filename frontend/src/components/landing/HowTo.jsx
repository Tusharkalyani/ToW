import { HOW_TO_STEPS } from '../../content/landing.js';
import Reveal from './Reveal.jsx';

/**
 * Numbered 1–4 workflow section (#how) with staggered scroll reveals
 * and subtle hover lift.
 */
export default function HowTo() {
  return (
    <section
      id="how"
      aria-labelledby="how-heading"
      className="mx-auto max-w-6xl scroll-mt-24 px-4 sm:px-6 lg:px-8"
    >
      <Reveal className="max-w-2xl">
        <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-cobalt-700">
          Workflow
        </p>
        <h2
          id="how-heading"
          className="mt-2 font-serif text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl"
        >
          How to convert
        </h2>
        <p className="mt-2 text-base text-slate-600">
          Four short steps from digital notes to printable or photo-style A4 sheets.
        </p>
      </Reveal>

      <ol className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {HOW_TO_STEPS.map((step, idx) => (
          <Reveal
            key={step.number}
            as="li"
            delayMs={idx * 45}
            className="flex flex-col rounded-xl border border-paper-300 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-[transform,border-color,box-shadow] duration-200 ease-out hover:-translate-y-0.5 hover:border-cobalt-200 hover:shadow-[0_10px_28px_-18px_rgba(37,99,235,0.4)]"
          >
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-cobalt-600 font-mono text-xs font-semibold text-white shadow-sm">
              {step.number}
            </span>
            <h3 className="mt-4 font-serif text-xl font-semibold tracking-tight text-slate-900">
              {step.title}
            </h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
              {step.description}
            </p>
          </Reveal>
        ))}
      </ol>
    </section>
  );
}
