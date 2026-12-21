/**
 * Original minimal pen-nib-over-A4-page brand mark for ToW (Handwrite A4).
 */
export default function BrandMark({ className = 'h-8 w-8' }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-lg border border-cobalt-500/40 bg-cobalt-600/20 text-cobalt-300 ${className}`}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        className="h-[18px] w-[18px]"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M6 3.5h8l4 4V20a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" />
        <path d="M14 3.5v4h4" />
        <path d="M8.5 14.5c1.6-.2 2.9-.9 4.5-2.5l2.2-2.2" />
        <path d="M8.5 17h5" opacity="0.7" />
      </svg>
    </span>
  );
}
