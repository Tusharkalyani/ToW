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
CAL_FIDUCIAL_SIZE = 88
CAL_FIDUCIAL_CENTERS: list[tuple[int, int]] = [
    (106, 106),
    (CAL_W - 106, 106),
    (106, CAL_H - 106),
    (CAL_W - 106, CAL_H - 106),
]

CAL_ARUCO_DICT_NAME = "DICT_4X4_50"
CAL_PAGE_ARUCO_IDS: dict[int, tuple[int, int, int, int]] = {
    1: (0, 1, 2, 3),  # TL, TR, BL, BR
    2: (4, 5, 6, 7),
}

# Page 1: A-Z (26) + a-z (26) + 0-9 (10) + duplicate common letters (8) = 70 comfortable cells (7 x 10)
PAGE1_PRIMARY_GLYPHS: list[str] = (
    list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    + list("abcdefghijklmnopqrstuvwxyz")
    + list("0123456789")
)
PAGE1_DUPLICATE_GLYPHS: list[str] = list("etaoinsr")
PAGE1_GLYPHS: list[str] = PAGE1_PRIMARY_GLYPHS + PAGE1_DUPLICATE_GLYPHS

# Page 2: Coding & Technical Syntax = 32 cells (8 x 4)
PAGE2_BRACKET_GLYPHS: list[str] = list("()[]{}<>")
PAGE2_OPERATOR_GLYPHS: list[str] = list("=+-*/%^~!&|")
PAGE2_PUNCT_GLYPHS: list[str] = list(";:_#@$\\\"'`.,?")
PAGE2_GLYPHS: list[str] = PAGE2_BRACKET_GLYPHS + PAGE2_OPERATOR_GLYPHS + PAGE2_PUNCT_GLYPHS

# Full unique glyph inventory across both calibration pages (62 + 32 = 94 unique targets)
CALIBRATION_GLYPHS: list[str] = list(dict.fromkeys(PAGE1_GLYPHS + PAGE2_GLYPHS))

# Wide un-segmented natural sample strips on Page 2
NATURAL_SAMPLE_STRIPS: list[dict[str, str]] = [
    {"label": "Hello", "hint": "Natural word spacing & slant"},
    {"label": "if (x == 0)", "hint": "Code syntax & operator flow"},
    {"label": "the quick note", "hint": "Multi-word rhythm & baseline"},
]

# Legacy v1 single-page definitions preserved for decoding previously printed sheets
LEGACY_V1_GLYPHS: list[str] = (
    list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    + list("abcdefghijklmnopqrstuvwxyz")
    + list("0123456789")
    + list(".,!?:;-'\"()/+*")
)
LEGACY_V1_WORDS: list[str] = ["the", "and", "ing", "note"]
CALIBRATION_WORDS: list[str] = [s["label"] for s in NATURAL_SAMPLE_STRIPS]

_SYMBOL_HINTS: dict[str, str] = {
    "(": "l-paren",
    ")": "r-paren",
    "[": "l-brack",
    "]": "r-brack",
    "{": "l-brace",
    "}": "r-brace",
    "<": "lt",
    ">": "gt",
    "=": "eq",
    "+": "plus",
    "-": "minus",
    "*": "star",
    "/": "slash",
    "%": "pct",
    "^": "caret",
    "~": "tilde",
    "!": "bang",
    "&": "amp",
    "|": "pipe",
    ";": "semi",
    ":": "colon",
    "_": "under",
    "#": "hash",
    "@": "at",
    "$": "dollar",
    "\\": "bkslash",
    '"': "dbl",
    "'": "quote",
    "`": "backtick",
    ".": "dot",
    ",": "comma",
    "?": "quest",
}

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


def get_legacy_v1_grid_spec() -> dict[str, Any]:
    """Legacy v1 single-page 80-cell calibration spec for backwards compatibility with older sheets."""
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

    items = LEGACY_V1_GLYPHS + LEGACY_V1_WORDS
    cells: list[dict[str, Any]] = []
    for idx, label in enumerate(items):
        r = idx // cols
        c = idx % cols
        bx = int(round(grid_x0 + c * col_pitch + 9))
        ly = int(round(grid_y0 + r * row_pitch))
        by = ly + label_h
        is_word = idx >= len(LEGACY_V1_GLYPHS)
        cells.append(
            {
                "index": idx,
                "page": 1,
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
        "version": 1,
        "canvas_width": CAL_W,
        "canvas_height": CAL_H,
        "dpi": 200,
        "fiducial_size": 72,
        "fiducial_centers": CAL_FIDUCIAL_CENTERS,
        "cells": cells,
    }


def _build_page1_spec() -> dict[str, Any]:
    """Compute deterministic box coordinates for Calibration Page 1 (7x10 comfortable grid)."""
    cols = 7
    rows = 10
    grid_x0 = 120
    grid_x1 = CAL_W - 120
    grid_y0 = 264
    grid_y1 = CAL_H - 164

    col_pitch = (grid_x1 - grid_x0) / cols
    row_pitch = (grid_y1 - grid_y0) / rows
    box_w = int(col_pitch - 20)
    label_h = 34
    box_h = int(row_pitch - label_h - 14)

    cells: list[dict[str, Any]] = []
    for idx, label in enumerate(PAGE1_GLYPHS):
        r = idx // cols
        c = idx % cols
        bx = int(round(grid_x0 + c * col_pitch + 10))
        ly = int(round(grid_y0 + r * row_pitch))
        by = ly + label_h
        is_dup = idx >= len(PAGE1_PRIMARY_GLYPHS)
        cells.append(
            {
                "index": idx,
                "page": 1,
                "label": label,
                "display_label": f"{label} (alt)" if is_dup else label,
                "kind": "glyph",
                "variant": 2 if is_dup else 1,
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
        "page": 1,
        "title": "PAGE 1 OF 2 — LETTERS, DIGITS & NATURAL VARIANTS",
        "aruco_dict": CAL_ARUCO_DICT_NAME,
        "aruco_ids": list(CAL_PAGE_ARUCO_IDS[1]),
        "fiducial_size": CAL_FIDUCIAL_SIZE,
        "fiducial_centers": CAL_FIDUCIAL_CENTERS,
        "cells": cells,
    }


def _build_page2_spec() -> dict[str, Any]:
    """Compute deterministic box coordinates for Calibration Page 2 (32 coding symbols + 3 wide strips)."""
    cols = 8
    grid_x0 = 120
    grid_x1 = CAL_W - 120
    grid_y0 = 264
    row_pitch = 196.0
    col_pitch = (grid_x1 - grid_x0) / cols
    box_w = int(col_pitch - 18)
    label_h = 36
    box_h = int(row_pitch - label_h - 16)

    cells: list[dict[str, Any]] = []
    for idx, label in enumerate(PAGE2_GLYPHS):
        r = idx // cols
        c = idx % cols
        bx = int(round(grid_x0 + c * col_pitch + 9))
        ly = int(round(grid_y0 + r * row_pitch))
        by = ly + label_h
        hint = _SYMBOL_HINTS.get(label, "")
        cells.append(
            {
                "index": idx,
                "page": 2,
                "label": label,
                "display_label": label,
                "hint": hint,
                "kind": "glyph",
                "variant": 1,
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

    # 3 spacious un-segmented natural spacing & rhythm sample strips
    strip_w = grid_x1 - grid_x0
    strip_h = 220
    strip_start_y = 1132
    strip_pitch = 310
    for s_idx, strip_info in enumerate(NATURAL_SAMPLE_STRIPS):
        ly = strip_start_y + s_idx * strip_pitch
        by = ly + 42
        cells.append(
            {
                "index": len(PAGE2_GLYPHS) + s_idx,
                "page": 2,
                "label": strip_info["label"],
                "display_label": f'Write naturally:  "{strip_info["label"]}"',
                "hint": strip_info["hint"],
                "kind": "natural_strip",
                "x": grid_x0,
                "y": by,
                "w": strip_w,
                "h": strip_h,
                "label_y": ly,
                "baseline_y_frac": 0.74,
                "xheight_y_frac": 0.46,
                "ascender_y_frac": 0.22,
                "descender_y_frac": 0.90,
            }
        )

    return {
        "page": 2,
        "title": "PAGE 2 OF 2 — CODING SYNTAX & NATURAL SPACING SAMPLES",
        "aruco_dict": CAL_ARUCO_DICT_NAME,
        "aruco_ids": list(CAL_PAGE_ARUCO_IDS[2]),
        "fiducial_size": CAL_FIDUCIAL_SIZE,
        "fiducial_centers": CAL_FIDUCIAL_CENTERS,
        "cells": cells,
    }


def get_calibration_grid_spec(page: int | None = None) -> dict[str, Any]:
    """Compute deterministic 2-page calibration geometry (Page 1, Page 2, or combined v2 spec)."""
    p1 = _build_page1_spec()
    p2 = _build_page2_spec()
    if page == 1:
        return {
            "version": 2,
            "page_count": 2,
            "canvas_width": CAL_W,
            "canvas_height": CAL_H,
            "dpi": 200,
            **p1,
        }
    if page == 2:
        return {
            "version": 2,
            "page_count": 2,
            "canvas_width": CAL_W,
            "canvas_height": CAL_H,
            "dpi": 200,
            **p2,
        }
    return {
        "version": 2,
        "page_count": 2,
        "canvas_width": CAL_W,
        "canvas_height": CAL_H,
        "dpi": 200,
        "aruco_dict": CAL_ARUCO_DICT_NAME,
        "fiducial_size": CAL_FIDUCIAL_SIZE,
        "fiducial_centers": CAL_FIDUCIAL_CENTERS,
        "unique_glyph_count": len(CALIBRATION_GLYPHS),
        "pages": [p1, p2],
        "cells": p1["cells"] + p2["cells"],
    }


def _draw_aruco_fiducial(img: Image.Image, cx: int, cy: int, marker_id: int, size: int) -> None:
    """Paste a crisp ArUco DICT_4X4_50 corner marker centered at (cx, cy)."""
    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker = cv2.aruco.generateImageMarker(aruco_dict, int(marker_id), int(size))
    half = size // 2
    x0 = int(cx - half)
    y0 = int(cy - half)
    # Keep a subtle clean white quiet pad behind the marker
    pad = 10
    draw = ImageDraw.Draw(img)
    draw.rectangle([x0 - pad, y0 - pad, x0 + size + pad, y0 + size + pad], fill=(255, 255, 255))
    marker_rgb = Image.fromarray(cv2.cvtColor(marker, cv2.COLOR_GRAY2RGB), mode="RGB")
    img.paste(marker_rgb, (x0, y0))


def _render_calibration_page_image(page_spec: dict[str, Any]) -> Image.Image:
    """Render one printable 200 DPI A4 calibration sheet page."""
    img = Image.new("RGB", (CAL_W, CAL_H), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    # 4 corner ArUco markers distinct to this page (IDs 0-3 for Page 1, 4-7 for Page 2)
    for (cx, cy), m_id in zip(page_spec["fiducial_centers"], page_spec["aruco_ids"]):
        _draw_aruco_fiducial(img, cx, cy, int(m_id), CAL_FIDUCIAL_SIZE)

    title_font = _resolve_ui_font(30)
    sub_font = _resolve_ui_font(19)
    cell_font = _resolve_ui_font(24)
    hint_font = _resolve_ui_font(14)
    strip_font = _resolve_ui_font(22)
    strip_hint_font = _resolve_ui_font(17)

    page_num = int(page_spec["page"])
    short_title = (
        "HANDWRITE-A4  CALIBRATION (PAGE 1/2): LETTERS & DIGITS"
        if page_num == 1
        else "HANDWRITE-A4  CALIBRATION (PAGE 2/2): CODING & SPACING"
    )
    draw.text((192, 68), short_title, fill=(20, 26, 40), font=title_font)
    if page_num == 1:
        draw.text(
            (192, 118),
            "1. Print at 100% scale (A4) or write digitally.   2. Write each character along the blue baseline.",
            fill=(72, 82, 98),
            font=sub_font,
        )
        draw.text(
            (192, 148),
            "3. Upload Page 1, Page 2, or both (images / 2-page PDF). Keep all 4 corner markers unobstructed.",
            fill=(72, 82, 98),
            font=sub_font,
        )
    else:
        draw.text(
            (192, 118),
            "1. Fill each coding/math symbol along the blue baseline guides in the top 4 rows.",
            fill=(72, 82, 98),
            font=sub_font,
        )
        draw.text(
            (192, 148),
            "2. Write each sample phrase naturally across the bottom strips to measure true spacing & slant.",
            fill=(72, 82, 98),
            font=sub_font,
        )
    draw.line([(120, 210), (CAL_W - 120, 210)], fill=(205, 214, 226), width=2)

    guide_border = (176, 206, 232)
    guide_dash = (206, 224, 240)
    guide_base = (158, 198, 234)
    section_drawn = False

    for cell in page_spec["cells"]:
        x, y, w, h = cell["x"], cell["y"], cell["w"], cell["h"]
        ly = cell["label_y"]
        kind = cell["kind"]
        display_label = cell.get("display_label", cell["label"])

        if kind == "natural_strip" and not section_drawn:
            section_drawn = True
            draw.line([(120, ly - 54), (CAL_W - 120, ly - 54)], fill=(205, 214, 226), width=2)
            draw.text(
                (120, ly - 42),
                "NATURAL WORD & CODE SPACING SAMPLES  (Write smoothly at your normal speed)",
                fill=(38, 52, 78),
                font=sub_font,
            )

        if kind == "natural_strip":
            draw.text((x + 6, ly + 6), display_label, fill=(24, 34, 54), font=strip_font)
            hint_txt = cell.get("hint", "")
            if hint_txt:
                draw.text((x + w - 340, ly + 10), hint_txt, fill=(108, 118, 134), font=strip_hint_font)
        else:
            # Label strictly above the box so CV ink extraction inside the box stays pure
            draw.text((x + 6, ly + 3), display_label, fill=(24, 34, 54), font=cell_font)
            hint_txt = cell.get("hint", "")
            if hint_txt:
                # Place tiny clarifying tag on the right side of the label row above box
                draw.text((x + 42, ly + 10), hint_txt, fill=(116, 126, 142), font=hint_font)

        # Box border in pale cyan
        draw.rectangle([x, y, x + w, y + h], outline=guide_border, width=2)

        # Horizontal ascender / x-height / baseline / descender guides
        asc_y = int(round(y + h * cell["ascender_y_frac"]))
        xh_y = int(round(y + h * cell["xheight_y_frac"]))
        base_y = int(round(y + h * cell["baseline_y_frac"]))
        desc_y = int(round(y + h * cell["descender_y_frac"]))

        step = 16 if kind == "natural_strip" else 12
        dash_len = 7 if kind == "natural_strip" else 5
        for gx in range(x + 6, x + w - 6, step):
            draw.line([(gx, asc_y), (min(gx + dash_len, x + w - 6), asc_y)], fill=guide_dash, width=1)
            draw.line([(gx, xh_y), (min(gx + dash_len, x + w - 6), xh_y)], fill=guide_dash, width=1)
            draw.line([(gx, desc_y), (min(gx + dash_len, x + w - 6), desc_y)], fill=guide_dash, width=1)

        draw.line([(x + 4, base_y), (x + w - 4, base_y)], fill=guide_base, width=2)

    draw.text(
        (200, CAL_H - 114),
        f"Page {page_num} of 2  •  Use dark blue or black pen for highest fidelity. Keep corner ArUco squares unobstructed.",
        fill=(96, 106, 122),
        font=sub_font,
    )
    return img


def build_calibration_assets(force: bool = False, page: int | None = None) -> tuple[Path, Path, Path]:
    """Generate printable 2-page Calibration Sheet PNGs, 2-page A4 PDF, and v2 JSON spec."""
    CALIBRATION_DIR.mkdir(parents=True, exist_ok=True)
    png_p1_path = CALIBRATION_DIR / "calibration_template_p1.png"
    png_p2_path = CALIBRATION_DIR / "calibration_template_p2.png"
    png_compat_path = CALIBRATION_DIR / "calibration_template.png"
    pdf_path = CALIBRATION_DIR / "calibration_template.pdf"
    spec_path = CALIBRATION_DIR / "calibration_spec.json"

    spec_is_v2 = False
    if spec_path.exists():
        try:
            existing_spec = json.loads(spec_path.read_text(encoding="utf-8"))
            spec_is_v2 = int(existing_spec.get("version", 1)) >= 2
        except Exception:
            spec_is_v2 = False

    if (
        spec_is_v2
        and png_p1_path.exists()
        and png_p2_path.exists()
        and png_compat_path.exists()
        and pdf_path.exists()
        and not force
    ):
        chosen_png = png_p2_path if page == 2 else png_p1_path
        return chosen_png, pdf_path, spec_path

    spec = get_calibration_grid_spec()
    spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

    img_p1 = _render_calibration_page_image(spec["pages"][0])
    img_p2 = _render_calibration_page_image(spec["pages"][1])
    img_p1.save(png_p1_path, format="PNG", dpi=(200, 200), optimize=True)
    img_p1.save(png_compat_path, format="PNG", dpi=(200, 200), optimize=True)
    img_p2.save(png_p2_path, format="PNG", dpi=(200, 200), optimize=True)

    # Convert both pages into a single 2-page exact A4 PDF
    a4_pt = (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297))
    layout_fun = img2pdf.get_layout_fun(a4_pt)
    pdf_bytes = img2pdf.convert([str(png_p1_path), str(png_p2_path)], layout_fun=layout_fun)
    pdf_path.write_bytes(pdf_bytes)

    chosen_png = png_p2_path if page == 2 else png_p1_path
    return chosen_png, pdf_path, spec_path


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
