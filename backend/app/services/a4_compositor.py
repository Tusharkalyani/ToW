"""300 DPI A4 pagination, paper textures, ink-paper compositing, realism filters, and PDF/ZIP export."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import logging
import math
import shutil
import threading
import time
import uuid
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import cv2
import img2pdf
import numpy as np
from PIL import Image

from app.assets.paper_templates import (
    A4_DPI,
    A4_H,
    A4_W,
    PAPER_TEMPLATES,
    RULED_FIRST_LINE_Y,
    RULED_LINE_PITCH,
    RULED_MARGIN_X,
    resolve_paper_template,
)
from app.config import JOBS_DIR, Settings, get_settings
from app.models.schemas import (
    DeskPhotoSettings,
    DocumentBlock,
    GenerateResponse,
    HeaderConfig,
    HumanizeSettings,
    PageConfig,
    PagePreviewInfo,
    ScanFilterRequest,
)
from app.services.dataset_loader import contains_hebrew, detect_text_script
from app.services.desk_photo import DeskPhotoConfig, render_desk_photo
from app.services.equation_renderer import render_equation_box
from app.services.header_renderer import (
    compute_body_start_y,
    render_page_header,
    render_standalone_page_number,
)
from app.services.humanizer import LineDynamicsPlanner, blit_alpha_layer, draw_handwritten_stroke_mask
from app.services.input_parser import parse_markdown_to_blocks
from app.services.scan_filters import ScanFilterConfig, apply_scan_filter
from app.services.style_extractor import ExtractedStyleData, build_preset_style, get_style_store
from app.services.table_renderer import (
    TableSliceSpec,
    render_table_slice_to_layers,
    split_table_slice_for_remaining_height,
)
from app.services.synthesizer import (
    HandwritingEngine,
    InlineSpan,
    PreparedStyle,
    RenderedLine,
    WrappedLinePlan,
    estimate_word_width,
    get_synthesis_engine,
    parse_inline_spans,
    wrap_spans_to_lines,
    wrap_spans_to_lines_with_layout,
)

logger = logging.getLogger(__name__)

PX_PER_MM = A4_DPI / 25.4  # ~11.811 px/mm

_INK_PRESETS: dict[str, tuple[int, int, int]] = {
    "ballpoint_blue": (24, 58, 146),
    "gel_black": (22, 24, 30),
    "fountain_indigo": (32, 38, 96),
    "pencil_graphite": (74, 78, 84),
}


def _parse_hex_rgb(hex_str: str) -> tuple[int, int, int]:
    cleaned = hex_str.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return (24, 58, 146)
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return (24, 58, 146)


def resolve_ink_rgb(settings: HumanizeSettings, style_data: ExtractedStyleData) -> tuple[int, int, int]:
    if settings.ink_mode == "sampled":
        return style_data.profile.ink_rgb
    if settings.ink_mode in _INK_PRESETS:
        return _INK_PRESETS[settings.ink_mode]
    return _parse_hex_rgb(settings.ink_color)


_MARGIN_KEYS = ("margin_left_mm", "margin_right_mm", "margin_top_mm", "margin_bottom_mm")
_RAW_SYNTHESIS_KEYS = {
    "paper_type",
    "line_opacity",
    "show_paper_lines",
    "line_spacing",
    "margin_left_mm",
    "margin_right_mm",
    "margin_top_mm",
    "margin_bottom_mm",
    "show_page_numbers",
    "ink_mode",
    "ink_color",
    "font_size",
    "slant_override",
    "stroke_thickness",
    "baseline_jitter",
    "line_drift",
    "kerning_jitter",
    "pressure_variance",
    "cursive_connect",
    "margin_realism",
    "seed",
    "engine",
    "use_dataset_variants",
    "hebrew_rtl_auto",
    "header_config",
}


def deep_merge_dicts(base: dict[str, Any], override: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Recursively merge plain dictionaries while cloning arrays and leaf values."""
    out = copy.deepcopy(base)
    if not override:
        return out
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge_dicts(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def page_config_to_sparse_dict(cfg: PageConfig | dict[str, Any] | None) -> dict[str, Any]:
    """Normalize a PageConfig or dict into a sparse override dict containing only explicitly set fields."""
    if cfg is None:
        return {}
    if isinstance(cfg, PageConfig):
        return cfg.model_dump(exclude_unset=True)
    if isinstance(cfg, dict):
        if not cfg:
            return {}
        parsed = PageConfig.model_validate(cfg)
        return parsed.model_dump(exclude_unset=True)
    return {}


def normalize_page_overrides_map(
    page_overrides: Optional[dict[int | str, PageConfig | dict[str, Any]]],
) -> dict[int, dict[str, Any]]:
    """Normalize dict keys to non-negative ints and strip empty page overrides."""
    if not page_overrides:
        return {}
    out: dict[int, dict[str, Any]] = {}
    for raw_k, raw_v in page_overrides.items():
        try:
            idx = int(raw_k)
        except (TypeError, ValueError):
            continue
        if idx < 0:
            continue
        sparse = page_config_to_sparse_dict(raw_v)
        if sparse:
            out[idx] = sparse
    return out


def compute_overrides_digest(
    global_filter: Optional[ScanFilterRequest | ScanFilterConfig | dict[str, Any]],
    page_overrides: Optional[dict[int, dict[str, Any]]],
    global_realism: Optional[str] = None,
    global_desk_photo: Optional[DeskPhotoSettings | dict[str, Any]] = None,
) -> str:
    """Stable short hash covering global filter/realism/desk defaults and all per-page overrides."""
    if isinstance(global_filter, ScanFilterConfig):
        flt_d = {
            "preset": global_filter.preset,
            "intensity": global_filter.intensity,
            "contrast": global_filter.contrast,
            "brightness": global_filter.brightness,
            "sharpness": global_filter.sharpness,
            "shadow_cleanup": global_filter.shadow_cleanup,
        }
    elif isinstance(global_filter, ScanFilterRequest):
        flt_d = global_filter.model_dump()
    elif isinstance(global_filter, dict):
        flt_d = dict(global_filter)
    else:
        flt_d = ScanFilterRequest().model_dump()

    dp_d = (
        global_desk_photo.model_dump()
        if isinstance(global_desk_photo, DeskPhotoSettings)
        else dict(global_desk_photo or {})
    )
    payload = {
        "flt": flt_d,
        "rm": global_realism,
        "dp": dp_d,
        "ov": {str(k): page_overrides[k] for k in sorted(page_overrides or {})},
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _filter_obj_to_config(flt: ScanFilterRequest | ScanFilterConfig | dict[str, Any] | None) -> ScanFilterConfig:
    if flt is None:
        return ScanFilterConfig()
    if isinstance(flt, ScanFilterConfig):
        return flt
    if isinstance(flt, ScanFilterRequest):
        return ScanFilterConfig(
            preset=flt.preset,
            intensity=flt.intensity,
            contrast=flt.contrast,
            brightness=flt.brightness,
            sharpness=flt.sharpness,
            shadow_cleanup=flt.shadow_cleanup,
        )
    req = ScanFilterRequest(**flt)
    return ScanFilterConfig(
        preset=req.preset,
        intensity=req.intensity,
        contrast=req.contrast,
        brightness=req.brightness,
        sharpness=req.sharpness,
        shadow_cleanup=req.shadow_cleanup,
    )


def _sanitize_merged_header_dict(hdr_dict: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(hdr_dict)
    fields = out.get("fields")
    if isinstance(fields, dict):
        for sk in ("title", "student_name", "registration_no", "subject", "date"):
            if fields.get(sk) is None:
                fields[sk] = ""
        if fields.get("custom_fields") is None:
            fields["custom_fields"] = []
    elif fields is None:
        out["fields"] = {}
    return out


def resolve_effective_page_config(
    global_settings: HumanizeSettings,
    global_header: Optional[HeaderConfig],
    global_filter: Optional[ScanFilterRequest | ScanFilterConfig | dict[str, Any]],
    page_override: Optional[dict[str, Any]],
    global_fields_set: Optional[set[str]] = None,
) -> tuple[HumanizeSettings, set[str], HeaderConfig, ScanFilterConfig, bool]:
    """Resolve effective (HumanizeSettings, fields_set, HeaderConfig, ScanFilterConfig, force_hdr_override)."""
    ov = page_override or {}
    g_fields = set(global_fields_set if global_fields_set is not None else getattr(global_settings, "model_fields_set", set()))
    g_dict = global_settings.model_dump()
    g_tpl = resolve_paper_template(global_settings.paper_type)

    merged_dict = copy.deepcopy(g_dict)
    for k, v in ov.items():
        if k in {"header_config", "filter", "desk_photo"}:
            continue
        merged_dict[k] = copy.deepcopy(v)

    if "desk_photo" in ov and isinstance(ov["desk_photo"], dict):
        merged_dict["desk_photo"] = deep_merge_dicts(g_dict.get("desk_photo", {}), ov["desk_photo"])

    # If paper_type is overridden without explicit margins, inherit the new template's default margins
    # whenever global margins matched the global template defaults (or were omitted).
    ov_paper_type = ov.get("paper_type")
    if ov_paper_type is not None and ov_paper_type != global_settings.paper_type:
        new_tpl = resolve_paper_template(ov_paper_type)
        tpl_margin_map = {
            "margin_left_mm": (g_tpl.margins.left, new_tpl.margins.left),
            "margin_right_mm": (g_tpl.margins.right, new_tpl.margins.right),
            "margin_top_mm": (g_tpl.margins.top, new_tpl.margins.top),
            "margin_bottom_mm": (g_tpl.margins.bottom, new_tpl.margins.bottom),
        }
        for mk, (g_def, new_def) in tpl_margin_map.items():
            if mk not in ov and (mk not in g_fields or abs(float(g_dict.get(mk, g_def)) - g_def) < 0.08):
                merged_dict[mk] = new_def

    eff_settings = HumanizeSettings(**merged_dict)
    eff_fields_set = set(g_fields) | {k for k in ov.keys() if k not in {"header_config", "filter", "desk_photo"}}
    if ov_paper_type is not None:
        eff_fields_set.update(_MARGIN_KEYS)

    base_hdr = global_header.model_dump() if global_header is not None else HeaderConfig().model_dump()
    hdr_ov = ov.get("header_config")
    force_hdr_override = False
    if isinstance(hdr_ov, dict) and hdr_ov:
        merged_hdr = _sanitize_merged_header_dict(deep_merge_dicts(base_hdr, hdr_ov))
        eff_header = HeaderConfig(**merged_hdr)
        touched_visual_hdr = any(
            k in hdr_ov for k in ("enabled", "fields", "layout", "underline_title", "page_number_style", "page_number_format")
        )
        if touched_visual_hdr and hdr_ov.get("scope") != "first_page_only":
            force_hdr_override = True
    else:
        eff_header = HeaderConfig(**base_hdr)

    base_flt = _filter_obj_to_config(global_filter)
    flt_ov = ov.get("filter")
    if isinstance(flt_ov, dict) and flt_ov:
        flt_dict = {
            "preset": base_flt.preset,
            "intensity": base_flt.intensity,
            "contrast": base_flt.contrast,
            "brightness": base_flt.brightness,
            "sharpness": base_flt.sharpness,
            "shadow_cleanup": base_flt.shadow_cleanup,
        }
        for fk, fv in flt_ov.items():
            if fv is not None:
                flt_dict[fk] = fv
        eff_filter = _filter_obj_to_config(flt_dict)
    else:
        eff_filter = base_flt

    return eff_settings, eff_fields_set, eff_header, eff_filter, force_hdr_override


@dataclass
class JobRecord:
    job_id: str
    job_dir: Path
    page_count: int
    engine_used: str
    style_id: str
    pages_png: list[Path] = field(default_factory=list)
    pages_preview: list[Path] = field(default_factory=list)
    raw_pages_png: list[Path] = field(default_factory=list)
    raw_pages_preview: list[Path] = field(default_factory=list)
    realism_mode: str = "scanned"
    baked_realism_mode: str = "scanned"
    baked_desk_key: Optional[str] = None
    active_desk_photo: Optional[dict[str, Any]] = None
    desk_target_page: int = 1
    pdf_path: Optional[Path] = None
    zip_path: Optional[Path] = None
    markdown: str = ""
    preset_style: str = "natural_cursive"
    global_settings: Optional[dict[str, Any]] = None
    global_fields_set: list[str] = field(default_factory=list)
    global_header_config: Optional[dict[str, Any]] = None
    global_filter: Optional[dict[str, Any]] = None
    page_overrides: dict[int, dict[str, Any]] = field(default_factory=dict)
    page_raw_sigs: list[str] = field(default_factory=list)
    page_baked_sigs: list[str] = field(default_factory=list)
    page_snapshots: list[dict[str, Any]] = field(default_factory=list)
    exports_stale: bool = False


_JOB_LOCKS_GUARD = threading.Lock()
_JOB_LOCKS: dict[str, threading.Lock] = {}


def get_job_lock(job_id: str) -> threading.Lock:
    with _JOB_LOCKS_GUARD:
        lock = _JOB_LOCKS.get(job_id)
        if lock is None:
            lock = threading.Lock()
            _JOB_LOCKS[job_id] = lock
        return lock


_RAW_PREV_CACHE: OrderedDict[tuple[str, int], np.ndarray] = OrderedDict()


def _cache_raw_preview(job_id: str, page_num: int, arr: np.ndarray) -> None:
    key = (job_id, page_num)
    if key in _RAW_PREV_CACHE:
        _RAW_PREV_CACHE.move_to_end(key)
    _RAW_PREV_CACHE[key] = arr
    while len(_RAW_PREV_CACHE) > 16:
        _RAW_PREV_CACHE.popitem(last=False)


def _get_raw_preview_arr(rec: JobRecord, page_num: int) -> np.ndarray:
    key = (rec.job_id, page_num)
    cached = _RAW_PREV_CACHE.get(key)
    if cached is not None:
        _RAW_PREV_CACHE.move_to_end(key)
        return cached
    if rec.raw_pages_preview and len(rec.raw_pages_preview) >= page_num and rec.raw_pages_preview[page_num - 1].exists():
        arr = np.array(Image.open(rec.raw_pages_preview[page_num - 1]).convert("RGB"), dtype=np.uint8)
    else:
        src_p = rec.raw_pages_png[page_num - 1] if (rec.raw_pages_png and len(rec.raw_pages_png) >= page_num and rec.raw_pages_png[page_num - 1].exists()) else rec.pages_preview[page_num - 1]
        arr = np.array(Image.open(src_p).convert("RGB"), dtype=np.uint8)
    _cache_raw_preview(rec.job_id, page_num, arr)
    return arr


class JobStore:
    """Bounded LRU store managing generated multi-page A4 output directories with disk persistence."""

    def __init__(self, max_jobs: int = 24) -> None:
        self._jobs: OrderedDict[str, JobRecord] = OrderedDict()
        self.max_jobs = max_jobs

    def _save_meta(self, rec: JobRecord) -> None:
        try:
            meta = {
                "job_id": rec.job_id,
                "page_count": rec.page_count,
                "engine_used": rec.engine_used,
                "style_id": rec.style_id,
                "pages_png": [p.name for p in rec.pages_png],
                "pages_preview": [p.name for p in rec.pages_preview],
                "raw_pages_png": [p.name for p in rec.raw_pages_png],
                "raw_pages_preview": [p.name for p in rec.raw_pages_preview],
                "realism_mode": rec.realism_mode,
                "baked_realism_mode": rec.baked_realism_mode,
                "baked_desk_key": rec.baked_desk_key,
                "active_desk_photo": rec.active_desk_photo,
                "desk_target_page": rec.desk_target_page,
                "pdf_name": rec.pdf_path.name if rec.pdf_path else None,
                "zip_name": rec.zip_path.name if rec.zip_path else None,
                "markdown": rec.markdown,
                "preset_style": rec.preset_style,
                "global_settings": rec.global_settings,
                "global_fields_set": rec.global_fields_set,
                "global_header_config": rec.global_header_config,
                "global_filter": rec.global_filter,
                "page_overrides": {str(k): v for k, v in (rec.page_overrides or {}).items()},
                "page_raw_sigs": rec.page_raw_sigs,
                "page_baked_sigs": rec.page_baked_sigs,
                "page_snapshots": rec.page_snapshots,
                "exports_stale": rec.exports_stale,
            }
            (rec.job_dir / "job.json").write_text(json.dumps(meta), encoding="utf-8")
        except Exception as exc:
            logger.warning("Could not persist job %s metadata: %s", rec.job_id, exc)

    def update_meta(self, rec: JobRecord) -> None:
        self._save_meta(rec)

    def _load_from_disk(self, job_id: str) -> Optional[JobRecord]:
        job_dir = JOBS_DIR / job_id
        meta_path = job_dir / "job.json"
        if not meta_path.exists():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            raw_ov = meta.get("page_overrides") or {}
            parsed_ov = {int(k): v for k, v in raw_ov.items() if isinstance(v, dict)}
            return JobRecord(
                job_id=meta["job_id"],
                job_dir=job_dir,
                page_count=int(meta["page_count"]),
                engine_used=str(meta["engine_used"]),
                style_id=str(meta["style_id"]),
                pages_png=[job_dir / n for n in meta.get("pages_png", [])],
                pages_preview=[job_dir / n for n in meta.get("pages_preview", [])],
                raw_pages_png=[job_dir / n for n in meta.get("raw_pages_png", [])],
                raw_pages_preview=[job_dir / n for n in meta.get("raw_pages_preview", [])],
                realism_mode=str(meta.get("realism_mode", "scanned")),
                baked_realism_mode=str(meta.get("baked_realism_mode", meta.get("realism_mode", "scanned"))),
                baked_desk_key=meta.get("baked_desk_key"),
                active_desk_photo=meta.get("active_desk_photo"),
                desk_target_page=int(meta.get("desk_target_page", 1)),
                pdf_path=(job_dir / meta["pdf_name"]) if meta.get("pdf_name") else None,
                zip_path=(job_dir / meta["zip_name"]) if meta.get("zip_name") else None,
                markdown=str(meta.get("markdown", "")),
                preset_style=str(meta.get("preset_style", "natural_cursive")),
                global_settings=meta.get("global_settings"),
                global_fields_set=list(meta.get("global_fields_set") or []),
                global_header_config=meta.get("global_header_config"),
                global_filter=meta.get("global_filter"),
                page_overrides=parsed_ov,
                page_raw_sigs=list(meta.get("page_raw_sigs") or []),
                page_baked_sigs=list(meta.get("page_baked_sigs") or []),
                page_snapshots=list(meta.get("page_snapshots") or []),
                exports_stale=bool(meta.get("exports_stale", False)),
            )
        except Exception:
            return None

    def put(self, rec: JobRecord) -> None:
        if rec.job_id in self._jobs:
            self._jobs.move_to_end(rec.job_id)
        self._jobs[rec.job_id] = rec
        self._save_meta(rec)
        while len(self._jobs) > self.max_jobs:
            _old_id, old_rec = self._jobs.popitem(last=False)
            try:
                if old_rec.job_dir.exists():
                    shutil.rmtree(old_rec.job_dir, ignore_errors=True)
            except Exception:
                pass

    def get(self, job_id: str) -> Optional[JobRecord]:
        rec = self._jobs.get(job_id)
        if rec is not None:
            self._jobs.move_to_end(job_id)
            return rec
        loaded = self._load_from_disk(job_id)
        if loaded is not None:
            self._jobs[job_id] = loaded
            return loaded
        return None

    def prune_disk_cache(self, max_jobs: Optional[int] = None) -> int:
        """Delete oldest on-disk job directories beyond max_jobs so storage stays bounded across restarts."""
        limit = self.max_jobs if max_jobs is None else max(1, int(max_jobs))
        if not JOBS_DIR.exists():
            return 0
        try:
            job_dirs = [d for d in JOBS_DIR.iterdir() if d.is_dir() and d.name.startswith("job_")]
            job_dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
        except Exception as exc:
            logger.warning("Could not scan JOBS_DIR for pruning: %s", exc)
            return 0

        removed = 0
        for stale_dir in job_dirs[limit:]:
            try:
                shutil.rmtree(stale_dir, ignore_errors=True)
                self._jobs.pop(stale_dir.name, None)
                removed += 1
            except Exception as exc:
                logger.warning("Could not prune old job dir %s: %s", stale_dir.name, exc)
        return removed


_JOB_STORE = JobStore(max_jobs=get_settings().max_cached_jobs)


def get_job_store() -> JobStore:
    return _JOB_STORE


@dataclass
class PlannedVisualLine:
    """One wrapped visual line, equation block, or table slice ready to be placed on an A4 sheet."""

    kind: str  # heading, paragraph, bullet_item, numbered_item, quote, code, divider, blank, equation_block, table_slice
    spans: list[InlineSpan]
    x_height_px: float
    indent_px: float
    gutter_marker: str = ""
    heading_level: int = 0
    is_quote: bool = False
    is_code: bool = False
    add_underline: bool = False
    extra_space_before_lines: int = 0
    keep_with_next: bool = False
    left_offset_px: float = 0.0
    gutter_offset_px: float = 0.0
    right_margin_delta_px: float = 0.0
    tail_squeeze_chars: int = 0
    squeeze_scale_x: float = 1.0
    squeeze_char_sp_mult: float = 1.0
    squeeze_slope_deg: float = 0.0
    eq_latex: str = ""
    eq_display: bool = False
    table_headers: list[str] = field(default_factory=list)
    table_rows: list[list[str]] = field(default_factory=list)
    table_alignments: list[str] = field(default_factory=list)
    table_col_widths: list[int] = field(default_factory=list)
    table_repeat_header: bool = True
    table_is_continuation: bool = False
    table_show_top_border: bool = True
    table_show_bottom_border: bool = True
    table_seed_offset: int = 0


_estimate_word_width = estimate_word_width
_wrap_spans_to_lines = wrap_spans_to_lines


def _plan_document_lines(
    blocks: list[DocumentBlock],
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    content_width_px: float,
) -> list[PlannedVisualLine]:
    """Convert structured DocumentBlocks into wrapped, layout-aware PlannedVisualLine entries."""
    base_xh = settings.font_size * 0.72  # font_size ~ cap height; x-height ~ 0.72x
    prof = prepared.style_data.profile
    target_slant = settings.slant_override if settings.slant_override is not None else prof.slant_angle_deg
    base_slant = target_slant - prepared.font_natural_slant
    planned: list[PlannedVisualLine] = []

    for b_idx, blk in enumerate(blocks):
        if blk.type == "blank":
            if planned and planned[-1].kind != "blank":
                planned.append(PlannedVisualLine(kind="blank", spans=[], x_height_px=base_xh, indent_px=0.0))
            continue

        if blk.type == "divider":
            planned.append(PlannedVisualLine(kind="divider", spans=[], x_height_px=base_xh, indent_px=0.0))
            continue

        if blk.type == "heading":
            scale = {1: 1.38, 2: 1.20, 3: 1.08}.get(blk.level, 1.15)
            h_xh = base_xh * scale
            raw_spans = [
                InlineSpan(text=s.text, bold=True, italic=s.italic, underline=s.underline, highlight=s.highlight)
                for s in parse_inline_spans(blk.text)
            ]
            wrapped = _wrap_spans_to_lines(
                raw_spans, content_width_px, engine, prepared, h_xh, settings.stroke_thickness * 1.25, base_slant
            )
            for l_idx, w_spans in enumerate(wrapped):
                planned.append(
                    PlannedVisualLine(
                        kind="heading",
                        spans=w_spans,
                        x_height_px=h_xh,
                        indent_px=0.0,
                        heading_level=blk.level,
                        add_underline=(blk.level <= 2 and l_idx == len(wrapped) - 1),
                        extra_space_before_lines=1 if (l_idx == 0 and b_idx > 0 and planned and planned[-1].kind != "blank") else 0,
                        keep_with_next=(l_idx == len(wrapped) - 1),
                    )
                )
            continue

        if blk.type in {"bullet_item", "numbered_item"}:
            marker = blk.marker or ("•" if blk.type == "bullet_item" else "1.")
            gutter = 58.0 if blk.type == "bullet_item" else max(82.0, len(marker) * 26.0 + 30.0)
            indent = blk.level * 56.0 + gutter
            avail = max(240.0, content_width_px - indent)
            spans = parse_inline_spans(blk.text)
            wrapped = _wrap_spans_to_lines(
                spans, avail, engine, prepared, base_xh, settings.stroke_thickness, base_slant
            )
            for l_idx, w_spans in enumerate(wrapped):
                planned.append(
                    PlannedVisualLine(
                        kind=blk.type,
                        spans=w_spans,
                        x_height_px=base_xh,
                        indent_px=indent,
                        gutter_marker=marker if l_idx == 0 else "",
                    )
                )
            continue

        if blk.type == "quote":
            indent = 52.0
            avail = max(240.0, content_width_px - indent)
            raw_spans = [
                InlineSpan(text=s.text, bold=s.bold, italic=True, underline=s.underline, highlight=s.highlight)
                for s in parse_inline_spans(blk.text)
            ]
            wrapped = _wrap_spans_to_lines(
                raw_spans, avail, engine, prepared, base_xh * 0.96, settings.stroke_thickness, base_slant
            )
            for w_spans in wrapped:
                planned.append(
                    PlannedVisualLine(
                        kind="quote",
                        spans=w_spans,
                        x_height_px=base_xh * 0.96,
                        indent_px=indent,
                        is_quote=True,
                    )
                )
            continue

        if blk.type == "code":
            indent = 36.0
            avail = max(240.0, content_width_px - indent)
            for code_line in blk.text.split("\n"):
                spans = [InlineSpan(text=code_line if code_line.strip() else " ", code=True)]
                wrapped = _wrap_spans_to_lines(
                    spans, avail, engine, prepared, base_xh * 0.88, settings.stroke_thickness, base_slant * 0.25
                )
                for w_spans in wrapped:
                    planned.append(
                        PlannedVisualLine(
                            kind="code",
                            spans=w_spans,
                            x_height_px=base_xh * 0.88,
                            indent_px=indent,
                            is_code=True,
                        )
                    )
            continue

        # Standard paragraph
        spans = parse_inline_spans(blk.text)
        wrapped = _wrap_spans_to_lines(
            spans, content_width_px, engine, prepared, base_xh, settings.stroke_thickness, base_slant
        )
        for w_spans in wrapped:
            planned.append(
                PlannedVisualLine(
                    kind="paragraph",
                    spans=w_spans,
                    x_height_px=base_xh,
                    indent_px=0.0,
                )
            )

    return planned


def _composite_ink_and_highlight(
    paper_rgb: np.ndarray,
    ink_alpha: np.ndarray,
    hl_alpha: np.ndarray,
    ink_rgb: tuple[int, int, int],
    bleed_rgb: tuple[int, int, int] = (92, 114, 174),
    pooling_layer: Optional[np.ndarray] = None,
    is_pencil: bool = False,
) -> np.ndarray:
    """Multiply-blend highlighter, soft outer ink bleed, core pen ink, and junction pooling onto paper."""
    out = paper_rgb.astype(np.float32)

    # 1. Soft pastel highlighter pass underneath ink
    if float(hl_alpha.max()) > 0.01:
        hl_col = np.array([255.0, 245.0, 128.0], dtype=np.float32).reshape(1, 1, 3)
        hl_a = np.clip(hl_alpha * 0.42, 0.0, 0.50)[:, :, None]
        multiplied_hl = out * (hl_col / 255.0)
        out = out * (1.0 - hl_a) + multiplied_hl * hl_a

    # 2. Ink bleed + core multiply + pooling at stroke intersections
    if float(ink_alpha.max()) > 0.01:
        if not is_pencil:
            soft_bleed = cv2.GaussianBlur(ink_alpha, (3, 3), 0.75)
            bleed_mask = np.clip((soft_bleed - ink_alpha * 0.75) * 0.42, 0.0, 0.25)[:, :, None]
            bleed_col = np.array(bleed_rgb, dtype=np.float32).reshape(1, 1, 3)
            out = out * (1.0 - bleed_mask) + (out * (bleed_col / 255.0)) * bleed_mask

        ink_norm = np.array(ink_rgb, dtype=np.float32).reshape(1, 1, 3) / 255.0
        paper_luma = (0.299 * out[:, :, 0] + 0.587 * out[:, :, 1] + 0.114 * out[:, :, 2]) / 255.0
        tooth = (0.74 + 0.26 * paper_luma) if is_pencil else (0.91 + 0.09 * paper_luma)
        eff_alpha = np.clip(ink_alpha * tooth * (0.88 if is_pencil else 0.96), 0.0, 1.0)[:, :, None]

        # Multiply ink dye onto paper grain
        ink_on_paper = out * ink_norm
        ink_target = ink_on_paper * 0.72 + np.array(ink_rgb, dtype=np.float32).reshape(1, 1, 3) * 0.28

        # Subtle darkening at stroke intersections / pen lifts (ink pooling)
        if pooling_layer is not None and not is_pencil:
            pool_boost = np.clip(pooling_layer, 0.0, 1.0)[:, :, None] * 0.18
            ink_target = ink_target * (1.0 - pool_boost)

        out = out * (1.0 - eff_alpha) + ink_target * eff_alpha

    return np.clip(out, 0.0, 255.0).astype(np.uint8)


def desk_settings_to_config(
    dp: DeskPhotoSettings | dict[str, Any] | None,
    seed_override: Optional[int] = None,
    page_index: int = 0,
    session_seed: Optional[int] = None,
) -> DeskPhotoConfig:
    """Convert Pydantic/dict DeskPhotoSettings into immutable DeskPhotoConfig."""
    if dp is None:
        base = DeskPhotoSettings()
    elif isinstance(dp, DeskPhotoSettings):
        base = dp
    else:
        base = DeskPhotoSettings(**dp)
    eff_seed = seed_override if seed_override is not None else base.seed
    return DeskPhotoConfig(
        surface=base.surface,
        posture=base.posture,
        lighting=base.lighting,
        waviness=base.waviness,
        camera_angle=base.camera_angle,
        shadow_strength=base.shadow_strength,
        phone_shadow=base.phone_shadow,
        camera_realism=base.camera_realism,
        backside_ghosting=base.backside_ghosting,
        seed=eff_seed,
        unique_shot_per_page=base.unique_shot_per_page,
        ambient_details=base.ambient_details,
        page_index=max(0, int(page_index)),
        session_seed=session_seed if session_seed is not None else base.seed,
    )


def _apply_realism_filter(
    page_rgb: np.ndarray,
    realism_mode: str,
    seed: int,
    desk_cfg: Optional[DeskPhotoConfig] = None,
) -> np.ndarray:
    """Apply clean, flatbed-scan, or 7-stage 3D Desk Photo finishing to an A4 sheet."""
    if realism_mode == "clean":
        return page_rgb

    rng = np.random.default_rng(seed)
    h, w = page_rgb.shape[:2]

    if realism_mode == "scanned":
        # Subtle uneven scanner bar illumination & ultra-gentle tilt (0.15-0.3 deg)
        yy = np.linspace(-1.0, 1.0, h, dtype=np.float32).reshape(h, 1)
        xx = np.linspace(-1.0, 1.0, w, dtype=np.float32).reshape(1, w)
        illum = 1.0 - 0.025 * (xx * xx) - 0.015 * yy
        lit = np.clip(page_rgb.astype(np.float32) * illum[:, :, None], 0.0, 255.0).astype(np.uint8)

        angle = float(rng.uniform(-0.28, 0.28))
        M = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), angle, 1.0)
        return cv2.warpAffine(lit, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    cfg = desk_cfg or DeskPhotoConfig(seed=seed)
    return render_desk_photo(page_rgb, config=cfg, preview=False)


@dataclass
class _ResolvedPageCtx:
    """Resolved per-page synthesis settings, template geometry, and header clearance."""

    page_index: int  # 0-based
    page_num: int    # 1-based
    eff_settings: HumanizeSettings
    eff_fields_set: set[str]
    eff_header: HeaderConfig
    eff_filter: ScanFilterConfig
    force_hdr_override: bool
    template: Any
    engine: HandwritingEngine
    prepared: PreparedStyle
    margin_l: int
    margin_r: int
    margin_t: int
    margin_b: int
    content_w: int
    line_pitch: float
    first_baseline_y: float
    base_xh: float
    base_slant: float
    hdr_bottom_y: Optional[float]
    max_baseline_y: float
    has_overrides: bool


def _serialize_planned_entries(entries: list[tuple[PlannedVisualLine, float]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pln, base_y in entries:
        entry: dict[str, Any] = {
            "kind": pln.kind,
            "spans": [
                {
                    "text": s.text,
                    "bold": s.bold,
                    "italic": s.italic,
                    "underline": s.underline,
                    "highlight": s.highlight,
                    "code": s.code,
                    "is_math": s.is_math,
                }
                for s in pln.spans
            ],
            "x_height_px": float(pln.x_height_px),
            "indent_px": float(pln.indent_px),
            "gutter_marker": pln.gutter_marker,
            "heading_level": int(pln.heading_level),
            "is_quote": bool(pln.is_quote),
            "is_code": bool(pln.is_code),
            "add_underline": bool(pln.add_underline),
            "extra_space_before_lines": int(pln.extra_space_before_lines),
            "keep_with_next": bool(pln.keep_with_next),
            "left_offset_px": float(pln.left_offset_px),
            "gutter_offset_px": float(pln.gutter_offset_px),
            "right_margin_delta_px": float(pln.right_margin_delta_px),
            "tail_squeeze_chars": int(pln.tail_squeeze_chars),
            "squeeze_scale_x": float(pln.squeeze_scale_x),
            "squeeze_char_sp_mult": float(pln.squeeze_char_sp_mult),
            "squeeze_slope_deg": float(pln.squeeze_slope_deg),
            "base_y": float(base_y),
        }
        if pln.eq_latex:
            entry["eq_latex"] = pln.eq_latex
            entry["eq_display"] = bool(pln.eq_display)
        if pln.kind == "table_slice":
            entry["table_headers"] = list(pln.table_headers)
            entry["table_rows"] = [list(r) for r in pln.table_rows]
            entry["table_alignments"] = list(pln.table_alignments)
            entry["table_col_widths"] = [int(w) for w in pln.table_col_widths]
            entry["table_repeat_header"] = bool(pln.table_repeat_header)
            entry["table_is_continuation"] = bool(pln.table_is_continuation)
            entry["table_show_top_border"] = bool(pln.table_show_top_border)
            entry["table_show_bottom_border"] = bool(pln.table_show_bottom_border)
            entry["table_seed_offset"] = int(pln.table_seed_offset)
        out.append(entry)
    return out


def _deserialize_planned_entries(raw_entries: list[dict[str, Any]]) -> list[tuple[PlannedVisualLine, float]]:
    out: list[tuple[PlannedVisualLine, float]] = []
    for item in raw_entries:
        spans = [InlineSpan(**sp) for sp in item.get("spans", [])]
        pln = PlannedVisualLine(
            kind=str(item["kind"]),
            spans=spans,
            x_height_px=float(item["x_height_px"]),
            indent_px=float(item["indent_px"]),
            gutter_marker=str(item.get("gutter_marker", "")),
            heading_level=int(item.get("heading_level", 0)),
            is_quote=bool(item.get("is_quote", False)),
            is_code=bool(item.get("is_code", False)),
            add_underline=bool(item.get("add_underline", False)),
            extra_space_before_lines=int(item.get("extra_space_before_lines", 0)),
            keep_with_next=bool(item.get("keep_with_next", False)),
            left_offset_px=float(item.get("left_offset_px", 0.0)),
            gutter_offset_px=float(item.get("gutter_offset_px", 0.0)),
            right_margin_delta_px=float(item.get("right_margin_delta_px", 0.0)),
            tail_squeeze_chars=int(item.get("tail_squeeze_chars", 0)),
            squeeze_scale_x=float(item.get("squeeze_scale_x", 1.0)),
            squeeze_char_sp_mult=float(item.get("squeeze_char_sp_mult", 1.0)),
            squeeze_slope_deg=float(item.get("squeeze_slope_deg", 0.0)),
            eq_latex=str(item.get("eq_latex", "")),
            eq_display=bool(item.get("eq_display", False)),
            table_headers=list(item.get("table_headers", [])),
            table_rows=[list(r) for r in item.get("table_rows", [])],
            table_alignments=list(item.get("table_alignments", [])),
            table_col_widths=[int(w) for w in item.get("table_col_widths", [])],
            table_repeat_header=bool(item.get("table_repeat_header", True)),
            table_is_continuation=bool(item.get("table_is_continuation", False)),
            table_show_top_border=bool(item.get("table_show_top_border", True)),
            table_show_bottom_border=bool(item.get("table_show_bottom_border", True)),
            table_seed_offset=int(item.get("table_seed_offset", 0)),
        )
        out.append((pln, float(item["base_y"])))
    return out


def _compute_page_raw_sig(
    serialized_entries: list[dict[str, Any]],
    eff_settings: HumanizeSettings,
    eff_header: HeaderConfig,
    force_hdr_override: bool,
    style_id: str,
    preset_style: str,
    total_pages: int,
    margin_l: int,
    margin_r: int,
    margin_t: int,
    margin_b: int,
) -> str:
    s_dump = eff_settings.model_dump()
    s_dump.pop("realism_mode", None)
    s_dump.pop("desk_photo", None)
    payload = {
        "entries": serialized_entries,
        "settings": s_dump,
        "header": eff_header.model_dump(),
        "force_hdr": force_hdr_override,
        "style_id": style_id,
        "preset_style": preset_style,
        "total_pages": total_pages,
        "margins_px": [margin_l, margin_r, margin_t, margin_b],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _compute_page_baked_sig(
    raw_sig: str,
    eff_settings: HumanizeSettings,
    p_num: int,
    desk_target_page: int = 1,
    session_seed: Optional[int] = None,
) -> tuple[str, Optional[DeskPhotoConfig]]:
    if eff_settings.realism_mode == "desk_photo":
        dp_base = eff_settings.desk_photo
        dp_cfg = desk_settings_to_config(
            dp_base,
            page_index=max(0, p_num - 1),
            session_seed=session_seed if session_seed is not None else dp_base.seed,
        )
        baked_key = f"{raw_sig}_dp_{dp_cfg.cache_key()}_all{int(dp_base.apply_to_all_pages)}_t{desk_target_page}"
        return hashlib.sha1(baked_key.encode("ascii")).hexdigest()[:12], dp_cfg
    baked_key = f"{raw_sig}_{eff_settings.realism_mode}_{eff_settings.seed}"
    return hashlib.sha1(baked_key.encode("ascii")).hexdigest()[:12], None


def _build_page_geometry(
    p_idx_0: int,
    style_data: ExtractedStyleData,
    eff_settings: HumanizeSettings,
    eff_fields_set: set[str],
    eff_header: HeaderConfig,
    eff_filter: ScanFilterConfig,
    force_hdr_override: bool,
    has_overrides: bool,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
) -> _ResolvedPageCtx:
    p_num = p_idx_0 + 1
    template = resolve_paper_template(eff_settings.paper_type)

    req_left_mm = eff_settings.margin_left_mm if "margin_left_mm" in eff_fields_set else template.margins.left
    req_right_mm = eff_settings.margin_right_mm if "margin_right_mm" in eff_fields_set else template.margins.right
    req_top_mm = eff_settings.margin_top_mm if "margin_top_mm" in eff_fields_set else template.margins.top
    req_bottom_mm = eff_settings.margin_bottom_mm if "margin_bottom_mm" in eff_fields_set else template.margins.bottom

    margin_l = int(round(max(req_left_mm, template.min_margins_mm.left) * PX_PER_MM))
    margin_r = int(round(max(req_right_mm, template.min_margins_mm.right) * PX_PER_MM))
    margin_t = int(round(max(req_top_mm, template.min_margins_mm.top) * PX_PER_MM))
    margin_b = int(round(max(req_bottom_mm, template.min_margins_mm.bottom) * PX_PER_MM))
    content_w = max(600, A4_W - margin_l - margin_r)

    if template.ruled:
        if template.grid_pitch_px:
            grid_step = float(template.grid_pitch_px)
            if eff_settings.line_spacing >= 1.38:
                line_pitch = grid_step * 3.0
            elif eff_settings.line_spacing <= 0.85 and eff_settings.font_size <= 42.0:
                line_pitch = grid_step
            else:
                line_pitch = float(template.line_height_px)
            first_baseline_y = float(template.first_line_y_px)
            while first_baseline_y < margin_t + 20:
                first_baseline_y += grid_step
        else:
            base_pitch = float(template.line_height_px)
            if eff_settings.line_spacing >= 1.45:
                line_pitch = base_pitch * 2.0
            elif 0.85 <= eff_settings.line_spacing <= 1.18:
                line_pitch = base_pitch
            else:
                line_pitch = base_pitch * eff_settings.line_spacing
            first_baseline_y = float(template.first_line_y_px)
            while first_baseline_y < margin_t + 20:
                first_baseline_y += base_pitch
    else:
        line_pitch = max(56.0, eff_settings.font_size * 1.72 * eff_settings.line_spacing)
        first_baseline_y = float(margin_t + eff_settings.font_size * 1.1)

    base_xh = eff_settings.font_size * 0.72
    target_slant = (
        eff_settings.slant_override
        if eff_settings.slant_override is not None
        else style_data.profile.slant_angle_deg
    )
    base_slant = target_slant - prepared.font_natural_slant

    hdr_bottom_y: Optional[float] = None
    if eff_header.enabled:
        probe_planner = LineDynamicsPlanner(
            style_data.profile, eff_settings, eff_settings.seed + p_num * 101, priors=prepared.priors
        )
        hdr_measure = render_page_header(
            eff_header,
            p_num,
            9,
            template,
            engine,
            prepared,
            eff_settings,
            probe_planner,
            margin_l,
            margin_r,
            margin_t,
            first_baseline_y,
            base_xh,
            base_slant,
            force_page_override=force_hdr_override,
        )
        if hdr_measure.items:
            hdr_bottom_y = hdr_measure.bottom_ink_y
        elif eff_header.page_number_style == "top_right":
            pn_probe = render_standalone_page_number(
                p_num,
                9,
                "top_right",
                eff_header.page_number_format,
                template,
                engine,
                prepared,
                eff_settings,
                probe_planner,
                margin_r,
                margin_t,
                margin_b,
            )
            if pn_probe is not None:
                b_y = pn_probe.bottom_ink_y()
                hdr_bottom_y = float(b_y) if b_y is not None else None

    if eff_header.enabled:
        has_bottom_pn = (eff_header.page_number_style == "bottom_right") and not (
            p_num > 1 and eff_header.scope == "running_minimal"
        )
    else:
        has_bottom_pn = eff_settings.show_page_numbers
    y_lim = float(A4_H - margin_b - (42 if has_bottom_pn else 10))
    if template.border_bottom_y_px is not None:
        y_lim = min(y_lim, float(template.border_bottom_y_px - (64 if has_bottom_pn else 28)))

    return _ResolvedPageCtx(
        page_index=p_idx_0,
        page_num=p_num,
        eff_settings=eff_settings,
        eff_fields_set=eff_fields_set,
        eff_header=eff_header,
        eff_filter=eff_filter,
        force_hdr_override=force_hdr_override,
        template=template,
        engine=engine,
        prepared=prepared,
        margin_l=margin_l,
        margin_r=margin_r,
        margin_t=margin_t,
        margin_b=margin_b,
        content_w=content_w,
        line_pitch=line_pitch,
        first_baseline_y=first_baseline_y,
        base_xh=base_xh,
        base_slant=base_slant,
        hdr_bottom_y=hdr_bottom_y,
        max_baseline_y=y_lim,
        has_overrides=has_overrides,
    )


def _compute_safe_margin_bounds(ctx: _ResolvedPageCtx) -> tuple[int, int, float]:
    """Return (safe_left_px, hard_right_x, max_safe_right_excess_px) respecting paper borders & edges."""
    safe_left_px = max(36, ctx.margin_l - 18)
    phys_right_lim = A4_W - 42
    if ctx.template.id == "assignment_bordered":
        phys_right_lim = min(phys_right_lim, A4_W - 134)
    elif ctx.template.id == "lab_record_grid":
        phys_right_lim = min(phys_right_lim, 2262)

    nom_right_x = A4_W - ctx.margin_r
    mr = float(np.clip(getattr(ctx.eff_settings, "margin_realism", 0.5), 0.0, 1.0))
    if mr <= 0.001:
        max_excess = 0.0
    else:
        avail_clear = max(0.0, float(phys_right_lim - nom_right_x))
        max_excess = min(38.0 * mr, avail_clear)

    hard_right_x = min(phys_right_lim, int(round(nom_right_x + max_excess)))
    return safe_left_px, hard_right_x, max_excess


def _render_raw_page_composited(
    ctx: _ResolvedPageCtx,
    page_entries: list[tuple[PlannedVisualLine, float]],
    style_data: ExtractedStyleData,
    total_pages: int,
) -> np.ndarray:
    """Render ink, highlights, header, page number, and paper background into a 300 DPI raw RGB sheet."""
    p_idx = ctx.page_num
    settings = ctx.eff_settings
    hdr_cfg = ctx.eff_header
    template = ctx.template
    engine = ctx.engine
    prepared = ctx.prepared
    margin_l = ctx.margin_l
    margin_r = ctx.margin_r
    margin_t = ctx.margin_t
    margin_b = ctx.margin_b
    content_w = ctx.content_w

    page_planner = LineDynamicsPlanner(
        style_data.profile,
        settings,
        settings.seed + p_idx * 101,
        priors=getattr(prepared, "priors", None),
    )

    ink_layer = np.zeros((A4_H, A4_W), dtype=np.float32)
    hl_layer = np.zeros((A4_H, A4_W), dtype=np.float32)
    pool_layer = np.zeros((A4_H, A4_W), dtype=np.float32)

    quote_span_ys: list[tuple[int, int, int]] = []
    code_span_ys: list[tuple[int, int, int]] = []

    safe_left_px, hard_right_x, max_excess_px = _compute_safe_margin_bounds(ctx)

    for l_idx, (pln, base_y) in enumerate(page_entries):
        line_seed = settings.seed * 1009 + p_idx * 131 + l_idx * 17
        line_flat_txt = "".join(s.text for s in pln.spans)
        is_rtl = settings.hebrew_rtl_auto and contains_hebrew(line_flat_txt)

        if pln.kind == "divider":
            div_w = int(content_w * 0.72)
            div_h = 24
            div_mask = draw_handwritten_stroke_mask(
                div_w,
                div_h,
                [(8.0, 12.0), (div_w - 8.0, 12.0)],
                thickness=2.8,
                seed=line_seed,
                wobble=1.8,
            )
            dy0 = max(0, int(round(base_y - 18)))
            dy1 = min(A4_H, dy0 + div_h)
            dx0 = max(0, margin_l + int(content_w * 0.12))
            dx1 = min(A4_W, dx0 + div_w)
            if dy1 > dy0 and dx1 > dx0:
                ink_layer[dy0:dy1, dx0:dx1] = np.maximum(
                    ink_layer[dy0:dy1, dx0:dx1],
                    div_mask[: dy1 - dy0, : dx1 - dx0] * 0.75,
                )
            continue

        if pln.kind == "equation_block":
            eq_box = render_equation_box(
                pln.eq_latex,
                engine=engine,
                prepared=prepared,
                settings=settings,
                target_x_height_px=pln.x_height_px,
                seed=line_seed,
                display_mode=True,
                max_width_px=float(content_w),
            )
            eq_rng = np.random.default_rng(line_seed + 37)
            center_x = margin_l + max(0, (content_w - eq_box.width_px) // 2)
            jitter_x = int(round(float(eq_rng.normal(0.0, 6.0))))
            eq_x = int(np.clip(center_x + jitter_x, margin_l, max(margin_l, A4_W - margin_r - eq_box.width_px)))
            eq_y = int(round(base_y - eq_box.baseline_y))
            _blit_layer(ink_layer, eq_box.alpha, eq_x, eq_y)
            _blit_layer(pool_layer, eq_box.pooling_mask, eq_x, eq_y)
            continue

        if pln.kind == "table_slice":
            slice_spec = TableSliceSpec(
                headers=list(pln.table_headers),
                rows=[list(r) for r in pln.table_rows],
                alignments=list(pln.table_alignments),
                col_widths=list(pln.table_col_widths),
                repeat_header=pln.table_repeat_header,
                is_continuation=pln.table_is_continuation,
                show_top_border=pln.table_show_top_border,
                show_bottom_border=pln.table_show_bottom_border,
                seed_offset=pln.table_seed_offset,
            )
            tbl_seed = settings.seed * 1009 + p_idx * 179 + pln.table_seed_offset + l_idx * 23
            render_table_slice_to_layers(
                spec=slice_spec,
                table_x0=margin_l,
                table_top_y=int(round(base_y)),
                content_w=content_w,
                line_pitch=ctx.line_pitch,
                engine=engine,
                prepared=prepared,
                settings=settings,
                planner=page_planner,
                base_xh=ctx.base_xh,
                base_slant=ctx.base_slant,
                ink_layer=ink_layer,
                hl_layer=hl_layer,
                pool_layer=pool_layer,
                seed=tbl_seed,
            )
            continue

        avail_line_w = float(max(240, hard_right_x - margin_l - pln.indent_px + 80))
        rendered: RenderedLine = engine.render_line(
            pln.spans,
            prepared,
            settings,
            page_planner,
            pln.x_height_px,
            avail_line_w,
            line_seed,
            tail_squeeze_chars=pln.tail_squeeze_chars,
            squeeze_scale_x=pln.squeeze_scale_x,
            squeeze_char_sp_mult=pln.squeeze_char_sp_mult,
            squeeze_slope_deg=pln.squeeze_slope_deg,
        )

        if is_rtl:
            line_x = int(round((A4_W - margin_r) - pln.indent_px - rendered.width_px - pln.left_offset_px))
            line_x = max(safe_left_px, min(line_x, max(safe_left_px, hard_right_x - rendered.width_px)))
        else:
            line_x = max(safe_left_px, int(round(margin_l + pln.indent_px + pln.left_offset_px)))

        max_allowed_w = max(240, hard_right_x - line_x)
        if rendered.width_px > max_allowed_w:
            scale_f = max_allowed_w / float(rendered.width_px)
            new_w = max_allowed_w
            new_h = max(4, int(round(rendered.alpha.shape[0] * scale_f)))
            rendered = RenderedLine(
                alpha=cv2.resize(rendered.alpha, (new_w, new_h), interpolation=cv2.INTER_AREA),
                highlight_mask=cv2.resize(rendered.highlight_mask, (new_w, new_h), interpolation=cv2.INTER_AREA),
                baseline_y=int(round(rendered.baseline_y * scale_f)),
                width_px=new_w,
                pooling_mask=(
                    cv2.resize(rendered.pooling_mask, (new_w, new_h), interpolation=cv2.INTER_AREA)
                    if rendered.pooling_mask is not None
                    else None
                ),
            )

        if pln.gutter_marker:
            g_spans = [InlineSpan(text=pln.gutter_marker, bold=True)]
            g_rendered = engine.render_line(
                g_spans,
                prepared,
                settings,
                page_planner,
                pln.x_height_px,
                180.0,
                line_seed + 7,
            )
            if is_rtl:
                gx_start = min(hard_right_x - g_rendered.width_px, int(round(line_x + rendered.width_px + 12 - pln.gutter_offset_px)))
            else:
                gx_start = max(safe_left_px, int(round(line_x - g_rendered.width_px - 10 + pln.gutter_offset_px)))
            gy_start = int(round(base_y - g_rendered.baseline_y))
            _blit_layer(ink_layer, g_rendered.alpha, gx_start, gy_start)

        if pln.is_quote:
            bar_x = (line_x + rendered.width_px + 20) if is_rtl else max(safe_left_px + 6, line_x - 24)
            quote_span_ys.append(
                (
                    bar_x,
                    int(round(base_y - pln.x_height_px * 1.15)),
                    int(round(base_y + pln.x_height_px * 0.4)),
                )
            )

        if pln.is_code:
            code_span_ys.append(
                (
                    max(safe_left_px + 6, line_x - 20),
                    int(round(base_y - pln.x_height_px * 1.15)),
                    int(round(base_y + pln.x_height_px * 0.4)),
                )
            )

        paste_y = int(round(base_y - rendered.baseline_y))
        _blit_layer(ink_layer, rendered.alpha, line_x, paste_y)
        _blit_layer(hl_layer, rendered.highlight_mask, line_x, paste_y)
        if rendered.pooling_mask is not None:
            _blit_layer(pool_layer, rendered.pooling_mask, line_x, paste_y)

        if pln.add_underline and rendered.width_px > 24:
            u_w = max(20, rendered.width_px - 18)
            u_h = 26
            u_mask = draw_handwritten_stroke_mask(
                u_w,
                u_h,
                [(4.0, 12.0), (u_w - 6.0, 13.0)],
                thickness=max(2.0, pln.x_height_px * 0.065),
                seed=line_seed + 503,
                wobble=1.5,
            )
            _blit_layer(ink_layer, u_mask * 0.80, line_x + 8, int(round(base_y + pln.x_height_px * 0.24)))

    if quote_span_ys:
        qx = quote_span_ys[0][0]
        qy0 = min(q[1] for q in quote_span_ys)
        qy1 = max(q[2] for q in quote_span_ys)
        bar_h = max(12, qy1 - qy0)
        bar_mask = draw_handwritten_stroke_mask(
            18,
            bar_h,
            [(9.0, 4.0), (9.0, bar_h - 4.0)],
            thickness=4.0,
            seed=settings.seed + p_idx * 41,
            wobble=1.5,
        )
        _blit_layer(ink_layer, bar_mask * 0.72, qx - 9, qy0)

    if code_span_ys:
        cx = code_span_ys[0][0]
        cy0 = min(c[1] for c in code_span_ys)
        cy1 = max(c[2] for c in code_span_ys)
        cbar_h = max(12, cy1 - cy0)
        cbar_mask = draw_handwritten_stroke_mask(
            24,
            cbar_h,
            [(16.0, 4.0), (6.0, 4.0), (6.0, cbar_h - 4.0), (16.0, cbar_h - 4.0)],
            thickness=2.6,
            seed=settings.seed + p_idx * 73,
            wobble=1.1,
        )
        _blit_layer(ink_layer, cbar_mask * 0.62, cx - 10, cy0)

    if hdr_cfg.enabled:
        hdr_plan = render_page_header(
            hdr_cfg,
            p_idx,
            total_pages,
            template,
            engine,
            prepared,
            settings,
            page_planner,
            margin_l,
            margin_r,
            margin_t,
            ctx.first_baseline_y,
            ctx.base_xh,
            ctx.base_slant,
            force_page_override=ctx.force_hdr_override,
        )
        hdr_plan.composite_into(ink_layer, pool_layer)
        if hdr_cfg.page_number_style != "none" and not hdr_plan.pn_rendered_in_header:
            pn_item = render_standalone_page_number(
                p_idx,
                total_pages,
                hdr_cfg.page_number_style,
                hdr_cfg.page_number_format,
                template,
                engine,
                prepared,
                settings,
                page_planner,
                margin_r,
                margin_t,
                margin_b,
            )
            if pn_item is not None:
                patch = pn_item.alpha if pn_item.opacity >= 0.999 else pn_item.alpha * pn_item.opacity
                _blit_layer(ink_layer, patch, pn_item.x, pn_item.y)
                if pn_item.pooling is not None:
                    p_patch = pn_item.pooling if pn_item.opacity >= 0.999 else pn_item.pooling * pn_item.opacity
                    _blit_layer(pool_layer, p_patch, pn_item.x, pn_item.y)
    elif settings.show_page_numbers:
        pn_text = f"{p_idx} / {total_pages}" if total_pages > 1 else "1"
        pn_line = engine.render_line(
            [InlineSpan(text=pn_text)],
            prepared,
            settings,
            page_planner,
            max(24.0, settings.font_size * 0.54),
            240.0,
            settings.seed + p_idx * 777,
        )
        pn_x = A4_W - margin_r - pn_line.width_px
        pn_y = A4_H - max(48, int(margin_b * 0.65)) - pn_line.baseline_y
        if template.border_bottom_y_px is not None:
            pn_y = min(pn_y, int(template.border_bottom_y_px - 34 - pn_line.baseline_y))
        _blit_layer(ink_layer, pn_line.alpha * 0.78, pn_x, pn_y)

    eff_opacity = float(settings.line_opacity) if settings.show_paper_lines else 0.0
    base_paper = template.render_background(A4_W, A4_H, A4_DPI, line_opacity=eff_opacity)
    ink_rgb = resolve_ink_rgb(settings, style_data)
    is_pencil = settings.ink_mode == "pencil_graphite"
    return _composite_ink_and_highlight(
        base_paper,
        ink_layer,
        hl_layer,
        ink_rgb,
        bleed_rgb=style_data.profile.ink_bleed_rgb,
        pooling_layer=pool_layer,
        is_pencil=is_pencil,
    )


class A4CompositorService:
    """Paginates and renders handwritten notes onto multi-page 300 DPI A4 images and PDF."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def generate(
        self,
        markdown: str,
        style_data: ExtractedStyleData,
        settings: HumanizeSettings,
        header_config: Optional[HeaderConfig] = None,
        filter_config: Optional[ScanFilterRequest] = None,
        page_overrides: Optional[dict[int | str, PageConfig | dict[str, Any]]] = None,
        job_id: Optional[str] = None,
        page_index: Optional[int] = None,
        preset_style: str = "natural_cursive",
    ) -> GenerateResponse:
        t0 = time.perf_counter()
        blocks = parse_markdown_to_blocks(markdown)
        if not blocks:
            blocks = parse_markdown_to_blocks(" ")

        hdr_cfg = header_config if header_config is not None else HeaderConfig()
        flt_cfg = filter_config if filter_config is not None else ScanFilterRequest()
        ov_map = normalize_page_overrides_map(page_overrides)
        global_fields_set = set(getattr(settings, "model_fields_set", set()))

        engine_cache: dict[str, HandwritingEngine] = {}
        prepared_cache: dict[tuple[str, bool], PreparedStyle] = {}

        def _get_engine_and_prepared(s_obj: HumanizeSettings) -> tuple[HandwritingEngine, PreparedStyle]:
            eng = engine_cache.get(s_obj.engine)
            if eng is None:
                eng = get_synthesis_engine(s_obj.engine, self.settings)
                engine_cache[s_obj.engine] = eng
            pkey = (s_obj.engine, bool(s_obj.use_dataset_variants))
            prep = prepared_cache.get(pkey)
            if prep is None:
                prep = eng.prepare_style(style_data, s_obj)
                prepared_cache[pkey] = prep
            return eng, prep

        def _ctx_for_page(p_idx_0: int) -> _ResolvedPageCtx:
            ov = ov_map.get(p_idx_0)
            eff_set, eff_fields, eff_hdr, eff_flt, force_hdr = resolve_effective_page_config(
                settings, hdr_cfg, flt_cfg, ov, global_fields_set
            )
            eng, prep = _get_engine_and_prepared(eff_set)
            return _build_page_geometry(
                p_idx_0=p_idx_0,
                style_data=style_data,
                eff_settings=eff_set,
                eff_fields_set=eff_fields,
                eff_header=eff_hdr,
                eff_filter=eff_flt,
                force_hdr_override=force_hdr,
                has_overrides=bool(ov),
                engine=eng,
                prepared=prep,
            )

        # Build progressive work queue of blocks
        work_queue: list[dict[str, Any]] = []
        for b_idx, blk in enumerate(blocks):
            if blk.type == "blank":
                if work_queue and work_queue[-1]["kind"] != "blank":
                    work_queue.append({"kind": "blank"})
                continue
            if blk.type == "divider":
                work_queue.append({"kind": "divider"})
                continue
            if blk.type == "heading":
                scale = {1: 1.38, 2: 1.20, 3: 1.08}.get(blk.level, 1.15)
                raw_spans = [
                    InlineSpan(text=s.text, bold=True, italic=s.italic, underline=s.underline, highlight=s.highlight)
                    for s in parse_inline_spans(blk.text)
                ]
                work_queue.append(
                    {
                        "kind": "heading",
                        "spans": raw_spans,
                        "scale": scale,
                        "thickness_mult": 1.25,
                        "slant_mult": 1.0,
                        "indent_px": 0.0,
                        "heading_level": blk.level,
                        "gutter_marker": "",
                        "is_quote": False,
                        "is_code": False,
                        "add_underline": blk.level <= 2,
                        "keep_with_next": True,
                        "space_before": bool(b_idx > 0 and work_queue and work_queue[-1]["kind"] != "blank"),
                    }
                )
                continue
            if blk.type in {"bullet_item", "numbered_item"}:
                marker = blk.marker or ("•" if blk.type == "bullet_item" else "1.")
                gutter = 58.0 if blk.type == "bullet_item" else max(82.0, len(marker) * 26.0 + 30.0)
                indent = blk.level * 56.0 + gutter
                work_queue.append(
                    {
                        "kind": blk.type,
                        "spans": parse_inline_spans(blk.text),
                        "scale": 1.0,
                        "thickness_mult": 1.0,
                        "slant_mult": 1.0,
                        "indent_px": indent,
                        "heading_level": 0,
                        "gutter_marker": marker,
                        "is_quote": False,
                        "is_code": False,
                        "add_underline": False,
                        "keep_with_next": False,
                        "space_before": False,
                    }
                )
                continue
            if blk.type == "quote":
                raw_spans = [
                    InlineSpan(text=s.text, bold=s.bold, italic=True, underline=s.underline, highlight=s.highlight)
                    for s in parse_inline_spans(blk.text)
                ]
                work_queue.append(
                    {
                        "kind": "quote",
                        "spans": raw_spans,
                        "scale": 0.96,
                        "thickness_mult": 1.0,
                        "slant_mult": 1.0,
                        "indent_px": 52.0,
                        "heading_level": 0,
                        "gutter_marker": "",
                        "is_quote": True,
                        "is_code": False,
                        "add_underline": False,
                        "keep_with_next": False,
                        "space_before": False,
                    }
                )
                continue
            if blk.type == "code":
                for code_line in blk.text.split("\n"):
                    work_queue.append(
                        {
                            "kind": "code",
                            "spans": [InlineSpan(text=code_line if code_line.strip() else " ", code=True)],
                            "scale": 0.88,
                            "thickness_mult": 1.0,
                            "slant_mult": 0.25,
                            "indent_px": 36.0,
                            "heading_level": 0,
                            "gutter_marker": "",
                            "is_quote": False,
                            "is_code": True,
                            "add_underline": False,
                            "keep_with_next": False,
                            "space_before": False,
                        }
                    )
                continue
            if blk.type == "equation_block":
                work_queue.append(
                    {
                        "kind": "equation_block",
                        "latex": blk.latex or blk.text,
                        "space_before": bool(b_idx > 0 and work_queue and work_queue[-1]["kind"] != "blank"),
                    }
                )
                continue
            if blk.type == "equation_inline":
                expr = blk.latex or blk.text
                work_queue.append(
                    {
                        "kind": "paragraph",
                        "spans": [InlineSpan(text=expr, is_math=True)],
                        "scale": 1.0,
                        "thickness_mult": 1.0,
                        "slant_mult": 1.0,
                        "indent_px": 0.0,
                        "heading_level": 0,
                        "gutter_marker": "",
                        "is_quote": False,
                        "is_code": False,
                        "add_underline": False,
                        "keep_with_next": False,
                        "space_before": False,
                    }
                )
                continue
            if blk.type == "table":
                work_queue.append(
                    {
                        "kind": "table",
                        "headers": list(blk.headers),
                        "rows": [list(r) for r in blk.rows],
                        "alignments": list(blk.alignments),
                        "is_continuation": False,
                        "repeat_header": True,
                        "space_before": bool(b_idx > 0 and work_queue and work_queue[-1]["kind"] != "blank"),
                        "seed_offset": b_idx * 409,
                    }
                )
                continue
            work_queue.append(
                {
                    "kind": "paragraph",
                    "spans": parse_inline_spans(blk.text),
                    "scale": 1.0,
                    "thickness_mult": 1.0,
                    "slant_mult": 1.0,
                    "indent_px": 0.0,
                    "heading_level": 0,
                    "gutter_marker": "",
                    "is_quote": False,
                    "is_code": False,
                    "add_underline": False,
                    "keep_with_next": False,
                    "space_before": False,
                }
            )

        # Stable pagination planner keyed by global seed so per-page seed re-rolls don't shift line breaks
        global_eng, global_prep = _get_engine_and_prepared(settings)
        layout_planner = LineDynamicsPlanner(
            style_data.profile,
            settings,
            settings.seed,
            priors=getattr(global_prep, "priors", None),
        )

        pages_plan: list[tuple[_ResolvedPageCtx, list[tuple[PlannedVisualLine, float]]]] = []
        p_idx_0 = 0
        ctx = _ctx_for_page(0)
        current_page: list[tuple[PlannedVisualLine, float]] = []
        cur_y: Optional[float] = None
        last_placed_was_blank = False
        q_idx = 0

        def _snap_cur_y_if_ruled(target_y: float, p_ctx: _ResolvedPageCtx) -> float:
            if not p_ctx.template.ruled:
                return target_y
            y = float(p_ctx.first_baseline_y)
            step = max(24.0, float(p_ctx.line_pitch))
            while y < target_y - 0.5:
                y += step
            return y

        while q_idx < len(work_queue):
            item = work_queue[q_idx]
            if item["kind"] == "blank":
                if current_page:
                    if cur_y is None:
                        cur_y = compute_body_start_y(
                            ctx.hdr_bottom_y, ctx.base_xh, ctx.first_baseline_y, ctx.line_pitch, ctx.template
                        )
                    cur_y += ctx.line_pitch * (1.0 if ctx.template.ruled else 0.72)
                last_placed_was_blank = True
                q_idx += 1
                continue

            if item["kind"] == "divider":
                if cur_y is None:
                    cur_y = compute_body_start_y(
                        ctx.hdr_bottom_y, ctx.base_xh, ctx.first_baseline_y, ctx.line_pitch, ctx.template
                    )
                if cur_y > ctx.max_baseline_y and current_page:
                    pages_plan.append((ctx, current_page))
                    p_idx_0 += 1
                    ctx = _ctx_for_page(p_idx_0)
                    current_page = []
                    cur_y = compute_body_start_y(
                        ctx.hdr_bottom_y, ctx.base_xh, ctx.first_baseline_y, ctx.line_pitch, ctx.template
                    )
                current_page.append((PlannedVisualLine(kind="divider", spans=[], x_height_px=ctx.base_xh, indent_px=0.0), cur_y))
                step_mult = 1.0 if ctx.template.ruled else layout_planner.line_spacing_multiplier()
                cur_y += ctx.line_pitch * step_mult
                last_placed_was_blank = False
                q_idx += 1
                continue

            if item["kind"] == "equation_block":
                if cur_y is None:
                    cur_y = compute_body_start_y(
                        ctx.hdr_bottom_y, ctx.base_xh, ctx.first_baseline_y, ctx.line_pitch, ctx.template
                    )
                if item.get("space_before") and current_page and not last_placed_was_blank:
                    cur_y += ctx.line_pitch * 0.40
                    item["space_before"] = False

                eq_xh = ctx.base_xh * 1.12
                eq_box = render_equation_box(
                    item["latex"],
                    engine=ctx.engine,
                    prepared=ctx.prepared,
                    settings=ctx.eff_settings,
                    target_x_height_px=eq_xh,
                    seed=ctx.eff_settings.seed + q_idx * 53,
                    display_mode=True,
                    max_width_px=float(ctx.content_w),
                )
                eq_ascent = float(eq_box.baseline_y)
                eq_descent = float(eq_box.height_px - eq_box.baseline_y)
                eq_base_y = cur_y + max(0.0, eq_ascent - ctx.line_pitch * 0.72)
                if ctx.hdr_bottom_y is not None:
                    eq_base_y = max(eq_base_y, float(ctx.hdr_bottom_y) + eq_ascent + 24.0)

                if eq_base_y + eq_descent > ctx.max_baseline_y + ctx.base_xh * 0.35 and current_page:
                    pages_plan.append((ctx, current_page))
                    p_idx_0 += 1
                    ctx = _ctx_for_page(p_idx_0)
                    current_page = []
                    cur_y = None
                    last_placed_was_blank = False
                    continue

                current_page.append(
                    (
                        PlannedVisualLine(
                            kind="equation_block",
                            spans=[InlineSpan(text=item["latex"], is_math=True)],
                            x_height_px=eq_xh,
                            indent_px=0.0,
                            eq_latex=item["latex"],
                            eq_display=True,
                        ),
                        eq_base_y,
                    )
                )
                next_min_y = eq_base_y + eq_descent + max(ctx.line_pitch * 0.78, ctx.base_xh * 1.2)
                cur_y = _snap_cur_y_if_ruled(next_min_y, ctx)
                last_placed_was_blank = False
                q_idx += 1
                continue

            if item["kind"] == "table":
                if cur_y is None:
                    cur_y = compute_body_start_y(
                        ctx.hdr_bottom_y, ctx.base_xh, ctx.first_baseline_y, ctx.line_pitch, ctx.template
                    )
                if item.get("space_before") and current_page and not last_placed_was_blank:
                    cur_y += ctx.line_pitch * 0.45
                    item["space_before"] = False

                table_top_y = float(cur_y - ctx.base_xh * 0.85)
                if ctx.hdr_bottom_y is not None:
                    table_top_y = max(table_top_y, float(ctx.hdr_bottom_y) + 22.0)
                table_top_y = max(table_top_y, float(ctx.margin_t))

                max_table_bottom = float(ctx.max_baseline_y + ctx.base_xh * 0.35)
                rem_h = max(0.0, max_table_bottom - table_top_y)
                tbl_seed = ctx.eff_settings.seed * 1009 + p_idx_0 * 179 + int(item.get("seed_offset", 0))
                slice_spec, rem_rows, slice_h = split_table_slice_for_remaining_height(
                    headers=item["headers"],
                    rows=item["rows"],
                    alignments=item["alignments"],
                    remaining_height_px=rem_h,
                    at_top_of_page=(not current_page),
                    content_w=ctx.content_w,
                    line_pitch=ctx.line_pitch,
                    engine=ctx.engine,
                    prepared=ctx.prepared,
                    settings=ctx.eff_settings,
                    planner=layout_planner,
                    base_xh=ctx.base_xh,
                    base_slant=ctx.base_slant,
                    seed=tbl_seed,
                    is_continuation=bool(item.get("is_continuation", False)),
                    repeat_header=bool(item.get("repeat_header", True)),
                )
                if slice_spec is None:
                    if current_page:
                        pages_plan.append((ctx, current_page))
                        p_idx_0 += 1
                        ctx = _ctx_for_page(p_idx_0)
                        current_page = []
                        cur_y = None
                        last_placed_was_blank = False
                        continue
                    q_idx += 1
                    continue

                current_page.append(
                    (
                        PlannedVisualLine(
                            kind="table_slice",
                            spans=[],
                            x_height_px=ctx.base_xh,
                            indent_px=0.0,
                            table_headers=slice_spec.headers,
                            table_rows=slice_spec.rows,
                            table_alignments=slice_spec.alignments,
                            table_col_widths=slice_spec.col_widths,
                            table_repeat_header=slice_spec.repeat_header,
                            table_is_continuation=slice_spec.is_continuation,
                            table_show_top_border=slice_spec.show_top_border,
                            table_show_bottom_border=slice_spec.show_bottom_border,
                            table_seed_offset=slice_spec.seed_offset,
                        ),
                        table_top_y,
                    )
                )
                last_placed_was_blank = False
                if rem_rows:
                    item["rows"] = rem_rows
                    item["is_continuation"] = True
                    item["seed_offset"] = int(item.get("seed_offset", 0)) + 1009
                    item["space_before"] = False
                    pages_plan.append((ctx, current_page))
                    p_idx_0 += 1
                    ctx = _ctx_for_page(p_idx_0)
                    current_page = []
                    cur_y = None
                    continue

                next_min_y = table_top_y + float(slice_h) + max(ctx.line_pitch * 0.90, ctx.base_xh * 1.4)
                cur_y = _snap_cur_y_if_ruled(next_min_y, ctx)
                q_idx += 1
                continue

            item_xh = ctx.base_xh * item["scale"]
            if cur_y is None:
                cur_y = compute_body_start_y(
                    ctx.hdr_bottom_y, item_xh, ctx.first_baseline_y, ctx.line_pitch, ctx.template
                )
            if item["space_before"] and current_page and not last_placed_was_blank:
                cur_y += ctx.line_pitch
                item["space_before"] = False

            avail = max(240.0, float(ctx.content_w) - float(item["indent_px"]))
            _s_left, _h_right, max_excess_px = _compute_safe_margin_bounds(ctx)
            wrapped = wrap_spans_to_lines_with_layout(
                item["spans"],
                avail,
                ctx.engine,
                ctx.prepared,
                item_xh,
                ctx.eff_settings.stroke_thickness * item["thickness_mult"],
                ctx.base_slant * item["slant_mult"],
                settings=ctx.eff_settings,
                planner=layout_planner,
                max_safe_right_excess_px=max_excess_px,
                is_list_item=(item["kind"] in {"bullet_item", "numbered_item"}),
                is_code=bool(item["is_code"]),
                is_heading=(item["kind"] == "heading"),
            )

            placed_in_item = 0
            for l_idx, w_plan in enumerate(wrapped):
                w_spans = w_plan.spans
                is_last_line = l_idx == len(wrapped) - 1
                is_keep = bool(item["keep_with_next"] and is_last_line)
                needed_extra = ctx.line_pitch if is_keep else 0.0

                # Check vertical extent for lines containing inline math (e.g. inline \frac or \sqrt)
                extra_ascent = 0.0
                extra_descent = 0.0
                if any(s.is_math for s in w_spans):
                    for s_i, sp in enumerate(w_spans):
                        if sp.is_math:
                            mb = render_equation_box(
                                sp.text,
                                engine=ctx.engine,
                                prepared=ctx.prepared,
                                settings=ctx.eff_settings,
                                target_x_height_px=item_xh,
                                seed=ctx.eff_settings.seed + q_idx * 31 + s_i,
                                display_mode=False,
                                max_width_px=max(180.0, avail * 0.94),
                            )
                            extra_ascent = max(extra_ascent, float(mb.baseline_y) - ctx.line_pitch * 0.72)
                            extra_descent = max(extra_descent, float(mb.height_px - mb.baseline_y) - ctx.line_pitch * 0.34)

                line_y = cur_y + (extra_ascent if extra_ascent > 8.0 and current_page else 0.0)
                if line_y + extra_descent + needed_extra > ctx.max_baseline_y and current_page:
                    break

                pln = PlannedVisualLine(
                    kind=item["kind"],
                    spans=w_spans,
                    x_height_px=item_xh,
                    indent_px=float(item["indent_px"]),
                    gutter_marker=item["gutter_marker"] if l_idx == 0 else "",
                    heading_level=int(item["heading_level"]),
                    is_quote=bool(item["is_quote"]),
                    is_code=bool(item["is_code"]),
                    add_underline=bool(item["add_underline"] and is_last_line),
                    extra_space_before_lines=0,
                    keep_with_next=is_keep,
                    left_offset_px=w_plan.left_offset_px,
                    gutter_offset_px=w_plan.gutter_offset_px,
                    right_margin_delta_px=w_plan.right_margin_delta_px,
                    tail_squeeze_chars=w_plan.tail_squeeze_chars,
                    squeeze_scale_x=w_plan.squeeze_scale_x,
                    squeeze_char_sp_mult=w_plan.squeeze_char_sp_mult,
                    squeeze_slope_deg=w_plan.squeeze_slope_deg,
                )
                current_page.append((pln, line_y))
                placed_in_item += 1
                last_placed_was_blank = False
                step_mult = 1.0 if ctx.template.ruled else layout_planner.line_spacing_multiplier()
                if item["heading_level"] == 1 and not ctx.template.ruled:
                    step_mult *= 1.25
                next_y = line_y + ctx.line_pitch * step_mult + max(0.0, extra_descent)
                cur_y = _snap_cur_y_if_ruled(next_y, ctx) if extra_descent > 6.0 else next_y

            if placed_in_item == len(wrapped):
                q_idx += 1
            else:
                if placed_in_item > 0:
                    rem_spans: list[InlineSpan] = []
                    for r_idx, r_line in enumerate(wrapped[placed_in_item:]):
                        if r_idx > 0:
                            rem_spans.append(InlineSpan(text=" "))
                        rem_spans.extend(r_line.spans)
                    item["spans"] = rem_spans
                    item["gutter_marker"] = ""
                    item["space_before"] = False
                pages_plan.append((ctx, current_page))
                p_idx_0 += 1
                ctx = _ctx_for_page(p_idx_0)
                current_page = []
                cur_y = None
                last_placed_was_blank = False

        if current_page or not pages_plan:
            pages_plan.append((ctx, current_page))

        total_pages = len(pages_plan)
        existing_rec: Optional[JobRecord] = None
        if job_id:
            cand = _JOB_STORE.get(job_id)
            if (
                cand is not None
                and cand.job_dir.exists()
                and cand.markdown == markdown
                and cand.style_id == style_data.profile.style_id
                and cand.preset_style == preset_style
            ):
                existing_rec = cand

        eff_job_id = existing_rec.job_id if existing_rec is not None else f"job_{uuid.uuid4().hex[:12]}"
        job_dir = existing_rec.job_dir if existing_rec is not None else (JOBS_DIR / eff_job_id)
        job_dir.mkdir(parents=True, exist_ok=True)

        pages_png: list[Path] = []
        pages_preview: list[Path] = []
        raw_pages_png: list[Path] = []
        raw_pages_preview: list[Path] = []
        page_raw_sigs: list[str] = []
        page_baked_sigs: list[str] = []
        page_snapshots: list[dict[str, Any]] = []
        page_infos: list[PagePreviewInfo] = []
        rendered_page_indices: list[int] = []

        script_detected = detect_text_script(markdown)
        ov_digest = compute_overrides_digest(
            flt_cfg,
            ov_map,
            global_realism=settings.realism_mode,
            global_desk_photo=settings.desk_photo,
        )

        with get_job_lock(eff_job_id):
            for p_idx0, (p_ctx, page_entries) in enumerate(pages_plan):
                p_num = p_idx0 + 1
                ser_entries = _serialize_planned_entries(page_entries)
                raw_sig = _compute_page_raw_sig(
                    ser_entries,
                    p_ctx.eff_settings,
                    p_ctx.eff_header,
                    p_ctx.force_hdr_override,
                    style_data.profile.style_id,
                    preset_style,
                    total_pages,
                    p_ctx.margin_l,
                    p_ctx.margin_r,
                    p_ctx.margin_t,
                    p_ctx.margin_b,
                )
                baked_sig, dp_cfg = _compute_page_baked_sig(
                    raw_sig,
                    p_ctx.eff_settings,
                    p_num,
                    session_seed=settings.desk_photo.seed,
                )

                raw_png_path = job_dir / f"raw_{p_num:03d}.png"
                raw_prev_path = job_dir / f"raw_prev_{p_num:03d}.png"
                png_path = job_dir / f"page_{p_num:03d}.png"
                prev_path = job_dir / f"preview_{p_num:03d}.webp"

                can_reuse_raw = (
                    existing_rec is not None
                    and p_idx0 < len(existing_rec.page_raw_sigs)
                    and existing_rec.page_raw_sigs[p_idx0] == raw_sig
                    and raw_png_path.exists()
                    and raw_prev_path.exists()
                )
                can_reuse_baked = (
                    can_reuse_raw
                    and p_idx0 < len(existing_rec.page_baked_sigs)  # type: ignore[union-attr]
                    and existing_rec.page_baked_sigs[p_idx0] == baked_sig  # type: ignore[union-attr]
                    and png_path.exists()
                    and prev_path.exists()
                )

                if can_reuse_baked:
                    with Image.open(png_path) as im_full:
                        out_w, out_h = im_full.size
                else:
                    if can_reuse_raw:
                        composited = np.array(Image.open(raw_png_path).convert("RGB"), dtype=np.uint8)
                    else:
                        composited = _render_raw_page_composited(p_ctx, page_entries, style_data, total_pages)
                        pil_raw = Image.fromarray(composited, mode="RGB")
                        pil_raw.save(raw_png_path, format="PNG", compress_level=1, dpi=(A4_DPI, A4_DPI))
                        pil_raw_prev = pil_raw.resize((1050, 1485), Image.Resampling.LANCZOS)
                        pil_raw_prev.save(raw_prev_path, format="PNG", compress_level=1)
                        _cache_raw_preview(eff_job_id, p_num, np.array(pil_raw_prev, dtype=np.uint8))

                    if p_ctx.eff_settings.realism_mode == "desk_photo" and dp_cfg is not None:
                        final_page = _apply_realism_filter(
                            composited, "desk_photo", dp_cfg.seed, desk_cfg=dp_cfg
                        )
                    else:
                        final_page = _apply_realism_filter(
                            composited, p_ctx.eff_settings.realism_mode, p_ctx.eff_settings.seed + p_num
                        )

                    pil_full = Image.fromarray(final_page, mode="RGB")
                    pil_full.save(png_path, format="PNG", compress_level=2, dpi=(A4_DPI, A4_DPI))
                    prev_size = (
                        (990, 1400) if p_ctx.eff_settings.realism_mode == "desk_photo" else (1240, 1754)
                    )
                    pil_prev = pil_full.resize(prev_size, Image.Resampling.LANCZOS)
                    pil_prev.save(prev_path, format="WEBP", quality=88)

                    if dp_cfg is not None:
                        dc_dir = job_dir / "desk_cache" / f"{dp_cfg.cache_key()}_{raw_sig}"
                        dc_dir.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(png_path, dc_dir / f"full_{p_num:03d}.png")
                        shutil.copyfile(prev_path, dc_dir / f"prev_{p_num:03d}.webp")

                    out_w, out_h = int(final_page.shape[1]), int(final_page.shape[0])
                    rendered_page_indices.append(p_idx0)

                pages_png.append(png_path)
                pages_preview.append(prev_path)
                raw_pages_png.append(raw_png_path)
                raw_pages_preview.append(raw_prev_path)
                page_raw_sigs.append(raw_sig)
                page_baked_sigs.append(baked_sig)
                page_snapshots.append({"entries": ser_entries})

                page_q = (
                    f"filter={p_ctx.eff_filter.preset}&intensity={p_ctx.eff_filter.intensity:.2f}"
                    f"&contrast={p_ctx.eff_filter.contrast:.2f}&brightness={p_ctx.eff_filter.brightness:.2f}"
                    f"&sharpness={p_ctx.eff_filter.sharpness:.2f}&shadow_cleanup={p_ctx.eff_filter.shadow_cleanup:.2f}"
                    f"&realism={p_ctx.eff_settings.realism_mode}&v={baked_sig}"
                )
                if dp_cfg is not None:
                    page_q += f"&dp_key={dp_cfg.cache_key()}"
                raw_q = f"filter=original&realism={p_ctx.eff_settings.realism_mode}&v={baked_sig}"
                if dp_cfg is not None:
                    raw_q += f"&dp_key={dp_cfg.cache_key()}"

                page_infos.append(
                    PagePreviewInfo(
                        page_number=p_num,
                        width_px=out_w,
                        height_px=out_h,
                        preview_url=f"/api/jobs/{eff_job_id}/pages/{p_num}?format=webp&{page_q}",
                        download_png_url=f"/api/jobs/{eff_job_id}/pages/{p_num}?format=png&{page_q}",
                        raw_preview_url=f"/api/jobs/{eff_job_id}/pages/{p_num}?format=webp&{raw_q}",
                        line_count=len(page_entries),
                        has_overrides=p_ctx.has_overrides,
                    )
                )

            # Defer eager PDF/ZIP bundling on single-page live preview calls (page_index is not None)
            pdf_path = job_dir / "handwritten_notes_a4.pdf"
            zip_path = job_dir / "handwritten_notes_pngs.zip"
            flt_cfg_obj = _filter_obj_to_config(flt_cfg)
            should_defer_bundle = (
                page_index is not None
                or not flt_cfg_obj.is_identity()
                or any(not p_ctx.eff_filter.is_identity() for p_ctx, _ in pages_plan)
            )
            if should_defer_bundle:
                exports_stale = True
            else:
                a4_pt = (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297))
                layout_fun = img2pdf.get_layout_fun(a4_pt)
                pdf_bytes = img2pdf.convert([str(p) for p in pages_png], layout_fun=layout_fun)
                pdf_path.write_bytes(pdf_bytes)

                with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for p_path in pages_png:
                        zf.write(p_path, arcname=p_path.name)
                exports_stale = False

            dp_base = settings.desk_photo
            rec = JobRecord(
                job_id=eff_job_id,
                job_dir=job_dir,
                page_count=len(pages_png),
                engine_used=global_eng.engine_name,
                style_id=style_data.profile.style_id,
                pages_png=pages_png,
                pages_preview=pages_preview,
                raw_pages_png=raw_pages_png,
                raw_pages_preview=raw_pages_preview,
                realism_mode=settings.realism_mode,
                baked_realism_mode=settings.realism_mode,
                baked_desk_key=(
                    f"{desk_settings_to_config(dp_base).cache_key()}_all{int(dp_base.apply_to_all_pages)}"
                    if settings.realism_mode == "desk_photo"
                    else None
                ),
                active_desk_photo=dp_base.model_dump(),
                desk_target_page=1,
                pdf_path=pdf_path if not exports_stale else None,
                zip_path=zip_path if not exports_stale else None,
                markdown=markdown,
                preset_style=preset_style,
                global_settings=settings.model_dump(),
                global_fields_set=sorted(global_fields_set),
                global_header_config=hdr_cfg.model_dump(),
                global_filter=flt_cfg.model_dump(),
                page_overrides=ov_map,
                page_raw_sigs=page_raw_sigs,
                page_baked_sigs=page_baked_sigs,
                page_snapshots=page_snapshots,
                exports_stale=exports_stale,
            )
            _JOB_STORE.put(rec)

        exp_q = f"filter={flt_cfg.preset}&intensity={flt_cfg.intensity:.2f}&contrast={flt_cfg.contrast:.2f}&brightness={flt_cfg.brightness:.2f}&sharpness={flt_cfg.sharpness:.2f}&shadow_cleanup={flt_cfg.shadow_cleanup:.2f}&realism={settings.realism_mode}&ov_key={ov_digest}"
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return GenerateResponse(
            job_id=eff_job_id,
            page_count=len(pages_png),
            engine_used=global_eng.engine_name,
            style_id=style_data.profile.style_id,
            script_detected=script_detected,
            priors_applied=True,
            pages=page_infos,
            pdf_download_url=f"/api/jobs/{eff_job_id}/export/pdf?{exp_q}",
            zip_download_url=f"/api/jobs/{eff_job_id}/export/zip?{exp_q}",
            render_time_ms=round(elapsed_ms, 1),
            rendered_page_indices=rendered_page_indices,
        )


def _ensure_page_raw_for_override(
    rec: JobRecord,
    page_num: int,
    page_override: Optional[dict[str, Any]],
) -> str:
    """Re-synthesize ONLY page_num's raw sheet if page_override altered paper/ink/header vs cached raw_sig."""
    p_idx0 = page_num - 1
    cur_sig = rec.page_raw_sigs[p_idx0] if p_idx0 < len(rec.page_raw_sigs) else ""
    if not page_override or not rec.global_settings or p_idx0 >= len(rec.page_snapshots):
        return cur_sig

    has_raw_changes = any(k in _RAW_SYNTHESIS_KEYS for k in page_override.keys())
    if not has_raw_changes:
        return cur_sig

    g_settings = HumanizeSettings(**rec.global_settings)
    g_fields = set(rec.global_fields_set or [])
    g_header = HeaderConfig(**rec.global_header_config) if rec.global_header_config else HeaderConfig()
    g_filter = ScanFilterRequest(**rec.global_filter) if rec.global_filter else ScanFilterRequest()

    eff_set, eff_fields, eff_hdr, eff_flt, force_hdr = resolve_effective_page_config(
        g_settings, g_header, g_filter, page_override, g_fields
    )
    snap = rec.page_snapshots[p_idx0]
    raw_entries = snap.get("entries") or []
    style_data = get_style_store().get(rec.style_id)
    if style_data is None:
        style_data = build_preset_style(rec.preset_style)
    engine = get_synthesis_engine(eff_set.engine)
    prepared = engine.prepare_style(style_data, eff_set)
    ctx = _build_page_geometry(
        p_idx_0=p_idx0,
        style_data=style_data,
        eff_settings=eff_set,
        eff_fields_set=eff_fields,
        eff_header=eff_hdr,
        eff_filter=eff_flt,
        force_hdr_override=force_hdr,
        has_overrides=True,
        engine=engine,
        prepared=prepared,
    )
    exact_sig = _compute_page_raw_sig(
        raw_entries,
        eff_set,
        eff_hdr,
        force_hdr,
        style_data.profile.style_id,
        rec.preset_style,
        rec.page_count,
        ctx.margin_l,
        ctx.margin_r,
        ctx.margin_t,
        ctx.margin_b,
    )
    if exact_sig == cur_sig and rec.raw_pages_png[p_idx0].exists():
        return cur_sig

    ov_raw_dir = rec.job_dir / "raw_ov_cache" / exact_sig
    ov_raw_dir.mkdir(parents=True, exist_ok=True)
    ov_raw_png = ov_raw_dir / f"raw_{page_num:03d}.png"
    ov_raw_prev = ov_raw_dir / f"raw_prev_{page_num:03d}.png"
    if not (ov_raw_png.exists() and ov_raw_prev.exists()):
        entries = _deserialize_planned_entries(raw_entries)
        composited = _render_raw_page_composited(ctx, entries, style_data, rec.page_count)
        pil_raw = Image.fromarray(composited, mode="RGB")
        pil_raw.save(ov_raw_png, format="PNG", compress_level=1, dpi=(A4_DPI, A4_DPI))
        pil_prev = pil_raw.resize((1050, 1485), Image.Resampling.LANCZOS)
        pil_prev.save(ov_raw_prev, format="PNG", compress_level=1)
    return exact_sig


def _get_raw_source_for_page(
    rec: JobRecord,
    page_num: int,
    preview: bool,
    raw_sig: str,
) -> Path:
    p_idx0 = page_num - 1
    ov_dir = rec.job_dir / "raw_ov_cache" / raw_sig
    ov_path = ov_dir / (f"raw_prev_{page_num:03d}.png" if preview else f"raw_{page_num:03d}.png")
    if ov_path.exists():
        return ov_path
    if preview:
        if rec.raw_pages_preview and len(rec.raw_pages_preview) >= page_num and rec.raw_pages_preview[p_idx0].exists():
            return rec.raw_pages_preview[p_idx0]
        return rec.pages_preview[p_idx0]
    if rec.raw_pages_png and len(rec.raw_pages_png) >= page_num and rec.raw_pages_png[p_idx0].exists():
        return rec.raw_pages_png[p_idx0]
    return rec.pages_png[p_idx0]


def render_desk_photo_page(
    rec: JobRecord,
    page_num: int,
    desk_cfg: DeskPhotoConfig,
    preview: bool = True,
    raw_sig: Optional[str] = None,
) -> Path:
    """Non-destructively render and cache a single page as a 3D Desk Photo."""
    p_idx0 = page_num - 1
    eff_sig = raw_sig or (rec.page_raw_sigs[p_idx0] if p_idx0 < len(rec.page_raw_sigs) else "default")
    d_key = f"{desk_cfg.cache_key()}_{eff_sig}"
    d_dir = rec.job_dir / "desk_cache" / d_key
    d_dir.mkdir(parents=True, exist_ok=True)
    target = d_dir / (f"prev_{page_num:03d}.webp" if preview else f"full_{page_num:03d}.png")
    if target.exists():
        return target

    if preview:
        ov_prev = rec.job_dir / "raw_ov_cache" / eff_sig / f"raw_prev_{page_num:03d}.png"
        if ov_prev.exists():
            src_arr = np.array(Image.open(ov_prev).convert("RGB"), dtype=np.uint8)
        else:
            src_arr = _get_raw_preview_arr(rec, page_num)
        rendered = render_desk_photo(src_arr, config=desk_cfg, preview=True)
        Image.fromarray(rendered, mode="RGB").save(target, format="WEBP", quality=90)
    else:
        src_path = _get_raw_source_for_page(rec, page_num, preview=False, raw_sig=eff_sig)
        src_arr = np.array(Image.open(src_path).convert("RGB"), dtype=np.uint8)
        rendered = render_desk_photo(src_arr, config=desk_cfg, preview=False)
        Image.fromarray(rendered, mode="RGB").save(target, format="PNG", compress_level=2, dpi=(A4_DPI, A4_DPI))
    return target


def resolve_effective_post_for_page(
    rec: JobRecord,
    page_num: int,
    filter_cfg: Optional[ScanFilterConfig] = None,
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    page_overrides: Optional[dict[int, dict[str, Any]]] = None,
) -> tuple[str, dict[str, Any], ScanFilterConfig, Optional[dict[str, Any]], bool]:
    """Resolve effective (realism_mode, desk_photo_dict, ScanFilterConfig, page_ov_dict, has_page_desk_ov) for page_num."""
    p_idx0 = page_num - 1
    ov_map = page_overrides if page_overrides is not None else (rec.page_overrides or {})
    page_ov = ov_map.get(p_idx0) or {}

    if "realism_mode" in page_ov and page_ov["realism_mode"] is not None:
        eff_mode = str(page_ov["realism_mode"])
    else:
        eff_mode = realism_override or rec.realism_mode

    base_dp = (
        desk_settings.model_dump()
        if isinstance(desk_settings, DeskPhotoSettings)
        else (dict(desk_settings) if desk_settings is not None else dict(rec.active_desk_photo or DeskPhotoSettings().model_dump()))
    )
    dp_ov = page_ov.get("desk_photo")
    if isinstance(dp_ov, dict) and dp_ov:
        eff_dp = deep_merge_dicts(base_dp, dp_ov)
        has_page_desk_ov = True
    else:
        eff_dp = base_dp
        has_page_desk_ov = page_ov.get("realism_mode") == "desk_photo"

    base_flt = filter_cfg if filter_cfg is not None else _filter_obj_to_config(rec.global_filter)
    flt_ov = page_ov.get("filter")
    if isinstance(flt_ov, dict) and flt_ov:
        flt_dict = {
            "preset": base_flt.preset,
            "intensity": base_flt.intensity,
            "contrast": base_flt.contrast,
            "brightness": base_flt.brightness,
            "sharpness": base_flt.sharpness,
            "shadow_cleanup": base_flt.shadow_cleanup,
        }
        for fk, fv in flt_ov.items():
            if fv is not None:
                flt_dict[fk] = fv
        eff_flt = _filter_obj_to_config(flt_dict)
    else:
        eff_flt = base_flt

    return eff_mode, eff_dp, eff_flt, page_ov if page_ov else None, has_page_desk_ov


def _resolve_base_page_for_job(
    rec: JobRecord,
    page_num: int,
    format: str = "webp",
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    target_page: Optional[int] = None,
    page_override: Optional[dict[str, Any]] = None,
) -> tuple[Path, str]:
    """Return (base_page_path, variant_tag) honoring per-page Desk Photo, paper, & realism settings."""
    p_idx0 = page_num - 1
    ov = page_override if page_override is not None else (rec.page_overrides.get(p_idx0) if rec.page_overrides else None)
    eff_raw_sig = _ensure_page_raw_for_override(rec, page_num, ov)
    baked_sig = rec.page_raw_sigs[p_idx0] if p_idx0 < len(rec.page_raw_sigs) else ""
    raw_matches_baked = (eff_raw_sig == baked_sig)

    eff_mode = str(ov["realism_mode"]) if (ov and ov.get("realism_mode")) else (realism_override or rec.realism_mode)
    base_dp = desk_settings if desk_settings is not None else rec.active_desk_photo
    dp_ov = ov.get("desk_photo") if ov else None
    has_page_desk = bool((ov and ov.get("realism_mode") == "desk_photo") or (isinstance(dp_ov, dict) and dp_ov))

    if eff_mode == "desk_photo" and (base_dp is not None or dp_ov is not None):
        dp_dict = (
            base_dp.model_dump()
            if isinstance(base_dp, DeskPhotoSettings)
            else dict(base_dp or DeskPhotoSettings().model_dump())
        )
        if isinstance(dp_ov, dict) and dp_ov:
            dp_dict = deep_merge_dicts(dp_dict, dp_ov)
        apply_all = bool(dp_dict.get("apply_to_all_pages", True))
        t_pg = target_page if target_page is not None else rec.desk_target_page
        if has_page_desk or apply_all or page_num == t_pg:
            base_seed = int(dp_dict.get("seed", 42))
            if isinstance(base_dp, DeskPhotoSettings):
                sess_seed = base_dp.seed
            elif isinstance(base_dp, dict):
                sess_seed = int(base_dp.get("seed", base_seed))
            else:
                sess_seed = base_seed
            cfg = desk_settings_to_config(
                dp_dict,
                seed_override=base_seed,
                page_index=max(0, page_num - 1),
                session_seed=sess_seed,
            )
            p_path = render_desk_photo_page(rec, page_num, cfg, preview=(format == "webp"), raw_sig=eff_raw_sig)
            return p_path, f"dp_{cfg.cache_key()}_{eff_raw_sig}"
        if rec.raw_pages_png and len(rec.raw_pages_png) >= page_num:
            raw_p = _get_raw_source_for_page(rec, page_num, preview=(format == "webp"), raw_sig=eff_raw_sig)
            return raw_p, f"raw_flat_{eff_raw_sig}"

    # Check what realism mode was actually baked on this page
    baked_page_ov = rec.page_overrides.get(p_idx0) if rec.page_overrides else None
    baked_page_mode = str(baked_page_ov["realism_mode"]) if (baked_page_ov and baked_page_ov.get("realism_mode")) else rec.baked_realism_mode

    if (
        (eff_mode != baked_page_mode or not raw_matches_baked)
        and rec.raw_pages_png
        and len(rec.raw_pages_png) >= page_num
    ):
        r_dir = rec.job_dir / "realism_cache" / f"{eff_mode}_{eff_raw_sig}"
        r_dir.mkdir(parents=True, exist_ok=True)
        cached = r_dir / (f"page_{page_num:03d}.png" if format == "png" else f"prev_{page_num:03d}.webp")
        if not cached.exists():
            if format == "webp":
                ov_prev = rec.job_dir / "raw_ov_cache" / eff_raw_sig / f"raw_prev_{page_num:03d}.png"
                if ov_prev.exists():
                    src_arr = np.array(Image.open(ov_prev).convert("RGB"), dtype=np.uint8)
                else:
                    src_arr = _get_raw_preview_arr(rec, page_num)
                out_arr = _apply_realism_filter(src_arr, eff_mode, page_num * 37)
                Image.fromarray(out_arr, mode="RGB").save(cached, format="WEBP", quality=88)
            else:
                src_p = _get_raw_source_for_page(rec, page_num, preview=False, raw_sig=eff_raw_sig)
                src_arr = np.array(Image.open(src_p).convert("RGB"), dtype=np.uint8)
                out_arr = _apply_realism_filter(src_arr, eff_mode, page_num * 37)
                Image.fromarray(out_arr, mode="RGB").save(cached, format="PNG", compress_level=2, dpi=(A4_DPI, A4_DPI))
        return cached, f"rm_{eff_mode}_{eff_raw_sig}"

    orig = rec.pages_png[p_idx0] if format == "png" else rec.pages_preview[p_idx0]
    return orig, f"baked_{baked_page_mode}_{eff_raw_sig}"


def resolve_base_page_for_job(
    rec: JobRecord,
    page_num: int,
    format: str = "webp",
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    target_page: Optional[int] = None,
    page_override: Optional[dict[str, Any]] = None,
) -> tuple[Path, str]:
    """Return (base_page_path, variant_tag) honoring Desk Photo, paper, & realism settings cleanly."""
    return _resolve_base_page_for_job(
        rec,
        page_num,
        format=format,
        desk_settings=desk_settings,
        realism_override=realism_override,
        target_page=target_page,
        page_override=page_override,
    )


def get_filtered_page_path(
    rec: JobRecord,
    page_num: int,
    filter_cfg: ScanFilterConfig,
    format: str = "webp",
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    target_page: Optional[int] = None,
    page_override: Optional[dict[str, Any]] = None,
) -> Path:
    """Apply Desk Photo + Adobe Scan filter non-destructively with per-variant disk caching."""
    base_path, base_tag = _resolve_base_page_for_job(
        rec,
        page_num,
        format=format,
        desk_settings=desk_settings,
        realism_override=realism_override,
        target_page=target_page,
        page_override=page_override,
    )
    if filter_cfg.is_identity():
        return base_path

    fkey = f"{base_tag}_{filter_cfg.cache_key()}"
    fdir = rec.job_dir / "filtered" / fkey
    fdir.mkdir(parents=True, exist_ok=True)
    target = fdir / f"page_{page_num:03d}.{format}"
    if target.exists():
        return target

    src_arr = np.array(Image.open(base_path).convert("RGB"), dtype=np.uint8)
    filtered = apply_scan_filter(src_arr, filter_cfg)
    if format == "webp":
        Image.fromarray(filtered, mode="RGB").save(target, format="WEBP", quality=88)
    else:
        Image.fromarray(filtered, mode="RGB").save(target, format="PNG", compress_level=2, dpi=(A4_DPI, A4_DPI))
    return target


def _export_cache_tag(
    rec: JobRecord,
    filter_cfg: ScanFilterConfig,
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    page_overrides: Optional[dict[int, dict[str, Any]]] = None,
) -> tuple[bool, str]:
    eff_mode = realism_override or rec.realism_mode
    dp_source = desk_settings if desk_settings is not None else rec.active_desk_photo
    ov_map = page_overrides if page_overrides is not None else (rec.page_overrides or {})

    cur_dp_key = None
    dp_tag = "none"
    if eff_mode == "desk_photo" and dp_source is not None:
        dp_dict = dp_source.model_dump() if isinstance(dp_source, DeskPhotoSettings) else dict(dp_source)
        all_flag = int(bool(dp_dict.get("apply_to_all_pages", True)))
        base_dp_key = desk_settings_to_config(dp_dict).cache_key()
        cur_dp_key = f"{base_dp_key}_all{all_flag}"
        dp_tag = f"{cur_dp_key}_p{rec.desk_target_page}"

    has_effective_ov = bool(ov_map)
    if (
        not rec.exports_stale
        and not has_effective_ov
        and filter_cfg.is_identity()
        and eff_mode == rec.baked_realism_mode
        and (eff_mode != "desk_photo" or cur_dp_key == rec.baked_desk_key)
    ):
        return True, "baked"

    ov_digest = compute_overrides_digest(
        filter_cfg,
        ov_map,
        global_realism=eff_mode,
        global_desk_photo=dp_source,
    )
    raw_sigs_tag = hashlib.sha1("|".join(rec.page_raw_sigs).encode("ascii")).hexdigest()[:8]
    return False, f"exp_{eff_mode}_{dp_tag}_{filter_cfg.cache_key()}_{ov_digest}_{raw_sigs_tag}"


def get_filtered_pdf_path(
    rec: JobRecord,
    filter_cfg: ScanFilterConfig,
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    page_overrides: Optional[dict[int, dict[str, Any]]] = None,
) -> Path:
    """Generate and cache a full-res multi-page A4 PDF preserving per-page templates, Desk Photo & Scan Filters."""
    use_baked, cache_tag = _export_cache_tag(
        rec, filter_cfg, desk_settings, realism_override, page_overrides=page_overrides
    )
    if use_baked and rec.pdf_path and rec.pdf_path.exists():
        return rec.pdf_path

    fdir = rec.job_dir / "filtered" / cache_tag
    fdir.mkdir(parents=True, exist_ok=True)
    pdf_out = fdir / "handwritten_notes_a4.pdf"
    if pdf_out.exists():
        return pdf_out

    filtered_pngs: list[str] = []
    for p_num in range(1, rec.page_count + 1):
        eff_mode_p, eff_dp_p, eff_flt_p, p_ov, _ = resolve_effective_post_for_page(
            rec,
            p_num,
            filter_cfg=filter_cfg,
            desk_settings=desk_settings,
            realism_override=realism_override,
            page_overrides=page_overrides,
        )
        p_path = get_filtered_page_path(
            rec,
            p_num,
            eff_flt_p,
            format="png",
            desk_settings=eff_dp_p,
            realism_override=eff_mode_p,
            page_override=p_ov,
        )
        filtered_pngs.append(str(p_path))

    a4_pt = (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297))
    layout_fun = img2pdf.get_layout_fun(a4_pt)
    pdf_bytes = img2pdf.convert(filtered_pngs, layout_fun=layout_fun)
    pdf_out.write_bytes(pdf_bytes)
    return pdf_out


def get_filtered_zip_path(
    rec: JobRecord,
    filter_cfg: ScanFilterConfig,
    desk_settings: Optional[DeskPhotoSettings | dict[str, Any]] = None,
    realism_override: Optional[str] = None,
    page_overrides: Optional[dict[int, dict[str, Any]]] = None,
) -> Path:
    """Generate and cache a full-res PNG ZIP archive preserving per-page templates, Desk Photo & Scan Filters."""
    use_baked, cache_tag = _export_cache_tag(
        rec, filter_cfg, desk_settings, realism_override, page_overrides=page_overrides
    )
    if use_baked and rec.zip_path and rec.zip_path.exists():
        return rec.zip_path

    fdir = rec.job_dir / "filtered" / cache_tag
    fdir.mkdir(parents=True, exist_ok=True)
    zip_out = fdir / "handwritten_notes_pngs.zip"
    if zip_out.exists():
        return zip_out

    with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p_num in range(1, rec.page_count + 1):
            eff_mode_p, eff_dp_p, eff_flt_p, p_ov, _ = resolve_effective_post_for_page(
                rec,
                p_num,
                filter_cfg=filter_cfg,
                desk_settings=desk_settings,
                realism_override=realism_override,
                page_overrides=page_overrides,
            )
            p_path = get_filtered_page_path(
                rec,
                p_num,
                eff_flt_p,
                format="png",
                desk_settings=eff_dp_p,
                realism_override=eff_mode_p,
                page_override=p_ov,
            )
            zf.write(p_path, arcname=f"page_{p_num:03d}.png")
    return zip_out


_blit_layer = blit_alpha_layer
