import {
  Camera,
  ClipboardList,
  FileText,
  PenTool,
  Sigma,
  SlidersHorizontal,
} from 'lucide-react';
import { FEATURE_ITEMS } from '../../content/landing.js';
import Reveal from './Reveal.jsx';

const ICON_MAP = {
  PenTool,
  FileText,
  ClipboardList,
  Sigma,
  SlidersHorizontal,
  Camera,
};

/**
 * 2-column × 3-row boxed feature grid (#features) aligned to max-w-6xl
 * with balanced internal padding, icon badges, and staggered scroll reveals.
 */
export default function Features() {
  return (
    <section
      id="features"
      aria-labelledby="features-heading"
      className="mx-auto max-w-6xl scroll-mt-24 px-4 sm:px-6 lg:px-8"
    >
      <Reveal className="max-w-2xl">
        <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-cobalt-700">
          Capabilities
        </p>
        <h2
          id="features-heading"
          className="mt-2 font-serif text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl"
        >
          Built for real notes and assignments
        </h2>
        <p className="mt-2 text-base text-slate-600">
          Everything needed to match your pen, sheet layout, formulas, and final capture look.
        </p>
      </Reveal>

      <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURE_ITEMS.map((item, idx) => {
          const Icon = ICON_MAP[item.icon] || FileText;
          return (
            <Reveal
              key={item.id}
              as="article"
              delayMs={idx * 45}
              className="flex flex-col rounded-xl border border-paper-300 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-[transform,border-color,box-shadow] duration-200 ease-out hover:-translate-y-0.5 hover:border-cobalt-200 hover:shadow-[0_10px_28px_-18px_rgba(37,99,235,0.4)] sm:p-6"
            >
              <div className="flex items-center gap-3">
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-cobalt-100 bg-cobalt-50 text-cobalt-700">
                  <Icon className="h-[18px] w-[18px]" strokeWidth={1.8} aria-hidden="true" />
                </span>
                <h3 className="font-serif text-xl font-semibold tracking-tight text-slate-900">
                  {item.title}
                </h3>
              </div>
              <p className="mt-3 text-sm leading-relaxed text-slate-600 sm:text-[15px]">
                {item.description}
              </p>
            </Reveal>
          );
        })}
      </div>
    </section>
  );
}
