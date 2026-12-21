"""Application configuration, environment loading, and compute device detection."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
ASSETS_DIR = APP_DIR / "assets"
PAPERS_DIR = ASSETS_DIR / "papers"
FONTS_DIR = ASSETS_DIR / "fonts"
CALIBRATION_DIR = ASSETS_DIR / "calibration"
SAMPLES_DIR = ASSETS_DIR / "samples"
DATASETS_CACHE_DIR = Path(os.getenv("DATASETS_CACHE_DIR") or (BACKEND_DIR / ".dataset_cache"))
STYLES_DIR = Path(os.getenv("STYLES_DIR") or (BACKEND_DIR / ".runtime_styles"))
JOBS_DIR = Path(os.getenv("JOBS_DIR") or (BACKEND_DIR / ".runtime_jobs"))


def detect_compute_device(preferred: str = "auto") -> dict[str, object]:
    """Detect best available compute device (mps, cuda, or cpu) without hardcoding CUDA."""
    pref = (preferred or "auto").lower().strip()
    torch_available = False
    mps_available = False
    cuda_available = False
    selected = "cpu"
    device_label = "CPU (NumPy / OpenCV)"

    try:
        import torch  # type: ignore

        torch_available = True
        mps_available = bool(
            getattr(torch.backends, "mps", None) and torch.backends.mps.is_available()
        )
        cuda_available = bool(torch.cuda.is_available())
    except Exception:
        torch_available = False

    if pref in {"mps", "cuda", "cpu"}:
        if pref == "mps" and mps_available:
            selected = "mps"
            device_label = "Apple Silicon MPS (PyTorch)"
        elif pref == "cuda" and cuda_available:
            selected = "cuda"
            device_label = "NVIDIA CUDA (PyTorch)"
        else:
            selected = "cpu"
            device_label = "CPU (NumPy / OpenCV)"
    else:
        if cuda_available:
            selected = "cuda"
            device_label = "NVIDIA CUDA (PyTorch)"
        elif mps_available:
            selected = "mps"
            device_label = "Apple Silicon MPS (PyTorch)"
        else:
            selected = "cpu"
            device_label = "CPU (NumPy / OpenCV)"

    return {
        "device": selected,
        "label": device_label,
        "torch_available": torch_available,
        "mps_available": mps_available,
        "cuda_available": cuda_available,
    }


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Personalized Handwriting-to-A4 Note Generator"
    app_env: Literal["development", "production", "test"] = "development"
    host: str = "0.0.0.0"
    port: int = 8000

    # Allowed browser origins (comma-separated).
    # Primary env var is ALLOWED_ORIGINS; CORS_ORIGINS is also accepted for backwards compatibility.
    # Add your live Vercel frontend URL (e.g. https://your-app.vercel.app) here in production.
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "CORS_ORIGINS"),
    )

    # Compute device ("auto", "mps", "cuda", "cpu")
    compute_device: str = "auto"

    # OCR / Vision Layer
    ocr_provider: Literal["auto", "gemini", "easyocr", "tesseract"] = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Synthesis Engine ("hybrid", "fewshot_torch", "external_api")
    synthesis_engine: Literal["hybrid", "fewshot_torch", "external_api"] = "hybrid"
    fewshot_checkpoint_path: str = ""
    external_synthesis_url: str = ""
    external_synthesis_api_key: str = ""

    # Upload & Caching Limits
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    max_cached_styles: int = Field(default=32, ge=4, le=512)
    max_cached_jobs: int = Field(default=24, ge=4, le=256)

    # A4 300 DPI Geometry (210mm x 297mm @ 300 DPI)
    a4_dpi: int = 300
    a4_width_px: int = 2480
    a4_height_px: int = 3508

    def get_cors_origins_list(self) -> list[str]:
        raw = self.cors_origins.strip()
        if not raw:
            return ["http://localhost:5173", "http://127.0.0.1:5173"]
        origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        # Never combine wildcard '*' with allow_credentials=True; prefer explicit origins.
        explicit = [origin for origin in origins if origin != "*"]
        if explicit:
            return explicit
        return ["*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance and ensure asset/runtime directories exist."""
    settings = Settings()
    for folder in (
        ASSETS_DIR,
        PAPERS_DIR,
        FONTS_DIR,
        CALIBRATION_DIR,
        SAMPLES_DIR,
        DATASETS_CACHE_DIR,
        STYLES_DIR,
        JOBS_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)
    return settings
