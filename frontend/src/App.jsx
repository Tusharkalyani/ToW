import { useEffect, useState } from 'react';
import { Route, Routes, useLocation } from 'react-router-dom';
import SiteFooter from './components/landing/SiteFooter.jsx';
import SiteHeader from './components/landing/SiteHeader.jsx';
import { usePageMeta } from './hooks/usePageMeta.js';
import AboutPage from './pages/AboutPage.jsx';
import LandingPage from './pages/LandingPage.jsx';
import NotFoundPage from './pages/NotFoundPage.jsx';
import PrivacyPage from './pages/PrivacyPage.jsx';
import StudioPage from './pages/StudioPage.jsx';
import TermsPage from './pages/TermsPage.jsx';

/**
 * Top-level router shell.
 * Keeps StudioPage mounted (hidden + inert) once first visited so navigating
 * between /studio and informational pages preserves editor, preview, and
 * per-page override state without triggering eager studio loads on /.
 */
export default function App() {
  const location = useLocation();
  const isStudioRoute = location.pathname === '/studio';
  const [studioMounted, setStudioMounted] = useState(isStudioRoute);

  useEffect(() => {
    if (isStudioRoute && !studioMounted) {
      setStudioMounted(true);
    }
  }, [isStudioRoute, studioMounted]);

  usePageMeta(
    isStudioRoute ? 'Studio — Handwrite A4 | ToW' : undefined,
    isStudioRoute
      ? 'Compose notes, match your handwriting, pick paper and scan filters, and export 300 DPI A4 handwritten PDF, PNG, or ZIP pages.'
      : undefined
  );

  // Scroll to section hash (e.g. /#how) or top on pathname changes for non-studio pages
  useEffect(() => {
    if (isStudioRoute) return;
    if (location.hash) {
      const targetId = location.hash.slice(1);
      const raf = requestAnimationFrame(() => {
        const el = document.getElementById(targetId);
        if (el) {
          const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
          el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth' });
        }
      });
      return () => cancelAnimationFrame(raf);
    }
    window.scrollTo({ top: 0, behavior: 'auto' });
    return undefined;
  }, [location.pathname, location.hash, isStudioRoute]);

  return (
    <>
      {studioMounted && (
        <div
          hidden={!isStudioRoute}
          inert={!isStudioRoute}
          className={isStudioRoute ? 'block' : 'hidden'}
        >
          <StudioPage />
        </div>
      )}

      {!isStudioRoute && (
        <div className="flex min-h-screen flex-col bg-paper-100 text-slate-900">
          <SiteHeader />
          <div className="flex-1">
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/about" element={<AboutPage />} />
              <Route path="/privacy" element={<PrivacyPage />} />
              <Route path="/terms" element={<TermsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </div>
          <SiteFooter />
        </div>
      )}
    </>
  );
}
