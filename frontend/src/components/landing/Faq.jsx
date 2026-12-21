import { useId, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { FAQ_ITEMS } from '../../content/faq.js';
import Reveal from './Reveal.jsx';

/**
 * Zero-jump accessible FAQ accordion (#faq) using CSS Grid row animation
 * (grid-rows-[0fr] ↔ grid-rows-[1fr]) for silky expand/collapse across every
 * modern browser including Firefox and Safari, with single-open behavior.
 */
export default function Faq() {
  const baseId = useId();
  const [openId, setOpenId] = useState(FAQ_ITEMS[0]?.id ?? null);

  const toggleItem = (id) => {
    setOpenId((prev) => (prev === id ? null : id));
  };

  return (
    <section
      id="faq"
      aria-labelledby="faq-heading"
      className="mx-auto max-w-4xl scroll-mt-24 px-4 sm:px-6 lg:px-8"
    >
      <Reveal className="text-center">
        <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-cobalt-700">
          FAQ
        </p>
        <h2
          id="faq-heading"
          className="mt-2 font-serif text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl"
        >
          Frequently Asked Questions
        </h2>
      </Reveal>

      <div className="mt-8 space-y-2.5">
        {FAQ_ITEMS.map((item) => {
          const isOpen = openId === item.id;
          const buttonId = `${baseId}-btn-${item.id}`;
          const panelId = `${baseId}-panel-${item.id}`;

          return (
            <div
              key={item.id}
              className={`rounded-xl border transition-[border-color,background-color,box-shadow] duration-200 ease-out ${
                isOpen
                  ? 'border-cobalt-200 bg-cobalt-50/40 shadow-[0_6px_20px_-16px_rgba(37,99,235,0.45)]'
                  : 'border-paper-300 bg-white hover:border-slate-300'
              }`}
            >
              <button
                id={buttonId}
                type="button"
                aria-expanded={isOpen}
                aria-controls={panelId}
                onClick={() => toggleItem(item.id)}
                className="flex w-full items-center justify-between gap-4 rounded-xl px-5 py-4 text-left text-[15px] font-semibold text-slate-900 transition-colors hover:text-cobalt-700 sm:px-6 sm:text-base"
              >
                <span>{item.question}</span>
                <ChevronDown
                  className={`h-4 w-4 shrink-0 text-cobalt-600 transition-transform duration-200 ease-out ${
                    isOpen ? 'rotate-180' : 'rotate-0'
                  }`}
                  aria-hidden="true"
                />
              </button>

              <div
                id={panelId}
                role="region"
                aria-labelledby={buttonId}
                inert={!isOpen}
                data-open={isOpen ? 'true' : 'false'}
                className="faq-grid-panel"
              >
                <div className="overflow-hidden">
                  <p className="px-5 pb-4 pt-0 text-sm leading-relaxed text-slate-600 sm:px-6 sm:pb-5 sm:text-[15px]">
                    {item.answer}
                  </p>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
