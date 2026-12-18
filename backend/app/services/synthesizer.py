"""Abstract HandwritingEngine interface, Hybrid Glyph/Stroke Renderer, and Few-Shot Torch / External adapters."""

from __future__ import annotations

import logging
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import cv2
import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.config import FONTS_DIR, Settings, detect_compute_device, get_settings
from app.models.schemas import HandwritingStyleProfile, HumanizeSettings
from app.services.dataset_loader import (
    HumanStrokePriors,
    contains_hebrew,
    get_dataset_manager,
    to_visual_bidi_line,
)
from app.services.equation_renderer import estimate_equation_width, render_equation_box
from app.services.human_font_engine import (
    VariantHistoryTracker,
    apply_human_edge_roughness_and_pooling,
)
from app.services.humanizer import (
    LineDynamicsPlanner,
    apply_thickness_adjustment,
    blit_alpha_layer,
    draw_handwritten_stroke_mask,
    humanize_glyph_with_anchor,
)
from app.services.input_parser import extract_inline_math_spans
from app.services.style_extractor import ExtractedStyleData, GlyphTemplate

logger = logging.getLogger(__name__)

_INLINE_TOKEN_RE = re.compile(
    r"(\*\*[^*\n]+\*\*|__[^_\n]+__|==[^=\n]+==|`[^`\n]+`|(?<!\s)\*(?!\s)[^*\n]+?(?<!\s)\*(?!\s)|(?<!\w)_(?!\s)[^_\n]+?(?<!\s)_(?!\w))"
)

_CURSIVE_EXIT = set("acdehiklmnruw")
_CURSIVE_ENTRY = set("acdeghimnopqrsuvwxy")


@dataclass
class InlineSpan:
    """Styled inline run inside a document block."""

    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    highlight: bool = False
    code: bool = False
    is_math: bool = False


def _parse_text_markdown_runs(text: str) -> list[InlineSpan]:
    """Parse lightweight Markdown formatting (**bold**, _italic_, __underline__, ==highlight==, `code`)."""
    if not text:
        return []
    spans: list[InlineSpan] = []
    pos = 0
    for match in _INLINE_TOKEN_RE.finditer(text):
        if match.start() > pos:
            spans.append(InlineSpan(text=text[pos : match.start()].replace("\\$", "$")))
        tok = match.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            spans.append(InlineSpan(text=tok[2:-2].replace("\\$", "$"), bold=True))
        elif tok.startswith("__") and tok.endswith("__"):
            spans.append(InlineSpan(text=tok[2:-2].replace("\\$", "$"), underline=True))
        elif tok.startswith("==") and tok.endswith("=="):
            spans.append(InlineSpan(text=tok[2:-2].replace("\\$", "$"), highlight=True))
        elif tok.startswith("`") and tok.endswith("`"):
            spans.append(InlineSpan(text=tok[1:-1], code=True))
        elif (tok.startswith("*") and tok.endswith("*")) or (tok.startswith("_") and tok.endswith("_")):
            spans.append(InlineSpan(text=tok[1:-1].replace("\\$", "$"), italic=True))
        else:
            spans.append(InlineSpan(text=tok))
        pos = match.end()
    if pos < len(text):
        spans.append(InlineSpan(text=text[pos:].replace("\\$", "$")))
    return spans


def parse_inline_spans(text: str) -> list[InlineSpan]:
    """Parse inline $math$ segments first, then Markdown emphasis/highlight/code spans."""
    if not text:
        return []
    math_segs = extract_inline_math_spans(text)
    if not math_segs:
        return _parse_text_markdown_runs(text)

    spans: list[InlineSpan] = []
    for seg in math_segs:
        if seg["type"] == "equation_inline":
            spans.append(InlineSpan(text=seg["latex"], is_math=True))
        else:
            spans.extend(_parse_text_markdown_runs(seg["text"]))
    return spans


@dataclass
class RenderedLine:
    """Rasterized alpha, highlight, and ink-pooling layers for a single handwritten line."""

    alpha: np.ndarray            # float32 [H, W] in [0, 1]
    highlight_mask: np.ndarray   # float32 [H, W] in [0, 1]
    baseline_y: int
    width_px: int
    pooling_mask: Optional[np.ndarray] = None  # float32 [H, W] in [0, 1]


@dataclass
class WrappedLinePlan:
    """One wrapped line together with organic margin placement and end-of-line squeeze dynamics."""

    spans: list[InlineSpan]
    left_offset_px: float = 0.0
    gutter_offset_px: float = 0.0
    right_margin_delta_px: float = 0.0
    tail_squeeze_chars: int = 0
    squeeze_scale_x: float = 1.0
    squeeze_char_sp_mult: float = 1.0
    squeeze_slope_deg: float = 0.0


@dataclass
class PreparedStyle:
    """Engine-specific prepared state for fast repeated glyph/line synthesis."""

    style_data: ExtractedStyleData
    font_path: Optional[Path]
    font_natural_slant: float
    font_natural_aspect: float
    font_natural_stroke_ratio: float
    hebrew_bank: dict[str, list[GlyphTemplate]] = field(default_factory=dict)
    emnist_bank: dict[str, list[GlyphTemplate]] = field(default_factory=dict)
    priors: HumanStrokePriors = field(default_factory=HumanStrokePriors)
    variant_tracker: VariantHistoryTracker = field(default_factory=VariantHistoryTracker)


def _reorder_spans_for_bidi(spans: list[InlineSpan]) -> list[InlineSpan]:
    """Convert logical InlineSpans containing Hebrew/RTL text into visual LTR sequence."""
    flat = "".join(s.text for s in spans if not s.is_math)
    if not contains_hebrew(flat):
        return spans

    # Fast path: single style across the entire line
    if len(spans) <= 1:
        if spans and spans[0].is_math:
            return spans
        return [
            InlineSpan(
                text=to_visual_bidi_line(flat),
                bold=spans[0].bold if spans else False,
                italic=spans[0].italic if spans else False,
                underline=spans[0].underline if spans else False,
                highlight=spans[0].highlight if spans else False,
                code=spans[0].code if spans else False,
                is_math=False,
            )
        ]

    # Reorder span chunks for RTL while applying bidi display inside non-math spans
    out: list[InlineSpan] = []
    for sp in reversed(spans):
        vis_txt = sp.text if sp.is_math else (to_visual_bidi_line(sp.text) if contains_hebrew(sp.text) else sp.text)
        out.append(
            InlineSpan(
                text=vis_txt,
                bold=sp.bold,
                italic=sp.italic,
                underline=sp.underline,
                highlight=sp.highlight,
                code=sp.code,
                is_math=sp.is_math,
            )
        )
    return out


def _discover_font_for_hint(hint: str) -> tuple[Optional[Path], float]:
    """Locate best available TTF handwriting font matching the style hint and its natural slant."""
    hint_map: dict[str, list[tuple[str, float]]] = {
        "natural_cursive": [
            ("Caveat-Regular.ttf", 6.5),
            ("Kalam-Regular.ttf", 5.0),
            ("PatrickHand-Regular.ttf", 2.0),
        ],
        "student_ballpoint": [
            ("Kalam-Regular.ttf", 5.0),
            ("IndieFlower-Regular.ttf", 3.5),
            ("Caveat-Regular.ttf", 6.5),
        ],
        "neat_print": [
            ("PatrickHand-Regular.ttf", 2.0),
            ("IndieFlower-Regular.ttf", 3.0),
            ("Kalam-Regular.ttf", 4.5),
        ],
        "architect_caps": [
            ("ArchitectsDaughter-Regular.ttf", 1.5),
            ("PatrickHand-Regular.ttf", 2.0),
            ("IndieFlower-Regular.ttf", 2.5),
        ],
    }

    for fname, slant in hint_map.get(hint, hint_map["natural_cursive"]):
        candidate = FONTS_DIR / fname
        if candidate.exists() and candidate.stat().st_size > 8000:
            try:
                ImageFont.truetype(str(candidate), size=48)
                return candidate, slant
            except Exception:
                continue

    # Any valid font in FONTS_DIR
    for p in sorted(FONTS_DIR.glob("*.ttf")):
        if p.stat().st_size > 8000:
            try:
                ImageFont.truetype(str(p), size=48)
                return p, 3.5
            except Exception:
                continue

    # Cross-platform system handwriting/fallback fonts
    system_fallbacks = [
        ("/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", 4.0),
        ("/System/Library/Fonts/Noteworthy.ttc", 3.0),
        ("/System/Library/Fonts/ChalkboardSE.ttc", 1.5),
        ("/System/Library/Fonts/Helvetica.ttc", 0.0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0.0),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", 0.0),
    ]
    for path_str, slant in system_fallbacks:
        p = Path(path_str)
        if p.exists():
            try:
                ImageFont.truetype(str(p), size=48)
                return p, slant
            except Exception:
                continue

    return None, 0.0


def _render_vector_symbol(ch: str, size_px: int = 80) -> Optional[GlyphTemplate]:
    """Procedural vector-stroke fallback for bullets, arrows, or missing Unicode glyphs."""
    canvas = np.zeros((size_px, size_px), dtype=np.float32)
    c = size_px // 2
    t = max(2, int(round(size_px * 0.09)))

    if ch in {"•", "●"}:
        cv2.circle(canvas, (c, int(size_px * 0.56)), max(3, int(size_px * 0.14)), 1.0, -1, cv2.LINE_AA)
        base_off = -0.32
    elif ch in {"◦", "○"}:
        cv2.circle(canvas, (c, int(size_px * 0.56)), max(3, int(size_px * 0.14)), 1.0, t, cv2.LINE_AA)
        base_off = -0.32
    elif ch in {"▪", "■"}:
        r = max(3, int(size_px * 0.12))
        cv2.rectangle(canvas, (c - r, int(size_px * 0.56) - r), (c + r, int(size_px * 0.56) + r), 1.0, -1)
        base_off = -0.32
    elif ch in {"→", "->"}:
        y = int(size_px * 0.55)
        cv2.line(canvas, (int(size_px * 0.16), y), (int(size_px * 0.82), y), 1.0, t, cv2.LINE_AA)
        cv2.line(canvas, (int(size_px * 0.62), y - int(size_px * 0.16)), (int(size_px * 0.84), y), 1.0, t, cv2.LINE_AA)
        cv2.line(canvas, (int(size_px * 0.62), y + int(size_px * 0.16)), (int(size_px * 0.84), y), 1.0, t, cv2.LINE_AA)
        base_off = -0.25
    elif ch in {"✓", "✔"}:
        pts = np.array(
            [
                [int(size_px * 0.18), int(size_px * 0.56)],
                [int(size_px * 0.40), int(size_px * 0.78)],
                [int(size_px * 0.84), int(size_px * 0.24)],
            ],
            dtype=np.int32,
        ).reshape(-1, 1, 2)
        cv2.polylines(canvas, [pts], False, 1.0, t, cv2.LINE_AA)
        base_off = 0.0
    elif ch in {"—", "–"}:
        y = int(size_px * 0.56)
        x0 = int(size_px * (0.10 if ch == "—" else 0.18))
        x1 = int(size_px * (0.90 if ch == "—" else 0.82))
        cv2.line(canvas, (x0, y), (x1, y), 1.0, t, cv2.LINE_AA)
        base_off = -0.35
    else:
        return None

    ys, xs = np.where(canvas > 0.03)
    if len(ys) == 0:
        return None
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    alpha = canvas[y0:y1, x0:x1]
    xh_ref = size_px * 0.46
    return GlyphTemplate(
        char=ch,
        alpha=alpha,
        intensity=alpha.copy(),
        baseline_offset=base_off,
        height_ratio=(y1 - y0) / xh_ref,
        width_ratio=(x1 - x0) / xh_ref,
        source="synthesized",
    )


@lru_cache(maxsize=64)
def _measure_font_reference(font_path_str: str) -> tuple[float, float, float, float]:
    """Measure canonical (x_height_px, baseline_y, natural_aspect, natural_stroke_ratio) at 140pt."""
    font = ImageFont.truetype(font_path_str, size=140)
    canvas = Image.new("L", (260, 260), 0)
    draw = ImageDraw.Draw(canvas)
    baseline_y = 180
    draw.text((40, baseline_y), "x", fill=255, font=font, anchor="ls")
    arr = np.array(canvas, dtype=np.uint8)
    ys, xs = np.where(arr > 25)
    if len(ys) == 0:
        return 62.0, float(baseline_y), 0.72, 0.11
    xh = float(ys.max() - ys.min() + 1)
    xw = float(xs.max() - xs.min() + 1)
    bin_m = (arr > 60).astype(np.uint8)
    dist = cv2.distanceTransform(bin_m, cv2.DIST_L2, 5)
    nz = dist[bin_m > 0]
    stroke_w = float(np.percentile(nz, 85) * 2.0) if len(nz) else 7.0
    return max(20.0, xh), float(baseline_y), xw / max(20.0, xh), stroke_w / max(20.0, xh)


@lru_cache(maxsize=2048)
def _rasterize_ttf_glyph(font_path_str: str, ch: str) -> Optional[GlyphTemplate]:
    """Rasterize a single TTF character at high resolution with exact baseline anchor."""
    # Check if font actually has glyph (skip replacement tofu when possible via vector fallback)
    if ch in {"•", "◦", "▪", "→", "✓", "✔"}:
        vec = _render_vector_symbol(ch)
        if vec is not None:
            return vec

    try:
        font = ImageFont.truetype(font_path_str, size=140)
    except Exception:
        return _render_vector_symbol(ch)

    xh, baseline_y, _, _ = _measure_font_reference(font_path_str)
    canvas = Image.new("L", (300, 300), 0)
    draw = ImageDraw.Draw(canvas)
    try:
        draw.text((60, int(baseline_y)), ch, fill=255, font=font, anchor="ls")
    except Exception:
        draw.text((60, 40), ch, fill=255, font=font)

    arr = np.array(canvas, dtype=np.float32) / 255.0
    ys, xs = np.where(arr > 0.04)
    if len(ys) == 0:
        return _render_vector_symbol(ch)

    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    alpha = arr[y0:y1, x0:x1].astype(np.float32)
    gh, gw = alpha.shape
    return GlyphTemplate(
        char=ch,
        alpha=alpha,
        intensity=np.clip(alpha * 0.92, 0.0, 1.0).astype(np.float32),
        baseline_offset=(y1 - baseline_y) / xh,
        height_ratio=gh / xh,
        width_ratio=gw / xh,
        source="synthesized",
    )


class HandwritingEngine(ABC):
    """Abstract interface for handwriting synthesis engines (local hybrid, few-shot ML, or external API)."""

    engine_name: str = "abstract"

    @abstractmethod
    def prepare_style(self, style_data: ExtractedStyleData, settings: HumanizeSettings) -> PreparedStyle:
        """Prepare style resources for rendering."""

    @abstractmethod
    def render_line(
        self,
        spans: list[InlineSpan],
        prepared: PreparedStyle,
        settings: HumanizeSettings,
        planner: LineDynamicsPlanner,
        target_x_height_px: float,
        max_line_width_px: float,
        line_seed: int,
        tail_squeeze_chars: int = 0,
        squeeze_scale_x: float = 1.0,
        squeeze_char_sp_mult: float = 1.0,
        squeeze_slope_deg: float = 0.0,
    ) -> RenderedLine:
        """Synthesize a complete line of styled handwritten text."""


class HybridGlyphEngine(HandwritingEngine):
    """Fast local hybrid synthesizer combining user-extracted glyphs with style-matched morph synthesis."""

    engine_name = "hybrid"

    def prepare_style(self, style_data: ExtractedStyleData, settings: HumanizeSettings) -> PreparedStyle:
        hint = style_data.fallback_font_hint or "natural_cursive"
        font_path, nat_slant = _discover_font_for_hint(hint)
        if font_path is not None:
            _xh, _by, nat_aspect, nat_stroke_ratio = _measure_font_reference(str(font_path))
        else:
            nat_aspect, nat_stroke_ratio = 0.72, 0.11

        dm = get_dataset_manager()
        hebrew_bank, priors = dm.get_hebrew_glyphs_and_priors(variants_per_char=12)
        emnist_bank = dm.get_emnist_glyphs(variants_per_char=8) if settings.use_dataset_variants else {}

        return PreparedStyle(
            style_data=style_data,
            font_path=font_path,
            font_natural_slant=nat_slant,
            font_natural_aspect=nat_aspect,
            font_natural_stroke_ratio=nat_stroke_ratio,
            hebrew_bank=hebrew_bank,
            emnist_bank=emnist_bank,
            priors=priors,
            variant_tracker=VariantHistoryTracker(),
        )

    def _get_base_glyph(
        self,
        ch: str,
        prepared: PreparedStyle,
        variant_seed: int,
        target_xh: float,
        thickness_mult: float,
        use_emnist_supplement: bool = False,
    ) -> Optional[tuple[GlyphTemplate, bool]]:
        """Return (GlyphTemplate, is_user_or_dataset_raw).

        Priority:
        1. User-extracted reference glyph bank (Calibration / Freeform aligned)
        2. For Hebrew: multi-variant real human glyph bank from sivan22/hebrew-handwritten-dataset
        3. For Latin/Digits: style-matched OFL handwriting TTF or EMNIST ByClass real crops warped to user DNA
        """
        rng = np.random.default_rng(variant_seed)

        # Tier 1: User's own extracted glyphs
        bank = prepared.style_data.glyph_bank
        if ch in bank and bank[ch]:
            variants = bank[ch]
            v_idx = prepared.variant_tracker.pick_variant(ch, len(variants), rng)
            return variants[v_idx], True

        # Tier 2: Real Hebrew handwritten dataset (28 classes, 12 real variants each)
        if ch in prepared.hebrew_bank and prepared.hebrew_bank[ch]:
            variants = prepared.hebrew_bank[ch]
            v_idx = prepared.variant_tracker.pick_variant(ch, len(variants), rng)
            raw_tmpl = variants[v_idx]
            prof = prepared.style_data.profile
            # Warp real Hebrew human glyph softly to match user's nib thickness & aspect
            gh = max(4, int(round(raw_tmpl.height_ratio * target_xh)))
            gw = max(3, int(round(raw_tmpl.width_ratio * target_xh)))
            interp = cv2.INTER_AREA if gh < raw_tmpl.alpha.shape[0] else cv2.INTER_CUBIC
            a_rs = np.clip(cv2.resize(raw_tmpl.alpha, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
            i_rs = np.clip(cv2.resize(raw_tmpl.intensity, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)

            # Match user stroke thickness prior
            stroke_corr = float(np.clip(thickness_mult * (prof.stroke_width_ratio / 0.11), 0.72, 1.45))
            if abs(stroke_corr - 1.0) > 0.08:
                a_rs = apply_thickness_adjustment(a_rs, stroke_corr)
                nh, nw = a_rs.shape
                i_rs = cv2.resize(i_rs, (nw, nh), interpolation=cv2.INTER_LINEAR)

            adapted_heb = GlyphTemplate(
                char=ch,
                alpha=a_rs,
                intensity=i_rs,
                baseline_offset=raw_tmpl.baseline_offset,
                height_ratio=a_rs.shape[0] / max(6.0, target_xh),
                width_ratio=a_rs.shape[1] / max(6.0, target_xh),
                source="dataset",
            )
            return adapted_heb, False

        # Tier 3A: Optional EMNIST ByClass real handwritten crop warped to reference style
        if use_emnist_supplement and ch in prepared.emnist_bank and prepared.emnist_bank[ch]:
            variants = prepared.emnist_bank[ch]
            v_idx = prepared.variant_tracker.pick_variant(ch, len(variants), rng)
            raw_tmpl = variants[v_idx]
            prof = prepared.style_data.profile
            gh = max(4, int(round(raw_tmpl.height_ratio * target_xh)))
            gw = max(3, int(round(raw_tmpl.width_ratio * target_xh)))
            interp = cv2.INTER_AREA if gh < raw_tmpl.alpha.shape[0] else cv2.INTER_CUBIC
            a_rs = np.clip(cv2.resize(raw_tmpl.alpha, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
            i_rs = np.clip(cv2.resize(raw_tmpl.intensity, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
            stroke_corr = float(np.clip(thickness_mult * (prof.stroke_width_ratio / 0.12), 0.70, 1.45))
            if abs(stroke_corr - 1.0) > 0.08:
                a_rs = apply_thickness_adjustment(a_rs, stroke_corr)
                nh, nw = a_rs.shape
                i_rs = cv2.resize(i_rs, (nw, nh), interpolation=cv2.INTER_LINEAR)
            return (
                GlyphTemplate(
                    char=ch,
                    alpha=a_rs,
                    intensity=i_rs,
                    baseline_offset=raw_tmpl.baseline_offset,
                    height_ratio=a_rs.shape[0] / max(6.0, target_xh),
                    width_ratio=a_rs.shape[1] / max(6.0, target_xh),
                    source="dataset",
                ),
                False,
            )

        # Tier 3B: Style-matched TTF or vector glyph warped to user DNA
        if prepared.font_path is not None:
            tmpl = _rasterize_ttf_glyph(str(prepared.font_path), ch)
        else:
            tmpl = _render_vector_symbol(ch)

        if tmpl is None:
            # Final fallback to EMNIST if font lacks character
            if ch in prepared.emnist_bank and prepared.emnist_bank[ch]:
                return prepared.emnist_bank[ch][variant_seed % len(prepared.emnist_bank[ch])], True
            return None

        # Match aspect ratio & stroke thickness to user's HandwritingStyleProfile
        prof = prepared.style_data.profile
        aspect_corr = float(
            np.clip(prof.letter_aspect_ratio / max(0.35, prepared.font_natural_aspect), 0.78, 1.24)
        )
        stroke_corr = float(
            np.clip(
                (prof.stroke_width_ratio / max(0.05, prepared.font_natural_stroke_ratio)) * thickness_mult,
                0.65,
                1.55,
            )
        )
        gh = max(2, int(round(tmpl.height_ratio * target_xh)))
        gw = max(2, int(round(tmpl.width_ratio * target_xh * aspect_corr)))
        interp = cv2.INTER_AREA if gh < tmpl.alpha.shape[0] else cv2.INTER_CUBIC
        a_rs = np.clip(cv2.resize(tmpl.alpha, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
        i_rs = np.clip(cv2.resize(tmpl.intensity, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
        if abs(stroke_corr - 1.0) > 0.08:
            a_rs = apply_thickness_adjustment(a_rs, stroke_corr)
            nh, nw = a_rs.shape
            i_rs = cv2.resize(i_rs, (nw, nh), interpolation=cv2.INTER_LINEAR)

        adapted = GlyphTemplate(
            char=ch,
            alpha=a_rs,
            intensity=i_rs,
            baseline_offset=tmpl.baseline_offset,
            height_ratio=a_rs.shape[0] / max(6.0, target_xh),
            width_ratio=a_rs.shape[1] / max(6.0, target_xh),
            source="synthesized",
        )
        return adapted, False

    def _refine_bitmap_hook(self, alpha: np.ndarray, prepared: PreparedStyle) -> np.ndarray:
        """Optional post-processing hook overridden by FewShotTorchEngine."""
        return alpha

    def render_line(
        self,
        spans: list[InlineSpan],
        prepared: PreparedStyle,
        settings: HumanizeSettings,
        planner: LineDynamicsPlanner,
        target_x_height_px: float,
        max_line_width_px: float,
        line_seed: int,
        tail_squeeze_chars: int = 0,
        squeeze_scale_x: float = 1.0,
        squeeze_char_sp_mult: float = 1.0,
        squeeze_slope_deg: float = 0.0,
    ) -> RenderedLine:
        raw_flat = "".join(s.text for s in spans)
        if not raw_flat.strip():
            h_empty = max(24, int(round(target_x_height_px * 2.2)))
            return RenderedLine(
                alpha=np.zeros((h_empty, 8), dtype=np.float32),
                highlight_mask=np.zeros((h_empty, 8), dtype=np.float32),
                baseline_y=int(round(target_x_height_px * 1.45)),
                width_px=8,
                pooling_mask=np.zeros((h_empty, 8), dtype=np.float32),
            )

        is_rtl_line = settings.hebrew_rtl_auto and contains_hebrew("".join(s.text for s in spans if not s.is_math))
        if is_rtl_line:
            spans = _reorder_spans_for_bidi(spans)

        flat_text = "".join(s.text for s in spans)
        char_plans = planner.plan_characters(flat_text, target_x_height_px, line_seed)
        prof = prepared.style_data.profile
        drift_curve = planner.build_line_drift_curve(max_line_width_px)

        # Pre-render inline equations so canvas height/width expand cleanly for fractions/roots
        math_boxes: dict[int, Any] = {}
        extra_top = 0
        extra_bot = 0
        extra_math_w = 0
        for s_idx, sp in enumerate(spans):
            if sp.is_math:
                mb = render_equation_box(
                    sp.text,
                    engine=self,
                    prepared=prepared,
                    settings=settings,
                    target_x_height_px=target_x_height_px,
                    seed=line_seed + s_idx * 67 + 19,
                    display_mode=False,
                    max_width_px=max(180.0, max_line_width_px * 0.94),
                )
                math_boxes[s_idx] = mb
                extra_math_w += mb.width_px + 24

        # Target slant (either override or profile slant)
        target_slant = settings.slant_override if settings.slant_override is not None else prof.slant_angle_deg
        char_sp_base = prof.char_spacing_ratio * target_x_height_px
        word_sp_base = prof.word_spacing_ratio * target_x_height_px

        # Allocate generous line strip canvas (expanding vertically if tall inline math or tail slope is present)
        top_pad = int(round(target_x_height_px * 1.75))
        bot_pad = int(round(target_x_height_px * 1.48))
        base_nom = top_pad + 16
        base_h = top_pad + bot_pad + 36
        for mb in math_boxes.values():
            extra_top = max(extra_top, mb.baseline_y + 12 - base_nom)
            extra_bot = max(extra_bot, (mb.height_px - mb.baseline_y) + 12 - (base_h - base_nom))

        canvas_h = base_h + extra_top + extra_bot
        baseline_y_nom = base_nom + extra_top
        canvas_w = int(max(800, max_line_width_px + 520, extra_math_w + 520))

        alpha_canvas = np.zeros((canvas_h, canvas_w), dtype=np.float32)
        hl_canvas = np.zeros((canvas_h, canvas_w), dtype=np.float32)
        pool_canvas = np.zeros((canvas_h, canvas_w), dtype=np.float32)

        cursor_x = 16.0
        char_idx = 0
        total_chars = len(flat_text)
        has_tail_squeeze = tail_squeeze_chars > 0 and squeeze_scale_x < 0.995
        squeeze_start_idx = max(0, total_chars - tail_squeeze_chars)
        squeeze_start_x: Optional[float] = None
        prev_char: Optional[str] = None
        prev_right_x: float = 0.0
        prev_base_y: float = float(baseline_y_nom)
        rng = np.random.default_rng(line_seed + 99)

        for s_idx, span in enumerate(spans):
            span_start_x = cursor_x
            if span.is_math:
                mb = math_boxes[s_idx]
                char_idx += len(span.text)
                drift_y = LineDynamicsPlanner.eval_drift_y(drift_curve, cursor_x, max_line_width_px)
                mx = int(round(cursor_x + max(2.0, char_sp_base * 0.45)))
                my = int(round(baseline_y_nom + drift_y - mb.baseline_y))
                blit_alpha_layer(alpha_canvas, mb.alpha, mx, my)
                blit_alpha_layer(pool_canvas, mb.pooling_mask, mx, my)
                cursor_x = float(mx + mb.width_px) + max(2.5, char_sp_base * 0.65)
                prev_char = None
                prev_right_x = float(mx + mb.width_px)
                prev_base_y = baseline_y_nom + drift_y
                continue

            span_chars = list(span.text)
            for ch in span_chars:
                cur_char_pos = char_idx
                plan = char_plans[char_idx]
                char_idx += 1

                if ch == " ":
                    step = word_sp_base + plan.dx_kerning_px
                    cursor_x += max(target_x_height_px * 0.25, step)
                    prev_char = None
                    continue

                if ch == "\t":
                    cursor_x += word_sp_base * 2.2
                    prev_char = None
                    continue

                in_tail_squeeze = has_tail_squeeze and (
                    cur_char_pos < tail_squeeze_chars if is_rtl_line else cur_char_pos >= squeeze_start_idx
                )
                if in_tail_squeeze and squeeze_start_x is None:
                    squeeze_start_x = cursor_x

                thick_mult = settings.stroke_thickness * (1.26 if span.bold else 1.0)
                fetched = self._get_base_glyph(
                    ch,
                    prepared,
                    plan.variant_seed,
                    target_x_height_px,
                    thick_mult,
                )
                if fetched is None:
                    cursor_x += target_x_height_px * 0.45
                    prev_char = None
                    continue

                tmpl, is_user_extracted = fetched

                # Scale user-extracted glyphs to target_x_height_px; dataset/fallback glyphs already scaled
                if is_user_extracted:
                    gh = max(2, int(round(tmpl.height_ratio * target_x_height_px)))
                    gw = max(2, int(round(tmpl.width_ratio * target_x_height_px)))
                    interp = cv2.INTER_AREA if gh < tmpl.alpha.shape[0] else cv2.INTER_CUBIC
                    raw_a = np.clip(cv2.resize(tmpl.alpha, (gw, gh), interpolation=interp), 0.0, 1.0).astype(
                        np.float32
                    )
                    raw_i = np.clip(cv2.resize(tmpl.intensity, (gw, gh), interpolation=interp), 0.0, 1.0).astype(
                        np.float32
                    )
                    if abs(thick_mult - 1.0) > 0.07:
                        raw_a = apply_thickness_adjustment(raw_a, thick_mult)
                        nh, nw = raw_a.shape
                        raw_i = cv2.resize(raw_i, (nw, nh), interpolation=cv2.INTER_LINEAR)
                    # Extracted glyph already embodies user's slant; apply only override delta + jitter
                    base_slant = (
                        (settings.slant_override - prof.slant_angle_deg)
                        if settings.slant_override is not None
                        else 0.0
                    )
                else:
                    raw_a, raw_i = tmpl.alpha, tmpl.intensity
                    if tmpl.source == "dataset":
                        base_slant = target_slant * 0.65
                    else:
                        base_slant = target_slant - prepared.font_natural_slant

                if span.italic:
                    base_slant += 7.5
                if span.code:
                    base_slant *= 0.25

                eff_scale_x = plan.scale_x * (squeeze_scale_x if in_tail_squeeze else 1.0)
                eff_rot_deg = plan.rotation_deg + (squeeze_slope_deg * 0.42 if in_tail_squeeze else 0.0)
                final_slant = float(np.clip(base_slant + plan.slant_delta_deg, -26.0, 26.0))
                h_a, _h_i, bottom_shift = humanize_glyph_with_anchor(
                    alpha=raw_a,
                    intensity=raw_i,
                    slant_deg=final_slant,
                    rotation_deg=eff_rot_deg,
                    scale_x=eff_scale_x,
                    scale_y=plan.scale_y,
                    elastic_amp=plan.elastic_amp,
                    pressure_mult=plan.pressure_mult * (1.12 if span.bold else 1.0),
                    pressure_variance=settings.pressure_variance,
                    seed=plan.variant_seed,
                    ink_texture_patch=prepared.style_data.ink_texture_patch,
                )

                h_a, h_pool = apply_human_edge_roughness_and_pooling(
                    h_a, prepared.priors, rng, settings.pressure_variance
                )
                h_a = self._refine_bitmap_hook(h_a, prepared)

                gh, gw = h_a.shape
                drift_y = LineDynamicsPlanner.eval_drift_y(drift_curve, cursor_x, max_line_width_px)
                dy_squeeze = 0.0
                if in_tail_squeeze and squeeze_start_x is not None and squeeze_slope_deg > 0.01:
                    dy_squeeze = max(0.0, cursor_x - squeeze_start_x) * math.tan(math.radians(squeeze_slope_deg))
                glyph_base_y = baseline_y_nom + drift_y + plan.dy_baseline_px + dy_squeeze
                y_bottom = int(round(glyph_base_y + tmpl.baseline_offset * target_x_height_px + bottom_shift))
                y_top = y_bottom - gh
                x_left = int(round(cursor_x + plan.dx_kerning_px * (0.72 if in_tail_squeeze else 1.0)))

                # Cursive connector hair-stroke when enabled & applicable (Latin lowercase only)
                connect_prob = settings.cursive_connect * (0.4 + 0.6 * prof.cursive_index)
                if (
                    prev_char is not None
                    and prev_char in _CURSIVE_EXIT
                    and ch in _CURSIVE_ENTRY
                    and connect_prob > 0.22
                    and (x_left - prev_right_x) <= target_x_height_px * 0.26
                    and rng.random() < connect_prob
                ):
                    conn_x0 = int(max(0, prev_right_x - 2))
                    conn_x1 = int(min(canvas_w - 1, x_left + 3))
                    if conn_x1 > conn_x0:
                        cy0 = int(np.clip(round(prev_base_y - target_x_height_px * 0.08), 2, canvas_h - 3))
                        cy1 = int(np.clip(round(glyph_base_y - target_x_height_px * 0.12), 2, canvas_h - 3))
                        mid_x = (conn_x0 + conn_x1) // 2
                        mid_y = max(cy0, cy1) + 2
                        pts = np.array([[conn_x0, cy0], [mid_x, mid_y], [conn_x1, cy1]], dtype=np.int32).reshape(
                            -1, 1, 2
                        )
                        cv2.polylines(
                            alpha_canvas,
                            [pts],
                            False,
                            float(0.48 * min(1.0, connect_prob)),
                            max(1, int(round(target_x_height_px * 0.055))),
                            cv2.LINE_AA,
                        )

                # Composite glyph & ink pooling onto line canvas safely (clipped to bounds)
                dst_x0 = max(0, x_left)
                dst_y0 = max(0, y_top)
                dst_x1 = min(canvas_w, x_left + gw)
                dst_y1 = min(canvas_h, y_top + gh)
                if dst_x1 > dst_x0 and dst_y1 > dst_y0:
                    src_x0 = dst_x0 - x_left
                    src_y0 = dst_y0 - y_top
                    src_x1 = src_x0 + (dst_x1 - dst_x0)
                    src_y1 = src_y0 + (dst_y1 - dst_y0)
                    patch = h_a[src_y0:src_y1, src_x0:src_x1]
                    region = alpha_canvas[dst_y0:dst_y1, dst_x0:dst_x1]
                    # Overlap intersection boosting pooling map naturally
                    overlap = region * patch
                    alpha_canvas[dst_y0:dst_y1, dst_x0:dst_x1] = 1.0 - (1.0 - region) * (1.0 - patch)
                    pool_patch = np.clip(h_pool[src_y0:src_y1, src_x0:src_x1] + overlap * 0.75, 0.0, 1.0)
                    pool_canvas[dst_y0:dst_y1, dst_x0:dst_x1] = np.maximum(
                        pool_canvas[dst_y0:dst_y1, dst_x0:dst_x1], pool_patch
                    )

                # Optical kerning tuck after overhanging capitals/tall strokes
                overhang_tuck = 0.0
                if prev_char in {"f", "r", "v", "w", "y", "T", "V", "W", "Y", "P", "F"} and ch.islower():
                    overhang_tuck = target_x_height_px * 0.06
                # Hebrew square letters use comfortable breathing spacing
                is_heb_ch = "\u0590" <= ch <= "\u05FF"
                sp_mult = 1.12 if span.code else (1.15 if is_heb_ch else 0.78)
                if in_tail_squeeze:
                    sp_mult *= squeeze_char_sp_mult
                advance = gw + char_sp_base * sp_mult - overhang_tuck
                if settings.cursive_connect > 0.35 and not is_heb_ch and ch.islower():
                    advance -= target_x_height_px * 0.08 * settings.cursive_connect
                prev_right_x = float(x_left + gw)
                prev_base_y = glyph_base_y
                prev_char = ch
                cursor_x += max(2.5, advance)

            span_end_x = cursor_x
            if span_end_x > span_start_x + 6:
                if span.underline:
                    u_w = int(span_end_x - span_start_x)
                    u_h = max(14, int(target_x_height_px * 0.45))
                    u_y = int(round(baseline_y_nom + target_x_height_px * 0.16))
                    u_mask = draw_handwritten_stroke_mask(
                        u_w,
                        u_h,
                        [(2.0, u_h * 0.45), (u_w - 2.0, u_h * 0.45)],
                        thickness=max(1.8, target_x_height_px * 0.075),
                        seed=line_seed + int(span_start_x),
                        wobble=1.6,
                    )
                    ux0 = max(0, int(round(span_start_x)))
                    ux1 = min(canvas_w, ux0 + u_w)
                    uy0 = max(0, u_y)
                    uy1 = min(canvas_h, uy0 + u_h)
                    if ux1 > ux0 and uy1 > uy0:
                        alpha_canvas[uy0:uy1, ux0:ux1] = np.maximum(
                            alpha_canvas[uy0:uy1, ux0:ux1],
                            u_mask[: uy1 - uy0, : ux1 - ux0] * 0.85,
                        )
                if span.highlight:
                    hx0 = max(0, int(round(span_start_x - 6)))
                    hx1 = min(canvas_w, int(round(span_end_x + 4)))
                    hy0 = max(0, int(round(baseline_y_nom - target_x_height_px * 1.05)))
                    hy1 = min(canvas_h, int(round(baseline_y_nom + target_x_height_px * 0.28)))
                    if hx1 > hx0 and hy1 > hy0:
                        hl_mask = draw_handwritten_stroke_mask(
                            hx1 - hx0,
                            hy1 - hy0,
                            [(4.0, (hy1 - hy0) * 0.52), (hx1 - hx0 - 4.0, (hy1 - hy0) * 0.48)],
                            thickness=max(10.0, (hy1 - hy0) * 0.78),
                            seed=line_seed + 313,
                            wobble=2.2,
                        )
                        hl_canvas[hy0:hy1, hx0:hx1] = np.maximum(hl_canvas[hy0:hy1, hx0:hx1], hl_mask)

        used_w = min(canvas_w, max(16, int(math.ceil(cursor_x + 16))))
        return RenderedLine(
            alpha=alpha_canvas[:, :used_w],
            highlight_mask=hl_canvas[:, :used_w],
            baseline_y=baseline_y_nom,
            width_px=used_w,
            pooling_mask=pool_canvas[:, :used_w],
        )


class FewShotTorchEngine(HybridGlyphEngine):
    """Pluggable PyTorch neural stroke-refinement engine with MPS / CUDA / CPU auto-detection."""

    engine_name = "fewshot_torch"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        dev_info = detect_compute_device(self.settings.compute_device)
        self.device_name = str(dev_info["device"])
        self._torch_ready = False
        self._model: Any = None
        self._torch: Any = None

        if dev_info["torch_available"]:
            try:
                import torch
                import torch.nn as nn

                class StrokeRefinerNet(nn.Module):
                    """Lightweight residual conv refiner smoothing synthetic nib edges and pressure flow."""

                    def __init__(self) -> None:
                        super().__init__()
                        self.conv = nn.Sequential(
                            nn.Conv2d(1, 8, kernel_size=3, padding=1, bias=False),
                            nn.SiLU(),
                            nn.Conv2d(8, 1, kernel_size=3, padding=1, bias=False),
                        )
                        # Initialize near identity + gentle ink smoothing kernel
                        with torch.no_grad():
                            for p in self.conv.parameters():
                                p.mul_(0.05)

                    def forward(self, x: torch.Tensor) -> torch.Tensor:
                        return torch.clamp(x + 0.12 * torch.tanh(self.conv(x)), 0.0, 1.0)

                self._torch = torch
                device = torch.device(self.device_name)
                model = StrokeRefinerNet().to(device).eval()
                ckpt = self.settings.fewshot_checkpoint_path.strip()
                if ckpt and Path(ckpt).exists():
                    state = torch.load(ckpt, map_location=device)
                    model.load_state_dict(state, strict=False)
                self._model = model
                self._torch_ready = True
                logger.info("FewShotTorchEngine initialized on device=%s", self.device_name)
            except Exception as exc:
                logger.warning("FewShotTorchEngine initialization failed (%s); falling back to Hybrid.", exc)
                self._torch_ready = False

    def _refine_bitmap_hook(self, alpha: np.ndarray, prepared: PreparedStyle) -> np.ndarray:
        if not self._torch_ready or self._model is None or self._torch is None:
            return alpha
        torch = self._torch
        try:
            with torch.no_grad():
                t = torch.from_numpy(alpha).unsqueeze(0).unsqueeze(0).to(self.device_name)
                out = self._model(t).squeeze(0).squeeze(0).cpu().numpy()
                return np.clip(out, 0.0, 1.0).astype(np.float32)
        except Exception:
            return alpha


class ExternalInferenceEngine(HybridGlyphEngine):
    """Adapter for calling an external generative handwriting inference endpoint with Hybrid fallback."""

    engine_name = "external_api"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def is_configured(self) -> bool:
        return bool(self.settings.external_synthesis_url.strip())

    def render_line(
        self,
        spans: list[InlineSpan],
        prepared: PreparedStyle,
        settings: HumanizeSettings,
        planner: LineDynamicsPlanner,
        target_x_height_px: float,
        max_line_width_px: float,
        line_seed: int,
        tail_squeeze_chars: int = 0,
        squeeze_scale_x: float = 1.0,
        squeeze_char_sp_mult: float = 1.0,
        squeeze_slope_deg: float = 0.0,
    ) -> RenderedLine:
        if not self.is_configured():
            return super().render_line(
                spans,
                prepared,
                settings,
                planner,
                target_x_height_px,
                max_line_width_px,
                line_seed,
                tail_squeeze_chars=tail_squeeze_chars,
                squeeze_scale_x=squeeze_scale_x,
                squeeze_char_sp_mult=squeeze_char_sp_mult,
                squeeze_slope_deg=squeeze_slope_deg,
            )

        try:
            text = "".join(s.text for s in spans)
            headers = {}
            if self.settings.external_synthesis_api_key.strip():
                headers["Authorization"] = f"Bearer {self.settings.external_synthesis_api_key.strip()}"
            payload = {
                "text": text,
                "x_height_px": target_x_height_px,
                "max_width_px": max_line_width_px,
                "slant_deg": prepared.style_data.profile.slant_angle_deg,
                "seed": line_seed,
            }
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(self.settings.external_synthesis_url.strip(), json=payload, headers=headers)
                resp.raise_for_status()
                # Expected grayscale PNG mask bytes
                arr = np.frombuffer(resp.content, dtype=np.uint8)
                mask = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
                if mask is not None and mask.size > 0:
                    alpha = np.clip(mask.astype(np.float32) / 255.0, 0.0, 1.0)
                    h, w = alpha.shape
                    return RenderedLine(
                        alpha=alpha,
                        highlight_mask=np.zeros((h, w), dtype=np.float32),
                        baseline_y=int(round(h * 0.72)),
                        width_px=w,
                    )
        except Exception as exc:
            logger.warning("External synthesis API failed (%s); falling back to HybridGlyphEngine.", exc)

        return super().render_line(
            spans,
            prepared,
            settings,
            planner,
            target_x_height_px,
            max_line_width_px,
            line_seed,
            tail_squeeze_chars=tail_squeeze_chars,
            squeeze_scale_x=squeeze_scale_x,
            squeeze_char_sp_mult=squeeze_char_sp_mult,
            squeeze_slope_deg=squeeze_slope_deg,
        )


def get_synthesis_engine(engine_name: Optional[str] = None, settings: Optional[Settings] = None) -> HandwritingEngine:
    """Factory returning requested HandwritingEngine with safe fallbacks."""
    cfg = settings or get_settings()
    choice = (engine_name or cfg.synthesis_engine or "hybrid").lower()
    if choice == "fewshot_torch":
        return FewShotTorchEngine(cfg)
    if choice == "external_api":
        return ExternalInferenceEngine(cfg)
    return HybridGlyphEngine()


def estimate_word_width(
    word: str,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    target_xh: float,
    thickness_mult: float,
    slant_deg: float = 0.0,
    is_math: bool = False,
    settings: Optional[HumanizeSettings] = None,
) -> float:
    """Estimate rendered pixel width of a word or atomic inline equation including slant/elastic padding."""
    if is_math:
        eff_set = settings or HumanizeSettings(stroke_thickness=thickness_mult)
        return estimate_equation_width(word, engine, prepared, eff_set, target_xh, display_mode=False) + target_xh * 0.25

    prof = prepared.style_data.profile
    char_sp = prof.char_spacing_ratio * target_xh * 0.85
    slant_extra = abs(math.tan(math.radians(slant_deg))) * target_xh * 0.42
    total = 0.0
    for idx, ch in enumerate(word):
        if hasattr(engine, "_get_base_glyph"):
            fetched = engine._get_base_glyph(ch, prepared, idx, target_xh, thickness_mult)  # type: ignore[attr-defined]
            if fetched is not None:
                tmpl, is_ext = fetched
                w = (tmpl.width_ratio * target_xh) if is_ext else float(tmpl.alpha.shape[1])
                total += w + slant_extra + 2.0 + char_sp
                continue
        total += target_xh * prof.letter_aspect_ratio + slant_extra + 2.0 + char_sp
    return total


def _tokenize_inline_spans(spans: list[InlineSpan]) -> list[tuple[str, InlineSpan]]:
    """Split InlineSpans into word and space tokens while preserving inline math atomicity."""
    tokens: list[tuple[str, InlineSpan]] = []
    for sp in spans:
        if sp.is_math:
            tokens.append((sp.text, sp))
            continue
        parts = sp.text.split(" ")
        for idx, part in enumerate(parts):
            if part:
                tokens.append(
                    (
                        part,
                        InlineSpan(
                            text=part,
                            bold=sp.bold,
                            italic=sp.italic,
                            underline=sp.underline,
                            highlight=sp.highlight,
                            code=sp.code,
                            is_math=False,
                        ),
                    )
                )
            if idx < len(parts) - 1:
                tokens.append(
                    (
                        " ",
                        InlineSpan(
                            text=" ",
                            bold=sp.bold,
                            italic=sp.italic,
                            underline=sp.underline,
                            highlight=sp.highlight,
                            code=sp.code,
                            is_math=False,
                        ),
                    )
                )
    return tokens


def wrap_spans_to_lines_with_layout(
    spans: list[InlineSpan],
    max_width_px: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    target_xh: float,
    thickness_mult: float,
    base_slant_deg: float = 0.0,
    settings: Optional[HumanizeSettings] = None,
    planner: Optional[LineDynamicsPlanner] = None,
    max_safe_right_excess_px: float = 28.0,
    is_list_item: bool = False,
    is_code: bool = False,
    is_heading: bool = False,
) -> list[WrappedLinePlan]:
    """Word-wrap InlineSpans with organic left/right margin drift, slight excess writing, and tail word squeeze."""
    if not spans:
        m_plan = (
            planner.next_line_margin_plan(is_list_item=is_list_item, is_code=is_code, is_heading=is_heading)
            if planner is not None
            else None
        )
        return [
            WrappedLinePlan(
                spans=[],
                left_offset_px=m_plan.left_offset_px if m_plan else 0.0,
                gutter_offset_px=m_plan.gutter_offset_px if m_plan else 0.0,
                right_margin_delta_px=m_plan.right_margin_delta_px if m_plan else 0.0,
            )
        ]

    tokens = _tokenize_inline_spans(spans)
    word_sp = prepared.style_data.profile.word_spacing_ratio * target_xh * 1.05
    mr = float(np.clip(getattr(settings, "margin_realism", 0.5) if settings else 0.0, 0.0, 1.0))

    def _new_line_bounds() -> tuple[float, float, float, float, float]:
        if planner is not None:
            m = planner.next_line_margin_plan(is_list_item=is_list_item, is_code=is_code, is_heading=is_heading)
            l_off, g_off, r_del = m.left_offset_px, m.gutter_offset_px, m.right_margin_delta_px
        else:
            l_off, g_off, r_del = 0.0, 0.0, 0.0
        eff_max_w = max(180.0, max_width_px - l_off)
        hard_max_w = eff_max_w + max(0.0, max_safe_right_excess_px)
        if mr <= 0.001:
            w_limit = eff_max_w * 0.94
        else:
            w_limit = min(hard_max_w, eff_max_w * 0.995 + r_del)
        return l_off, g_off, r_del, w_limit, hard_max_w

    lines: list[WrappedLinePlan] = []
    cur_line: list[InlineSpan] = []
    pending_space: Optional[InlineSpan] = None
    cur_w = 0.0
    left_off, gutter_off, right_delta, wrap_limit, hard_max_w = _new_line_bounds()

    def _flush_line(
        squeeze_chars: int = 0,
        sq_scale_x: float = 1.0,
        sq_char_sp: float = 1.0,
        sq_slope: float = 0.0,
    ) -> None:
        nonlocal cur_line, pending_space, cur_w, left_off, gutter_off, right_delta, wrap_limit, hard_max_w
        while cur_line and cur_line[-1].text == " " and not cur_line[-1].is_math:
            cur_line.pop()
        lines.append(
            WrappedLinePlan(
                spans=cur_line,
                left_offset_px=left_off,
                gutter_offset_px=gutter_off,
                right_margin_delta_px=right_delta,
                tail_squeeze_chars=squeeze_chars,
                squeeze_scale_x=sq_scale_x,
                squeeze_char_sp_mult=sq_char_sp,
                squeeze_slope_deg=sq_slope,
            )
        )
        cur_line = []
        pending_space = None
        cur_w = 0.0
        left_off, gutter_off, right_delta, wrap_limit, hard_max_w = _new_line_bounds()

    for tok_text, tok_span in tokens:
        if tok_text == " " and not tok_span.is_math:
            if cur_line:
                pending_space = tok_span
            continue

        tok_slant = base_slant_deg + (7.5 if tok_span.italic else 0.0)
        w_px = estimate_word_width(
            tok_text,
            engine,
            prepared,
            target_xh,
            thickness_mult,
            tok_slant,
            is_math=tok_span.is_math,
            settings=settings,
        )
        sp_w = word_sp if (cur_line and pending_space is not None) else 0.0
        needed_w = cur_w + sp_w + w_px

        if not cur_line or needed_w <= wrap_limit:
            if pending_space is not None and cur_line:
                cur_line.append(pending_space)
                cur_w += sp_w
            pending_space = None
            cur_line.append(tok_span)
            cur_w += w_px
            continue

        overflow = needed_w - wrap_limit
        handled = False

        if mr > 0.001 and planner is not None and not tok_span.is_math:
            # 1. End-of-Line Word Squeeze: word almost fits (exceeds by ~4-20%)
            max_squeeze_over = max(w_px * 0.21, target_xh * 0.65)
            min_squeeze_over = w_px * 0.03
            if (
                len(tok_text) >= 3
                and min_squeeze_over <= overflow <= max_squeeze_over
                and (cur_w + sp_w + w_px * 0.88) <= hard_max_w
                and planner.rng.random() < (0.42 + 0.38 * mr)
            ):
                req_scale = (wrap_limit - (cur_w + sp_w) + 6.0) / max(1.0, w_px)
                sq_scale = float(np.clip(req_scale, 0.88, 0.95))
                sq_char_sp = float(planner.rng.uniform(0.76, 0.86))
                sq_slope = float(planner.rng.uniform(1.0, 2.0) * (0.65 + 0.35 * mr))
                if pending_space is not None:
                    cur_line.append(pending_space)
                cur_line.append(tok_span)
                _flush_line(
                    squeeze_chars=len(tok_text),
                    sq_scale_x=sq_scale,
                    sq_char_sp=sq_char_sp,
                    sq_slope=sq_slope,
                )
                handled = True

            # 2. Slight Right-Margin Overflow ("Excess Writing") within physical safe bounds
            elif (
                overflow <= max(28.0 * mr, target_xh * 0.82 * mr)
                and needed_w <= hard_max_w
                and planner.rng.random() < (0.36 + 0.36 * mr)
            ):
                if pending_space is not None:
                    cur_line.append(pending_space)
                cur_line.append(tok_span)
                _flush_line()
                handled = True

        if not handled:
            _flush_line()
            cur_line = [tok_span]
            pending_space = None
            cur_w = w_px

    if cur_line or not lines:
        while cur_line and cur_line[-1].text == " " and not cur_line[-1].is_math:
            cur_line.pop()
        lines.append(
            WrappedLinePlan(
                spans=cur_line,
                left_offset_px=left_off,
                gutter_offset_px=gutter_off,
                right_margin_delta_px=right_delta,
            )
        )

    return lines


def wrap_spans_to_lines(
    spans: list[InlineSpan],
    max_width_px: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    target_xh: float,
    thickness_mult: float,
    base_slant_deg: float = 0.0,
    settings: Optional[HumanizeSettings] = None,
) -> list[list[InlineSpan]]:
    """Word-wrap InlineSpans accurately within max_width_px while keeping inline math atomic."""
    if not spans:
        return [[]]

    tokens = _tokenize_inline_spans(spans)
    word_sp = prepared.style_data.profile.word_spacing_ratio * target_xh * 1.05
    lines: list[list[InlineSpan]] = []
    cur_line: list[InlineSpan] = []
    cur_w = 0.0
    wrap_limit = max_width_px * 0.91

    for tok_text, tok_span in tokens:
        if tok_text == " " and not tok_span.is_math:
            if cur_line and cur_w + word_sp <= wrap_limit:
                cur_line.append(tok_span)
                cur_w += word_sp
            continue

        tok_slant = base_slant_deg + (7.5 if tok_span.italic else 0.0)
        w_px = estimate_word_width(
            tok_text,
            engine,
            prepared,
            target_xh,
            thickness_mult,
            tok_slant,
            is_math=tok_span.is_math,
            settings=settings,
        )
        if cur_line and (cur_w + w_px > wrap_limit):
            while cur_line and cur_line[-1].text == " " and not cur_line[-1].is_math:
                cur_line.pop()
            lines.append(cur_line)
            cur_line = [tok_span]
            cur_w = w_px
        else:
            cur_line.append(tok_span)
            cur_w += w_px

    while cur_line and cur_line[-1].text == " " and not cur_line[-1].is_math:
        cur_line.pop()
    if cur_line:
        lines.append(cur_line)

    return lines or [[]]
