"""Procedural 300 DPI A4 paper texture builder and printable Calibration Sheet generator."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import cv2
import img2pdf
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.assets.paper_templates import (
    A4_DPI,
    A4_H,
    A4_W,
    PAPER_TEMPLATES,
    RULED_FIRST_LINE_Y,
    RULED_LINE_PITCH,
    RULED_MARGIN_X,
    canonicalize_paper_id,
    resolve_paper_template,
)
from app.config import ASSETS_DIR, CALIBRATION_DIR, FONTS_DIR, PAPERS_DIR

# Canonical Calibration Sheet geometry (200 DPI A4: 1654 x 2339 px)
CAL_W = 1654
CAL_H = 2339
CAL_FIDUCIAL_SIZE = 72
CAL_FIDUCIAL_CENTERS: list[tuple[int, int]] = [
    (106, 106),
    (CAL_W - 106, 106),
    (106, CAL_H - 106),
    (CAL_W - 106, CAL_H - 106),
]

CALIBRATION_GLYPHS: list[str] = (
    list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    + list("abcdefghijklmnopqrstuvwxyz")
    + list("0123456789")
    + list(".,!?:;-'\"()/+*")
)  # 26 + 26 + 10 + 14 = 76 core glyphs

CALIBRATION_WORDS: list[str] = ["the", "and", "ing", "note"]

def build_paper_texture(
    paper_type: str,
    force: bool = False,
    line_opacity: float = 1.0,
) -> Path:
    """Create and cache a 300 DPI A4 paper texture PNG."""
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    template = resolve_paper_template(paper_type)
    canonical_id = canonicalize_paper_id(paper_type)
    op_pct = int(round(float(np.clip(line_opacity, 0.0, 1.0)) * 100.0))
    suffix = "" if op_pct == 100 else f"_op{op_pct}"
    out_path = PAPERS_DIR / f"{canonical_id}{suffix}.png"
    if out_path.exists() and not force:
        return out_path

    arr = template.render_background(A4_W, A4_H, A4_DPI, line_opacity=op_pct / 100.0)
    out_img = Image.fromarray(arr, mode="RGB")
    out_img.save(out_path, format="PNG", dpi=(A4_DPI, A4_DPI), optimize=True)
    return out_path


def _resolve_ui_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def get_calibration_grid_spec() -> dict[str, Any]:
    """Compute deterministic box coordinates for all 76 glyphs + 4 word samples."""
    cols = 8
    rows = 10
    grid_x0 = 120
    grid_x1 = CAL_W - 120
    grid_y0 = 264
    grid_y1 = CAL_H - 164

    col_pitch = (grid_x1 - grid_x0) / cols
    row_pitch = (grid_y1 - grid_y0) / rows
    box_w = int(col_pitch - 18)
    label_h = 34
    box_h = int(row_pitch - label_h - 14)

    items = CALIBRATION_GLYPHS + CALIBRATION_WORDS
    cells: list[dict[str, Any]] = []
    for idx, label in enumerate(items):
        r = idx // cols
        c = idx % cols
        bx = int(round(grid_x0 + c * col_pitch + 9))
        ly = int(round(grid_y0 + r * row_pitch))
        by = ly + label_h
        is_word = idx >= len(CALIBRATION_GLYPHS)
        cells.append(
            {
                "index": idx,
                "label": label,
                "kind": "word" if is_word else "glyph",
                "x": bx,
                "y": by,
                "w": box_w,
                "h": box_h,
                "label_y": ly,
                "baseline_y_frac": 0.76,
                "xheight_y_frac": 0.44,
                "ascender_y_frac": 0.20,
                "descender_y_frac": 0.92,
            }
        )

    return {
        "canvas_width": CAL_W,
        "canvas_height": CAL_H,
        "dpi": 200,
        "fiducial_size": CAL_FIDUCIAL_SIZE,
        "fiducial_centers": CAL_FIDUCIAL_CENTERS,
        "cells": cells,
    }


def _draw_concentric_fiducial(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int) -> None:
    half = size // 2
    draw.rectangle([cx - half, cy - half, cx + half, cy + half], fill=(12, 14, 18))
    mid = int(round(size * 0.33))
    draw.rectangle([cx - mid, cy - mid, cx + mid, cy + mid], fill=(255, 255, 255))
    inner = int(round(size * 0.165))
    draw.rectangle([cx - inner, cy - inner, cx + inner, cy + inner], fill=(12, 14, 18))


def build_calibration_assets(force: bool = False) -> tuple[Path, Path, Path]:
    """Generate printable Calibration Sheet PNG, A4 PDF, and JSON geometry spec."""
    CALIBRATION_DIR.mkdir(parents=True, exist_ok=True)
    png_path = CALIBRATION_DIR / "calibration_template.png"
    pdf_path = CALIBRATION_DIR / "calibration_template.pdf"
    spec_path = CALIBRATION_DIR / "calibration_spec.json"

    if png_path.exists() and pdf_path.exists() and spec_path.exists() and not force:
        return png_path, pdf_path, spec_path

    spec = get_calibration_grid_spec()
    spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

    img = Image.new("RGB", (CAL_W, CAL_H), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    # 4 corner concentric finder markers
    for cx, cy in CAL_FIDUCIAL_CENTERS:
        _draw_concentric_fiducial(draw, cx, cy, CAL_FIDUCIAL_SIZE)

    title_font = _resolve_ui_font(36)
    sub_font = _resolve_ui_font(21)
    cell_font = _resolve_ui_font(22)
    tag_font = _resolve_ui_font(17)

    # Header block (kept strictly clear of corner fiducials)
    draw.text((200, 74), "HANDWRITE-A4  CALIBRATION SHEET", fill=(20, 26, 40), font=title_font)
    draw.text(
        (200, 126),
        "1. Print at 100% scale (A4) or write digitally.   2. Write each glyph naturally on the blue baseline.",
        fill=(72, 82, 98),
        font=sub_font,
    )
    draw.text(
        (200, 158),
        "3. Photograph flat with all 4 black corner squares visible and upload in the Style Reference panel.",
        fill=(72, 82, 98),
        font=sub_font,
    )
    draw.line([(120, 212), (CAL_W - 120, 212)], fill=(205, 214, 226), width=2)

    # Draw 80 character & word cells
    guide_border = (176, 206, 232)
    guide_dash = (206, 224, 240)
    guide_base = (158, 198, 234)
    for cell in spec["cells"]:
        x, y, w, h = cell["x"], cell["y"], cell["w"], cell["h"]
        ly = cell["label_y"]
        label = cell["label"]
        kind = cell["kind"]

        # Label strictly above the box so OCR/CV glyph crop stays pure
        tag_text = f'"{label}"' if kind == "word" else label
        if label == " ":
            tag_text = "space"
        draw.text((x + 6, ly + 4), tag_text, fill=(28, 36, 52), font=cell_font if kind == "glyph" else tag_font)

        # Box border in pale cyan
        draw.rectangle([x, y, x + w, y + h], outline=guide_border, width=2)

        # Horizontal ascender / x-height / baseline guides in pale sky-blue
        asc_y = int(round(y + h * cell["ascender_y_frac"]))
        xh_y = int(round(y + h * cell["xheight_y_frac"]))
        base_y = int(round(y + h * cell["baseline_y_frac"]))
        desc_y = int(round(y + h * cell["descender_y_frac"]))

        for gx in range(x + 6, x + w - 6, 12):
            draw.line([(gx, asc_y), (min(gx + 5, x + w - 6), asc_y)], fill=guide_dash, width=1)
            draw.line([(gx, xh_y), (min(gx + 5, x + w - 6), xh_y)], fill=guide_dash, width=1)
            draw.line([(gx, desc_y), (min(gx + 5, x + w - 6), desc_y)], fill=guide_dash, width=1)

        # Slightly firmer baseline
        draw.line([(x + 4, base_y), (x + w - 4, base_y)], fill=guide_base, width=2)

    # Footer alignment note
    draw.text(
        (200, CAL_H - 118),
        "Tip: Use dark blue or black pen for highest ink-texture fidelity. Keep corner markers unobstructed.",
        fill=(96, 106, 122),
        font=sub_font,
    )

    img.save(png_path, format="PNG", dpi=(200, 200), optimize=True)

    # Convert to exact A4 PDF
    a4_pt = (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297))
    layout_fun = img2pdf.get_layout_fun(a4_pt)
    pdf_bytes = img2pdf.convert(str(png_path), layout_fun=layout_fun)
    pdf_path.write_bytes(pdf_bytes)

    return png_path, pdf_path, spec_path


def ensure_all_assets() -> dict[str, Any]:
    """Ensure paper textures, surface backdrops, and calibration sheet assets exist on disk."""
    from app.assets.surfaces import build_all_surface_textures

    papers = {}
    for ptype in (*PAPER_TEMPLATES.keys(), "vintage"):
        papers[ptype] = str(build_paper_texture(ptype))
    surfaces = build_all_surface_textures()
    cal_png, cal_pdf, cal_spec = build_calibration_assets()
    fonts = sorted(str(p) for p in FONTS_DIR.glob("*.ttf")) + sorted(str(p) for p in FONTS_DIR.glob("*.otf"))
    return {
        "papers": papers,
        "surfaces": surfaces,
        "calibration": {"png": str(cal_png), "pdf": str(cal_pdf), "spec": str(cal_spec)},
        "fonts": fonts,
    }
