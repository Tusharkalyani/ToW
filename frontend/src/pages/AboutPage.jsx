import { ArrowRight, ExternalLink } from 'lucide-react';
import { Link } from 'react-router-dom';
import Reveal from '../components/landing/Reveal.jsx';
import {
  GITHUB_REPO_URL,
  PIPELINE_STAGES,
  TECH_STACK,
} from '../content/landing.js';
import { usePageMeta } from '../hooks/usePageMeta.js';

export default function AboutPage() {
  usePageMeta(
    'About — ToW',
    'How ToW (Handwrite A4) turns digital notes into multi-page 300 DPI handwritten A4 pages, its five-stage rendering pipeline, and technology stack.'
  );

  return (
    <main className="surface-atelier bg-paper-100 text-slate-900">
      {/* Unified Darkroom Title Band */}
      <section className="landing-hero-surface surface-darkroom border-b border-darkroom-700 py-10 text-darkroom-100 sm:py-12">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <p className="font-mono text-xs font-medium uppercase tracking-[0.16em] text-cobalt-300">
            About ToW
          </p>
          <h1 className="mt-2.5 max-w-3xl font-serif text-3xl font-semibold tracking-tight text-white sm:text-4xl lg:text-5xl">
            Digital notes, rendered onto real A4 paper geometry
          </h1>
          <p className="mt-3 max-w-2xl text-base leading-relaxed text-darkroom-300">
            ToW (Handwrite A4) is a student-built web tool for turning typed text, Markdown,
            PDFs, or photos of notes into multi-page 300 DPI handwritten-style sheets.
          </p>
        </div>
      </section>

      <div className="mx-auto max-w-6xl space-y-12 px-4 py-12 sm:px-6 md:py-16 lg:px-8">
        {/* The Problem */}
        <Reveal as="section" aria-labelledby="problem-heading" className="max-w-3xl space-y-3">
          <h2
            id="problem-heading"
            className="font-serif text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl"
          >
            The problem it tackles
          </h2>
          <p className="text-[15px] leading-relaxed text-slate-600 sm:text-base">
            Most text-to-handwriting tools just stamp a single repeating cursive font onto a
            flat white rectangle. Every letter looks identical, margins stay rigidly straight,
            equations and tables break the illusion, and the final page looks unmistakably
            computer-generated.
          </p>
          <p className="text-[15px] leading-relaxed text-slate-600 sm:text-base">
            ToW models the physical workflow instead: measuring a real sample (or a structured
            two-page ArUco calibration sheet), varying spacing and stroke jitter per line,
            drawing tables and equations with the same pen parameters, compositing onto 300 DPI
            paper textures, and finishing with scan filters or a simulated desk photograph.
          </p>
        </Reveal>

        {/* Pipeline */}
        <section aria-labelledby="pipeline-heading" className="space-y-5">
          <h2
            id="pipeline-heading"
            className="font-serif text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl"
          >
            How the pipeline works
          </h2>
          <ol className="grid gap-3 sm:gap-4">
            {PIPELINE_STAGES.map((stage, idx) => (
              <Reveal
                key={stage.step}
                as="li"
                delayMs={idx * 50}
                className="grid gap-2.5 rounded-xl border border-paper-300 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-[border-color,transform] duration-200 hover:-translate-y-0.5 hover:border-cobalt-200 sm:grid-cols-[96px_1fr] sm:gap-5"
              >
                <span className="font-mono text-xs font-semibold tracking-wider text-cobalt-700 sm:pt-1">
                  STAGE {stage.step}
                </span>
                <div>
                  <h3 className="font-serif text-xl font-semibold tracking-tight text-slate-900">
                    {stage.title}
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-slate-600 sm:text-[15px]">
                    {stage.description}
                  </p>
                </div>
              </Reveal>
            ))}
          </ol>
        </section>

        {/* Tech Stack */}
        <section aria-labelledby="stack-heading" className="space-y-5">
          <h2
            id="stack-heading"
            className="font-serif text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl"
          >
            Tech stack
          </h2>
          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {TECH_STACK.map((item) => (
              <div
                key={item.name}
                className="rounded-xl border border-paper-300 bg-white px-5 py-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)]"
              >
                <dt className="font-semibold text-slate-900">{item.name}</dt>
                <dd className="mt-1 text-sm text-slate-600">{item.role}</dd>
              </div>
            ))}
          </dl>
        </section>

        {/* CTA */}
        <section className="flex flex-wrap items-center gap-4 rounded-2xl border border-paper-300 bg-paper-200/80 p-6 sm:p-7">
          <div className="min-w-[220px] flex-1">
            <h2 className="font-serif text-2xl font-semibold tracking-tight text-slate-900">
              Try it with your own notes
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Open the studio directly or inspect the source code on GitHub.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to="/studio"
              className="group inline-flex min-h-[42px] items-center gap-2 rounded-lg bg-cobalt-600 px-5 py-2 text-sm font-semibold text-white shadow-sm transition-[background-color,box-shadow,transform] duration-200 ease-out hover:bg-cobalt-700 hover:shadow-[0_6px_20px_-6px_rgba(37,99,235,0.6)] active:scale-[0.98]"
            >
              <span>Open Studio</span>
              <ArrowRight
                className="h-4 w-4 transition-transform duration-200 ease-out group-hover:translate-x-0.5"
                aria-hidden="true"
              />
            </Link>
            <a
              href={GITHUB_REPO_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-[42px] items-center gap-2 rounded-lg border border-paper-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition-colors hover:border-slate-300 hover:bg-paper-100"
            >
              <span>Source Code</span>
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>
        </section>
      </div>
    </main>
  );
}
