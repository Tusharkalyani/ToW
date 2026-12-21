import { Link } from 'react-router-dom';
import { getFooterColumns } from '../../content/footer.js';
import BrandMark from './BrandMark.jsx';

/**
 * Clean 4-column darkroom footer rendered on every non-studio page.
 */
export default function SiteFooter() {
  const columns = getFooterColumns();
  const year = new Date().getFullYear();

  return (
    <footer className="surface-darkroom border-t border-darkroom-700 bg-darkroom-900 text-darkroom-100">
      <div className="mx-auto grid max-w-6xl gap-10 px-4 py-11 sm:px-6 md:grid-cols-[1.2fr_2.2fr] lg:px-8 lg:py-12">
        {/* Left: Brand, Copyright & Attribution */}
        <div className="space-y-3">
          <Link
            to="/"
            className="inline-flex items-center gap-2.5 rounded-lg text-darkroom-100 transition-colors hover:text-white"
          >
            <BrandMark className="h-7 w-7" />
            <span className="font-serif text-lg font-semibold tracking-tight">ToW</span>
          </Link>
          <p className="text-sm font-medium text-darkroom-100">
            © {year} ToW
          </p>
          <p className="text-sm text-darkroom-300">
            Made by Tropicona
          </p>
        </div>

        {/* Right: 4 Link Columns */}
        <nav
          aria-label="Footer navigation"
          className="grid grid-cols-2 gap-8 sm:grid-cols-4"
        >
          {columns.map((col) => (
            <div key={col.heading} className="space-y-3">
              <h2 className="text-sm font-semibold text-white">{col.heading}</h2>
              <ul className="space-y-2.5 text-sm">
                {col.links.map((link) => (
                  <li key={link.label}>
                    {link.external ? (
                      <a
                        href={link.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-cobalt-300 transition-colors duration-150 hover:text-white hover:underline hover:underline-offset-4"
                      >
                        {link.label}
                      </a>
                    ) : (
                      <Link
                        to={link.to}
                        className="text-cobalt-300 transition-colors duration-150 hover:text-white hover:underline hover:underline-offset-4"
                      >
                        {link.label}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </div>
    </footer>
  );
}
