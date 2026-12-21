import { Link } from 'react-router-dom';
import { usePageMeta } from '../hooks/usePageMeta.js';

export default function PrivacyPage() {
  usePageMeta(
    'Privacy Policy (Draft) — ToW',
    'Draft privacy disclosure describing what files ToW processes, what is cached on the backend disk, browser localStorage usage, and conditional third-party APIs.'
  );

  return (
    <main className="surface-atelier bg-paper-100 text-slate-900">
      <section className="landing-hero-surface surface-darkroom border-b border-darkroom-700 py-10 text-darkroom-100 sm:py-12">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <span className="inline-flex items-center rounded-full border border-cobalt-500/45 bg-cobalt-600/20 px-3 py-0.5 font-mono text-xs font-semibold uppercase tracking-wider text-cobalt-300">
            Draft
          </span>
          <h1 className="mt-3 font-serif text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            Privacy Policy
          </h1>
          <p className="mt-2.5 max-w-2xl text-base text-darkroom-300">
            This draft summarizes how the ToW codebase currently handles uploaded files,
            cached outputs, browser storage, and optional third-party services.
          </p>
        </div>
      </section>

      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 md:py-12 lg:px-8">
        <div className="max-w-3xl space-y-8 text-[15px] leading-relaxed text-slate-600">
          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              1. What you upload
            </h2>
            <p>
              When you upload notes (<code>.txt</code>, <code>.md</code>, <code>.markdown</code>,{' '}
              <code>.pdf</code>, or supported images) or handwriting reference samples (images or
              filled calibration PDFs), the file bytes are sent to the configured ToW FastAPI
              backend for parsing or style extraction. Uploads are bounded to 25 MB by default
              (<code>MAX_UPLOAD_MB</code>).
            </p>
            <p>
              Raw uploaded note files parsed via <code>/api/parse</code> are processed in memory
              and not written raw to disk. However, the text extracted from them is stored in the
              generated job metadata when you render pages.
            </p>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              2. What is stored on the server disk and how long it stays
            </h2>
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <strong className="text-slate-900">Generated jobs (<code>JOBS_DIR</code>, default <code>backend/.runtime_jobs/</code>):</strong>{' '}
                Each generated job stores rendered PNG pages, WebP previews, exported PDF and ZIP
                bundles, and a <code>job.json</code> file containing your note Markdown, page
                overrides, and rendering settings. The store keeps up to{' '}
                <strong>24 jobs</strong> by default (<code>MAX_CACHED_JOBS</code>). When a new job
                pushes the count past 24, the oldest job directory is deleted, and oldest
                directories beyond 24 are also pruned on server startup.
              </li>
              <li>
                <strong className="text-slate-900">Handwriting style profiles (<code>STYLES_DIR</code>, default <code>backend/.runtime_styles/</code>):</strong>{' '}
                Extracted style metrics and cropped glyph bitmaps are saved as{' '}
                <code>profile.json</code>, <code>manifest.json</code>, and <code>glyphs.npz</code>.
                Up to <strong>32 non-preset styles</strong> (<code>MAX_CACHED_STYLES</code>) are
                kept in memory; older style folders on disk are pruned on server startup.
              </li>
              <li>
                <strong className="text-slate-900">No time-based auto-deletion:</strong> The
                backend does not currently run a timer to delete files after one hour or any fixed
                duration. Cleanup is strictly count-based as described above.
              </li>
            </ul>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              3. Browser storage (<code>localStorage</code>)
            </h2>
            <p>
              The studio stores only optional default Assignment Header details (student name,
              registration number, subject, custom fields, and layout/page-number preferences)
              under the key <code>handwrite_a4_header_profile_v1</code> when auto-save is enabled.
              You can turn this off or clear it inside the studio’s Assignment Header tab.
              Uploaded files and note contents are never written to <code>localStorage</code>.
            </p>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              4. Third-party services
            </h2>
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <strong className="text-slate-900">Google Gemini API (conditional):</strong> If the
                backend operator sets <code>GEMINI_API_KEY</code> and OCR runs with provider{' '}
                <code>auto</code> or <code>gemini</code>, uploaded images and scanned PDF pages
                (rendered to PNG at 220 DPI) are sent to Google’s Gemini API (
                <code>GEMINI_MODEL</code>, default <code>gemini-2.5-flash</code>) to extract
                Markdown text.
              </li>
              <li>
                <strong className="text-slate-900">External synthesis endpoint (optional):</strong>{' '}
                If <code>EXTERNAL_SYNTHESIS_URL</code> is configured and the{' '}
                <code>external_api</code> engine is chosen, synthesis requests containing text and
                rendering settings are posted to that configured URL.
              </li>
              <li>
                <strong className="text-slate-900">Public handwriting datasets:</strong> On first
                use without a cache, the backend may download public datasets from Hugging Face
                (<code>sivan22/hebrew-handwritten-dataset</code> and{' '}
                <code>nik662/emnist-byclass-processed</code>) into <code>.dataset_cache/</code>.
                No user data is sent in those requests.
              </li>
            </ul>
          </section>

          <section className="space-y-2.5">
            <h2 className="font-serif text-2xl font-semibold text-slate-900">
              5. Accounts, tracking, and changes
            </h2>
            <p>
              ToW has no user accounts, login system, payment processing, or built-in analytics
              trackers. If you self-host the app, your hosting environment’s standard HTTP logs and
              disk retention apply. Note that this document is a draft and may be updated as the
              project evolves.
            </p>
          </section>

          <div className="border-t border-paper-300 pt-6 text-sm text-slate-600">
            See also:{' '}
            <Link to="/terms" className="font-medium text-cobalt-700 underline underline-offset-4 hover:text-slate-900">
              Terms of Use (Draft)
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
