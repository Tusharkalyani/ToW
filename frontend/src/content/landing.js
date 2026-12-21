export const ACCEPTED_EXTENSIONS = [
  '.txt',
  '.md',
  '.markdown',
  '.pdf',
  '.png',
  '.jpg',
  '.jpeg',
  '.webp',
];

export const ACCEPT_ATTR = ACCEPTED_EXTENSIONS.join(',');
export const MAX_UPLOAD_MB = 25;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

export const GITHUB_REPO_URL = 'https://github.com/Tusharkalyani/ToW';
export const GITHUB_ISSUES_URL = 'https://github.com/Tusharkalyani/ToW/issues';
export const GITHUB_PROFILE_URL = 'https://github.com/Tusharkalyani';

export const HOW_TO_STEPS = [
  {
    number: '1',
    title: 'Add your notes',
    description: 'Type them, or upload a text file, PDF or image.',
  },
  {
    number: '2',
    title: 'Set your handwriting',
    description: 'Pick a preset, or upload a sample or filled calibration sheet.',
  },
  {
    number: '3',
    title: 'Choose paper and finish',
    description: 'Paper template, header, ink, scan filter or desk photo.',
  },
  {
    number: '4',
    title: 'Generate and download',
    description: 'Check the preview, then export PDF, PNG or ZIP.',
  },
];

export const FEATURE_ITEMS = [
  {
    id: 'handwriting',
    icon: 'PenTool',
    title: 'Your handwriting',
    description:
      'Upload a freeform writing sample or fill the two-page ArUco calibration sheet to match ink colour, slant, stroke weight, spacing, and extracted letters.',
  },
  {
    id: 'paper-templates',
    icon: 'FileText',
    title: '8 paper templates',
    description:
      'Choose from Plain A4, Assignment Ruled, Assignment Bordered, 3-Hole Ruled, Spiral Notebook, Lab / Eng Grid, Dotted Journal, and Exam Ivory.',
  },
  {
    id: 'assignment-header',
    icon: 'ClipboardList',
    title: 'Assignment header',
    description:
      'Add a handwritten title, name, registration number, subject, date, and custom fields in four layouts across the first page or all pages.',
  },
  {
    id: 'tables-equations',
    icon: 'Sigma',
    title: 'Tables and equations',
    description:
      'Markdown tables and LaTeX equations are drawn as hand-inked strokes and symbols in the same pen colour, thickness, and page slant.',
  },
  {
    id: 'scan-filters',
    icon: 'SlidersHorizontal',
    title: '12 scan filters',
    description:
      'Non-destructive scanner presets including Auto-Color, Magic Color, B&W Document, Grayscale, Whiteboard, Vintage, Warm Lamp, and Xerox Scan.',
  },
  {
    id: 'desk-photo',
    icon: 'Camera',
    title: 'Desk photo',
    description:
      'Render realistic sheets resting on a wood desk, fabric, matte table, or desk mat with 3D paper curl, room lighting, contact shadows, and backside ghosting.',
  },
];

export const PIPELINE_STAGES = [
  {
    step: '01',
    title: 'Parse',
    description:
      'Plain text and Markdown are structured directly into headings, lists, quotes, tables, and LaTeX math blocks. Digital PDFs use PyMuPDF layout and table detection; photos and scanned PDF pages fall back to OCR (Gemini Vision when configured, EasyOCR, or Tesseract).',
  },
  {
    step: '02',
    title: 'Style extraction',
    description:
      'From a freeform photo or the two-page ArUco calibration PDF, OpenCV measures ink colour, stroke width, slant angle, and character/word spacing, then slices and stores reusable glyph templates alongside natural sample strip metrics.',
  },
  {
    step: '03',
    title: 'Synthesis',
    description:
      'A hybrid handwriting engine lays out each line with margin-aware wrapping, anti-repetition glyph variants, cursive joins, baseline drift, hand-drawn table strokes, and AST-laid-out math equations. Missing glyphs fall back to bundled/system handwriting fonts or EMNIST variants.',
  },
  {
    step: '04',
    title: 'Compositing',
    description:
      'Ink and highlight layers are multiply-blended onto 300 DPI procedural A4 paper textures (2480 × 3508 px) with optional handwritten assignment headers, per-page overrides, and page numbers.',
  },
  {
    step: '05',
    title: 'Filters & desk photo',
    description:
      'Non-destructive post-processing adds either one of 12 scan filters (brightness, contrast, sharpness, shadow cleanup) or a 3D desk photo simulation with paper heightfields, perspective remap, lighting, and subtle ambient details before exporting PDF, PNG, or ZIP.',
  },
];

export const TECH_STACK = [
  { name: 'React 19', role: 'Frontend UI & Studio state' },
  { name: 'Vite', role: 'Dev server & production bundler' },
  { name: 'Tailwind CSS', role: 'Dual-surface design tokens & layout' },
  { name: 'FastAPI', role: 'Python 3.11+ REST backend' },
  { name: 'OpenCV', role: 'ArUco calibration, OCR prep, 3D remap & scan filters' },
  { name: 'Pillow', role: 'Image decoding, text rasterization & PDF/WebP/PNG I/O' },
  { name: 'PyMuPDF', role: 'PDF text/table extraction & page rasterization' },
];
