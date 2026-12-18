"""Exact Human-Made Style Engine: multi-variant glyph selection, human priors, ink physics, and TTF vector export."""

from __future__ import annotations

import io
import logging
import math
from typing import Any, Optional

import cv2
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from PIL import Image, ImageDraw, ImageFont

from app.services.dataset_loader import HumanStrokePriors
from app.services.style_extractor import ExtractedStyleData, GlyphTemplate

logger = logging.getLogger(__name__)


class VariantHistoryTracker:
    """Prevents consecutive or nearby occurrences of the same character from reusing identical glyph variants."""

    def __init__(self) -> None:
        self._last_indices: dict[str, list[int]] = {}

    def pick_variant(self, ch: str, num_variants: int, rng: np.random.Generator) -> int:
        if num_variants <= 1:
            return 0
        recent = self._last_indices.get(ch, [])
        candidates = [i for i in range(num_variants) if i not in recent]
        if not candidates:
            candidates = [i for i in range(num_variants) if i != recent[-1]] or [0]
        chosen = int(candidates[int(rng.integers(0, len(candidates)))])
        recent.append(chosen)
        max_mem = max(1, min(4, num_variants - 1))
        self._last_indices[ch] = recent[-max_mem:]
        return chosen


def apply_human_edge_roughness_and_pooling(
    alpha: np.ndarray,
    priors: HumanStrokePriors,
    rng: np.random.Generator,
    pressure_variance: float = 0.45,
) -> tuple[np.ndarray, np.ndarray]:
    """Simulate real pen-on-paper edge grain and ink pooling at dense stroke intersections.

    Returns (refined_alpha, pooling_map) both float32 [H, W] in [0, 1].
    """
    h, w = alpha.shape[:2]
    if h < 4 or w < 4:
        return alpha, np.zeros_like(alpha)

    # Organic paper-fiber boundary roughness scaled by empirical dataset prior
    amp = priors.edge_roughness_amp * (0.4 + 0.6 * pressure_variance)
    if amp > 0.02:
        gh, gw = max(2, h // 3), max(2, w // 3)
        noise = rng.normal(1.0, amp * 0.28, size=(gh, gw)).astype(np.float32)
        noise_up = cv2.resize(noise, (w, h), interpolation=cv2.INTER_LINEAR)
        # Apply fiber roughness mainly along antialiased stroke edges (0.15 < alpha < 0.88)
        edge_weight = np.clip(1.0 - np.abs(alpha - 0.5) * 2.1, 0.0, 1.0)
        alpha = np.clip(alpha * (1.0 + (noise_up - 1.0) * edge_weight), 0.0, 1.0).astype(np.float32)

    # Ink pooling map: high-density core interiors + stroke junctions get slightly richer pigment
    core = cv2.GaussianBlur(alpha, (3, 3), 0.7)
    pooling = np.clip((core - 0.74) / 0.24, 0.0, 1.0).astype(np.float32)
    return alpha, pooling


def _signed_area_y_up(pts: list[tuple[int, int]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += (x0 * y1) - (x1 * y0)
    return 0.5 * area


def _raster_glyph_to_ttf_contours(
    tmpl: GlyphTemplate,
    x_height_units: float = 500.0,
) -> tuple[list[list[tuple[int, int]]], int]:
    """Trace a raster GlyphTemplate alpha mask into TrueType Y-up quadratic contours + advance width."""
    alpha = tmpl.alpha
    gh, gw = alpha.shape[:2]
    if gh < 2 or gw < 2:
        return [], int(round(x_height_units * 0.5))

    # Upscale small glyphs so contour approximation produces smooth curves
    scale_up = max(1, int(math.ceil(120.0 / max(8, gh))))
    if scale_up > 1:
        up = cv2.resize(alpha, (gw * scale_up, gh * scale_up), interpolation=cv2.INTER_CUBIC)
    else:
        up = alpha

    uh, uw = up.shape[:2]
    pad = 6
    padded = np.pad((up > 0.40).astype(np.uint8) * 255, pad, mode="constant", constant_values=0)
    contours, hierarchy = cv2.findContours(padded, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_TC89_KCOS)
    if hierarchy is None or not contours:
        return [], int(round(max(0.25, tmpl.width_ratio) * x_height_units + x_height_units * 0.16))

    # Map glyph pixel coordinates to Y-up font units anchored at baseline y=0
    unit_scale = (tmpl.height_ratio * x_height_units) / max(1.0, float(uh))
    baseline_y_in_padded = pad + uh - (tmpl.baseline_offset * x_height_units / max(0.001, unit_scale))
    lsb_units = 36

    hier = hierarchy[0]
    loops: list[list[tuple[int, int]]] = []
    for idx, cnt in enumerate(contours):
        if cv2.contourArea(cnt) < 8.0:
            continue
        eps = max(0.65, min(uh, uw) * 0.007)
        approx = cv2.approxPolyDP(cnt, eps, closed=True)
        if len(approx) < 3:
            continue

        pts: list[tuple[int, int]] = []
        for pt in approx[:, 0, :]:
            fx = int(round((float(pt[0]) - pad) * unit_scale)) + lsb_units
            fy = int(round((baseline_y_in_padded - float(pt[1])) * unit_scale))
            if not pts or (fx, fy) != pts[-1]:
                pts.append((fx, fy))
        if len(pts) < 3:
            continue

        is_hole = int(hier[idx][3]) >= 0
        area = _signed_area_y_up(pts)
        # TrueType winding: outer contours clockwise (area < 0), holes counter-clockwise (area > 0)
        if not is_hole and area > 0:
            pts.reverse()
        elif is_hole and area < 0:
            pts.reverse()
        loops.append(pts)

    adv_width = int(round(max(0.25, tmpl.width_ratio) * x_height_units + lsb_units * 2.2))
    return loops, max(180, adv_width)


def _draw_loops_to_ttglyph(loops: list[list[tuple[int, int]]]) -> Any:
    """Convert polygon loops to smooth quadratic TrueType curves via off-curve spline knots."""
    pen = TTGlyphPen(None)
    for pts in loops:
        n = len(pts)
        if n < 3:
            continue
        pen.qCurveTo(*pts, None)
        pen.closePath()
    return pen.glyph()


def build_custom_ttf(
    style_data: ExtractedStyleData,
    fallback_font_path: Optional[str] = None,
) -> bytes:
    """Build an installable TrueType (.ttf) font from the user's extracted glyphs (with fallback coverage)."""
    upm = 1000
    x_height_units = 500.0
    safe_chars = list(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789()[]{}<>=+-*/%^~!&|;:_#@$\\\"'`.,?"
    )

    glyph_order = [".notdef", "space"]
    cmap: dict[int, str] = {32: "space"}
    glyphs: dict[str, Any] = {}
    metrics: dict[str, tuple[int, int]] = {}

    # Empty .notdef box and space
    notdef_pen = TTGlyphPen(None)
    notdef_pen.moveTo((60, 0))
    notdef_pen.lineTo((60, 680))
    notdef_pen.lineTo((440, 680))
    notdef_pen.lineTo((440, 0))
    notdef_pen.closePath()
    notdef_pen.moveTo((110, 50))
    notdef_pen.lineTo((390, 50))
    notdef_pen.lineTo((390, 630))
    notdef_pen.lineTo((110, 630))
    notdef_pen.closePath()
    glyphs[".notdef"] = notdef_pen.glyph()
    metrics[".notdef"] = (500, 60)

    space_pen = TTGlyphPen(None)
    glyphs["space"] = space_pen.glyph()
    metrics["space"] = (int(round(style_data.profile.word_spacing_ratio * x_height_units)), 0)

    # Prepare optional fallback PIL font for uncaptured ASCII characters
    pil_fb = None
    if fallback_font_path:
        try:
            pil_fb = ImageFont.truetype(fallback_font_path, size=140)
        except Exception:
            pil_fb = None

    fb_xh = 64.0
    fb_base = 180.0
    if pil_fb is not None:
        c_tmp = Image.new("L", (240, 240), 0)
        ImageDraw.Draw(c_tmp).text((40, int(fb_base)), "x", fill=255, font=pil_fb, anchor="ls")
        ys = np.where(np.array(c_tmp) > 25)[0]
        if len(ys):
            fb_xh = max(20.0, float(ys.max() - ys.min() + 1))

    # Populate extracted user glyphs + any Hebrew glyphs in bank + safe ASCII fallback
    target_chars = list(dict.fromkeys(list(style_data.glyph_bank.keys()) + safe_chars))

    for ch in target_chars:
        if ch == " " or ord(ch) < 32:
            continue
        gname = f"uni{ord(ch):04X}"
        if gname in glyphs:
            continue

        tmpl: Optional[GlyphTemplate] = None
        if ch in style_data.glyph_bank and style_data.glyph_bank[ch]:
            tmpl = style_data.glyph_bank[ch][0]
        elif pil_fb is not None and ord(ch) < 128:
            c_im = Image.new("L", (280, 280), 0)
            try:
                ImageDraw.Draw(c_im).text((50, int(fb_base)), ch, fill=255, font=pil_fb, anchor="ls")
                arr = np.array(c_im, dtype=np.float32) / 255.0
                ys, xs = np.where(arr > 0.06)
                if len(ys):
                    y0, y1 = int(ys.min()), int(ys.max()) + 1
                    x0, x1 = int(xs.min()), int(xs.max()) + 1
                    a_crop = arr[y0:y1, x0:x1]
                    tmpl = GlyphTemplate(
                        char=ch,
                        alpha=a_crop,
                        intensity=a_crop,
                        baseline_offset=(y1 - fb_base) / fb_xh,
                        height_ratio=(y1 - y0) / fb_xh,
                        width_ratio=(x1 - x0) / fb_xh,
                        source="synthesized",
                    )
            except Exception:
                tmpl = None

        if tmpl is None:
            continue

        loops, adv = _raster_glyph_to_ttf_contours(tmpl, x_height_units=x_height_units)
        if not loops:
            continue
        tt_glyph = _draw_loops_to_ttglyph(loops)
        glyph_order.append(gname)
        cmap[ord(ch)] = gname
        glyphs[gname] = tt_glyph
        lsb = min(pt[0] for loop in loops for pt in loop)
        metrics[gname] = (adv, int(lsb))

    fb = FontBuilder(upm, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=820, descent=-260)

    clean_name = "".join(c for c in style_data.profile.name if c.isalnum() or c in " -_")[:32].strip() or "CustomHand"
    family = f"HandwriteA4 {clean_name}"
    fb.setupNameTable({"familyName": family, "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=820, sTypoDescender=-260, sxHeight=int(x_height_units), sCapHeight=720)
    fb.setupPost()

    buf = io.BytesIO()
    fb.font.save(buf)
    return buf.getvalue()
