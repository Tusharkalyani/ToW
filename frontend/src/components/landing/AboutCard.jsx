import Reveal from './Reveal.jsx';

/**
 * Two-panel About card aligned to the max-w-6xl container using unified
 * cool slate surfaces and Royal Ink Blue accents.
 */
export default function AboutCard() {
  return (
    <Reveal
      as="section"
      aria-labelledby="about-card-heading"
      className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8"
    >
      <div className="grid overflow-hidden rounded-2xl border border-paper-300 bg-white shadow-[0_14px_38px_-26px_rgba(15,23,42,0.28)] md:grid-cols-[1.05fr_0.95fr]">
        {/* Left: Copy with Royal Ink left margin rule */}
        <div className="relative flex flex-col justify-center border-l-4 border-cobalt-600 p-6 sm:p-8 lg:p-10">
          <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-cobalt-700">
            Overview
          </p>
          <h2
            id="about-card-heading"
            className="mt-2 font-serif text-3xl font-semibold tracking-tight text-slate-900"
          >
            What is ToW?
          </h2>
          <p className="mt-3.5 max-w-xl text-[15px] leading-relaxed text-slate-600 sm:text-base">
            ToW is a student-built tool that converts digital notes into handwritten-style A4
            pages. Upload a sample of your writing or fill in the calibration sheet, choose
            your paper, and export.
          </p>
        </div>

        {/* Right: Original inline SVG — typed document → arrow → ruled, grid, desk photo */}
        <div className="flex items-center justify-center border-t border-paper-300 bg-paper-200/80 p-5 sm:p-7 md:border-l md:border-t-0">
          <svg
            viewBox="0 0 380 220"
            role="img"
            aria-label="Illustration showing a typed note document converting into three handwritten A4 outputs: ruled paper, grid paper, and a desk photo."
            className="h-auto w-full max-w-[380px]"
          >
            {/* Subtle background drafting dots */}
            <defs>
              <pattern id="tow-dot-grid" width="16" height="16" patternUnits="userSpaceOnUse">
                <circle cx="2" cy="2" r="0.9" fill="#94a3b8" opacity="0.45" />
              </pattern>
            </defs>
            <rect width="380" height="220" rx="12" fill="url(#tow-dot-grid)" />

            {/* Left: Typed document sheet */}
            <g transform="translate(20, 38)">
              <rect
                x="0"
                y="0"
                width="98"
                height="136"
                rx="6"
                fill="#ffffff"
                stroke="#cbd5e1"
                strokeWidth="1.5"
              />
              {/* Header bar */}
              <rect x="12" y="14" width="46" height="7" rx="2" fill="#0f172a" opacity="0.9" />
              {/* Typed lines */}
              <rect x="12" y="30" width="74" height="4" rx="1.5" fill="#64748b" opacity="0.5" />
              <rect x="12" y="40" width="66" height="4" rx="1.5" fill="#64748b" opacity="0.4" />
              <rect x="12" y="50" width="71" height="4" rx="1.5" fill="#64748b" opacity="0.4" />
              {/* Subheading */}
              <rect x="12" y="68" width="38" height="5" rx="1.5" fill="#2563eb" opacity="0.9" />
              <rect x="12" y="80" width="74" height="4" rx="1.5" fill="#64748b" opacity="0.4" />
              <rect x="12" y="90" width="58" height="4" rx="1.5" fill="#64748b" opacity="0.4" />
              <rect x="12" y="100" width="68" height="4" rx="1.5" fill="#64748b" opacity="0.4" />
              {/* Format tag */}
              <rect x="12" y="114" width="38" height="13" rx="3" fill="#eff6ff" stroke="#bfdbfe" />
              <text
                x="31"
                y="123.5"
                textAnchor="middle"
                fill="#1d4ed8"
                fontSize="6.8"
                fontFamily="JetBrains Mono, monospace"
                fontWeight="600"
              >
                TXT/PDF
              </text>
            </g>

            {/* Arrow connector */}
            <g transform="translate(131, 93)">
              <circle cx="15" cy="15" r="14" fill="#2563eb" />
              <path
                d="M9.5 15h11m-4-4 4 4-4 4"
                fill="none"
                stroke="#ffffff"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </g>

            {/* Right Sheet 1 (Back-left): Ruled Paper */}
            <g transform="translate(178, 18) rotate(-5)">
              <rect
                x="0"
                y="0"
                width="82"
                height="112"
                rx="4"
                fill="#ffffff"
                stroke="#cbd5e1"
                strokeWidth="1.2"
              />
              {/* 3-hole punches */}
              <circle cx="7" cy="24" r="2.2" fill="#e2e8f0" stroke="#94a3b8" strokeWidth="0.7" />
              <circle cx="7" cy="56" r="2.2" fill="#e2e8f0" stroke="#94a3b8" strokeWidth="0.7" />
              <circle cx="7" cy="88" r="2.2" fill="#e2e8f0" stroke="#94a3b8" strokeWidth="0.7" />
              {/* Margin + blue rules */}
              <line x1="15" y1="0" x2="15" y2="112" stroke="#fca5a5" strokeWidth="0.9" />
              {[22, 33, 44, 55, 66, 77, 88, 99].map((y) => (
                <line key={y} x1="1" y1={y} x2="81" y2={y} stroke="#bfdbfe" strokeWidth="0.75" />
              ))}
              {/* Handwritten strokes */}
              <path
                d="M20 20c8-3 18 1 28-1 6-1 14 2 20-1M20 31c10 2 20-2 30 0 8 1 13-1 19 0M20 42c7-1 15 1 25-1 9-1 15 2 22 0M20 53c9 1 18-2 29 1M20 64c12-2 22 1 32 0 6 0 11-1 15 0"
                fill="none"
                stroke="#1e3a8a"
                strokeWidth="1.25"
                strokeLinecap="round"
              />
              <text
                x="48"
                y="107"
                textAnchor="middle"
                fill="#475569"
                fontSize="6.5"
                fontFamily="JetBrains Mono, monospace"
              >
                RULED
              </text>
            </g>

            {/* Right Sheet 2 (Back-right): Engineering Grid */}
            <g transform="translate(268, 26) rotate(6)">
              <rect
                x="0"
                y="0"
                width="82"
                height="112"
                rx="4"
                fill="#f8fafc"
                stroke="#cbd5e1"
                strokeWidth="1.2"
              />
              {[14, 28, 42, 56, 70].map((x) => (
                <line key={`vx-${x}`} x1={x} y1="8" x2={x} y2="104" stroke="#cbd5e1" strokeWidth="0.55" />
              ))}
              {[18, 32, 46, 60, 74, 88, 102].map((y) => (
                <line key={`hy-${y}`} x1="8" y1={y} x2="74" y2={y} stroke="#cbd5e1" strokeWidth="0.55" />
              ))}
              <rect x="8" y="8" width="66" height="96" fill="none" stroke="#94a3b8" strokeWidth="0.9" />
              {/* Hand-inked strokes & mini equation */}
              <path
                d="M14 28c10-2 19 2 32-1M14 42c12 1 20-2 28 0M14 57c6 0 10-3 14 0s8-2 16 1"
                fill="none"
                stroke="#2563eb"
                strokeWidth="1.25"
                strokeLinecap="round"
              />
              <rect x="14" y="68" width="44" height="18" fill="none" stroke="#2563eb" strokeWidth="1" rx="1" />
              <line x1="14" y1="77" x2="58" y2="77" stroke="#2563eb" strokeWidth="0.85" />
              <line x1="36" y1="68" x2="36" y2="86" stroke="#2563eb" strokeWidth="0.85" />
              <text
                x="41"
                y="101"
                textAnchor="middle"
                fill="#475569"
                fontSize="6.5"
                fontFamily="JetBrains Mono, monospace"
              >
                GRID
              </text>
            </g>

            {/* Right Sheet 3 (Front-center): Desk Photo */}
            <g transform="translate(216, 92)">
              {/* Dark slate desk backdrop frame */}
              <rect
                x="0"
                y="0"
                width="108"
                height="112"
                rx="8"
                fill="#111827"
                stroke="#0b0f17"
                strokeWidth="1.5"
              />
              {/* Soft sheet drop shadow */}
              <polygon points="21,16 90,12 96,98 16,101" fill="#020617" opacity="0.52" />
              {/* Slightly tilted curled paper sheet */}
              <path
                d="M18 14 L87 10 Q90 54 93 96 Q54 92 14 98 Q16 56 18 14 Z"
                fill="#f8fafc"
                stroke="#cbd5e1"
                strokeWidth="0.9"
              />
              {/* Cool directional lighting sheen */}
              <path
                d="M18 14 L87 10 L89 38 Q52 40 16 44 Z"
                fill="#ffffff"
                opacity="0.45"
              />
              {/* Handwritten lines inside desk photo */}
              <path
                d="M25 27c12-2 25 1 40-2M24 38c14 1 26-2 46-1M24 49c11-1 22 2 34-1M23 60c13 0 24-2 44 0M23 71c9-1 18 1 28-1"
                fill="none"
                stroke="#1e3a8a"
                strokeWidth="1.25"
                strokeLinecap="round"
              />
              {/* Desk photo label pill */}
              <rect x="26" y="88" width="56" height="16" rx="8" fill="#0b0f17" opacity="0.92" />
              <text
                x="54"
                y="98.5"
                textAnchor="middle"
                fill="#f8fafc"
                fontSize="6.5"
                fontFamily="JetBrains Mono, monospace"
                fontWeight="600"
              >
                DESK PHOTO
              </text>
            </g>
          </svg>
        </div>
      </div>
    </Reveal>
  );
}
