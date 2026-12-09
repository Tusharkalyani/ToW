# Project Workspace Rules — Handwritten A4 Notes Generator
- Read PROJECT_MAP.md before planning any task, and update it when adding new routes or modules.
## Architecture & Stack
- Frontend: React (Vite) + Tailwind CSS (`frontend/`)
- Backend: Python 3.11+ FastAPI, OpenCV, NumPy, Pillow, PyMuPDF (`backend/`)
- Runtime: macOS Apple Silicon (MPS / CPU). Never introduce CUDA-only or Windows-specific paths or dependencies.

## Engineering Guardrails
1. Always inspect existing files before editing; never guess file paths or API schemas.
2. Preserve backwards compatibility for all existing endpoints and working features unless explicitly asked to replace them.
3. Never leave mocked data, stubbed handlers, or non-functional UI buttons.
4. Keep modules clean and separated (do not dump image-processing logic into `main.py` or React components).
5. Always verify changes before finishing: run frontend build (`npm run build`) and backend checks/tests, and report exact commands run.

## Workflow Rule
- For every new feature, produce an Implementation Plan artifact first and wait for approval before modifying files.
- Keep diffs scoped strictly to the requested feature. Do not refactor unrelated files.