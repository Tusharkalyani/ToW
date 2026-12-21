import AboutCard from '../components/landing/AboutCard.jsx';
import Faq from '../components/landing/Faq.jsx';
import Features from '../components/landing/Features.jsx';
import Hero from '../components/landing/Hero.jsx';
import HowTo from '../components/landing/HowTo.jsx';
import UploadCard from '../components/landing/UploadCard.jsx';
import { usePageMeta } from '../hooks/usePageMeta.js';

export default function LandingPage() {
  usePageMeta(
    'ToW — Turn your notes into handwriting',
    'Drop in text, a PDF or a photo of notes and get multi-page 300 DPI A4 handwritten pages based on your style, ready to download as PDF or PNG.'
  );

  return (
    <main className="surface-atelier bg-paper-100 text-slate-900">
      <Hero />
      <UploadCard />

      {/* Alternating subtle architectural bands eliminate dead vertical voids */}
      <div className="py-12 md:py-16">
        <AboutCard />
      </div>

      <div className="border-y border-paper-300 bg-white py-12 md:py-16">
        <HowTo />
      </div>

      <div className="py-12 md:py-16">
        <Features />
      </div>

      <div className="border-t border-paper-300 bg-white py-12 md:py-16">
        <Faq />
      </div>
    </main>
  );
}
