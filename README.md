# Handwrite A4 — Personalized Handwriting-to-A4 Note Generator

An end-to-end full-stack computer vision and document composition application that transforms **plain text/Markdown, PDFs, or images of notes** into realistic, multi-page **300 DPI A4 handwritten notes** matching your personal handwriting style—featuring dataset-backed multi-variant synthesis (`sivan22/hebrew-handwritten-dataset` & `EMNIST ByClass`), automatic Hebrew RTL layout, exportable `.ttf` custom fonts, and non-destructive Adobe Scan-style post-processing filters.

## Architecture

```text
handwrite-a4/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI routes, file uploads, filter & TTF export endpoints
│   │   ├── config.py                # Env vars, cache directories & MPS/CUDA/CPU auto-detection
│   │   ├── models/schemas.py        # Pydantic document, style, scan filter & compositor models
│   │   ├── services/
│   │   │   ├── input_parser.py      # Text / PDF (PyMuPDF + scanned OCR) / Image (Gemini + EasyOCR/Tesseract)
│   │   │   ├── style_extractor.py   # Fiducial homography, ink/bleed sampling, glyph extraction & persistence
│   │   │   ├── dataset_loader.py    # HF dataset loader (sivan22/hebrew-handwritten-dataset + EMNIST + priors)
│   │   │   ├── human_font_engine.py # Multi-variant tracking, human ink physics & fontTools .TTF builder
│   │   │   ├── synthesizer.py       # HandwritingEngine ABC + Hybrid / FewShotTorch (MPS) / External API
│   │   │   ├── humanizer.py         # Empirical-prior AR(1) baseline jitter, slant, kerning & elastic warps
│   │   │   ├── scan_filters.py      # Non-destructive Adobe Scan filters (Auto-Color, B&W, Grayscale, Whiteboard)
│   │   │   └── a4_compositor.py     # 300 DPI A4 LTR/RTL pagination, paper textures, multiply/bleed & PDF/ZIP
│   │   └── assets/                  # 300 DPI papers, OFL handwriting fonts, calibration template
│   ├── tests/                       # Pytest verification suite
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── components/              # UploadZone, StyleControls, A4Preview (Scan Filter Bar), CalibrationModal
    │   ├── api/client.js            # FastAPI client helpers
    │   └── App.jsx
    └── package.json
```

## Setup & Running Locally

### 1. Backend (FastAPI + Computer Vision)
```bash
cd handwrite-a4/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Optional: set GEMINI_API_KEY in .env for Vision LLM layout-aware OCR
uvicorn app.main:app --reload --port 8000
```

> **Apple Silicon / Local OCR Notes:**
> - PyTorch auto-detects `mps` on Apple Silicon, `cuda` on NVIDIA GPUs, or `cpu`.
> - Local offline image OCR (`EasyOCR`) works out of the box; optional `tesseract` CLI (`brew install tesseract`) and `GEMINI_API_KEY` are also supported.
> - First run caches `sivan22/hebrew-handwritten-dataset` (28 classes) and `EMNIST ByClass` (62 classes) under `backend/.dataset_cache/`.

### 2. Frontend (React + Vite + Tailwind CSS)
```bash
cd handwrite-a4/frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api/*` directly to `http://127.0.0.1:8000`.

### 3. Tests
```bash
cd handwrite-a4/backend
./.venv/bin/pytest -v
```
