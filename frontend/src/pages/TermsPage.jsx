import { Link } from 'react-router-dom';
import { GITHUB_ISSUES_URL } from '../content/landing.js';
import { usePageMeta } from '../hooks/usePageMeta.js';

export default function TermsPage() {
  usePageMeta(
    'Terms of Use (Draft) — ToW',
    'Draft terms of use for ToW (Handwrite A4): acceptable use rules, no forgery or impersonation, academic integrity notice, and no warranty.'
  );

  return (
    <main className="surface-atelier bg-paper-100 text-slate-900">
      <section className="landing-hero-surface surface-darkroom border-b border-darkroom-700 py-10 text-darkroom-100 sm:py-12">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <span className="inline-flex items-center rounded-full border border-cobalt-500/45 bg-cobalt-600/20 px-3 py-0.5 font-mono text-xs font-semibold uppercase tracking-wider text-cobalt-300">
            Draft
          </span>
          <h1 className="mt-3 font-serif text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            Terms of Use
          </h1>
          <p className="mt-2.5 max-w-2xl text-base text-darkroom-300">
            Plain-language draft terms governing your use of ToW (Handwrite A4).
          </p>
        </div>
      </section>

      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 md:py-12 lg:px-8">
        <div className="max-w-3xl space-y-8 text-[15px] leading-relaxed text-slate-600">
          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              1. Acceptable use
            </h2>
            <p>
              ToW is meant for personal study notes, drafts, formatting experiments, and projects
              where synthetic handwriting is permitted. By using the app, you agree{' '}
              <strong className="text-slate-900">not</strong> to:
            </p>
            <ul className="list-disc space-y-2 pl-5">
              <li>
                Forge, imitate, or reproduce another person’s handwriting or signature without
                their explicit permission.
              </li>
              <li>
                Use generated pages for impersonation, fraud, falsified records, or misleading
                official documents.
              </li>
              <li>
                Submit generated pages as handwritten work where prohibited by your school,
                university, or workplace policies.
              </li>
              <li>
                Upload content you do not have the right to process, or attempt to disrupt or
                overload the hosted backend.
              </li>
            </ul>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              2. Responsibility for output
            </h2>
            <p>
              OCR extraction and handwriting synthesis can produce errors, missing glyphs, or
              imperfect formatting. You are responsible for reviewing all extracted text and
              generated pages before downloading, printing, or sharing them, and for checking
              whether your institution allows generated handwritten pages.
            </p>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              3. No warranty
            </h2>
            <p>
              ToW is provided “as is” and “as available,” without warranties of any kind—express
              or implied—including fitness for a particular purpose, uninterrupted uptime, OCR
              accuracy, or permanent storage of generated jobs or style profiles. Cached files may
              be pruned when storage caps are reached or when the server restarts.
            </p>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              4. Questions or issues
            </h2>
            <p>
              Because this project is student-built and in active development, these terms are a
              draft. Report bugs or questions on{' '}
              <a
                href={GITHUB_ISSUES_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-cobalt-700 underline underline-offset-4 hover:text-slate-900"
              >
                GitHub Issues
              </a>
              .
            </p>
          </section>

          <div className="border-t border-paper-300 pt-6 text-sm text-slate-600">
            See also:{' '}
            <Link to="/privacy" className="font-medium text-cobalt-700 underline underline-offset-4 hover:text-slate-900">
              Privacy Policy (Draft)
            </Link>{' '}
            ·{' '}
            <Link to="/about" className="font-medium text-cobalt-700 underline underline-offset-4 hover:text-slate-900">
              About ToW
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
}
