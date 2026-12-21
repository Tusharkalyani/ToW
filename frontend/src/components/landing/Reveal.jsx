import { useInView } from '../../hooks/useInView.js';

/**
 * Reusable scroll-triggered reveal wrapper driven by IntersectionObserver
 * and GPU-only opacity/transform CSS transitions (honors reduced motion).
 */
export default function Reveal({
  as: Tag = 'div',
  delayMs = 0,
  className = '',
  children,
  ...rest
}) {
  const [ref, inView] = useInView();

  return (
    <Tag
      ref={ref}
      data-visible={inView ? 'true' : 'false'}
      style={delayMs ? { transitionDelay: `${delayMs}ms` } : undefined}
      className={`tow-reveal ${className}`}
      {...rest}
    >
      {children}
    </Tag>
  );
}
