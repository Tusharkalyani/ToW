"""FastAPI application entry point for Personalized Handwriting-to-A4 Note Generator."""

from __future__ import annotations

import base64
import io
import logging
import platform
import time
from contextlib import asynccontextmanager
from typing import Literal, Optional
from urllib.parse import urlencode

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from PIL import Image

from app.assets.asset_builder import build_calibration_assets, ensure_all_assets
from app.assets.paper_templates import list_paper_templates_metadata
from app.config import detect_compute_device, get_settings
from app.models.schemas import (
    DeskPhotoRenderRequest,
    DeskPhotoSettings,
    ExportJobRequest,
    FilterPreviewRequest,
    GenerateRequest,
    GenerateResponse,
    HandwritingStyleProfile,
    HumanizeSettings,
    MathPreviewRequest,
    MathPreviewResponse,
    PaperTemplatesResponse,
    ParseResponse,
    ScanFilterRequest,
)
from app.services.a4_compositor import (
    A4CompositorService,
    JobRecord,
    _composite_ink_and_highlight,
    compute_overrides_digest,
    desk_settings_to_config,
    get_filtered_page_path,
    get_filtered_pdf_path,
    get_filtered_zip_path,
    get_job_store,
    normalize_page_overrides_map,
    resolve_base_page_for_job,
    resolve_effective_post_for_page,
    resolve_ink_rgb,
)
from app.services.dataset_loader import get_dataset_manager
from app.services.desk_photo import get_desk_photo_catalog, render_desk_photo
from app.services.equation_renderer import render_equation_box
from app.services.human_font_engine import build_custom_ttf
from app.services.input_parser import InputParserService, OCRBackendUnavailableError
from app.services.scan_filters import (
    FILTER_PRESETS_CATALOG,
    FilterPreset,
    ScanFilterConfig,
    apply_scan_filter,
    generate_filter_thumbnails,
    get_default_thumbnail_sample,
)
from app.services.style_extractor import (
    StyleExtractorService,
    build_preset_style,
    get_style_store,
)
from app.services.synthesizer import _discover_font_for_hint, get_synthesis_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    ensure_all_assets()
    # Prune stale on-disk caches left over from previous server runs so disk usage stays bounded.
    pruned_jobs = get_job_store().prune_disk_cache(settings.max_cached_jobs)
    pruned_styles = get_style_store().prune_disk_cache(settings.max_cached_styles)
    if pruned_jobs or pruned_styles:
        logger.info("Startup cache cleanup removed %d old job(s) and %d old style(s).", pruned_jobs, pruned_styles)
    # Warm default preset style
    build_preset_style("natural_cursive")
    logger.info(
        "Handwrite-A4 backend ready (device=%s, env=%s)",
        detect_compute_device(settings.compute_device)["device"],
        settings.app_env,
    )
    yield


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
)

# Configure CORS from ALLOWED_ORIGINS (or legacy CORS_ORIGINS) as a comma-separated list.
# On Hugging Face Spaces, set ALLOWED_ORIGINS to include your live https://<app>.vercel.app URL.
_cors_origins = settings.get_cors_origins_list()
_allow_credentials = _cors_origins != ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

_parser_service = InputParserService(settings)
_style_service = StyleExtractorService(settings)
_compositor_service = A4CompositorService(settings)


async def _read_upload_bounded(upload: UploadFile) -> bytes:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_mb} MB.",
        )
    return data


@app.get("/health")
def health_lightweight() -> dict[str, object]:
    """Lightweight liveness/readiness check (avoids triggering dataset downloads)."""
    dev = detect_compute_device(settings.compute_device)
    return {
        "status": "ok",
        "python_version": platform.python_version(),
        "device": dev["device"],
        "compute": dev,
    }


@app.get("/api/health")
def health() -> dict[str, object]:
    dev = detect_compute_device(settings.compute_device)
    ocr_backends = _parser_service.get_available_ocr_backends()
    dm = get_dataset_manager()
    heb_bank, priors = dm.get_hebrew_glyphs_and_priors()
    emnist_bank = dm.get_emnist_glyphs()
    return {
        "status": "ok",
        "compute": dev,
        "ocr_backends": ocr_backends,
        "synthesis_engines": {
            "hybrid": True,
            "fewshot_torch": bool(dev["torch_available"]),
            "external_api": bool(settings.external_synthesis_url.strip()),
        },
        "datasets": {
            "hebrew_classes": len(heb_bank),
            "emnist_classes": len(emnist_bank),
            "human_priors_samples": priors.samples_analyzed,
        },
        "font_export": True,
        "desk_photo_3d": True,
        "a4_dimensions_px": [settings.a4_width_px, settings.a4_height_px],
        "a4_dpi": settings.a4_dpi,
    }


@app.get("/api/presets")
def get_presets() -> dict[str, object]:
    return {
        "papers": [
            {"id": "ruled", "label": "College Ruled", "description": "Classic lined notebook with margin"},
            {"id": "plain", "label": "Plain A4 Bond", "description": "Crisp 100gsm off-white sheet"},
            {"id": "grid", "label": "Engineering Grid", "description": "5mm technical square grid"},
            {"id": "dotgrid", "label": "Dot Grid", "description": "Minimalist 5mm bullet dots"},
            {"id": "vintage", "label": "Warm Stationery", "description": "Cream aged cotton paper"},
        ],
        "styles": [
            {"id": "natural_cursive", "label": "Natural Cursive"},
            {"id": "neat_print", "label": "Neat Study Print"},
            {"id": "student_ballpoint", "label": "Everyday Ballpoint"},
            {"id": "architect_caps", "label": "Architectural Notebook"},
        ],
        "inks": [
            {"id": "sampled", "label": "Match Reference Sample", "hex": None},
            {"id": "ballpoint_blue", "label": "Ballpoint Blue", "hex": "#183a92"},
            {"id": "gel_black", "label": "Gel Black", "hex": "#16181e"},
            {"id": "fountain_indigo", "label": "Fountain Indigo", "hex": "#202660"},
            {"id": "pencil_graphite", "label": "Graphite Pencil", "hex": "#4a4e54"},
            {"id": "custom", "label": "Custom Color", "hex": "#1a3a8a"},
        ],
        "realism_modes": [
            {"id": "clean", "label": "Clean Digital"},
            {"id": "scanned", "label": "Flatbed Scan"},
            {"id": "desk_photo", "label": "Desk Photo"},
        ],
        "scan_filters": FILTER_PRESETS_CATALOG,
        "desk_photo": get_desk_photo_catalog(),
    }


@app.get("/api/paper-templates", response_model=PaperTemplatesResponse)
def get_paper_templates() -> dict[str, object]:
    """Return metadata and visual preview descriptors for all 8 curated A4 paper templates."""
    return {
        "default_template": "three_hole_ruled",
        "templates": list_paper_templates_metadata(),
    }


@app.get("/api/calibration/template")
def download_calibration_template(
    format: Literal["pdf", "png"] = Query(default="pdf"),
    page: Optional[int] = Query(default=None, ge=1, le=2),
) -> FileResponse:
    png_path, pdf_path, _spec_path = build_calibration_assets(page=page)
    if format == "png":
        suffix = f"_p{page}" if page in (1, 2) else ""
        return FileResponse(
            path=str(png_path),
            media_type="image/png",
            filename=f"handwrite_a4_calibration_sheet{suffix}.png",
        )
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename="handwrite_a4_calibration_sheet.pdf",
    )


@app.post("/api/style/preset", response_model=HandwritingStyleProfile)
def select_preset_style(
    preset: Literal["natural_cursive", "neat_print", "student_ballpoint", "architect_caps"] = Query(
        default="natural_cursive"
    ),
) -> HandwritingStyleProfile:
    style_data = build_preset_style(preset)
    return style_data.profile


@app.post("/api/style/analyze", response_model=HandwritingStyleProfile)
async def analyze_style_reference(
    file: Optional[UploadFile] = File(default=None),
    files: Optional[list[UploadFile]] = File(default=None),
    mode: Literal["auto", "calibration", "freeform"] = Form(default="auto"),
    transcript: Optional[str] = Form(default=None),
    merge_style_id: Optional[str] = Form(default=None),
) -> HandwritingStyleProfile:
    upload_list = ([file] if file is not None else []) + (files or [])
    if not upload_list:
        raise HTTPException(status_code=400, detail="Provide at least one calibration image or PDF file.")

    decoded_pages: list[np.ndarray] = []
    names: list[str] = []
    for up in upload_list:
        data = await _read_upload_bounded(up)
        fname = up.filename or "Uploaded Handwriting Sample"
        names.append(fname)
        try:
            decoded_pages.extend(_style_service.decode_reference_bytes(data, filename=fname))
        except Exception as exc:
            logger.exception("Failed to decode uploaded style reference '%s'", fname)
            raise HTTPException(status_code=422, detail=f"Could not read handwriting file '{fname}': {exc}") from exc

    if not decoded_pages:
        raise HTTPException(status_code=422, detail="Uploaded file(s) contained no readable pages.")

    base_style = get_style_store().get(merge_style_id) if merge_style_id else None
    sample_label = names[0] if len(names) == 1 else f"{names[0]} (+{len(names) - 1} more)"
    try:
        style_data = _style_service.analyze_reference_pages(
            pages_rgb=decoded_pages,
            mode=mode,
            transcript=transcript,
            sample_name=sample_label,
            base_style=base_style,
        )
    except Exception as exc:
        logger.exception("Style extraction failed")
        raise HTTPException(status_code=422, detail=f"Could not analyze handwriting image: {exc}") from exc
    return style_data.profile


@app.post("/api/parse", response_model=ParseResponse)
async def parse_input_source(
    file: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
    ocr_provider: Literal["auto", "gemini", "easyocr", "tesseract"] = Form(default="auto"),
) -> ParseResponse:
    if file is not None:
        raw = await _read_upload_bounded(file)
        fname = (file.filename or "").lower()
        ctype = (file.content_type or "").lower()

        if fname.endswith((".txt", ".md", ".markdown")) or ctype.startswith("text/"):
            decoded = raw.decode("utf-8", errors="replace")
            return _parser_service.parse_plain_text(decoded)

        if fname.endswith(".pdf") or ctype == "application/pdf":
            try:
                return await _parser_service.parse_pdf(raw, ocr_provider=ocr_provider)
            except Exception as exc:
                logger.exception("PDF parsing failed")
                raise HTTPException(status_code=422, detail=f"PDF parsing failed: {exc}") from exc

        if fname.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")) or ctype.startswith(
            "image/"
        ):
            mime = ctype if ctype.startswith("image/") else "image/png"
            try:
                return await _parser_service.parse_image(raw, mime_type=mime, ocr_provider=ocr_provider)
            except OCRBackendUnavailableError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except Exception as exc:
                logger.exception("Image OCR failed")
                raise HTTPException(status_code=422, detail=f"Image OCR failed: {exc}") from exc

        raise HTTPException(
            status_code=415,
            detail="Unsupported file format. Please upload .txt, .md, .pdf, or an image (.png, .jpg, .webp).",
        )

    if text is not None and text.strip():
        return _parser_service.parse_plain_text(text)

    raise HTTPException(status_code=400, detail="Provide either 'text' or a 'file' to parse.")


@app.post("/api/math/preview", response_model=MathPreviewResponse)
def preview_math_equation(req: MathPreviewRequest) -> MathPreviewResponse:
    """Render a fast, ink-matched handwritten preview of a LaTeX math expression."""
    t0 = time.perf_counter()
    style_data = get_style_store().get(req.style_id) if req.style_id else None
    if style_data is None:
        style_data = build_preset_style(req.preset_style)

    eff_settings = HumanizeSettings(
        ink_mode=req.ink_mode,
        ink_color=req.ink_color,
        font_size=req.font_size,
        stroke_thickness=req.stroke_thickness,
        slant_override=req.slant_override,
        seed=req.seed,
        use_dataset_variants=False,
    )
    engine = get_synthesis_engine("hybrid", settings)
    prepared = engine.prepare_style(style_data, eff_settings)
    xh = eff_settings.font_size * 0.78
    eq_box = render_equation_box(
        req.latex,
        engine=engine,
        prepared=prepared,
        settings=eff_settings,
        target_x_height_px=xh,
        seed=req.seed,
        display_mode=req.display_mode,
        max_width_px=960.0,
    )
    pad_x, pad_y = 20, 14
    pw = max(64, eq_box.width_px + pad_x * 2)
    ph = max(44, eq_box.height_px + pad_y * 2)
    paper = np.full((ph, pw, 3), (253, 252, 249), dtype=np.uint8)
    ink_alpha = np.zeros((ph, pw), dtype=np.float32)
    hl_alpha = np.zeros((ph, pw), dtype=np.float32)
    pool_alpha = np.zeros((ph, pw), dtype=np.float32)
    ink_alpha[pad_y : pad_y + eq_box.height_px, pad_x : pad_x + eq_box.width_px] = eq_box.alpha
    pool_alpha[pad_y : pad_y + eq_box.height_px, pad_x : pad_x + eq_box.width_px] = eq_box.pooling_mask

    ink_rgb = resolve_ink_rgb(eff_settings, style_data)
    composited = _composite_ink_and_highlight(
        paper,
        ink_alpha,
        hl_alpha,
        ink_rgb=ink_rgb,
        bleed_rgb=style_data.profile.ink_bleed_rgb,
        pooling_layer=pool_alpha,
        is_pencil=(eff_settings.ink_mode == "pencil_graphite"),
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return MathPreviewResponse(
        image_b64=_encode_array_webp_b64(composited, quality=88),
        width_px=pw,
        height_px=ph,
        render_time_ms=elapsed_ms,
        fallback_used=eq_box.fallback_used,
    )


@app.post("/api/generate", response_model=GenerateResponse)
def generate_a4_notes(req: GenerateRequest) -> GenerateResponse:
    store = get_style_store()
    if req.style_id:
        style_data = store.get(req.style_id)
        if style_data is None:
            raise HTTPException(
                status_code=404,
                detail=f"Handwriting style '{req.style_id}' not found or expired. Re-upload your sample or choose a preset.",
            )
    else:
        style_data = build_preset_style(req.preset_style)

    try:
        return _compositor_service.generate(
            markdown=req.markdown,
            style_data=style_data,
            settings=req.settings,
            header_config=req.header_config,
            filter_config=req.filter,
            page_overrides=req.page_overrides,
            job_id=req.job_id,
            page_index=req.page_index,
            preset_style=req.preset_style,
        )
    except Exception as exc:
        logger.exception("A4 note generation failed")
        raise HTTPException(status_code=500, detail=f"Handwriting synthesis failed: {exc}") from exc


@app.get("/api/style/{style_id}/export-font")
def export_custom_font(style_id: str) -> Response:
    style_data = get_style_store().get(style_id)
    if style_data is None and style_id.startswith("preset_"):
        style_data = build_preset_style(style_id.removeprefix("preset_"))
    if style_data is None:
        raise HTTPException(status_code=404, detail=f"Style '{style_id}' not found.")

    fb_path, _ = _discover_font_for_hint(style_data.fallback_font_hint)
    ttf_bytes = build_custom_ttf(style_data, fallback_font_path=str(fb_path) if fb_path else None)
    return Response(
        content=ttf_bytes,
        media_type="font/ttf",
        headers={"Content-Disposition": f'attachment; filename="handwrite_a4_{style_id}.ttf"'},
    )


def _make_filter_cfg(
    preset: FilterPreset,
    intensity: float,
    contrast: float,
    brightness: float,
    sharpness: float,
    shadow_cleanup: float = 0.0,
) -> ScanFilterConfig:
    return ScanFilterConfig(
        preset=preset,
        intensity=intensity,
        contrast=contrast,
        brightness=brightness,
        sharpness=sharpness,
        shadow_cleanup=shadow_cleanup,
    )


def _build_page_query(
    filter_req: Optional[ScanFilterRequest],
    realism: Optional[str] = None,
    dp_key: Optional[str] = None,
    version_tag: Optional[str] = None,
    ov_key: Optional[str] = None,
) -> str:
    flt = filter_req or ScanFilterRequest()
    params: dict[str, str] = {
        "filter": flt.preset,
        "intensity": f"{flt.intensity:.2f}",
        "contrast": f"{flt.contrast:.2f}",
        "brightness": f"{flt.brightness:.2f}",
        "sharpness": f"{flt.sharpness:.2f}",
        "shadow_cleanup": f"{flt.shadow_cleanup:.2f}",
    }
    if realism:
        params["realism"] = realism
    if dp_key:
        params["dp_key"] = dp_key
    if version_tag:
        params["v"] = version_tag
    if ov_key:
        params["ov_key"] = ov_key
    return urlencode(params)


def _active_desk_dp_key(rec: JobRecord, realism_mode: Optional[str] = None) -> Optional[str]:
    eff = realism_mode or rec.realism_mode
    if eff == "desk_photo" and rec.active_desk_photo:
        return f"{desk_settings_to_config(rec.active_desk_photo).cache_key()}_p{rec.desk_target_page}"
    return None


def _build_job_urls(
    rec: JobRecord,
    filter_req: Optional[ScanFilterRequest],
    realism: Optional[str] = None,
    dp_key: Optional[str] = None,
    page_overrides: Optional[dict[int, dict[str, object]]] = None,
    force_per_page: bool = False,
) -> dict[str, object]:
    ov_map = page_overrides if page_overrides is not None else (rec.page_overrides or {})
    if not ov_map and not force_per_page:
        q = _build_page_query(filter_req, realism=realism, dp_key=dp_key)
        raw_q = _build_page_query(ScanFilterRequest(preset="original"), realism=realism, dp_key=dp_key)
        pages = [
            {
                "page_number": p_num,
                "preview_url": f"/api/jobs/{rec.job_id}/pages/{p_num}?format=webp&{q}",
                "download_png_url": f"/api/jobs/{rec.job_id}/pages/{p_num}?format=png&{q}",
                "raw_preview_url": f"/api/jobs/{rec.job_id}/pages/{p_num}?format=webp&{raw_q}",
            }
            for p_num in range(1, rec.page_count + 1)
        ]
        return {
            "pages": pages,
            "pdf_download_url": f"/api/jobs/{rec.job_id}/export/pdf?{q}",
            "zip_download_url": f"/api/jobs/{rec.job_id}/export/zip?{q}",
        }

    base_flt_cfg = (
        _make_filter_cfg(
            filter_req.preset,
            filter_req.intensity,
            filter_req.contrast,
            filter_req.brightness,
            filter_req.sharpness,
            filter_req.shadow_cleanup,
        )
        if filter_req is not None
        else None
    )
    pages = []
    for p_num in range(1, rec.page_count + 1):
        p_idx0 = p_num - 1
        eff_mode_p, eff_dp_p, eff_flt_p, p_ov, _ = resolve_effective_post_for_page(
            rec,
            p_num,
            filter_cfg=base_flt_cfg,
            realism_override=realism,
            page_overrides=ov_map,
        )
        flt_req_p = ScanFilterRequest(
            preset=eff_flt_p.preset,
            intensity=eff_flt_p.intensity,
            contrast=eff_flt_p.contrast,
            brightness=eff_flt_p.brightness,
            sharpness=eff_flt_p.sharpness,
            shadow_cleanup=eff_flt_p.shadow_cleanup,
        )
        sess_seed = int((rec.active_desk_photo or {}).get("seed", eff_dp_p.get("seed", 42)))
        dp_key_p = (
            f"{desk_settings_to_config(eff_dp_p, page_index=p_idx0, session_seed=sess_seed).cache_key()}_p{p_num}"
            if eff_mode_p == "desk_photo"
            else None
        )
        raw_sig = rec.page_raw_sigs[p_idx0] if p_idx0 < len(rec.page_raw_sigs) else ""
        v_tag = f"{raw_sig}_{compute_overrides_digest(eff_flt_p, {0: p_ov} if p_ov else {}, global_realism=eff_mode_p, global_desk_photo=eff_dp_p)}"
        q_p = _build_page_query(flt_req_p, realism=eff_mode_p, dp_key=dp_key_p, version_tag=v_tag)
        raw_q_p = _build_page_query(ScanFilterRequest(preset="original"), realism=eff_mode_p, dp_key=dp_key_p, version_tag=v_tag)
        pages.append(
            {
                "page_number": p_num,
                "preview_url": f"/api/jobs/{rec.job_id}/pages/{p_num}?format=webp&{q_p}",
                "download_png_url": f"/api/jobs/{rec.job_id}/pages/{p_num}?format=png&{q_p}",
                "raw_preview_url": f"/api/jobs/{rec.job_id}/pages/{p_num}?format=webp&{raw_q_p}",
            }
        )

    ov_digest = compute_overrides_digest(
        filter_req or rec.global_filter,
        ov_map,
        global_realism=realism or rec.realism_mode,
        global_desk_photo=rec.active_desk_photo,
    )
    exp_q = _build_page_query(filter_req, realism=realism, dp_key=dp_key, ov_key=ov_digest)
    return {
        "pages": pages,
        "pdf_download_url": f"/api/jobs/{rec.job_id}/export/pdf?{exp_q}",
        "zip_download_url": f"/api/jobs/{rec.job_id}/export/zip?{exp_q}",
    }


def _encode_array_webp_b64(arr: np.ndarray, quality: int = 86) -> str:
    buf = io.BytesIO()
    mode = "RGBA" if (arr.ndim == 3 and arr.shape[2] == 4) else "RGB"
    Image.fromarray(arr, mode=mode).save(buf, format="WEBP", quality=quality)
    return f"data:image/webp;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


@app.post("/api/desk-photo/render")
def render_desk_photo_endpoint(req: DeskPhotoRenderRequest) -> dict[str, object]:
    """Non-destructively render 3D Desk Photo view (fast preview ~1400px or full export)."""
    t0 = time.perf_counter()
    dp_settings = DeskPhotoSettings(
        surface=req.surface,
        posture=req.posture,
        lighting=req.lighting,
        waviness=req.waviness,
        camera_angle=req.camera_angle,
        shadow_strength=req.shadow_strength,
        phone_shadow=req.phone_shadow,
        camera_realism=req.camera_realism,
        backside_ghosting=req.backside_ghosting,
        seed=req.seed,
        apply_to_all_pages=req.apply_to_all_pages,
        unique_shot_per_page=req.unique_shot_per_page,
        ambient_details=req.ambient_details,
    )
    standalone_idx = req.page_index if req.page_index is not None else max(0, req.page_number - 1)
    cfg = desk_settings_to_config(dp_settings, page_index=standalone_idx)

    # Standalone base64 image mode (when no job_id is specified)
    if not req.job_id:
        if not req.image_b64:
            raise HTTPException(status_code=400, detail="Provide either 'job_id' or 'image_b64'.")
        try:
            raw_b64 = req.image_b64.split(",")[-1]
            src_arr = np.array(Image.open(io.BytesIO(base64.b64decode(raw_b64))).convert("RGB"), dtype=np.uint8)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid base64 image: {exc}") from exc

        rendered = render_desk_photo(src_arr, config=cfg, preview=req.preview)
        buf = io.BytesIO()
        fmt = "WEBP" if req.preview else "PNG"
        Image.fromarray(rendered, mode="RGB").save(buf, format=fmt, quality=90)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        mime = "image/webp" if req.preview else "image/png"
        return {
            "cache_key": cfg.cache_key(),
            "width_px": int(rendered.shape[1]),
            "height_px": int(rendered.shape[0]),
            "preview": req.preview,
            "render_time_ms": elapsed_ms,
            "image_b64": f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode('ascii')}",
        }

    store = get_job_store()
    rec = store.get(req.job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated job not found or expired.")
    target_page_num = (req.page_index + 1) if req.page_index is not None else req.page_number
    if target_page_num < 1 or target_page_num > rec.page_count:
        raise HTTPException(status_code=404, detail=f"Page {target_page_num} out of range (1..{rec.page_count}).")

    if req.page_overrides is not None:
        ov_map = normalize_page_overrides_map(req.page_overrides)
        rec.page_overrides = ov_map
        if req.page_index is None:
            rec.realism_mode = "desk_photo"
            rec.active_desk_photo = dp_settings.model_dump()
            rec.desk_target_page = target_page_num
    elif req.page_index is not None:
        p_ov = dict(rec.page_overrides.get(req.page_index) or {})
        p_ov["realism_mode"] = "desk_photo"
        p_ov["desk_photo"] = dp_settings.model_dump()
        rec.page_overrides[req.page_index] = p_ov
    else:
        rec.realism_mode = "desk_photo"
        rec.active_desk_photo = dp_settings.model_dump()
        rec.desk_target_page = target_page_num

    rec.exports_stale = True
    store.update_meta(rec)

    flt_req = req.filter or (ScanFilterRequest(**rec.global_filter) if rec.global_filter else ScanFilterRequest())
    filter_cfg = _make_filter_cfg(
        flt_req.preset,
        flt_req.intensity,
        flt_req.contrast,
        flt_req.brightness,
        flt_req.sharpness,
        flt_req.shadow_cleanup,
    )
    eff_mode_p, eff_dp_p, eff_flt_p, p_ov, _ = resolve_effective_post_for_page(
        rec,
        target_page_num,
        filter_cfg=filter_cfg,
        desk_settings=dp_settings if req.page_overrides is None else None,
        realism_override="desk_photo" if req.page_index is not None or req.page_overrides is None else None,
        page_overrides=rec.page_overrides,
    )
    sess_seed = int((rec.active_desk_photo or {}).get("seed", eff_dp_p.get("seed", 42)))
    eff_dp_cfg = desk_settings_to_config(eff_dp_p, page_index=max(0, target_page_num - 1), session_seed=sess_seed)

    out_fmt = "webp" if req.preview else "png"
    target_path = get_filtered_page_path(
        rec,
        target_page_num,
        eff_flt_p,
        format=out_fmt,
        desk_settings=eff_dp_p,
        realism_override=eff_mode_p,
        target_page=target_page_num,
        page_override=p_ov,
    )
    with Image.open(target_path) as im:
        w_out, h_out = im.size

    dp_key = f"{eff_dp_cfg.cache_key()}_all{int(req.apply_to_all_pages)}_p{target_page_num}"
    urls = _build_job_urls(
        rec,
        flt_req,
        realism=rec.realism_mode,
        dp_key=_active_desk_dp_key(rec) or dp_key,
        page_overrides=rec.page_overrides,
    )
    pages = urls["pages"]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "job_id": req.job_id,
        "page_number": target_page_num,
        "page_index": target_page_num - 1,
        "cache_key": eff_dp_cfg.cache_key(),
        "width_px": int(w_out),
        "height_px": int(h_out),
        "preview": req.preview,
        "preview_url": pages[target_page_num - 1]["preview_url"],  # type: ignore[index]
        "download_png_url": pages[target_page_num - 1]["download_png_url"],  # type: ignore[index]
        **urls,
        "render_time_ms": elapsed_ms,
    }


@app.post("/api/jobs/{job_id}/realism")
def switch_job_realism(
    job_id: str,
    mode: Literal["clean", "scanned", "desk_photo"] = Query(default="scanned"),
    filter_preset: FilterPreset = Query(default="original"),
) -> dict[str, object]:
    """Non-destructively switch page realism mode between clean, scanned, and desk_photo."""
    store = get_job_store()
    rec = store.get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated job not found or expired.")
    rec.realism_mode = mode
    rec.exports_stale = True
    store.update_meta(rec)

    flt_req = ScanFilterRequest(preset=filter_preset)
    dp_key = _active_desk_dp_key(rec, realism_mode=mode)
    cfg = _make_filter_cfg(
        flt_req.preset,
        flt_req.intensity,
        flt_req.contrast,
        flt_req.brightness,
        flt_req.sharpness,
        flt_req.shadow_cleanup,
    )
    get_filtered_page_path(rec, 1, cfg, format="webp", realism_override=mode)
    urls = _build_job_urls(rec, flt_req, realism=mode, dp_key=dp_key, page_overrides=rec.page_overrides)
    return {
        "job_id": job_id,
        "realism_mode": mode,
        **urls,
    }


@app.post("/api/filter/preview")
def preview_scan_filter(req: FilterPreviewRequest) -> dict[str, object]:
    """Fast non-destructive single-page scanner preview & 12-preset thumbnail batch generator."""
    t0 = time.perf_counter()
    rec: Optional[JobRecord] = None
    eff_mode = req.realism_mode
    dp_key: Optional[str] = None
    target_page_num = (req.page_index + 1) if req.page_index is not None else req.page_number
    base_flt_req: Optional[ScanFilterRequest] = None
    eff_flt_cfg: Optional[ScanFilterConfig] = None

    if req.job_id:
        store = get_job_store()
        rec = store.get(req.job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Generated job not found or expired.")
        if target_page_num < 1 or target_page_num > rec.page_count:
            raise HTTPException(
                status_code=404,
                detail=f"Page {target_page_num} out of range (1..{rec.page_count}).",
            )

        if req.page_overrides is not None:
            ov_map = normalize_page_overrides_map(req.page_overrides)
            rec.page_overrides = ov_map
            if req.global_filter is not None:
                rec.global_filter = req.global_filter.model_dump()
            elif req.page_index is None and not req.presets:
                rec.global_filter = ScanFilterRequest(
                    preset=req.preset,
                    intensity=req.intensity,
                    contrast=req.contrast,
                    brightness=req.brightness,
                    sharpness=req.sharpness,
                    shadow_cleanup=req.shadow_cleanup,
                ).model_dump()
            if req.realism_mode is not None and req.page_index is None:
                rec.realism_mode = req.realism_mode
            rec.exports_stale = True
            store.update_meta(rec)

            base_flt_req = req.global_filter or (
                ScanFilterRequest(**rec.global_filter)
                if rec.global_filter
                else ScanFilterRequest(
                    preset=req.preset,
                    intensity=req.intensity,
                    contrast=req.contrast,
                    brightness=req.brightness,
                    sharpness=req.sharpness,
                    shadow_cleanup=req.shadow_cleanup,
                )
            )
            base_flt_cfg = _make_filter_cfg(
                base_flt_req.preset,
                base_flt_req.intensity,
                base_flt_req.contrast,
                base_flt_req.brightness,
                base_flt_req.sharpness,
                base_flt_req.shadow_cleanup,
            )
            eff_mode_p, eff_dp_p, eff_flt_cfg, p_ov, _ = resolve_effective_post_for_page(
                rec,
                target_page_num,
                filter_cfg=base_flt_cfg,
                realism_override=req.realism_mode if req.page_index is None else None,
                page_overrides=ov_map,
            )
            eff_mode = req.realism_mode or rec.realism_mode
            dp_key = _active_desk_dp_key(rec, realism_mode=eff_mode)
            base_path, _tag = resolve_base_page_for_job(
                rec,
                target_page_num,
                format="webp",
                desk_settings=eff_dp_p,
                realism_override=eff_mode_p,
                page_override=p_ov,
            )
        else:
            eff_mode = req.realism_mode or rec.realism_mode
            dp_key = _active_desk_dp_key(rec, realism_mode=eff_mode)
            base_path, _tag = resolve_base_page_for_job(
                rec,
                target_page_num,
                format="webp",
                realism_override=eff_mode,
            )
        src_arr = np.array(Image.open(base_path).convert("RGB"), dtype=np.uint8)
    elif req.image_b64:
        try:
            raw_b64 = req.image_b64.split(",")[-1]
            pil_im = Image.open(io.BytesIO(base64.b64decode(raw_b64)))
            if pil_im.mode not in {"L", "RGB", "RGBA"}:
                pil_im = pil_im.convert("RGBA" if "A" in pil_im.getbands() else "RGB")
            src_arr = np.array(pil_im, dtype=np.uint8)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid base64 image: {exc}") from exc
    elif req.presets:
        src_arr = get_default_thumbnail_sample()
    else:
        raise HTTPException(status_code=400, detail="Provide 'job_id', 'image_b64', or 'presets'.")

    if req.presets:
        thumbs = generate_filter_thumbnails(src_arr, presets=list(req.presets), max_edge=min(req.max_edge, 480))
        encoded = {pid: _encode_array_webp_b64(arr, quality=80) for pid, arr in thumbs.items()}
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "job_id": req.job_id,
            "page_number": target_page_num,
            "page_index": target_page_num - 1,
            "thumbnails": encoded,
            "render_time_ms": elapsed_ms,
        }

    h, w = src_arr.shape[:2]
    if max(h, w) > req.max_edge:
        scale = float(req.max_edge) / float(max(h, w))
        tw = max(32, int(round(w * scale)))
        th = max(32, int(round(h * scale)))
        work_arr = cv2.resize(src_arr, (tw, th), interpolation=cv2.INTER_AREA)
    else:
        work_arr = src_arr

    cfg = eff_flt_cfg or _make_filter_cfg(
        req.preset,
        req.intensity,
        req.contrast,
        req.brightness,
        req.sharpness,
        req.shadow_cleanup,
    )
    filtered = apply_scan_filter(work_arr, cfg)
    image_b64 = _encode_array_webp_b64(filtered, quality=86)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    payload: dict[str, object] = {
        "preset": cfg.preset,
        "filter_key": cfg.cache_key(),
        "width_px": int(filtered.shape[1]),
        "height_px": int(filtered.shape[0]),
        "image_b64": image_b64,
        "render_time_ms": elapsed_ms,
        "filter_time_ms": elapsed_ms,
    }
    if rec is not None:
        flt_req = base_flt_req or ScanFilterRequest(
            preset=req.preset,
            intensity=req.intensity,
            contrast=req.contrast,
            brightness=req.brightness,
            sharpness=req.sharpness,
            shadow_cleanup=req.shadow_cleanup,
        )
        urls = _build_job_urls(
            rec,
            flt_req,
            realism=eff_mode,
            dp_key=dp_key,
            page_overrides=rec.page_overrides if req.page_overrides is not None else None,
        )
        page_urls = urls["pages"]
        payload.update(
            {
                "job_id": rec.job_id,
                "page_number": target_page_num,
                "page_index": target_page_num - 1,
                "raw_preview_url": page_urls[target_page_num - 1]["raw_preview_url"],  # type: ignore[index]
                **urls,
            }
        )
    return payload


@app.post("/api/jobs/{job_id}/filter")
def apply_job_filter(job_id: str, req: ScanFilterRequest) -> dict[str, object]:
    rec = get_job_store().get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated job not found or expired.")

    t0 = time.perf_counter()
    cfg = _make_filter_cfg(
        req.preset,
        req.intensity,
        req.contrast,
        req.brightness,
        req.sharpness,
        req.shadow_cleanup,
    )
    dp_key = _active_desk_dp_key(rec)
    for p_num in range(1, rec.page_count + 1):
        get_filtered_page_path(rec, p_num, cfg, format="webp")

    urls = _build_job_urls(rec, req, realism=rec.realism_mode, dp_key=dp_key, page_overrides=rec.page_overrides)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "job_id": job_id,
        "filter_key": cfg.cache_key(),
        "preset": req.preset,
        **urls,
        "filter_time_ms": elapsed_ms,
    }


@app.post("/api/export")
def unified_export(req: ExportJobRequest) -> FileResponse:
    """Export multi-page A4 PDF, PNG ZIP archive, or single PNG with per-page overrides, Desk Photo & Scan Filters."""
    store = get_job_store()
    rec = store.get(req.job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated job not found or expired.")

    eff_mode = req.realism_mode or rec.realism_mode
    dp_settings = req.desk_photo
    if eff_mode == "desk_photo" and dp_settings is not None:
        rec.realism_mode = "desk_photo"
        rec.active_desk_photo = dp_settings.model_dump()
        store.update_meta(rec)

    ov_map = (
        normalize_page_overrides_map(req.page_overrides)
        if req.page_overrides is not None
        else (rec.page_overrides or {})
    )
    flt = req.filter or (ScanFilterRequest(**rec.global_filter) if rec.global_filter else ScanFilterRequest())
    cfg = _make_filter_cfg(
        flt.preset,
        flt.intensity,
        flt.contrast,
        flt.brightness,
        flt.sharpness,
        flt.shadow_cleanup,
    )

    if req.format == "png":
        target_page_num = (req.page_index + 1) if req.page_index is not None else req.page_number
        if target_page_num < 1 or target_page_num > rec.page_count:
            raise HTTPException(status_code=404, detail=f"Page {target_page_num} out of range.")
        eff_mode_p, eff_dp_p, eff_flt_p, p_ov, _ = resolve_effective_post_for_page(
            rec,
            target_page_num,
            filter_cfg=cfg,
            desk_settings=dp_settings,
            realism_override=req.realism_mode,
            page_overrides=ov_map,
        )
        p_path = get_filtered_page_path(
            rec,
            target_page_num,
            eff_flt_p,
            format="png",
            desk_settings=eff_dp_p,
            realism_override=eff_mode_p,
            page_override=p_ov,
        )
        return FileResponse(
            path=str(p_path),
            media_type="image/png",
            filename=f"handwritten_page_{target_page_num}_{eff_mode_p}_{eff_flt_p.preset}.png",
        )
    if req.format == "zip":
        z_path = get_filtered_zip_path(
            rec,
            cfg,
            desk_settings=dp_settings,
            realism_override=req.realism_mode,
            page_overrides=ov_map,
        )
        return FileResponse(
            path=str(z_path),
            media_type="application/zip",
            filename=f"handwritten_notes_{req.job_id}_{eff_mode}_{flt.preset}.zip",
        )
    pdf_path = get_filtered_pdf_path(
        rec,
        cfg,
        desk_settings=dp_settings,
        realism_override=req.realism_mode,
        page_overrides=ov_map,
    )
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"handwritten_notes_{req.job_id}_{eff_mode}_{flt.preset}.pdf",
    )


@app.get("/api/jobs/{job_id}/pages/{page_num}")
def get_generated_page(
    job_id: str,
    page_num: int,
    format: Literal["webp", "png"] = Query(default="webp"),
    filter: FilterPreset = Query(default="original"),
    intensity: float = Query(default=1.0, ge=0.0, le=1.0),
    contrast: float = Query(default=0.0, ge=-0.5, le=0.5),
    brightness: float = Query(default=0.0, ge=-0.5, le=0.5),
    sharpness: float = Query(default=0.0, ge=0.0, le=1.0),
    shadow_cleanup: float = Query(default=0.0, ge=0.0, le=1.0),
    realism: Optional[Literal["clean", "scanned", "desk_photo"]] = Query(default=None),
    dp_key: Optional[str] = Query(default=None),
    v: Optional[str] = Query(default=None),
) -> FileResponse:
    rec = get_job_store().get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated job not found or expired.")
    if page_num < 1 or page_num > rec.page_count:
        raise HTTPException(status_code=404, detail=f"Page {page_num} out of range (1..{rec.page_count}).")

    cfg = _make_filter_cfg(filter, intensity, contrast, brightness, sharpness, shadow_cleanup)
    target = get_filtered_page_path(rec, page_num, cfg, format=format, realism_override=realism)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Rendered page asset missing.")

    media = "image/png" if format == "png" else "image/webp"
    return FileResponse(
        path=str(target),
        media_type=media,
        filename=f"handwritten_page_{page_num}_{filter}.{format}" if format == "png" else None,
    )


@app.get("/api/jobs/{job_id}/export/pdf")
def export_job_pdf(
    job_id: str,
    filter: FilterPreset = Query(default="original"),
    intensity: float = Query(default=1.0, ge=0.0, le=1.0),
    contrast: float = Query(default=0.0, ge=-0.5, le=0.5),
    brightness: float = Query(default=0.0, ge=-0.5, le=0.5),
    sharpness: float = Query(default=0.0, ge=0.0, le=1.0),
    shadow_cleanup: float = Query(default=0.0, ge=0.0, le=1.0),
    realism: Optional[Literal["clean", "scanned", "desk_photo"]] = Query(default=None),
    dp_key: Optional[str] = Query(default=None),
    ov_key: Optional[str] = Query(default=None),
) -> FileResponse:
    rec = get_job_store().get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated PDF not found or expired.")
    cfg = _make_filter_cfg(filter, intensity, contrast, brightness, sharpness, shadow_cleanup)
    pdf_path = get_filtered_pdf_path(rec, cfg, realism_override=realism, page_overrides=rec.page_overrides)
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Generated PDF not found or expired.")
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"handwritten_notes_{job_id}_{filter}.pdf",
    )


@app.get("/api/jobs/{job_id}/export/zip")
def export_job_zip(
    job_id: str,
    filter: FilterPreset = Query(default="original"),
    intensity: float = Query(default=1.0, ge=0.0, le=1.0),
    contrast: float = Query(default=0.0, ge=-0.5, le=0.5),
    brightness: float = Query(default=0.0, ge=-0.5, le=0.5),
    sharpness: float = Query(default=0.0, ge=0.0, le=1.0),
    shadow_cleanup: float = Query(default=0.0, ge=0.0, le=1.0),
    realism: Optional[Literal["clean", "scanned", "desk_photo"]] = Query(default=None),
    dp_key: Optional[str] = Query(default=None),
    ov_key: Optional[str] = Query(default=None),
) -> FileResponse:
    rec = get_job_store().get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Generated ZIP archive not found or expired.")
    cfg = _make_filter_cfg(filter, intensity, contrast, brightness, sharpness, shadow_cleanup)
    zip_path = get_filtered_zip_path(rec, cfg, realism_override=realism, page_overrides=rec.page_overrides)
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="Generated ZIP archive not found or expired.")
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=f"handwritten_notes_{job_id}_{filter}_300dpi.zip",
    )
