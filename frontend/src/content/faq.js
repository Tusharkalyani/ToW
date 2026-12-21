/**
 * FAQ entries verified directly against backend/app/main.py, config.py,
 * input_parser.py, style_extractor.py, synthesizer.py, a4_compositor.py,
 * and frontend/src/pages/StudioPage.jsx.
 */
export const FAQ_ITEMS = [
  {
    id: 'files',
    question: 'What files can I upload?',
    answer:
      'From this page you can upload Text (.txt), Markdown (.md, .markdown), PDF (.pdf), PNG (.png), JPG (.jpg, .jpeg), and WebP (.webp) files up to 25 MB. The backend parser also accepts .bmp, .tif, and .tiff images inside the studio. HEIC is not supported yet.',
  },
  {
    id: 'how-copy',
    question: 'How does it copy my handwriting?',
    answer:
      'It measures ink colour, slant angle, stroke width, and character and word spacing from your sample, then reuses the letters it can extract. Filling out the two-page ArUco calibration sheet gives the best match because each glyph sits in its own aligned cell alongside natural sample strips.',
  },
  {
    id: 'exact-match',
    question: 'Will it look exactly like my writing?',
    answer:
      'Not always. Letters missing from your sample are filled with fallback handwriting font shapes (and optional dataset variants), so always inspect the rendered preview before exporting.',
  },
  {
    id: 'scanned-ocr',
    question: 'Can it read scanned PDFs and photos?',
    answer:
      'Yes, using OCR. Digital PDFs are read directly with PyMuPDF, while photos and scanned PDF pages go through OCR (Gemini Vision when configured on the backend, otherwise EasyOCR or Tesseract if installed). Review the extracted text in the editor before generating, because OCR can make mistakes.',
  },
  {
    id: 'downloads',
    question: 'What can I download?',
    answer:
      'You can download a multi-page A4 PDF, individual 300 DPI PNG pages, or a ZIP archive of all PNG pages. Inside the Hand & Ink step of the studio, you can also export your style profile as a .TTF font.',
  },
  {
    id: 'privacy-files',
    question: 'Where do my files go?',
    answer:
      'Files are sent to the ToW backend for processing. Uploaded note files are parsed in memory and not saved raw, but your extracted Markdown text, settings, and generated pages (PNG, WebP, PDF, ZIP) are cached on the backend disk (up to 24 jobs by count, with oldest jobs evicted when the cap is exceeded and on server restart). Extracted handwriting style profiles are also cached on disk (up to 32 non-preset styles in memory; older folders on disk are pruned on server restart). There is no automatic time-based deletion. If GEMINI_API_KEY is configured on the backend, OCR images and scanned PDF pages may be sent to Google’s Gemini API (and if an external synthesis URL is configured and selected, synthesis requests go there). Your browser’s localStorage only saves optional default Assignment Header details (name, registration number, subject, custom fields, and layout preferences)—never your uploaded files or notes.',
  },
  {
    id: 'free',
    question: 'Is it free?',
    answer:
      'Yes. There is no payment, subscription, pricing tier, or account system in the app.',
  },
  {
    id: 'academic-submission',
    question: 'Can I submit the pages as handwritten work?',
    answer:
      'Only where that is allowed. Check your institution’s rules and academic integrity policy before submitting generated pages.',
  },
];
