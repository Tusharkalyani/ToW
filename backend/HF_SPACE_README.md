---
title: Handwrite-A4 Backend
emoji: ✍️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# Handwrite-A4 Backend (Hugging Face Spaces)

> **Important:** When uploading or pushing the `backend/` folder to your Hugging Face Space repository, rename or copy this file to `README.md` at the root of the Space repo so Hugging Face reads the YAML configuration above. (Our main project root `README.md` stays untouched.)

## Required Space Configuration
- **Secret:** `GEMINI_API_KEY` *(optional — enables Gemini Vision OCR; falls back to EasyOCR / Tesseract if omitted)*
- **Variable:** `ALLOWED_ORIGINS` — comma-separated list of allowed frontend origins (e.g. `https://your-app.vercel.app,http://localhost:5173`)
- **Health Check:** `GET /health`
