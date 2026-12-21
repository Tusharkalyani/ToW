import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { ArrowRight, Github, Menu, X } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import { GITHUB_REPO_URL } from '../../content/landing.js';
import BrandMark from './BrandMark.jsx';

const NAV_LINKS = [
  { label: 'How it works', to: '/#how' },
  { label: 'Features', to: '/#features' },
  { label: 'FAQ', to: '/#faq' },
  { label: 'About', to: '/about' },
];

/**
 * Shared site header for all non-studio routes.
 * Uses a single semantic <nav> landmark and a native popover menu on mobile
 * with a graceful state fallback when Popover API is unavailable.
 */
export default function SiteHeader() {
  const location = useLocation();
  const menuId = useId();
  const popoverRef = useRef(null);
  const [fallbackOpen, setFallbackOpen] = useState(false);
  const [supportsPopover, setSupportsPopover] = useState(true);

  useEffect(() => {
    setSupportsPopover(
      typeof HTMLElement !== 'undefined' && Object.hasOwn(HTMLElement.prototype, 'popover')
    );
  }, []);

  const closeMobileMenu = useCallback(() => {
    const el = popoverRef.current;
    if (supportsPopover && el && typeof el.hidePopover === 'function') {
      try {
        if (el.matches(':popover-open')) el.hidePopover();
      } catch {
        // Ignore if already closed
      }
    }
    setFallbackOpen(false);
  }, [supportsPopover]);

  useEffect(() => {
    closeMobileMenu();
  }, [location.pathname, location.hash, closeMobileMenu]);

  const handleToggleFallback = () => {
    if (!supportsPopover) {
      setFallbackOpen((v) => !v);
    }
  };

  const isActive = (to) => {
    if (to === '/about') return location.pathname === '/about';
    if (to.startsWith('/#')) {
      return location.pathname === '/' && location.hash === to.slice(1);
    }
    return false;
  };

  return (
    <header className="surface-darkroom sticky top-0 z-40 border-b border-darkroom-700/90 bg-darkroom-900/95 text-darkroom-100 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        {/* Left: Brand + Inline Navigation */}
        <div className="flex min-w-0 items-center gap-7 lg:gap-9">
          <Link
            to="/"
            className="inline-flex shrink-0 items-center gap-2.5 rounded-lg py-1 pr-1 text-darkroom-100 transition-colors duration-200 hover:text-white"
          >
            <BrandMark />
            <span className="font-serif text-xl font-semibold tracking-tight">ToW</span>
          </Link>

          <nav aria-label="Primary" className="hidden md:flex items-center gap-6">
            {NAV_LINKS.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                aria-current={isActive(item.to) ? 'page' : undefined}
                className={`landing-nav-link whitespace-nowrap text-sm font-medium transition-colors duration-200 ${
                  isActive(item.to)
                    ? 'text-white'
                    : 'text-darkroom-300 hover:text-white'
                }`}
              >
                {item.label}
              </Link>
            ))}
          </nav>
        </div>

        {/* Right: GitHub + Primary Open Studio + Mobile Menu Trigger */}
        <div className="flex shrink-0 items-center gap-2 sm:gap-3">
          <a
            href={GITHUB_REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="ToW source code on GitHub"
            title="View source code on GitHub"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-darkroom-700 bg-darkroom-850 text-darkroom-300 transition-[background-color,border-color,color] duration-200 hover:border-darkroom-600 hover:bg-darkroom-800 hover:text-white"
          >
            <Github className="h-4 w-4" aria-hidden="true" />
          </a>

          <Link
            to="/studio"
            className="group inline-flex min-h-[36px] items-center justify-center gap-1.5 whitespace-nowrap rounded-lg bg-cobalt-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm transition-[background-color,box-shadow,transform] duration-200 ease-out hover:bg-cobalt-700 hover:shadow-[0_6px_20px_-6px_rgba(37,99,235,0.6)] active:scale-[0.98]"
          >
            <span>Open Studio</span>
            <ArrowRight
              className="h-3.5 w-3.5 shrink-0 transition-transform duration-200 ease-out group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </Link>

          <button
            type="button"
            aria-label="Menu"
            aria-controls={menuId}
            aria-expanded={!supportsPopover ? fallbackOpen : undefined}
            popoverTarget={supportsPopover ? menuId : undefined}
            onClick={handleToggleFallback}
            className="landing-menu-trigger inline-flex h-9 w-9 items-center justify-center rounded-lg border border-darkroom-700 bg-darkroom-850 text-darkroom-100 transition-[background-color,border-color] duration-200 hover:border-darkroom-600 hover:bg-darkroom-800 md:hidden"
          >
            {!supportsPopover && fallbackOpen ? (
              <X className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Menu className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      {/* Mobile Navigation Popover */}
      <div
        ref={popoverRef}
        id={menuId}
        popover={supportsPopover ? 'auto' : undefined}
        hidden={!supportsPopover ? !fallbackOpen : undefined}
        className="landing-mobile-menu rounded-xl border border-darkroom-700 bg-darkroom-850 p-3 text-darkroom-100 shadow-2xl md:hidden"
      >
        <div className="mb-2 flex items-center justify-between border-b border-darkroom-700/80 pb-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-darkroom-400">
            Navigate
          </span>
          <button
            type="button"
            onClick={closeMobileMenu}
            aria-label="Close menu"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-darkroom-300 transition-colors hover:bg-darkroom-800 hover:text-white"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <nav aria-label="Mobile navigation">
          <ul className="space-y-1">
            {NAV_LINKS.map((item) => (
              <li key={item.to}>
                <Link
                  to={item.to}
                  aria-current={isActive(item.to) ? 'page' : undefined}
                  onClick={closeMobileMenu}
                  className={`flex min-h-[40px] items-center rounded-lg px-3 text-sm font-medium transition-colors ${
                    isActive(item.to)
                      ? 'bg-darkroom-800 text-white'
                      : 'text-darkroom-300 hover:bg-darkroom-800/80 hover:text-white'
                  }`}
                >
                  {item.label}
                </Link>
              </li>
            ))}
            <li className="pt-2">
              <Link
                to="/studio"
                onClick={closeMobileMenu}
                className="group flex min-h-[40px] items-center justify-center gap-1.5 rounded-lg bg-cobalt-600 px-3 text-sm font-semibold text-white transition-[background-color,transform] duration-200 hover:bg-cobalt-700 active:scale-[0.98]"
              >
                <span>Open Studio</span>
                <ArrowRight
                  className="h-3.5 w-3.5 transition-transform duration-200 ease-out group-hover:translate-x-0.5"
                  aria-hidden="true"
                />
              </Link>
            </li>
          </ul>
        </nav>
      </div>
    </header>
  );
}
