import { useEffect, useRef, useState } from 'react';

/**
 * Lightweight IntersectionObserver hook (once: true) that triggers scroll-in
 * reveals and falls back immediately to visible under prefers-reduced-motion
 * or when IntersectionObserver is unavailable.
 */
export function useInView({ threshold = 0.12, rootMargin = '0px 0px -32px 0px' } = {}) {
  const ref = useRef(null);
  const [inView, setInView] = useState(() => {
    if (typeof window === 'undefined') return true;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return true;
    if (typeof IntersectionObserver === 'undefined') return true;
    return false;
  });

  useEffect(() => {
    if (inView) return undefined;
    const node = ref.current;
    if (!node || typeof IntersectionObserver === 'undefined') {
      setInView(true);
      return undefined;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry?.isIntersecting) {
          setInView(true);
          observer.disconnect();
        }
      },
      { threshold, rootMargin }
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, [inView, threshold, rootMargin]);

  return [ref, inView];
}
