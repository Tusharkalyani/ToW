"""High-resolution procedural surface backdrop generators (cached as PNGs)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from PIL import Image

SurfaceType = Literal[
    "study_desk_wood",
    "bedsheet_fabric",
    "hostel_table_matte",
    "dark_desk_mat",
]

SURFACES_ROOT = Path(__file__).resolve().parent
SURFACE_TEXTURES_DIR = SURFACES_ROOT / "textures"

# Each cached texture spans 460mm x 460mm of world desk surface (~3.48 px/mm)
SURFACE_SPAN_MM = 460.0
SURFACE_TEX_SIZE = 1600

SURFACE_CATALOG: list[dict[str, str]] = [
    {
        "id": "study_desk_wood",
        "label": "Wood Desk",
        "description": "Warm oak planks with matte grain & natural wood variation",
    },
    {
        "id": "bedsheet_fabric",
        "label": "Bed Sheet",
        "description": "Soft woven cotton bedsheet with organic cloth texture",
    },
    {
        "id": "hostel_table_matte",
        "label": "Hostel Table",
        "description": "Off-white laminated study table with matte pebble wear",
    },
    {
        "id": "dark_desk_mat",
        "label": "Dark Mat",
        "description": "Charcoal textured desk pad for crisp page contrast",
    },
]


def _periodic_fbm(size: int, octaves: list[tuple[int, float]], rng: np.random.Generator) -> np.ndarray:
    """Fast vectorized multi-octave smooth noise in [-1, 1] with mirror-friendly boundaries."""
    acc = np.zeros((size, size), dtype=np.float32)
    weight_sum = 0.0
    for grid, w in octaves:
        base = rng.normal(0.0, 1.0, size=(grid, grid)).astype(np.float32)
        up = cv2.resize(base, (size, size), interpolation=cv2.INTER_CUBIC)
        acc += up * w
        weight_sum += w
    if weight_sum > 0:
        acc /= weight_sum
    return np.clip(acc, -2.5, 2.5) / 2.5


def _build_study_desk_wood(size: int = SURFACE_TEX_SIZE) -> np.ndarray:
    """Generate warm oak/walnut study desk planks with directional grain and pores."""
    rng = np.random.default_rng(1041)
    y_norm = np.linspace(0.0, 1.0, size, dtype=np.float32).reshape(size, 1)
    x_norm = np.linspace(0.0, 1.0, size, dtype=np.float32).reshape(1, size)

    # 4 longitudinal study-table planks running vertically
    plank_edges = [0.0, 0.255, 0.515, 0.76, 1.01]
    plank_id = np.zeros((size, size), dtype=np.int32)
    seam_mask = np.zeros((size, size), dtype=np.float32)
    plank_tone = np.zeros((size, size), dtype=np.float32)

    plank_offsets = [0.15, 0.62, 0.37, 0.84]
    plank_shifts = [0.0, -7.5, +5.5, -3.5]

    for idx in range(4):
        x0, x1 = plank_edges[idx], plank_edges[idx + 1]
        mask_cols = (x_norm[0] >= x0) & (x_norm[0] < x1)
        plank_id[:, mask_cols] = idx
        plank_tone[:, mask_cols] = plank_shifts[idx]
        if idx > 0:
            dist = np.abs(x_norm - x0)
            seam_mask = np.maximum(seam_mask, np.exp(-((dist / 0.0014) ** 2)))

    # Anisotropic flow noise stretched along grain axis (Y) for realistic wood rings
    coarse_flow = _periodic_fbm(size // 4, [(8, 0.65), (20, 0.35)], rng)
    flow_up = cv2.resize(coarse_flow, (size, size), interpolation=cv2.INTER_CUBIC)
    micro_stretch = rng.normal(0.0, 1.0, size=(size // 8, size // 2)).astype(np.float32)
    streak = cv2.resize(micro_stretch, (size, size), interpolation=cv2.INTER_LINEAR)

    # Per-plank offset coordinate so growth rings don't align across seams
    plank_u_shift = np.zeros((size, size), dtype=np.float32)
    for idx in range(4):
        plank_u_shift += (plank_id == idx).astype(np.float32) * plank_offsets[idx]

    ring_coord = (x_norm * 14.0 + plank_u_shift * 9.0 + flow_up * 1.45 + 0.08 * np.sin(y_norm * 5.0 + plank_u_shift * 4.0))
    rings = 0.5 + 0.5 * np.sin(ring_coord * np.pi * 2.0 + 0.45 * np.sin(ring_coord * np.pi * 4.0))
    rings = np.power(np.clip(rings, 0.0, 1.0), 1.35)

    # Fine dark timber vessels / wood pores elongated vertically
    pores_raw = rng.uniform(0.0, 1.0, size=(size // 10, size // 2)).astype(np.float32)
    pores_mask = (pores_raw > 0.87).astype(np.float32) * rng.uniform(0.3, 1.0, size=pores_raw.shape).astype(np.float32)
    pores_up = cv2.resize(pores_mask, (size, size), interpolation=cv2.INTER_LINEAR)
    pores_up = cv2.GaussianBlur(pores_up, (0, 0), sigmaX=0.7, sigmaY=2.4)

    # Color mixing: warm light honey oak base -> rich caramel ring grain -> dark walnut pores/seams
    base_rgb = np.array([166.0, 120.0, 78.0], dtype=np.float32)
    ring_rgb = np.array([130.0, 88.0, 53.0], dtype=np.float32)
    var_macro = _periodic_fbm(size // 4, [(6, 0.6), (14, 0.4)], rng)
    var_up = cv2.resize(var_macro, (size, size), interpolation=cv2.INTER_LINEAR)

    mix_t = np.clip(0.32 + 0.54 * rings + 0.16 * streak, 0.0, 1.0)[:, :, None]
    wood = base_rgb[None, None, :] * (1.0 - mix_t) + ring_rgb[None, None, :] * mix_t
    wood += (var_up * 8.5 + plank_tone)[:, :, None]
    wood -= pores_up[:, :, None] * np.array([42.0, 32.0, 22.0], dtype=np.float32)[None, None, :]
    wood -= seam_mask[:, :, None] * np.array([70.0, 54.0, 38.0], dtype=np.float32)[None, None, :]

    # Subtle satin varnish sheen band variation
    fine_grain = rng.normal(0.0, 1.4, size=(size, size, 1)).astype(np.float32)
    wood += fine_grain
    return np.clip(wood, 0.0, 255.0).astype(np.uint8)


def _build_bedsheet_fabric(size: int = SURFACE_TEX_SIZE) -> np.ndarray:
    """Generate crisp woven cotton bedsheet texture in warm oatmeal-linen tones."""
    rng = np.random.default_rng(2083)
    idx = np.arange(size, dtype=np.float32)
    # Fine ~3.2px thread pitch (~0.9mm woven linen / heavy cotton)
    thread_freq = (2.0 * np.pi) / 3.4
    warp = 0.5 + 0.5 * np.sin(idx * thread_freq).reshape(1, size)
    weft = 0.5 + 0.5 * np.sin(idx * thread_freq).reshape(size, 1)

    # Basket-weave alternation so warp sits on top of weft every half cycle
    warp_phase = np.sin(idx * thread_freq * 0.5).reshape(1, size)
    weft_phase = np.sin(idx * thread_freq * 0.5).reshape(size, 1)
    weave = np.where(warp_phase * weft_phase >= 0, warp * 0.68 + weft * 0.32, weft * 0.68 + warp * 0.32)

    # Soft cotton slub irregularity & broad pillowy tonal variation
    slub_x = rng.normal(0.0, 1.0, size=(size // 6, size)).astype(np.float32)
    slub_x = cv2.resize(slub_x, (size, size), interpolation=cv2.INTER_LINEAR)
    slub_y = rng.normal(0.0, 1.0, size=(size, size // 6)).astype(np.float32)
    slub_y = cv2.resize(slub_y, (size, size), interpolation=cv2.INTER_LINEAR)

    macro = _periodic_fbm(size // 4, [(5, 0.6), (11, 0.4)], rng)
    macro_up = cv2.resize(macro, (size, size), interpolation=cv2.INTER_LINEAR)

    # Warm muted oat/cotton tone (contrasts naturally with bright ~235 paper)
    base = np.array([186.0, 180.0, 170.0], dtype=np.float32)
    img = np.empty((size, size, 3), dtype=np.float32)
    weave_delta = (weave - 0.5) * 9.5 + (slub_x + slub_y) * 2.1 + macro_up * 5.2
    img[:, :, 0] = base[0] + weave_delta * 1.02
    img[:, :, 1] = base[1] + weave_delta * 1.00
    img[:, :, 2] = base[2] + weave_delta * 0.96

    micro = rng.normal(0.0, 1.6, size=(size, size, 1)).astype(np.float32)
    img += micro
    return np.clip(img, 0.0, 255.0).astype(np.uint8)


def _build_hostel_table_matte(size: int = SURFACE_TEX_SIZE) -> np.ndarray:
    """Generate off-white/greyish-beige laminated study table with subtle speckle & wear."""
    rng = np.random.default_rng(3097)
    base = np.array([196.0, 191.0, 181.0], dtype=np.float32)

    cloud = _periodic_fbm(size // 4, [(5, 0.5), (12, 0.35), (28, 0.15)], rng)
    cloud_up = cv2.resize(cloud, (size, size), interpolation=cv2.INTER_LINEAR)

    # Subtle melamine speckle & matte surface micro-pebble
    pebble = rng.normal(0.0, 1.0, size=(size // 2, size // 2)).astype(np.float32)
    pebble_up = cv2.resize(pebble, (size, size), interpolation=cv2.INTER_LINEAR)
    fleck_noise = rng.uniform(0.0, 1.0, size=(size // 2, size // 2)).astype(np.float32)
    dark_flecks = cv2.resize((fleck_noise > 0.965).astype(np.float32), (size, size), interpolation=cv2.INTER_LINEAR)
    light_flecks = cv2.resize((fleck_noise < 0.025).astype(np.float32), (size, size), interpolation=cv2.INTER_LINEAR)

    img = np.empty((size, size, 3), dtype=np.float32)
    for c, mult in enumerate((1.02, 1.0, 0.97)):
        img[:, :, c] = (
            base[c]
            + cloud_up * 7.5 * mult
            + pebble_up * 3.1
            - dark_flecks * 14.0
            + light_flecks * 8.5
        )

    # Add 3 very faint hairline laminated surface scuffs
    img_u8 = np.clip(img, 0, 255).astype(np.uint8)
    for _ in range(4):
        x0 = int(rng.integers(100, size - 100))
        y0 = int(rng.integers(100, size - 100))
        ang = float(rng.uniform(0, np.pi))
        length = float(rng.uniform(90, 260))
        x1 = int(x0 + np.cos(ang) * length)
        y1 = int(y0 + np.sin(ang) * length)
        cv2.line(img_u8, (x0, y0), (x1, y1), (186, 181, 172), thickness=1, lineType=cv2.LINE_AA)

    blended = img * 0.72 + img_u8.astype(np.float32) * 0.28
    return np.clip(blended, 0.0, 255.0).astype(np.uint8)


def _build_dark_desk_mat(size: int = SURFACE_TEX_SIZE) -> np.ndarray:
    """Generate textured charcoal/slate desk mat with fine pebbled leather/felt grain."""
    rng = np.random.default_rng(4129)
    base = np.array([50.0, 54.0, 61.0], dtype=np.float32)

    macro = _periodic_fbm(size // 4, [(6, 0.6), (16, 0.4)], rng)
    macro_up = cv2.resize(macro, (size, size), interpolation=cv2.INTER_LINEAR)

    # Fine pebbled grain at ~2.5px scale
    pebble = rng.normal(0.0, 1.0, size=(size // 2, size // 2)).astype(np.float32)
    pebble_up = cv2.resize(pebble, (size, size), interpolation=cv2.INTER_CUBIC)
    fine = rng.normal(0.0, 1.0, size=(size, size)).astype(np.float32)

    # Subtle anisotropic woven undertone
    idx = np.arange(size, dtype=np.float32)
    weave = 0.5 * np.sin(idx * 1.45).reshape(1, size) + 0.5 * np.sin(idx * 1.45).reshape(size, 1)

    img = np.empty((size, size, 3), dtype=np.float32)
    delta = macro_up * 3.8 + pebble_up * 3.1 + weave * 1.6 + fine * 1.4
    img[:, :, 0] = base[0] + delta * 0.94
    img[:, :, 1] = base[1] + delta * 0.98
    img[:, :, 2] = base[2] + delta * 1.05
    return np.clip(img, 0.0, 255.0).astype(np.uint8)


_BUILDERS = {
    "study_desk_wood": _build_study_desk_wood,
    "bedsheet_fabric": _build_bedsheet_fabric,
    "hostel_table_matte": _build_hostel_table_matte,
    "dark_desk_mat": _build_dark_desk_mat,
}


def build_surface_texture(surface: SurfaceType, force: bool = False) -> Path:
    """Build and cache a procedural surface texture PNG on disk."""
    if surface not in _BUILDERS:
        raise ValueError(f"Unsupported surface backdrop: {surface}")
    SURFACE_TEXTURES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SURFACE_TEXTURES_DIR / f"{surface}.png"
    if out_path.exists() and not force:
        return out_path

    tex = _BUILDERS[surface](SURFACE_TEX_SIZE)
    Image.fromarray(tex, mode="RGB").save(out_path, format="PNG", optimize=True)
    return out_path


@lru_cache(maxsize=8)
def get_surface_texture(surface: SurfaceType) -> np.ndarray:
    """Load and cache the RGB uint8 surface texture in memory."""
    path = build_surface_texture(surface)
    return np.array(Image.open(path).convert("RGB"), dtype=np.uint8)


def build_all_surface_textures(force: bool = False) -> dict[str, str]:
    """Ensure all 4 surface backdrop PNGs exist on disk."""
    out: dict[str, str] = {}
    for surf in _BUILDERS:
        out[surf] = str(build_surface_texture(surf, force=force))
    return out
