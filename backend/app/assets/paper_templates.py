"""Curated 8-template A4 paper registry and procedural 300 DPI background renderer."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Literal, Optional

import cv2
import numpy as np

A4_W = 2480
A4_H = 3508
A4_DPI = 300

# Legacy 3-hole ruled geometry shared with A4Compositor so lines align precisely on printed rules
RULED_FIRST_LINE_Y = 350
RULED_LINE_PITCH = 96
RULED_MARGIN_X = 276

LEGACY_PAPER_ALIASES: dict[str, str] = {
    "ruled": "three_hole_ruled",
    "plain": "plain_a4",
    "grid": "lab_record_grid",
    "dotgrid": "dotted_journal",
}


@dataclass(frozen=True)
class PaperMargins:
    """Page margins in millimeters."""

    top: float
    right: float
    bottom: float
    left: float

    def to_dict(self) -> dict[str, float]:
        return {
            "top": self.top,
            "right": self.right,
            "bottom": self.bottom,
            "left": self.left,
        }

    def to_px(self, dpi: int = A4_DPI) -> tuple[int, int, int, int]:
        """Return (top_px, right_px, bottom_px, left_px) at the given DPI."""
        px_per_mm = dpi / 25.4
        return (
            int(round(self.top * px_per_mm)),
            int(round(self.right * px_per_mm)),
            int(round(self.bottom * px_per_mm)),
            int(round(self.left * px_per_mm)),
        )


@dataclass(frozen=True)
class PaperTemplatePreviewSpec:
    """Lightweight visual descriptor for crisp frontend mini-preview cards."""

    paper_hex: str
    line_hex: Optional[str] = None
    margin_hex: Optional[str] = None
    border_hex: Optional[str] = None
    double_margin: bool = False
    header_zone: bool = False
    border: bool = False
    holes: Literal["none", "three_hole", "spiral"] = "none"
    pattern: Literal["plain", "ruled", "grid", "dots"] = "plain"

    def to_dict(self) -> dict[str, object]:
        return {
            "paper_hex": self.paper_hex,
            "line_hex": self.line_hex,
            "margin_hex": self.margin_hex,
            "border_hex": self.border_hex,
            "double_margin": self.double_margin,
            "header_zone": self.header_zone,
            "border": self.border,
            "holes": self.holes,
            "pattern": self.pattern,
        }


@dataclass(frozen=True)
class PaperTemplate:
    """Structured metadata and background generator for an A4 paper template."""

    id: str
    name: str
    category: str
    description: str
    margins: PaperMargins
    min_margins_mm: PaperMargins
    line_height_px: int
    ruled: bool
    has_markings: bool
    first_line_y_px: int
    grid_pitch_px: Optional[int]
    border_bottom_y_px: Optional[int]
    preview_spec: PaperTemplatePreviewSpec
    _renderer: Callable[[int, int, int, float], np.ndarray]

    def render_background(
        self,
        width: int = A4_W,
        height: int = A4_H,
        dpi: int = A4_DPI,
        line_opacity: float = 1.0,
    ) -> np.ndarray:
        """Render an RGB uint8 paper background image of shape (height, width, 3)."""
        op = float(np.clip(line_opacity, 0.0, 1.0))
        return self._renderer(int(width), int(height), int(dpi), op)

    def to_metadata_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "margins": self.margins.to_dict(),
            "min_margins_mm": self.min_margins_mm.to_dict(),
            "line_height_px": self.line_height_px,
            "first_line_y_px": self.first_line_y_px,
            "ruled": self.ruled,
            "has_markings": self.has_markings,
            "preview_spec": self.preview_spec.to_dict(),
        }


_FIBER_CACHE: OrderedDict[tuple[str, int, int], np.ndarray] = OrderedDict()
_RENDER_CACHE: OrderedDict[tuple[str, int, int, int, int], np.ndarray] = OrderedDict()


def _smooth_paper_noise(height: int, width: int, seed: int = 17) -> np.ndarray:
    """Generate multi-octave natural cellulose paper fiber noise in [-1, 1]."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((height, width), dtype=np.float32)
    weights = [(64, 0.45), (256, 0.30), (max(16, width // 3), 0.25)]
    for grid_w, weight in weights:
        gh = max(4, int(grid_w * (height / max(1, width))))
        gw = max(4, int(grid_w))
        coarse = rng.normal(0.0, 1.0, size=(gh, gw)).astype(np.float32)
        up = cv2.resize(coarse, (width, height), interpolation=cv2.INTER_CUBIC)
        acc += up * weight

    fine_h = max(4, height // 2)
    fine_w = max(4, width // 2)
    fine = rng.normal(0.0, 0.35, size=(fine_h, fine_w)).astype(np.float32)
    fine_up = cv2.resize(fine, (width, height), interpolation=cv2.INTER_LINEAR)
    acc += fine_up * 0.35
    return np.clip(acc, -2.5, 2.5) / 2.5


def _get_fiber_base(
    key: str,
    width: int,
    height: int,
    base_rgb: tuple[float, float, float],
    noise_amp: float,
    seed: int,
    vignette_strength: float = 0.0,
) -> np.ndarray:
    """Return cached float32 cellulose-textured paper base of shape (height, width, 3)."""
    ckey = (key, width, height)
    cached = _FIBER_CACHE.get(ckey)
    if cached is not None:
        _FIBER_CACHE.move_to_end(ckey)
        return cached.copy()

    noise = _smooth_paper_noise(height, width, seed=seed)
    img = np.empty((height, width, 3), dtype=np.float32)
    for c in range(3):
        img[:, :, c] = base_rgb[c] + noise * noise_amp

    if vignette_strength > 0.0:
        yy, xx = np.ogrid[:height, :width]
        cy, cx = height / 2.0, width / 2.0
        dist = np.sqrt(((xx - cx) / max(1.0, cx)) ** 2 + ((yy - cy) / max(1.0, cy)) ** 2)
        vignette = np.clip((dist - 0.58) / 0.85, 0.0, 1.0) ** 1.6
        img[:, :, 0] -= vignette * (12.0 * vignette_strength)
        img[:, :, 1] -= vignette * (14.0 * vignette_strength)
        img[:, :, 2] -= vignette * (17.0 * vignette_strength)

    _FIBER_CACHE[ckey] = img
    while len(_FIBER_CACHE) > 10:
        _FIBER_CACHE.popitem(last=False)
    return img.copy()


def _blend_h_line(
    img: np.ndarray,
    y: int,
    x0: int,
    x1: int,
    thickness: int,
    color: tuple[float, float, float],
    alpha: float,
) -> None:
    if alpha <= 0.001 or x1 <= x0:
        return
    h, w = img.shape[:2]
    y0 = max(0, y)
    y1 = min(h, y + max(1, thickness))
    x0c = max(0, x0)
    x1c = min(w, x1)
    if y1 <= y0 or x1c <= x0c:
        return
    col = np.array(color, dtype=np.float32)
    img[y0:y1, x0c:x1c] = img[y0:y1, x0c:x1c] * (1.0 - alpha) + col * alpha


def _blend_v_line(
    img: np.ndarray,
    x: int,
    y0: int,
    y1: int,
    thickness: int,
    color: tuple[float, float, float],
    alpha: float,
) -> None:
    if alpha <= 0.001 or y1 <= y0:
        return
    h, w = img.shape[:2]
    x0 = max(0, x)
    x1 = min(w, x + max(1, thickness))
    y0c = max(0, y0)
    y1c = min(h, y1)
    if x1 <= x0 or y1c <= y0c:
        return
    col = np.array(color, dtype=np.float32)
    img[y0c:y1c, x0:x1] = img[y0c:y1c, x0:x1] * (1.0 - alpha) + col * alpha


def _cached_render(
    template_id: str,
    width: int,
    height: int,
    dpi: int,
    line_opacity: float,
    build_fn: Callable[[int, int, int, float], np.ndarray],
) -> np.ndarray:
    op_bucket = int(round(float(np.clip(line_opacity, 0.0, 1.0)) * 100.0))
    ckey = (template_id, width, height, dpi, op_bucket)
    cached = _RENDER_CACHE.get(ckey)
    if cached is not None:
        _RENDER_CACHE.move_to_end(ckey)
        return cached.copy()
    arr = build_fn(width, height, dpi, op_bucket / 100.0)
    _RENDER_CACHE[ckey] = arr
    while len(_RENDER_CACHE) > 12:
        _RENDER_CACHE.popitem(last=False)
    return arr.copy()


def _scale_helpers(width: int, height: int) -> tuple[float, float, float]:
    sx = width / float(A4_W)
    sy = height / float(A4_H)
    s_min = min(sx, sy)
    return sx, sy, s_min


# ---------------------------------------------------------------------------
# Individual Template Background Renderers
# ---------------------------------------------------------------------------

def _render_plain_a4(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, _op: float) -> np.ndarray:
        img = _get_fiber_base("plain_a4", w, h, (253.0, 252.0, 249.0), 3.2, seed=107)
        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("plain_a4", width, height, dpi, line_opacity, _build)


def _render_assignment_ruled(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base("assignment_ruled", w, h, (252.0, 250.0, 245.0), 3.4, seed=211)
        if op > 0.001:
            line_col = (182.0, 205.0, 232.0)
            hdr_col = (164.0, 190.0, 222.0)
            margin_col = (218.0, 134.0, 144.0)
            line_t = max(1, int(round(2.0 * s_min)))

            # Neat top double header rule (no binder holes)
            hdr1_y = int(round(282 * sy))
            hdr2_y = int(round(290 * sy))
            _blend_h_line(img, hdr1_y, 0, w, line_t, hdr_col, 0.72 * op)
            _blend_h_line(img, hdr2_y, 0, w, line_t, hdr_col, 0.72 * op)

            # Light blue ruled horizontal lines below header zone
            for y_ref in range(386, A4_H - 180, RULED_LINE_PITCH):
                _blend_h_line(img, int(round(y_ref * sy)), 0, w, line_t, line_col, 0.68 * op)

            # Double vertical red left margin
            m1_x = int(round(264 * sx))
            m2_x = int(round(276 * sx))
            _blend_v_line(img, m1_x, 0, h, line_t, margin_col, 0.70 * op)
            _blend_v_line(img, m2_x, 0, h, line_t, margin_col, 0.70 * op)

        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("assignment_ruled", width, height, dpi, line_opacity, _build)


def _render_assignment_bordered(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base("assignment_bordered", w, h, (252.0, 251.0, 248.0), 3.1, seed=313)

        bx0 = int(round(120 * sx))
        by0 = int(round(120 * sy))
        bx1 = int(round((A4_W - 120) * sx))
        by1 = int(round((A4_H - 120) * sy))
        title_y = int(round(320 * sy))
        margin_x = int(round(296 * sx))

        line_t = max(1, int(round(2.0 * s_min)))
        border_t = max(1, int(round(3.0 * s_min)))

        # Interior horizontal rules inside the body frame (controlled cleanly by line_opacity)
        if op > 0.001:
            rule_col = (188.0, 208.0, 232.0)
            for y_ref in range(416, A4_H - 200, RULED_LINE_PITCH):
                yr = int(round(y_ref * sy))
                if yr < by1 - max(4, int(round(24 * sy))):
                    _blend_h_line(img, yr, bx0 + border_t, bx1 - border_t, line_t, rule_col, 0.62 * op)

        # Left margin rule inside body box (subtle structural anchor softened by line_opacity)
        margin_alpha = 0.28 + 0.44 * op
        _blend_v_line(img, margin_x, title_y, by1, line_t, (214.0, 142.0, 150.0), margin_alpha)

        # Clean printed outer rectangular border & top title divider
        border_col = (128.0, 144.0, 166.0)
        _blend_h_line(img, by0, bx0, bx1, border_t, border_col, 0.86)
        _blend_h_line(img, by1 - border_t, bx0, bx1, border_t, border_col, 0.86)
        _blend_v_line(img, bx0, by0, by1, border_t, border_col, 0.86)
        _blend_v_line(img, bx1 - border_t, by0, by1, border_t, border_col, 0.86)
        _blend_h_line(img, title_y, bx0, bx1, line_t, (144.0, 160.0, 180.0), 0.82)

        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("assignment_bordered", width, height, dpi, line_opacity, _build)


def _render_three_hole_ruled(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base("three_hole_ruled", w, h, (251.0, 249.0, 243.0), 3.5, seed=409)
        if op > 0.001:
            line_col = (186.0, 206.0, 228.0)
            margin_col = (224.0, 152.0, 160.0)
            line_t = max(1, int(round(2.0 * s_min)))
            margin_t = max(1, int(round(3.0 * s_min)))

            for y_ref in range(RULED_FIRST_LINE_Y, A4_H - 180, RULED_LINE_PITCH):
                _blend_h_line(img, int(round(y_ref * sy)), 0, w, line_t, line_col, 0.65 * op)

            hdr_y = RULED_FIRST_LINE_Y - RULED_LINE_PITCH
            _blend_h_line(img, int(round(hdr_y * sy)), 0, w, line_t, line_col, 0.65 * op)
            _blend_v_line(img, int(round(RULED_MARGIN_X * sx)), 0, h, margin_t, margin_col, 0.70 * op)

        # 3 subtle binder punch holes on far left margin
        img_u8 = np.clip(img, 0, 255).astype(np.uint8)
        hx = int(round(96 * sx))
        rad = max(2, int(round(34 * s_min)))
        rim_t = max(1, int(round(2 * s_min)))
        for py_ref in (520, A4_H // 2, A4_H - 520):
            py = int(round(py_ref * sy))
            cv2.circle(img_u8, (hx, py), rad, (230, 228, 222), thickness=-1, lineType=cv2.LINE_AA)
            cv2.circle(img_u8, (hx, py), rad, (204, 201, 194), thickness=rim_t, lineType=cv2.LINE_AA)
        return img_u8

    return _cached_render("three_hole_ruled", width, height, dpi, line_opacity, _build)


def _render_spiral_notebook(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base("spiral_notebook", w, h, (251.0, 249.0, 244.0), 3.4, seed=521)

        # Subtle left binding gutter shadow fading smoothly across the first ~165px
        gutter_w = max(8, int(round(168 * sx)))
        xs = np.linspace(0.0, 1.0, gutter_w, dtype=np.float32)
        shadow = 1.0 - 0.115 * ((1.0 - xs) ** 2.2)
        img[:, :gutter_w] *= shadow.reshape(1, gutter_w, 1)

        if op > 0.001:
            line_col = (184.0, 205.0, 229.0)
            margin_col = (222.0, 150.0, 158.0)
            line_t = max(1, int(round(2.0 * s_min)))
            margin_t = max(1, int(round(3.0 * s_min)))
            rule_x0 = int(round(118 * sx))

            for y_ref in range(RULED_FIRST_LINE_Y, A4_H - 180, RULED_LINE_PITCH):
                _blend_h_line(img, int(round(y_ref * sy)), rule_x0, w, line_t, line_col, 0.66 * op)

            hdr_y = RULED_FIRST_LINE_Y - RULED_LINE_PITCH
            _blend_h_line(img, int(round(hdr_y * sy)), rule_x0, w, line_t, line_col, 0.66 * op)
            _blend_v_line(img, int(round(308 * sx)), 0, h, margin_t, margin_col, 0.70 * op)

        # Realistic punched spiral-edge holes and metallic wire loops along left edge
        img_u8 = np.clip(img, 0, 255).astype(np.uint8)
        hole_x = int(round(68 * sx))
        hole_r = max(2, int(round(19 * s_min)))
        wire_t = max(1, int(round(7 * s_min)))
        spec_t = max(1, int(round(2 * s_min)))
        rim_t = max(1, int(round(2 * s_min)))

        for py_ref in range(145, A4_H - 120, 116):
            py = int(round(py_ref * sy))
            # Soft cast drop shadow of spiral ring on paper
            cv2.ellipse(
                img_u8,
                (int(round(38 * sx)), py + max(1, int(round(4 * s_min)))),
                (max(2, int(round(34 * sx))), max(2, int(round(9 * sy)))),
                -8,
                0,
                360,
                (205, 202, 195),
                thickness=-1,
                lineType=cv2.LINE_AA,
            )
            # Punched dark hole recess with subtle rim highlight
            cv2.circle(img_u8, (hole_x, py), hole_r + rim_t, (192, 188, 180), thickness=-1, lineType=cv2.LINE_AA)
            cv2.circle(img_u8, (hole_x, py), hole_r, (58, 60, 66), thickness=-1, lineType=cv2.LINE_AA)
            cv2.circle(
                img_u8,
                (hole_x - max(1, hole_r // 5), py - max(1, hole_r // 5)),
                max(1, int(round(hole_r * 0.72))),
                (36, 38, 44),
                thickness=-1,
                lineType=cv2.LINE_AA,
            )
            # Dark metallic twin-loop wire entering the punched hole from left edge
            p0 = (0, py - max(1, int(round(6 * sy))))
            p1 = (hole_x, py)
            cv2.line(img_u8, p0, p1, (72, 76, 84), thickness=wire_t, lineType=cv2.LINE_AA)
            cv2.line(
                img_u8,
                (0, p0[1] - max(1, wire_t // 4)),
                (max(1, hole_x - 2), py - max(1, wire_t // 4)),
                (148, 154, 164),
                thickness=spec_t,
                lineType=cv2.LINE_AA,
            )

        return img_u8

    return _cached_render("spiral_notebook", width, height, dpi, line_opacity, _build)


def _render_lab_record_grid(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base("lab_record_grid", w, h, (250.0, 251.0, 248.0), 3.0, seed=617)
        if op > 0.001:
            minor_col = (204.0, 222.0, 232.0)
            major_col = (166.0, 198.0, 216.0)
            frame_col = (150.0, 184.0, 204.0)

            pitch = 59
            gx0_ref, gy0_ref = 207, 260
            cols = 35  # 7 major 25mm blocks (2065 px)
            rows = 50  # 10 major 25mm blocks (2950 px)
            gx1_ref = gx0_ref + cols * pitch
            gy1_ref = gy0_ref + rows * pitch

            gx0 = int(round(gx0_ref * sx))
            gx1 = int(round(gx1_ref * sx))
            gy0 = int(round(gy0_ref * sy))
            gy1 = int(round(gy1_ref * sy))
            minor_t = max(1, int(round(1.0 * s_min)))
            major_t = max(1, int(round(2.0 * s_min)))

            for idx in range(cols + 1):
                x = int(round((gx0_ref + idx * pitch) * sx))
                is_major = idx % 5 == 0
                col = frame_col if (idx == 0 or idx == cols) else (major_col if is_major else minor_col)
                t = major_t if is_major else minor_t
                alpha = (0.78 if is_major else 0.62) * op
                _blend_v_line(img, x, gy0, gy1, t, col, alpha)

            for idx in range(rows + 1):
                y = int(round((gy0_ref + idx * pitch) * sy))
                is_major = idx % 5 == 0
                col = frame_col if (idx == 0 or idx == rows) else (major_col if is_major else minor_col)
                t = major_t if is_major else minor_t
                alpha = (0.78 if is_major else 0.62) * op
                _blend_h_line(img, y, gx0, gx1, t, col, alpha)

        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("lab_record_grid", width, height, dpi, line_opacity, _build)


def _render_dotted_journal(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base("dotted_journal", w, h, (251.0, 250.0, 246.0), 3.2, seed=733)
        if op > 0.001:
            dot_layer = img.copy()
            img_u8 = np.clip(dot_layer, 0, 255).astype(np.uint8)
            pitch = 59
            rad = max(1, int(round(2.0 * s_min)))
            for y_ref in range(200, A4_H - 160, pitch):
                py = int(round(y_ref * sy))
                for x_ref in range(180, A4_W - 140, pitch):
                    px = int(round(x_ref * sx))
                    cv2.circle(img_u8, (px, py), rad, (166, 164, 158), thickness=-1, lineType=cv2.LINE_AA)
            if op < 0.999:
                img = img * (1.0 - op) + img_u8.astype(np.float32) * op
            else:
                return img_u8

        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("dotted_journal", width, height, dpi, line_opacity, _build)


def _render_exam_ivory(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    def _build(w: int, h: int, _d: int, op: float) -> np.ndarray:
        sx, sy, s_min = _scale_helpers(w, h)
        img = _get_fiber_base(
            "exam_ivory",
            w,
            h,
            (246.0, 239.0, 222.0),
            5.4,
            seed=829,
            vignette_strength=0.45,
        )
        if op > 0.001:
            line_col = (194.0, 190.0, 180.0)
            margin_col = (198.0, 138.0, 134.0)
            line_t = max(1, int(round(2.0 * s_min)))

            # Subtle double top header rule
            _blend_h_line(img, int(round(256 * sy)), 0, w, line_t, line_col, 0.68 * op)
            _blend_h_line(img, int(round(264 * sy)), 0, w, line_t, line_col, 0.68 * op)

            for y_ref in range(360, A4_H - 180, RULED_LINE_PITCH):
                _blend_h_line(img, int(round(y_ref * sy)), 0, w, line_t, line_col, 0.62 * op)

            _blend_v_line(img, int(round(276 * sx)), 0, h, line_t, margin_col, 0.68 * op)

        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("exam_ivory", width, height, dpi, line_opacity, _build)


def _render_legacy_vintage(width: int, height: int, dpi: int, line_opacity: float) -> np.ndarray:
    """Preserved legacy warm aged stationery sheet for backwards compatibility."""
    def _build(w: int, h: int, _d: int, _op: float) -> np.ndarray:
        img = _get_fiber_base(
            "vintage",
            w,
            h,
            (242.0, 232.0, 211.0),
            7.2,
            seed=907,
            vignette_strength=1.45,
        )
        return np.clip(img, 0, 255).astype(np.uint8)

    return _cached_render("vintage", width, height, dpi, line_opacity, _build)


# ---------------------------------------------------------------------------
# Structured PAPER_TEMPLATES Registry (8 Curated A4 Templates)
# ---------------------------------------------------------------------------

PAPER_TEMPLATES: dict[str, PaperTemplate] = {
    "plain_a4": PaperTemplate(
        id="plain_a4",
        name="Plain A4",
        category="Minimal",
        description="Clean unruled white A4 assignment sheet with standard academic margins",
        margins=PaperMargins(top=25.4, right=22.0, bottom=25.4, left=25.4),
        min_margins_mm=PaperMargins(top=10.0, right=8.0, bottom=10.0, left=10.0),
        line_height_px=96,
        ruled=False,
        has_markings=False,
        first_line_y_px=300,
        grid_pitch_px=None,
        border_bottom_y_px=None,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fdfcf9",
            pattern="plain",
            holes="none",
        ),
        _renderer=_render_plain_a4,
    ),
    "assignment_ruled": PaperTemplate(
        id="assignment_ruled",
        name="Assignment Ruled",
        category="Academic",
        description="College assignment sheet with blue lines, double red margin, and header zone",
        margins=PaperMargins(top=31.0, right=16.0, bottom=18.0, left=28.0),
        min_margins_mm=PaperMargins(top=26.5, right=10.0, bottom=14.0, left=26.5),
        line_height_px=RULED_LINE_PITCH,
        ruled=True,
        has_markings=True,
        first_line_y_px=386,
        grid_pitch_px=None,
        border_bottom_y_px=None,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fcfaf5",
            line_hex="#b6cee8",
            margin_hex="#da8690",
            double_margin=True,
            header_zone=True,
            holes="none",
            pattern="ruled",
        ),
        _renderer=_render_assignment_ruled,
    ),
    "assignment_bordered": PaperTemplate(
        id="assignment_bordered",
        name="Assignment Bordered",
        category="Academic",
        description="Formal university sheet with thin rectangular border, margin, and title space",
        margins=PaperMargins(top=33.0, right=18.0, bottom=22.0, left=29.0),
        min_margins_mm=PaperMargins(top=29.5, right=14.0, bottom=18.0, left=27.5),
        line_height_px=RULED_LINE_PITCH,
        ruled=True,
        has_markings=True,
        first_line_y_px=416,
        grid_pitch_px=None,
        border_bottom_y_px=A4_H - 120,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fcfbf8",
            line_hex="#bcd0e8",
            margin_hex="#d68e96",
            border_hex="#8090a6",
            header_zone=True,
            border=True,
            holes="none",
            pattern="ruled",
        ),
        _renderer=_render_assignment_bordered,
    ),
    "three_hole_ruled": PaperTemplate(
        id="three_hole_ruled",
        name="3-Hole Ruled",
        category="Notebook",
        description="Classic loose-leaf ruled sheet with 3 binder punch holes on left margin",
        margins=PaperMargins(top=24.0, right=16.0, bottom=18.0, left=27.5),
        min_margins_mm=PaperMargins(top=21.0, right=10.0, bottom=14.0, left=27.3),
        line_height_px=RULED_LINE_PITCH,
        ruled=True,
        has_markings=True,
        first_line_y_px=RULED_FIRST_LINE_Y,
        grid_pitch_px=None,
        border_bottom_y_px=None,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fbf9f3",
            line_hex="#bacee4",
            margin_hex="#e098a0",
            header_zone=True,
            holes="three_hole",
            pattern="ruled",
        ),
        _renderer=_render_three_hole_ruled,
    ),
    "spiral_notebook": PaperTemplate(
        id="spiral_notebook",
        name="Spiral Notebook",
        category="Notebook",
        description="Ruled sheet with metallic punched spiral holes and subtle gutter shadow",
        margins=PaperMargins(top=24.0, right=16.0, bottom=18.0, left=30.0),
        min_margins_mm=PaperMargins(top=21.0, right=10.0, bottom=14.0, left=28.5),
        line_height_px=RULED_LINE_PITCH,
        ruled=True,
        has_markings=True,
        first_line_y_px=RULED_FIRST_LINE_Y,
        grid_pitch_px=None,
        border_bottom_y_px=None,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fbf9f4",
            line_hex="#b8cde5",
            margin_hex="#de969e",
            header_zone=True,
            holes="spiral",
            pattern="ruled",
        ),
        _renderer=_render_spiral_notebook,
    ),
    "lab_record_grid": PaperTemplate(
        id="lab_record_grid",
        name="Lab / Eng Grid",
        category="Technical",
        description="Engineering/Lab 5mm square graph sheet with subtle thicker major grid lines",
        margins=PaperMargins(top=29.0, right=20.0, bottom=27.0, left=20.0),
        min_margins_mm=PaperMargins(top=26.0, right=18.0, bottom=25.5, left=18.0),
        line_height_px=118,
        ruled=True,
        has_markings=True,
        first_line_y_px=378,
        grid_pitch_px=59,
        border_bottom_y_px=3210,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fafbf8",
            line_hex="#a6c6da",
            border_hex="#96b8cc",
            holes="none",
            pattern="grid",
        ),
        _renderer=_render_lab_record_grid,
    ),
    "dotted_journal": PaperTemplate(
        id="dotted_journal",
        name="Dotted Journal",
        category="Minimal",
        description="Clean subtle 5mm dot-grid sheet with faint matte grey dots",
        margins=PaperMargins(top=22.0, right=18.0, bottom=20.0, left=22.0),
        min_margins_mm=PaperMargins(top=10.0, right=8.0, bottom=10.0, left=10.0),
        line_height_px=96,
        ruled=False,
        has_markings=True,
        first_line_y_px=260,
        grid_pitch_px=59,
        border_bottom_y_px=None,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#fbfaf6",
            line_hex="#a6a49e",
            holes="none",
            pattern="dots",
        ),
        _renderer=_render_dotted_journal,
    ),
    "exam_ivory": PaperTemplate(
        id="exam_ivory",
        name="Exam Ivory",
        category="Exam",
        description="Warm cream university exam booklet sheet with light rules and fiber grain",
        margins=PaperMargins(top=25.0, right=16.0, bottom=18.0, left=27.5),
        min_margins_mm=PaperMargins(top=21.0, right=10.0, bottom=14.0, left=27.0),
        line_height_px=RULED_LINE_PITCH,
        ruled=True,
        has_markings=True,
        first_line_y_px=360,
        grid_pitch_px=None,
        border_bottom_y_px=None,
        preview_spec=PaperTemplatePreviewSpec(
            paper_hex="#f6efde",
            line_hex="#c2beb4",
            margin_hex="#c68a86",
            header_zone=True,
            holes="none",
            pattern="ruled",
        ),
        _renderer=_render_exam_ivory,
    ),
}

_LEGACY_VINTAGE_TEMPLATE = PaperTemplate(
    id="vintage",
    name="Warm Stationery",
    category="Legacy",
    description="Cream aged cotton stationery paper",
    margins=PaperMargins(top=24.0, right=16.0, bottom=18.0, left=26.0),
    min_margins_mm=PaperMargins(top=10.0, right=8.0, bottom=10.0, left=10.0),
    line_height_px=96,
    ruled=False,
    has_markings=False,
    first_line_y_px=280,
    grid_pitch_px=None,
    border_bottom_y_px=None,
    preview_spec=PaperTemplatePreviewSpec(
        paper_hex="#f2e8d3",
        holes="none",
        pattern="plain",
    ),
    _renderer=_render_legacy_vintage,
)


def canonicalize_paper_id(paper_type: str) -> str:
    """Resolve legacy paper IDs to canonical template IDs while preserving 'vintage'."""
    key = (paper_type or "three_hole_ruled").strip()
    return LEGACY_PAPER_ALIASES.get(key, key)


def resolve_paper_template(paper_type: str) -> PaperTemplate:
    """Return the PaperTemplate for any canonical or legacy paper_type."""
    canonical = canonicalize_paper_id(paper_type)
    if canonical in PAPER_TEMPLATES:
        return PAPER_TEMPLATES[canonical]
    if canonical == "vintage":
        return _LEGACY_VINTAGE_TEMPLATE
    raise ValueError(f"Unsupported paper_type: {paper_type}")


def list_paper_templates_metadata() -> list[dict[str, object]]:
    """Serialize all 8 curated PAPER_TEMPLATES entries for /api/paper-templates."""
    return [tpl.to_metadata_dict() for tpl in PAPER_TEMPLATES.values()]
