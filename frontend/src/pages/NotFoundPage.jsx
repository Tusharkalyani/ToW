import { ArrowLeft, ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { usePageMeta } from '../hooks/usePageMeta.js';

export default function NotFoundPage() {
  usePageMeta(
    'Page not found — ToW',
    'The requested page does not exist. Return to the ToW landing page or open the Handwrite A4 studio.'
  );

  return (
    <main className="surface-atelier flex min-h-[60vh] items-center justify-center bg-paper-100 px-4 py-16 text-slate-900">
      <div className="max-w-md rounded-2xl border border-paper-300 bg-white p-8 text-center shadow-[0_12px_32px_-20px_rgba(15,23,42,0.22)] sm:p-10">
        <span className="font-mono text-xs font-semibold uppercase tracking-[0.2em] text-cobalt-700">
          Error 404
        </span>
        <h1 className="mt-3 font-serif text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">
          Page not found
        </h1>
        <p className="mt-3 text-sm leading-relaxed text-slate-600">
          That address does not match any page on ToW. You can head back to the home page or
          jump straight into the studio.
        </p>
        <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
          <Link
            to="/"
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-paper-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition-colors hover:border-slate-300 hover:bg-paper-100"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Back Home</span>
          </Link>
          <Link
            to="/studio"
            className="group inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-cobalt-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition-[background-color,box-shadow,transform] duration-200 ease-out hover:bg-cobalt-700 hover:shadow-[0_6px_20px_-6px_rgba(37,99,235,0.6)] active:scale-[0.98]"
          >
            <span>Open Studio</span>
            <ArrowRight
              className="h-4 w-4 transition-transform duration-200 ease-out group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </Link>
        </div>
      </div>
    </main>
  );
}
