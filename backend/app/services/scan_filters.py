"""Non-destructive Adobe Scan & CamScanner-style post-processing filters for previews and 300 DPI exports."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal, Optional

import cv2
import numpy as np

CanonicalFilterPreset = Literal[
    "original",
    "auto_color",
    "magic_color",
    "bw_crisp",
    "bw_soft",
    "grayscale_clean",
    "whiteboard",
    "lighten_ink",
    "vintage_paper",
    "warm_indoor",
    "cool_daylight",
    "high_contrast_xerox",
]

FilterPreset = Literal[
    "original",
    "auto_color",
    "magic_color",
    "bw_crisp",
    "bw_soft",
    "grayscale_clean",
    "whiteboard",
    "lighten_ink",
    "vintage_paper",
    "warm_indoor",
    "cool_daylight",
    "high_contrast_xerox",
    # Legacy filter IDs preserved for backwards compatibility
    "black_white",
    "grayscale",
]

LEGACY_FILTER_ALIASES: dict[str, CanonicalFilterPreset] = {
    "black_white": "bw_crisp",
    "grayscale": "grayscale_clean",
}

FILTER_PRESETS_CATALOG: list[dict[str, str]] = [
    {
        "id": "original",
        "label": "Original",
        "description": "Unmodified rendered sheet",
        "category": "Natural",
    },
    {
        "id": "auto_color",
        "label": "Auto-Color",
        "description": "White balance & gentle shadow leveling with crisp ink",
        "category": "Color",
    },
    {
        "id": "magic_color",
        "label": "Magic Color",
        "description": "CamScanner vivid clarity, bright paper & sharp edges",
        "category": "Color",
    },
    {
        "id": "bw_crisp",
        "label": "B&W Document",
        "description": "Adaptive thresholding & despeckled black-on-white scan",
        "category": "Monochrome",
    },
    {
        "id": "bw_soft",
        "label": "B&W Eco",
        "description": "Tonal office photocopy preserving faint stroke pressure",
        "category": "Monochrome",
    },
    {
        "id": "grayscale_clean",
        "label": "Grayscale",
        "description": "Clean luminance conversion with gentle S-curve contrast",
        "category": "Monochrome",
    },
    {
        "id": "whiteboard",
        "label": "Whiteboard",
        "description": "Bright-white cleanup keeping colored ink vivid",
        "category": "Color",
    },
    {
        "id": "lighten_ink",
        "label": "Light Text Boost",
        "description": "CLAHE local contrast & thickening for faint pencil/ink",
        "category": "Enhance",
    },
    {
        "id": "vintage_paper",
        "label": "Vintage",
        "description": "Warm aged paper, gentle sepia, vignette & paper grain",
        "category": "Tone",
    },
    {
        "id": "warm_indoor",
        "label": "Warm Lamp",
        "description": "Soft tungsten indoor amber shift",
        "category": "Tone",
    },
    {
        "id": "cool_daylight",
        "label": "Cool Daylight",
        "description": "Crisp fluorescent & window daylight balance",
        "category": "Tone",
    },
    {
        "id": "high_contrast_xerox",
        "label": "Xerox Scan",
        "description": "High-contrast scanner texture with subtle micro-speckle",
        "category": "Monochrome",
    },
]

CANONICAL_FILTER_IDS: tuple[CanonicalFilterPreset, ...] = tuple(
    item["id"] for item in FILTER_PRESETS_CATALOG  # type: ignore[misc]
)
_CANONICAL_SET: set[str] = set(CANONICAL_FILTER_IDS)


def resolve_filter_preset(preset: str) -> CanonicalFilterPreset:
    """Resolve legacy filter aliases to canonical filter preset IDs."""
    mapped = LEGACY_FILTER_ALIASES.get(preset, preset)
    if mapped in _CANONICAL_SET:
        return mapped  # type: ignore[return-value]
    return "original"


@dataclass(frozen=True)
class ScanFilterConfig:
    """Parameters controlling non-destructive photo scanner post-processing."""

    preset: FilterPreset = "original"
    intensity: float = 1.0       # 0.0 (base) .. 1.0 (full preset)
    contrast: float = 0.0        # -0.5 .. +0.5
    brightness: float = 0.0      # -0.5 .. +0.5
    sharpness: float = 0.0       # 0.0 .. 1.0
    shadow_cleanup: float = 0.0  # 0.0 .. 1.0

    def canonical_preset(self) -> CanonicalFilterPreset:
        return resolve_filter_preset(self.preset)

    def cache_key(self) -> str:
        raw = (
            f"{self.canonical_preset()}:{self.intensity:.2f}:{self.contrast:.2f}:"
            f"{self.brightness:.2f}:{self.sharpness:.2f}:{self.shadow_cleanup:.2f}"
        )
        return hashlib.sha1(raw.encode("ascii")).hexdigest()[:12]

    def is_identity(self) -> bool:
        return (
            self.canonical_preset() == "original"
            and abs(self.contrast) < 0.01
            and abs(self.brightness) < 0.01
            and self.sharpness <= 0.01
            and self.shadow_cleanup <= 0.01
        )


def _normalize_channels(image: np.ndarray) -> tuple[np.ndarray, Optional[np.ndarray]]:
    """Convert grayscale, single-channel, RGB, or RGBA ndarray into uint8 RGB + optional alpha."""
    if not isinstance(image, np.ndarray) or image.size == 0:
        raise ValueError("Input image must be a non-empty numpy array.")

    arr = image if image.dtype == np.uint8 else np.clip(image, 0, 255).astype(np.uint8)

    if arr.ndim == 2:
        return np.repeat(arr[:, :, None], 3, axis=2), None
    if arr.ndim == 3:
        ch = arr.shape[2]
        if ch == 1:
            return np.repeat(arr, 3, axis=2), None
        if ch == 3:
            return arr, None
        if ch == 4:
            return arr[:, :, :3], arr[:, :, 3]
    raise ValueError(f"Unsupported image shape for scan filter: {arr.shape}")


def _estimate_illumination_bg(
    img_f: np.ndarray,
    sigma_frac: float = 0.035,
) -> tuple[np.ndarray, np.ndarray]:
    """Estimate smooth illumination/shadow background via fast downsampled morphological closing + blur."""
    h, w = img_f.shape[:2]
    scale = min(1.0, 480.0 / max(1, max(h, w)))
    sw = max(12, int(round(w * scale)))
    sh = max(12, int(round(h * scale)))
    small = cv2.resize(img_f, (sw, sh), interpolation=cv2.INTER_AREA)

    k = max(5, int(round(min(sw, sh) * sigma_frac)) | 1)
    k = min(k, max(3, (min(sw, sh) - 1) | 1))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    closed = cv2.morphologyEx(small, cv2.MORPH_CLOSE, kernel)
    blurred = cv2.GaussianBlur(closed, (0, 0), sigmaX=max(2.5, k * 0.65))
    bg_full = cv2.resize(blurred, (w, h), interpolation=cv2.INTER_LINEAR)
    return bg_full, blurred


def _apply_unsharp(img_f: np.ndarray, amount: float) -> np.ndarray:
    if amount <= 0.02:
        return img_f
    long_edge = max(img_f.shape[:2])
    sigma = float(np.clip(1.10 * (long_edge / 1754.0), 0.55, 2.20))
    blur = cv2.GaussianBlur(img_f, (0, 0), sigmaX=sigma)
    return np.clip(img_f + (img_f - blur) * (amount * 1.15), 0.0, 255.0)


def _apply_shadow_cleanup(img_f: np.ndarray, strength: float) -> np.ndarray:
    """Level uneven background illumination and shadows proportionally to strength [0..1]."""
    s = float(np.clip(strength, 0.0, 1.0))
    if s <= 0.01:
        return img_f
    bg_full, small_bg = _estimate_illumination_bg(img_f, 0.04)
    bg_safe = np.maximum(bg_full, 24.0)
    paper_ref = np.percentile(small_bg.reshape(-1, 3), 92, axis=0).astype(np.float32)
    clean_white = np.array([252.0, 251.0, 249.0], dtype=np.float32)
    target = paper_ref * (1.0 - 0.65 * s) + clean_white * (0.65 * s)
    leveled = np.clip((img_f / bg_safe) * target.reshape(1, 1, 3), 0.0, 255.0)
    return img_f * (1.0 - s) + leveled * s


def _seeded_grain_field(h: int, w: int, seed: int, base_long_edge: int = 720, sigma: float = 1.0) -> np.ndarray:
    """Generate deterministic, resolution-consistent tactile grain upsampled to (h, w)."""
    scale = min(1.0, float(base_long_edge) / max(1, max(h, w)))
    gw = max(24, int(round(w * scale)))
    gh = max(24, int(round(h * scale)))
    rng = np.random.default_rng(seed)
    grain = rng.normal(0.0, sigma, size=(gh, gw)).astype(np.float32)
    if gw != w or gh != h:
        return cv2.resize(grain, (w, h), interpolation=cv2.INTER_LINEAR)
    return grain


def _radial_vignette(h: int, w: int, strength: float) -> np.ndarray:
    """Smooth centered elliptical vignette factor [1-strength .. 1.0]."""
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32).reshape(h, 1)
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32).reshape(1, w)
    r2 = np.clip((xx * xx + yy * yy) * 0.5, 0.0, 1.0)
    return 1.0 - strength * (r2 ** 1.25)


def _filter_auto_color(rgb: np.ndarray) -> np.ndarray:
    """White-balance normalization, gentle shadow leveling, and clean colored-ink preservation."""
    img_f = rgb.astype(np.float32)
    bg, small_bg = _estimate_illumination_bg(img_f, 0.035)
    bg = np.maximum(bg, 24.0)

    paper_ref = np.percentile(small_bg.reshape(-1, 3), 90, axis=0)
    target_white = np.array([251.0, 250.0, 248.0], dtype=np.float32)
    wb_gain = np.clip(target_white / np.maximum(paper_ref, 60.0), 0.85, 1.32)

    divided = (img_f / bg) * 250.0
    balanced = np.clip(divided * (0.45 + 0.55 * wb_gain.reshape(1, 1, 3)), 0.0, 255.0)

    hsv = cv2.cvtColor(balanced.astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
    ink_weight = np.clip((238.0 - hsv[:, :, 2]) / 90.0, 0.0, 1.0)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1.0 + 0.34 * ink_weight), 0.0, 255.0)
    v = hsv[:, :, 2]
    hsv[:, :, 2] = np.clip(252.0 - (252.0 - v) * (1.0 + 0.24 * ink_weight), 0.0, 255.0)

    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    return _apply_unsharp(out, 0.42)


def _filter_magic_color(rgb: np.ndarray) -> np.ndarray:
    """CamScanner-style vivid clarity: bright crisp paper, rich ink saturation, micro-edge sharpness."""
    img_f = rgb.astype(np.float32)
    bg, small_bg = _estimate_illumination_bg(img_f, 0.028)
    bg = np.maximum(bg, 24.0)

    paper_ref = np.percentile(small_bg.reshape(-1, 3), 92, axis=0)
    wb_gain = np.clip(np.array([253.0, 253.0, 252.0], dtype=np.float32) / np.maximum(paper_ref, 55.0), 0.85, 1.38)
    leveled = np.clip(((img_f / bg) * 252.0) * (0.40 + 0.60 * wb_gain.reshape(1, 1, 3)), 0.0, 255.0)

    # Local LAB luminance clarity on strokes while keeping bright paper crisp
    lab = cv2.cvtColor(leveled.astype(np.uint8), cv2.COLOR_RGB2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.9, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l_ch).astype(np.float32)
    l_base = l_ch.astype(np.float32)
    # Only apply CLAHE clarity below highlight paper floor so margins stay bright white
    ink_region = np.clip((236.0 - l_base) / 65.0, 0.0, 1.0)
    l_mix = np.clip(l_base * (1.0 - 0.42 * ink_region) + l_clahe * (0.42 * ink_region), 0.0, 255.0)
    lab_out = cv2.merge([l_mix.astype(np.uint8), a_ch, b_ch])
    clarity_rgb = cv2.cvtColor(lab_out, cv2.COLOR_LAB2RGB)

    # Vivid ink pop + clean paper whitening
    hsv = cv2.cvtColor(clarity_rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    near_paper = np.clip((hsv[:, :, 2] - 224.0) / 24.0, 0.0, 1.0) * np.clip((48.0 - hsv[:, :, 1]) / 48.0, 0.0, 1.0)
    hsv[:, :, 2] = hsv[:, :, 2] * (1.0 - near_paper * 0.72) + 253.0 * (near_paper * 0.72)
    hsv[:, :, 1] = hsv[:, :, 1] * (1.0 - near_paper * 0.65)

    ink_w = np.clip((228.0 - hsv[:, :, 2]) / 88.0, 0.0, 1.0)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1.0 + 0.58 * ink_w), 0.0, 255.0)
    hsv[:, :, 2] = np.clip(hsv[:, :, 2] - 20.0 * ink_w, 0.0, 255.0)

    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    return _apply_unsharp(out, 0.62)


def _filter_bw_crisp(rgb: np.ndarray) -> np.ndarray:
    """High-contrast adaptive Sauvola/box document scan with fast O(N) morphological despeckling."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    bg, _ = _estimate_illumination_bg(gray, 0.04)
    norm_gray = np.clip((gray / np.maximum(bg, 20.0)) * 255.0, 0.0, 255.0)

    h, w = norm_gray.shape
    win = max(9, int(round(min(h, w) * 0.032)) | 1)
    win = min(win, max(5, (min(h, w) - 1) | 1))

    # Fast O(1)-per-pixel boxFilter for local mean & variance (5-10x faster than large GaussianBlur)
    local_mean = cv2.boxFilter(norm_gray, ddepth=-1, ksize=(win, win), normalize=True)
    local_sq = cv2.boxFilter(norm_gray * norm_gray, ddepth=-1, ksize=(win, win), normalize=True)
    local_std = np.sqrt(np.maximum(0.0, local_sq - local_mean * local_mean))

    sauvola_t = local_mean * (1.0 + 0.22 * (local_std / 128.0 - 1.0))
    darkness = np.maximum(sauvola_t - norm_gray, 0.0)
    ink_prob = np.clip((darkness - 6.0) / 18.0, 0.0, 1.0)

    # Resolution-scaled connected-component dust suppression via fast LUT
    bin_mask = (ink_prob > 0.35).astype(np.uint8)
    num_cc, labels, stats, _ = cv2.connectedComponentsWithStats(bin_mask, connectivity=8)
    min_area = 1 if max(h, w) < 500 else (2 if max(h, w) < 1600 else 4)
    keep_mask = np.zeros_like(bin_mask, dtype=np.float32)
    if num_cc > 1:
        areas = stats[:, cv2.CC_STAT_AREA]
        lut = np.zeros(num_cc, dtype=np.float32)
        lut[1:] = (areas[1:] >= min_area).astype(np.float32)
        keep_mask = lut[labels]

    keep_soft = cv2.dilate(keep_mask, np.ones((3, 3), np.uint8), iterations=1)
    ink_clean = np.clip(ink_prob * keep_soft, 0.0, 1.0)

    rim = max(1, min(4, int(round(min(h, w) * 0.003))))
    if h > rim * 2 and w > rim * 2:
        ink_clean[:rim, :] = 0.0
        ink_clean[-rim:, :] = 0.0
        ink_clean[:, :rim] = 0.0
        ink_clean[:, -rim:] = 0.0

    bw = 254.0 * (1.0 - ink_clean) + 14.0 * ink_clean
    return np.repeat(bw[:, :, None], 3, axis=2)


def _filter_bw_soft(rgb: np.ndarray) -> np.ndarray:
    """Softer tonal B&W photocopy preserving faint stroke pressure gradients without hard binary edges."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    bg, _ = _estimate_illumination_bg(gray, 0.036)
    norm = np.clip((gray / np.maximum(bg, 22.0)) * 248.0, 0.0, 255.0)

    # Smooth photocopy tonal response: pull paper highlights gently clean, deepen midtone ink naturally
    tonal = np.power(norm / 255.0, 1.38) * 255.0
    paper_lift = np.clip((norm - 214.0) / 34.0, 0.0, 1.0)
    out_g = tonal * (1.0 - paper_lift * 0.72) + 249.0 * (paper_lift * 0.72)
    # Soft toner black floor (24) avoids harsh binary clipping
    out_g = np.clip(24.0 + (out_g / 255.0) * (250.0 - 24.0), 0.0, 255.0)
    out_rgb = np.repeat(out_g[:, :, None], 3, axis=2)
    return _apply_unsharp(out_rgb, 0.24)


def _filter_grayscale_clean(rgb: np.ndarray) -> np.ndarray:
    """Illumination-normalized grayscale document scan with gentle S-curve contrast and clean highlights."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    bg, _ = _estimate_illumination_bg(gray, 0.035)
    norm = np.clip((gray / np.maximum(bg, 24.0)) * 251.0, 0.0, 255.0)

    paper_lift = np.clip((norm - 224.0) / 28.0, 0.0, 1.0)
    ink_pull = np.clip((228.0 - norm) / 140.0, 0.0, 1.0)
    out_g = norm + paper_lift * (252.0 - norm) * 0.72 - ink_pull * 24.0
    out_g = np.clip(out_g, 0.0, 255.0)
    out_rgb = np.repeat(out_g[:, :, None], 3, axis=2)
    return _apply_unsharp(out_rgb, 0.35)


def _filter_whiteboard(rgb: np.ndarray) -> np.ndarray:
    """Aggressive bright-white paper/board cleanup keeping colored pen strokes vivid and crisp."""
    img_f = rgb.astype(np.float32)
    bg, small_bg = _estimate_illumination_bg(img_f, 0.025)
    bg = np.maximum(bg, 24.0)

    paper_ref = np.percentile(small_bg.reshape(-1, 3), 90, axis=0)
    wb_gain = np.clip(np.array([253.0, 253.0, 253.0], dtype=np.float32) / np.maximum(paper_ref, 55.0), 0.85, 1.38)
    leveled = np.clip(((img_f / bg) * 253.0) * (0.35 + 0.65 * wb_gain.reshape(1, 1, 3)), 0.0, 255.0)

    hsv = cv2.cvtColor(leveled.astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
    near_white = np.clip((hsv[:, :, 2] - 208.0) / 28.0, 0.0, 1.0) * np.clip((58.0 - hsv[:, :, 1]) / 58.0, 0.0, 1.0)
    hsv[:, :, 2] = hsv[:, :, 2] * (1.0 - near_white) + 254.0 * near_white
    hsv[:, :, 1] = hsv[:, :, 1] * (1.0 - near_white * 0.90)

    ink_mask = np.clip((218.0 - hsv[:, :, 2]) / 85.0, 0.0, 1.0)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1.0 + 0.68 * ink_mask), 0.0, 255.0)
    hsv[:, :, 2] = np.clip(hsv[:, :, 2] - 26.0 * ink_mask, 0.0, 255.0)

    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    return _apply_unsharp(out, 0.58)


def _filter_lighten_ink(rgb: np.ndarray) -> np.ndarray:
    """CLAHE local contrast + gamma boost + tiny stroke thickening to enhance faint pencil/pen strokes."""
    img_f = rgb.astype(np.float32)
    bg, _ = _estimate_illumination_bg(img_f, 0.032)
    leveled = np.clip((img_f / np.maximum(bg, 24.0)) * 250.0, 0.0, 255.0).astype(np.uint8)

    lab = cv2.cvtColor(leveled, cv2.COLOR_RGB2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)

    # Local CLAHE boosts faint stroke visibility relative to surrounding paper
    clahe = cv2.createCLAHE(clipLimit=2.6, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l_ch).astype(np.float32)
    l_base = l_ch.astype(np.float32)
    l_enhanced = l_base * 0.45 + l_clahe * 0.55

    # Ink-weighted gamma boost (darkens faint strokes while preserving white paper)
    stroke_w = np.clip((236.0 - l_enhanced) / 70.0, 0.0, 1.0)
    l_gamma = np.power(np.clip(l_enhanced / 255.0, 0.0, 1.0), 1.50) * 255.0
    l_boosted = l_enhanced * (1.0 - stroke_w * 0.68) + l_gamma * (stroke_w * 0.68)

    # Tiny morphological stroke thickening (eroding L channel expands dark ink slightly)
    h, w = l_boosted.shape
    if max(h, w) >= 360:
        k_sz = 3 if max(h, w) >= 2000 else 2
        eroded = cv2.erode(l_boosted.astype(np.uint8), np.ones((k_sz, k_sz), np.uint8), iterations=1).astype(np.float32)
        thick_w = np.clip((232.0 - eroded) / 75.0, 0.0, 1.0) * 0.36
        l_final = l_boosted * (1.0 - thick_w) + eroded * thick_w
    else:
        l_final = l_boosted

    # Clean paper floor so light paper noise isn't amplified
    paper_w = np.clip((l_base - 236.0) / 16.0, 0.0, 1.0)
    l_final = l_final * (1.0 - paper_w * 0.6) + 251.0 * (paper_w * 0.6)

    lab_out = cv2.merge([np.clip(l_final, 0, 255).astype(np.uint8), a_ch, b_ch])
    out_rgb = cv2.cvtColor(lab_out, cv2.COLOR_LAB2RGB)

    # Gentle chroma lift on faint colored strokes
    hsv = cv2.cvtColor(out_rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    ink_c = np.clip((232.0 - hsv[:, :, 2]) / 90.0, 0.0, 1.0)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1.0 + 0.24 * ink_c), 0.0, 255.0)
    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    return _apply_unsharp(out, 0.28)


def _filter_vintage_paper(rgb: np.ndarray) -> np.ndarray:
    """Subtle warm yellowing, gentle sepia tone, soft corner vignette, and fine paper grain."""
    img_f = rgb.astype(np.float32)
    h, w = img_f.shape[:2]

    # Classic warm sepia matrix blended subtly with original ink colors
    r, g, b = img_f[:, :, 0], img_f[:, :, 1], img_f[:, :, 2]
    sepia_r = 0.393 * r + 0.769 * g + 0.189 * b
    sepia_g = 0.349 * r + 0.686 * g + 0.168 * b
    sepia_b = 0.272 * r + 0.534 * g + 0.131 * b
    sepia = np.stack([sepia_r, sepia_g, sepia_b], axis=2)

    aged = img_f * 0.58 + sepia * 0.42
    # Warm aged cotton paper tone & matte dynamic range
    aged[:, :, 0] = aged[:, :, 0] * 1.015 + 4.0
    aged[:, :, 1] = aged[:, :, 1] * 0.965 + 2.0
    aged[:, :, 2] = aged[:, :, 2] * 0.825
    aged = np.clip(aged * 0.91 + 16.0, 0.0, 255.0)

    # Soft radial corner vignette + fine tactile paper grain
    vignette = _radial_vignette(h, w, strength=0.19)[:, :, None]
    grain = _seeded_grain_field(h, w, seed=19, base_long_edge=720, sigma=4.6)[:, :, None]
    out = aged * vignette + grain
    return np.clip(out, 0.0, 255.0)


def _filter_warm_indoor(rgb: np.ndarray) -> np.ndarray:
    """Realistic warm indoor tungsten lamp tint (soft amber shift with subtle lamp falloff)."""
    img_f = rgb.astype(np.float32)
    h, w = img_f.shape[:2]

    gains = np.array([1.055, 0.985, 0.845], dtype=np.float32).reshape(1, 1, 3)
    bias = np.array([6.0, 1.5, -7.0], dtype=np.float32).reshape(1, 1, 3)
    warm = img_f * gains + bias

    # Subtle radial desk-lamp corner falloff
    falloff = _radial_vignette(h, w, strength=0.07)[:, :, None]
    return np.clip(warm * falloff, 0.0, 255.0)


def _filter_cool_daylight(rgb: np.ndarray) -> np.ndarray:
    """Crisp cool fluorescent / window daylight tint with clean highlight clarity."""
    img_f = rgb.astype(np.float32)
    gains = np.array([0.935, 0.992, 1.065], dtype=np.float32).reshape(1, 1, 3)
    bias = np.array([-4.0, 1.0, 7.0], dtype=np.float32).reshape(1, 1, 3)
    cool = np.clip(img_f * gains + bias, 0.0, 255.0)
    return _apply_unsharp(cool, 0.25)


def _filter_high_contrast_xerox(rgb: np.ndarray) -> np.ndarray:
    """Classic slightly imperfect B&W scanner texture with micro-speckle and high-contrast strokes."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    h, w = gray.shape
    bg, _ = _estimate_illumination_bg(gray, 0.036)
    norm = np.clip((gray / np.maximum(bg, 20.0)) * 250.0, 0.0, 255.0)

    # Steep Xerox S-curve around mid-dark threshold (182)
    # Produces high-contrast ink (~16) and textured light gray-white paper (~246)
    centered = (norm - 184.0) / 20.0
    sigmoid = 1.0 / (1.0 + np.exp(-np.clip(centered, -12.0, 12.0)))
    xerox = 16.0 + sigmoid * (246.0 - 16.0)

    # Deterministic copier texture & sparse micro-speckle
    scale = min(1.0, 800.0 / max(1, max(h, w)))
    gw = max(24, int(round(w * scale)))
    gh = max(24, int(round(h * scale)))
    rng = np.random.default_rng(73)
    fine_noise = rng.normal(0.0, 4.5, size=(gh, gw)).astype(np.float32)
    speckle_draw = rng.random((gh, gw), dtype=np.float32)
    speckle_map = np.where(speckle_draw < 0.0032, -55.0, np.where(speckle_draw > 0.9965, 18.0, 0.0)).astype(
        np.float32
    )
    noise_field = fine_noise + speckle_map
    if gw != w or gh != h:
        noise_full = cv2.resize(noise_field, (w, h), interpolation=cv2.INTER_LINEAR)
    else:
        noise_full = noise_field

    xerox_noisy = np.clip(xerox + noise_full, 12.0, 250.0)
    out_rgb = np.repeat(xerox_noisy[:, :, None], 3, axis=2)
    return _apply_unsharp(out_rgb, 0.38)


_PRESET_DISPATCH = {
    "auto_color": _filter_auto_color,
    "magic_color": _filter_magic_color,
    "bw_crisp": _filter_bw_crisp,
    "bw_soft": _filter_bw_soft,
    "grayscale_clean": _filter_grayscale_clean,
    "whiteboard": _filter_whiteboard,
    "lighten_ink": _filter_lighten_ink,
    "vintage_paper": _filter_vintage_paper,
    "warm_indoor": _filter_warm_indoor,
    "cool_daylight": _filter_cool_daylight,
    "high_contrast_xerox": _filter_high_contrast_xerox,
}


def apply_scan_filter(image: np.ndarray, cfg: ScanFilterConfig) -> np.ndarray:
    """Apply non-destructive scanner preset, shadow cleanup, and tone adjustments safely across channels."""
    rgb, alpha = _normalize_channels(image)
    if cfg.is_identity():
        if alpha is not None:
            return np.dstack([rgb, alpha])
        return rgb

    base_f = rgb.astype(np.float32)
    work_f = _apply_shadow_cleanup(base_f, cfg.shadow_cleanup) if cfg.shadow_cleanup > 0.01 else base_f
    work_rgb = np.clip(work_f, 0.0, 255.0).astype(np.uint8) if cfg.shadow_cleanup > 0.01 else rgb

    preset = cfg.canonical_preset()
    fn = _PRESET_DISPATCH.get(preset)
    if fn is not None:
        filtered_f = fn(work_rgb)
    else:
        filtered_f = work_f.copy()

    # Blend preset result according to intensity [0..1]
    t = float(np.clip(cfg.intensity, 0.0, 1.0))
    blended = work_f * (1.0 - t) + filtered_f * t if preset != "original" else work_f

    # Apply manual brightness / contrast / sharpness adjustments cleanly
    if abs(cfg.contrast) > 0.01 or abs(cfg.brightness) > 0.01:
        c_mult = 1.0 + float(np.clip(cfg.contrast, -0.5, 0.5)) * 1.1
        b_shift = float(np.clip(cfg.brightness, -0.5, 0.5)) * 65.0
        blended = (blended - 127.5) * c_mult + 127.5 + b_shift

    if cfg.sharpness > 0.02 and preset == "original":
        blended = _apply_unsharp(blended, float(np.clip(cfg.sharpness, 0.0, 1.0)) * 0.7)
    elif cfg.sharpness > 0.02 and preset != "original":
        blended = _apply_unsharp(blended, float(np.clip(cfg.sharpness, 0.0, 1.0)) * 0.55)

    out_rgb = np.clip(blended, 0.0, 255.0).astype(np.uint8)
    if alpha is not None:
        return np.dstack([out_rgb, alpha])
    return out_rgb


_SAMPLE_THUMB_CACHE: Optional[np.ndarray] = None


def get_default_thumbnail_sample(width: int = 240, height: int = 339) -> np.ndarray:
    """Create a cached synthetic handwritten note sample for filter thumbnails before first generation."""
    global _SAMPLE_THUMB_CACHE
    if _SAMPLE_THUMB_CACHE is not None and _SAMPLE_THUMB_CACHE.shape[:2] == (height, width):
        return _SAMPLE_THUMB_CACHE

    canvas = np.full((height, width, 3), [250, 248, 241], dtype=np.uint8)
    # Soft uneven lighting gradient so shadow cleanup & color tints are visibly apparent
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32).reshape(height, 1)
    xx = np.linspace(0.0, 1.0, width, dtype=np.float32).reshape(1, width)
    shade = (1.0 - 0.14 * xx * yy - 0.05 * (1.0 - xx))[:, :, None]
    canvas = np.clip(canvas.astype(np.float32) * shade, 0, 255).astype(np.uint8)

    # Ruled blue lines & pink left margin
    margin_x = int(width * 0.13)
    cv2.line(canvas, (margin_x, 0), (margin_x, height), (218, 152, 160), 1, cv2.LINE_AA)
    for y in range(int(height * 0.14), height - 16, max(12, int(height * 0.068))):
        cv2.line(canvas, (0, y), (width, y), (190, 212, 232), 1, cv2.LINE_AA)

    # Simulated heading + blue/black/red ink strokes + faint pencil stroke
    y0 = int(height * 0.14)
    step = max(12, int(height * 0.068))
    cv2.putText(canvas, "Lecture Notes", (margin_x + 8, y0 - 4), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 0.52, (24, 52, 138), 1, cv2.LINE_AA)
    cv2.line(canvas, (margin_x + 8, y0 - 1), (int(width * 0.65), y0 - 1), (24, 52, 138), 1, cv2.LINE_AA)

    strokes = [
        ("Wave equation &", (24, 58, 146), 1),
        ("Hilbert space basis", (28, 32, 38), 1),
        ("Key: E = h * nu", (175, 42, 48), 1),
        ("Faint pencil note", (132, 136, 142), 1),
        ("Boundary check", (24, 58, 146), 1),
    ]
    for idx, (txt, col, thick) in enumerate(strokes, start=1):
        sy = y0 + idx * step - 3
        if sy < height - 10:
            cv2.putText(canvas, txt, (margin_x + 8, sy), cv2.FONT_HERSHEY_SIMPLEX, 0.34, col, thick, cv2.LINE_AA)

    _SAMPLE_THUMB_CACHE = canvas
    return canvas


def generate_filter_thumbnails(
    image: np.ndarray,
    presets: Optional[list[str]] = None,
    max_edge: int = 240,
) -> dict[str, np.ndarray]:
    """Render compact preview thumbnails across requested filter presets from a single downsampled source."""
    rgb, _ = _normalize_channels(image)
    h, w = rgb.shape[:2]
    if max(h, w) > max_edge:
        scale = float(max_edge) / float(max(h, w))
        tw = max(48, int(round(w * scale)))
        th = max(48, int(round(h * scale)))
        thumb_src = cv2.resize(rgb, (tw, th), interpolation=cv2.INTER_AREA)
    else:
        thumb_src = rgb

    target_ids = presets or list(CANONICAL_FILTER_IDS)
    out: dict[str, np.ndarray] = {}
    for pid in target_ids:
        out[pid] = apply_scan_filter(thumb_src, ScanFilterConfig(preset=pid))  # type: ignore[arg-type]
    return out
