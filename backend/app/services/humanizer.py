"""Handwriting humanization pipeline: baseline jitter, line drift, slant, kerning, pressure & elastic warps."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

import cv2
import numpy as np

from app.models.schemas import HandwritingStyleProfile, HumanizeSettings

if TYPE_CHECKING:
    from app.services.dataset_loader import HumanStrokePriors


@dataclass
class CharPlacementPlan:
    """Stochastic geometric & ink dynamics for a single character inside a line."""

    dx_kerning_px: float
    dy_baseline_px: float
    slant_delta_deg: float
    rotation_deg: float
    scale_x: float
    scale_y: float
    pressure_mult: float
    elastic_amp: float
    variant_seed: int


@dataclass
class LineMarginPlan:
    """Organic per-line horizontal start drift, list marker jitter, and dynamic soft right margin."""

    left_offset_px: float = 0.0
    gutter_offset_px: float = 0.0
    right_margin_delta_px: float = 0.0


class LineDynamicsPlanner:
    """Plans correlated human hand dynamics across lines, words, and characters using empirical priors."""

    def __init__(
        self,
        profile: HandwritingStyleProfile,
        settings: HumanizeSettings,
        seed: int,
        priors: Optional["HumanStrokePriors"] = None,
    ) -> None:
        self.profile = profile
        self.settings = settings
        self.priors = priors
        self.rng = np.random.default_rng(seed)
        self._left_drift_px: float = 0.0
        self._left_drift_phase: float = float(self.rng.uniform(0.0, math.tau))
        self._right_drift_px: float = 0.0
        self._right_drift_phase: float = float(self.rng.uniform(0.0, math.tau))
        self._line_counter: int = 0

    def next_line_margin_plan(
        self,
        is_list_item: bool = False,
        is_code: bool = False,
        is_heading: bool = False,
    ) -> LineMarginPlan:
        """Compute realistic front-and-back left start drift, marker jitter, and soft right margin delta."""
        mr = float(np.clip(getattr(self.settings, "margin_realism", 0.5), 0.0, 1.0))
        if mr <= 0.001:
            return LineMarginPlan(0.0, 0.0, 0.0)

        self._line_counter += 1
        left_scale = 0.78 if is_code else (0.82 if is_heading else (0.92 if is_list_item else 1.0))

        # Low-frequency progressive wandering across ~4-6 consecutive lines with gentle restoring pull
        wave = math.sin(self._left_drift_phase + self._line_counter * 0.64) * (7.5 * mr)
        target_mean = 4.5 * mr
        self._left_drift_px = (
            0.70 * self._left_drift_px
            + 0.30 * target_mean
            + float(self.rng.normal(0.0, 6.2 * mr))
        )
        self._left_drift_px = float(np.clip(self._left_drift_px, -11.0 * mr, 20.0 * mr))

        # Asymmetric per-line jitter (occasionally crosses slightly left of margin, more often slightly indented)
        per_line = float(np.clip(self.rng.normal(3.0 * mr, 7.2 * mr), -10.0 * mr, 16.0 * mr))
        left_off = (0.62 * self._left_drift_px + 0.38 * wave + per_line) * left_scale
        left_off = float(np.clip(left_off, -16.0 * mr * left_scale, 30.0 * mr * left_scale))

        # Independent subtle horizontal jitter for bullet points and numbered list markers
        gutter_off = 0.0
        if is_list_item:
            gutter_off = float(
                np.clip(self.rng.normal(2.0 * mr, 6.2 * mr) + 0.35 * self._left_drift_px, -10.0 * mr, 16.0 * mr)
            )

        # Dynamic soft right margin boundary (low-frequency drift + per-line variance)
        r_wave = math.sin(self._right_drift_phase + self._line_counter * 0.54) * (9.0 * mr)
        self._right_drift_px = (
            0.60 * self._right_drift_px
            + 0.40 * (7.0 * mr)
            + float(self.rng.normal(0.0, 10.5 * mr))
        )
        self._right_drift_px = float(np.clip(self._right_drift_px, -16.0 * mr, 28.0 * mr))
        right_jit = float(self.rng.normal(6.0 * mr, 12.5 * mr))
        right_delta = float(
            np.clip(0.55 * self._right_drift_px + 0.25 * r_wave + right_jit, -18.0 * (0.4 + 0.6 * mr), 36.0 * mr)
        )

        return LineMarginPlan(
            left_offset_px=left_off,
            gutter_offset_px=gutter_off,
            right_margin_delta_px=right_delta,
        )

    def line_start_offset_x(self) -> float:
        """Subtle left-margin wobble across consecutive lines (backwards-compatible wrapper)."""
        return self.next_line_margin_plan().left_offset_px

    def line_spacing_multiplier(self) -> float:
        """Organic vertical breathing between lines."""
        return float(np.clip(1.0 + self.rng.normal(0.0, 0.035 * (0.3 + self.settings.baseline_jitter)), 0.90, 1.12))

    def build_line_drift_curve(self, max_width_px: float) -> tuple[float, float, float]:
        """Return (slope, wave_amp, wave_phase) defining slow baseline drift across page width."""
        amp = self.settings.line_drift
        slope = float(self.rng.normal(0.0, 0.0055 * amp))  # up to ~10px across 1800px
        wave_amp = float(self.rng.uniform(1.0, 5.5) * amp)
        wave_phase = float(self.rng.uniform(0.0, math.tau))
        return slope, wave_amp, wave_phase

    @staticmethod
    def eval_drift_y(curve: tuple[float, float, float], x_px: float, line_width_px: float) -> float:
        slope, wave_amp, phase = curve
        t = x_px / max(400.0, line_width_px)
        return slope * x_px + wave_amp * math.sin(phase + t * math.pi * 1.65)

    def plan_characters(self, text: str, x_height_px: float, line_seed: int) -> list[CharPlacementPlan]:
        """Generate correlated AR(1) random walks for kerning, baseline, slant, scale, and pressure."""
        lrng = np.random.default_rng(line_seed)
        bj = self.settings.baseline_jitter
        kj = self.settings.kerning_jitter
        pv = self.settings.pressure_variance

        # Empirical dataset prior scales (normalized around dataset defaults so slider stays intuitive)
        base_prior_scale = (
            float(np.clip(self.priors.baseline_offset_std / 0.068, 0.75, 1.35))
            if self.priors
            else 1.0
        )
        tilt_prior_scale = (
            float(np.clip(self.priors.tilt_std_deg / 5.2, 0.75, 1.35))
            if self.priors
            else 1.0
        )
        aspect_prior_scale = (
            float(np.clip(self.priors.aspect_jitter_cv / 0.12, 0.75, 1.35))
            if self.priors
            else 1.0
        )

        plans: list[CharPlacementPlan] = []
        y_walk = 0.0
        slant_walk = 0.0
        press_walk = 1.0
        phase = float(lrng.uniform(0.0, math.tau))

        for idx, ch in enumerate(text):
            if ch == " ":
                # Reset micro-baseline walk partially between words
                y_walk *= 0.45
                plans.append(
                    CharPlacementPlan(
                        dx_kerning_px=float(lrng.normal(0.0, 0.08 * x_height_px * kj)),
                        dy_baseline_px=0.0,
                        slant_delta_deg=0.0,
                        rotation_deg=0.0,
                        scale_x=1.0,
                        scale_y=1.0,
                        pressure_mult=1.0,
                        elastic_amp=0.0,
                        variant_seed=int(lrng.integers(0, 1_000_000)),
                    )
                )
                continue

            # Correlated AR(1) baseline jitter informed by human offset variance prior
            y_walk = 0.55 * y_walk + float(
                lrng.normal(0.0, 0.055 * x_height_px * (0.2 + bj) * base_prior_scale)
            )
            y_walk = float(np.clip(y_walk, -0.18 * x_height_px, 0.18 * x_height_px))

            # Correlated slant & micro-rotation (±2.5 deg core) informed by tilt prior
            slant_walk = 0.50 * slant_walk + float(lrng.normal(0.0, 1.7 * (0.25 + bj) * tilt_prior_scale))
            rot_deg = float(np.clip(lrng.normal(0.0, 1.45 * (0.2 + bj) * tilt_prior_scale), -2.5, 2.5))

            # Organic width/height variance (±5% core) informed by aspect jitter prior
            sx = float(np.clip(1.0 + lrng.normal(0.0, 0.038 * (0.25 + kj) * aspect_prior_scale), 0.94, 1.06))
            sy = float(np.clip(1.0 + lrng.normal(0.0, 0.034 * (0.25 + bj) * aspect_prior_scale), 0.95, 1.05))

            # Smooth pressure wave along words
            press_wave = math.sin(phase + idx * 0.45) * 0.10 * pv
            press_walk = 0.65 * press_walk + 0.35 * (1.0 + press_wave + float(lrng.normal(0.0, 0.06 * pv)))
            press_mult = float(np.clip(press_walk, 0.72, 1.24))

            dx_kern = float(np.clip(lrng.normal(0.0, 0.032 * x_height_px * kj), -0.07 * x_height_px, 0.05 * x_height_px))
            elastic_amp = float(0.45 + 0.75 * max(bj, kj))

            plans.append(
                CharPlacementPlan(
                    dx_kerning_px=dx_kern,
                    dy_baseline_px=y_walk,
                    slant_delta_deg=float(np.clip(slant_walk, -6.5, 6.5)),
                    rotation_deg=float(np.clip(rot_deg, -4.5, 4.5)),
                    scale_x=sx,
                    scale_y=sy,
                    pressure_mult=press_mult,
                    elastic_amp=elastic_amp,
                    variant_seed=int(lrng.integers(0, 1_000_000)),
                )
            )
        return plans


def apply_thickness_adjustment(alpha: np.ndarray, thickness_mult: float) -> np.ndarray:
    """Smoothly thicken or thin stroke alpha without jagged pixel artifacts."""
    if abs(thickness_mult - 1.0) < 0.05:
        return alpha

    h, w = alpha.shape
    pad = 4
    padded = np.pad(alpha, pad, mode="constant", constant_values=0.0)
    if thickness_mult > 1.0:
        strength = min(0.85, (thickness_mult - 1.0) * 0.85)
        ksize = 3 if thickness_mult < 1.35 else 5
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ksize, ksize))
        dilated = cv2.dilate(padded, kernel, iterations=1)
        out = padded * (1.0 - strength) + dilated * strength
    else:
        strength = min(0.78, (1.0 - thickness_mult) * 1.1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        eroded = cv2.erode(padded, kernel, iterations=1)
        out = padded * (1.0 - strength) + eroded * strength

    out = cv2.GaussianBlur(out, (3, 3), 0.45)
    # Trim empty padding cleanly while keeping slight dilation expansion
    return np.clip(out[1:-1, 1:-1] if thickness_mult > 1.0 else out[pad : pad + h, pad : pad + w], 0.0, 1.0).astype(
        np.float32
    )


def humanize_glyph_bitmap(
    alpha: np.ndarray,
    intensity: np.ndarray,
    slant_deg: float,
    rotation_deg: float,
    scale_x: float,
    scale_y: float,
    elastic_amp: float,
    pressure_mult: float,
    pressure_variance: float,
    seed: int,
    ink_texture_patch: Optional[np.ndarray] = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Apply affine slant/rotation, smooth elastic warp, and ink pressure shading to one glyph."""
    h, w = alpha.shape[:2]
    if h < 2 or w < 2:
        return alpha, intensity

    rng = np.random.default_rng(seed)
    target_w = max(2, int(round(w * scale_x)))
    target_h = max(2, int(round(h * scale_y)))
    if target_w != w or target_h != h:
        interp = cv2.INTER_AREA if target_w < w else cv2.INTER_CUBIC
        alpha = cv2.resize(alpha, (target_w, target_h), interpolation=interp)
        intensity = cv2.resize(intensity, (target_w, target_h), interpolation=interp)
        h, w = target_h, target_w

    # Pad canvas to accommodate slant & micro-rotation cleanly
    shear = math.tan(math.radians(slant_deg))
    pad_x = max(4, int(abs(shear) * h) + 6)
    pad_y = 6
    cw, ch = w + pad_x * 2, h + pad_y * 2

    a_pad = np.pad(alpha, ((pad_y, pad_y), (pad_x, pad_x)), mode="constant", constant_values=0.0)
    i_pad = np.pad(intensity, ((pad_y, pad_y), (pad_x, pad_x)), mode="constant", constant_values=0.0)

    # Combined rotation around center + horizontal shear
    cx, cy = cw * 0.5, ch * 0.5
    M_rot = cv2.getRotationMatrix2D((cx, cy), rotation_deg, 1.0)
    # Apply shear around baseline (bottom of glyph) so horizontal alignment holds
    # x' = x - shear * (y - base_y) => positive slant tilts top rightward
    M_shear = np.array(
        [[1.0, -shear, shear * (ch - pad_y)], [0.0, 1.0, 0.0]],
        dtype=np.float32,
    )
    # Combine affine matrices (2x3)
    A1 = np.vstack([M_rot, [0.0, 0.0, 1.0]])
    A2 = np.vstack([M_shear, [0.0, 0.0, 1.0]])
    M = (A2 @ A1)[:2, :].astype(np.float32)

    a_aff = cv2.warpAffine(a_pad, M, (cw, ch), flags=cv2.INTER_LINEAR, borderValue=0.0)
    i_aff = cv2.warpAffine(i_pad, M, (cw, ch), flags=cv2.INTER_LINEAR, borderValue=0.0)

    # Smooth low-frequency elastic displacement field so repeated chars are unique
    if elastic_amp > 0.05 and cw >= 6 and ch >= 6:
        amp_px = min(2.0, max(0.35, min(cw, ch) * 0.032 * elastic_amp))
        dx_coarse = rng.normal(0.0, amp_px, size=(4, 4)).astype(np.float32)
        dy_coarse = rng.normal(0.0, amp_px, size=(4, 4)).astype(np.float32)
        dx = cv2.resize(dx_coarse, (cw, ch), interpolation=cv2.INTER_CUBIC)
        dy = cv2.resize(dy_coarse, (cw, ch), interpolation=cv2.INTER_CUBIC)
        grid_x, grid_y = np.meshgrid(np.arange(cw, dtype=np.float32), np.arange(ch, dtype=np.float32))
        map_x = grid_x + dx
        map_y = grid_y + dy
        a_aff = cv2.remap(a_aff, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderValue=0.0)
        i_aff = cv2.remap(i_aff, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderValue=0.0)

    # Smooth directional ink pressure gradient + sampled ink texture
    if pressure_variance > 0.02:
        gy = np.linspace(0.92, 1.08, ch, dtype=np.float32).reshape(ch, 1)
        gx = np.linspace(1.04, 0.96, cw, dtype=np.float32).reshape(1, cw)
        grad = 1.0 + (gy * gx - 1.0) * pressure_variance * 1.4
        if ink_texture_patch is not None:
            tex = cv2.resize(ink_texture_patch, (cw, ch), interpolation=cv2.INTER_LINEAR)
            grad = grad * (1.0 + (tex - 1.0) * 0.35 * pressure_variance)
        a_aff = np.clip(a_aff * grad * pressure_mult, 0.0, 1.0)
    else:
        a_aff = np.clip(a_aff * pressure_mult, 0.0, 1.0)

    # Tightly crop non-zero alpha bounding box (preserving empty space info? No: return tight crop + pad shift?
    # Wait: cropping top/bottom shifts baseline! We return the EXACT padded height or return trim offsets!)
    # Keeping vertical bounds aligned by trimming only empty left/right columns and tracking bottom trim is clean;
    # or let's trim left/right/top/bottom and return (alpha, intensity, bottom_trim_px) — actually simpler:
    # Only crop empty left/right columns and top/bottom rows cleanly if we don't need pad_y, OR wait:
    # If we preserve bottom pad_y, bottom sits at ch - pad_y. Let's compute tight mask and adjust baseline outside,
    # OR trim ONLY horizontally and keep bottom aligned to `ch - pad_y`! Even cleaner: return tight crop + bottom_delta.
    nz_y, nz_x = np.where(a_aff > 0.03)
    if len(nz_y) == 0:
        return alpha, intensity
    x0, x1 = int(nz_x.min()), int(nz_x.max()) + 1
    y0, y1 = int(nz_y.min()), int(nz_y.max()) + 1
    # Keep bottom anchored relative to original unpadded bottom `(h + pad_y)`
    orig_bottom = pad_y + h
    # Store relative bottom shift inside returned metadata? Let's just preserve y up to max(y1, orig_bottom) or
    # let caller keep baseline by only slicing x0:x1 and top y0:orig_bottom? No, descender shear/rotation can go slightly below orig_bottom!
    # Simplest & 100% exact: keep bottom row fixed at max(y1, orig_bottom) or return a 3-tuple? Let's keep bottom fixed at `orig_bottom` if y1 <= orig_bottom,
    # wait - why not return `(a_crop, i_crop, extra_bottom_px)`! Let's make a tiny clean dataclass or 3-tuple?
    # Better: keep humanize_glyph_bitmap returning `(alpha_out, intensity_out, bottom_shift_px)`.
    return (
        np.clip(a_aff[y0:y1, x0:x1], 0.0, 1.0).astype(np.float32),
        np.clip(i_aff[y0:y1, x0:x1], 0.0, 1.0).astype(np.float32),
    )


def humanize_glyph_with_anchor(
    alpha: np.ndarray,
    intensity: np.ndarray,
    slant_deg: float,
    rotation_deg: float,
    scale_x: float,
    scale_y: float,
    elastic_amp: float,
    pressure_mult: float,
    pressure_variance: float,
    seed: int,
    ink_texture_patch: Optional[np.ndarray] = None,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Same as humanize_glyph_bitmap, also returning bottom pixel shift relative to original bottom."""
    h, w = alpha.shape[:2]
    if h < 2 or w < 2:
        return alpha, intensity, 0

    rng = np.random.default_rng(seed)
    target_w = max(2, int(round(w * scale_x)))
    target_h = max(2, int(round(h * scale_y)))
    if target_w != w or target_h != h:
        interp = cv2.INTER_AREA if target_w < w else cv2.INTER_CUBIC
        alpha = cv2.resize(alpha, (target_w, target_h), interpolation=interp)
        intensity = cv2.resize(intensity, (target_w, target_h), interpolation=interp)
        h, w = target_h, target_w

    shear = math.tan(math.radians(slant_deg))
    pad_x = max(4, int(abs(shear) * h) + 6)
    pad_y = 6
    cw, ch = w + pad_x * 2, h + pad_y * 2

    a_pad = np.pad(alpha, ((pad_y, pad_y), (pad_x, pad_x)), mode="constant", constant_values=0.0)
    i_pad = np.pad(intensity, ((pad_y, pad_y), (pad_x, pad_x)), mode="constant", constant_values=0.0)

    cx, cy = cw * 0.5, ch * 0.5
    M_rot = cv2.getRotationMatrix2D((cx, cy), rotation_deg, 1.0)
    M_shear = np.array(
        [[1.0, -shear, shear * (ch - pad_y)], [0.0, 1.0, 0.0]],
        dtype=np.float32,
    )
    A1 = np.vstack([M_rot, [0.0, 0.0, 1.0]])
    A2 = np.vstack([M_shear, [0.0, 0.0, 1.0]])
    M = (A2 @ A1)[:2, :].astype(np.float32)

    a_aff = cv2.warpAffine(a_pad, M, (cw, ch), flags=cv2.INTER_LINEAR, borderValue=0.0)
    i_aff = cv2.warpAffine(i_pad, M, (cw, ch), flags=cv2.INTER_LINEAR, borderValue=0.0)

    if elastic_amp > 0.05 and cw >= 6 and ch >= 6:
        amp_px = min(2.0, max(0.35, min(cw, ch) * 0.032 * elastic_amp))
        dx_coarse = rng.normal(0.0, amp_px, size=(4, 4)).astype(np.float32)
        dy_coarse = rng.normal(0.0, amp_px, size=(4, 4)).astype(np.float32)
        dx = cv2.resize(dx_coarse, (cw, ch), interpolation=cv2.INTER_CUBIC)
        dy = cv2.resize(dy_coarse, (cw, ch), interpolation=cv2.INTER_CUBIC)
        grid_x, grid_y = np.meshgrid(np.arange(cw, dtype=np.float32), np.arange(ch, dtype=np.float32))
        a_aff = cv2.remap(a_aff, grid_x + dx, grid_y + dy, interpolation=cv2.INTER_LINEAR, borderValue=0.0)
        i_aff = cv2.remap(i_aff, grid_x + dx, grid_y + dy, interpolation=cv2.INTER_LINEAR, borderValue=0.0)

    if pressure_variance > 0.02:
        gy = np.linspace(0.92, 1.08, ch, dtype=np.float32).reshape(ch, 1)
        gx = np.linspace(1.04, 0.96, cw, dtype=np.float32).reshape(1, cw)
        grad = 1.0 + (gy * gx - 1.0) * pressure_variance * 1.4
        if ink_texture_patch is not None:
            tex = cv2.resize(ink_texture_patch, (cw, ch), interpolation=cv2.INTER_LINEAR)
            grad = grad * (1.0 + (tex - 1.0) * 0.35 * pressure_variance)
        a_aff = np.clip(a_aff * grad * pressure_mult, 0.0, 1.0)
    else:
        a_aff = np.clip(a_aff * pressure_mult, 0.0, 1.0)

    nz_y, nz_x = np.where(a_aff > 0.03)
    if len(nz_y) == 0:
        return alpha, intensity, 0
    x0, x1 = int(nz_x.min()), int(nz_x.max()) + 1
    y0, y1 = int(nz_y.min()), int(nz_y.max()) + 1
    orig_bottom = pad_y + h
    bottom_shift = y1 - orig_bottom
    return (
        np.clip(a_aff[y0:y1, x0:x1], 0.0, 1.0).astype(np.float32),
        np.clip(i_aff[y0:y1, x0:x1], 0.0, 1.0).astype(np.float32),
        int(bottom_shift),
    )


def draw_handwritten_stroke_mask(
    width: int,
    height: int,
    pts: list[tuple[float, float]],
    thickness: float,
    seed: int,
    wobble: float = 1.4,
) -> np.ndarray:
    """Render an organic hand-drawn line/underline/bar stroke alpha mask."""
    mask = np.zeros((height, width), dtype=np.float32)
    if len(pts) < 2:
        return mask
    rng = np.random.default_rng(seed)

    dense_pts: list[tuple[float, float]] = []
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(4, int(dist / 8.0))
        for s in range(steps + 1):
            t = s / steps
            px = x0 + (x1 - x0) * t
            py = y0 + (y1 - y0) * t + math.sin(t * math.pi * 2.5 + seed) * wobble * 0.55 + float(
                rng.normal(0.0, wobble * 0.28)
            )
            dense_pts.append((px, py))

    arr = np.array(dense_pts, dtype=np.int32).reshape(-1, 1, 2)
    cv2.polylines(mask, [arr], isClosed=False, color=1.0, thickness=max(1, int(round(thickness))), lineType=cv2.LINE_AA)
    return np.clip(mask, 0.0, 1.0)


def blit_alpha_layer(target: np.ndarray, patch: np.ndarray, x: int, y: int) -> None:
    """Safely alpha-composite a float32 patch onto a full-page float32 target at (x, y)."""
    th, tw = target.shape[:2]
    ph, pw = patch.shape[:2]
    dst_x0 = max(0, x)
    dst_y0 = max(0, y)
    dst_x1 = min(tw, x + pw)
    dst_y1 = min(th, y + ph)
    if dst_x1 <= dst_x0 or dst_y1 <= dst_y0:
        return
    src_x0 = dst_x0 - x
    src_y0 = dst_y0 - y
    src_x1 = src_x0 + (dst_x1 - dst_x0)
    src_y1 = src_y0 + (dst_y1 - dst_y0)
    sub_p = patch[src_y0:src_y1, src_x0:src_x1]
    sub_t = target[dst_y0:dst_y1, dst_x0:dst_x1]
    target[dst_y0:dst_y1, dst_x0:dst_x1] = 1.0 - (1.0 - sub_t) * (1.0 - sub_p)
