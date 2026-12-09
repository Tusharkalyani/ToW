"""Physically grounded 7-stage 3D Desk Photo rendering engine (CPU vectorized NumPy + OpenCV)."""

from __future__ import annotations

import hashlib
import io
import math
from dataclasses import dataclass
from typing import Literal, Optional

import cv2
import numpy as np
from PIL import Image

from app.assets.surfaces import SURFACE_CATALOG, SurfaceType, get_surface_texture
from app.assets.surfaces.surface_builder import SURFACE_SPAN_MM

PosturePreset = Literal[
    "natural_wave",
    "bed_soft",
    "curled_edges",
    "notebook_curve",
    "folded_sheet",
]

LightingPreset = Literal[
    "study_lamp",
    "overhead_tube",
    "window_daylight",
    "dim_room",
]

AmbientDetailsMode = Literal["none", "subtle", "natural"]
CornerId = Literal["top_left", "top_right", "bottom_left", "bottom_right"]

_CORNER_UV: dict[CornerId, tuple[float, float]] = {
    "top_left": (0.0, 0.0),
    "top_right": (1.0, 0.0),
    "bottom_left": (0.0, 1.0),
    "bottom_right": (1.0, 1.0),
}

# Physical A4 dimensions in millimeters
A4_W_MM = 210.0
A4_H_MM = 297.0
A4_HALF_W = A4_W_MM * 0.5
A4_HALF_H = A4_H_MM * 0.5

# Preview & high-res output sizes preserving exact A4 aspect (1 : sqrt(2))
PREVIEW_OUT_SIZE = (990, 1400)   # 1400px long edge (< 0.8s target)
EXPORT_OUT_SIZE = (1980, 2800)   # 2800px long edge (< 2.5s target)

POSTURE_CATALOG: list[dict[str, str]] = [
    {"id": "natural_wave", "label": "Loose Wave", "description": "Gentle table waves & lightly lifted corner"},
    {"id": "bed_soft", "label": "Bed Sag", "description": "Broad soft undulations over mattress or blanket"},
    {"id": "curled_edges", "label": "Curled Corners", "description": "Pronounced upward corner curl & center belly lift"},
    {"id": "notebook_curve", "label": "Notebook", "description": "Binding spine gutter dip & stacked page edges"},
    {"id": "folded_sheet", "label": "Folded Crease", "description": "Soft mid-page horizontal fold line & natural tilt"},
]

LIGHTING_CATALOG: list[dict[str, str]] = [
    {"id": "study_lamp", "label": "Study Lamp", "description": "Warm directional desk lamp with gentle corner falloff"},
    {"id": "overhead_tube", "label": "Tubelight", "description": "Neutral-cool indoor overhead illumination"},
    {"id": "window_daylight", "label": "Daylight", "description": "Crisp directional side daylight from window"},
    {"id": "dim_room", "label": "Late Night", "description": "Dim warm room lighting with soft grain"},
]

AMBIENT_DETAILS_CATALOG: list[dict[str, str]] = [
    {"id": "none", "label": "Clean Surface", "description": "Pure desk or bedsheet backdrop with no extra props"},
    {"id": "subtle", "label": "Subtle Real Clutter", "description": "Occasional peeking sheet corner, pen tip, or soft hand cue"},
    {"id": "natural", "label": "Natural Student Desk", "description": "Richer desk margins with stacked sheet, pen edge & soft shadow"},
]


@dataclass(frozen=True)
class DeskPhotoConfig:
    """Parameters configuring the 7-stage physical smartphone photo renderer."""

    surface: SurfaceType = "study_desk_wood"
    posture: PosturePreset = "natural_wave"
    lighting: LightingPreset = "study_lamp"
    waviness: float = 0.55
    camera_angle: float = 0.45
    shadow_strength: float = 0.65
    phone_shadow: bool = False
    camera_realism: float = 0.60
    backside_ghosting: float = 0.35
    seed: int = 42
    unique_shot_per_page: bool = True
    ambient_details: AmbientDetailsMode = "none"
    page_index: int = 0
    session_seed: Optional[int] = None

    def cache_key(self) -> str:
        eff_idx = max(0, int(self.page_index)) if self.unique_shot_per_page else 0
        sess = int(self.session_seed) if self.session_seed is not None else int(self.seed)
        raw = (
            f"{self.surface}:{self.posture}:{self.lighting}:"
            f"{self.waviness:.2f}:{self.camera_angle:.2f}:{self.shadow_strength:.2f}:"
            f"{int(self.phone_shadow)}:{self.camera_realism:.2f}:{self.backside_ghosting:.2f}:"
            f"{int(self.unique_shot_per_page)}:{self.ambient_details}:{eff_idx}:{sess}:{self.seed}"
        )
        return hashlib.sha1(raw.encode("ascii")).hexdigest()[:14]


@dataclass(frozen=True)
class DeskPhotoShotParams:
    """Deterministic per-page camera, 3D paper, surface crop, lighting, and prop variation."""

    shot_seed: int
    page_index: int
    doc_seed: int
    unique_applied: bool

    # 1. Camera Pose Drift (within realistic handheld smartphone bounds)
    pitch_delta_deg: float
    yaw_delta_deg: float
    roll_delta_deg: float
    framing_margin_scale: float
    target_offset_x_mm: float
    target_offset_y_mm: float

    # 2. 3D Paper Geometry Drift
    wave_phase_1: float
    wave_phase_2: float
    wave_phase_3: float
    wave_freq_scale_1: float
    wave_freq_scale_2: float
    wave_ang_offset_rad: float
    primary_curl_corner: CornerId
    secondary_curl_corner: CornerId
    primary_curl_gain: float
    secondary_curl_gain: float
    center_bulge_mm: float
    spine_bend_gain: float
    notebook_arch_peak: float

    # 3. Surface Shift & Crop
    surface_shift_x_mm: float
    surface_shift_y_mm: float
    surface_rot_rad: float
    fabric_phase_1: float
    fabric_phase_2: float

    # 4. Subtle Lighting, Exposure & Shadow Drift
    session_light_side_x: float
    exposure_mult: float
    kelvin_shift: float
    light_azimuth_shift_deg: float
    light_elev_shift_mm: float
    shadow_softness_mult: float

    # 5. Optional Ambient Desk Details
    ambient_details: AmbientDetailsMode = "none"
    show_pen_prop: bool = False
    pen_corner: Literal["bottom_right", "top_right", "bottom_left"] = "bottom_right"
    pen_angle_deg: float = 28.0
    pen_edge_gap_mm: float = 10.5
    pen_along_frac: float = 0.65
    pen_variant: int = 0
    show_stacked_sheet: bool = False
    stack_shift_x_mm: float = 5.5
    stack_shift_y_mm: float = 4.2
    stack_rot_deg: float = 2.1
    show_hand_shadow: bool = False
    hand_shadow_x_frac: float = 0.56
    hand_shadow_strength: float = 0.11


def _derive_shot_seed(doc_seed: int, page_index: int) -> int:
    """Derive a reproducible 31-bit per-page seed via SHA-256."""
    payload = f"desk_shot_v1:{int(doc_seed)}:{max(0, int(page_index))}".encode("ascii")
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:4], "big") & 0x7FFFFFFF


def generate_page_shot_params(
    base_config: DeskPhotoConfig,
    page_index: int,
    doc_seed: int,
    session_seed: Optional[int] = None,
) -> DeskPhotoShotParams:
    """Generate deterministic, organically varied smartphone Desk Photo shot parameters per page."""
    eff_page_index = max(0, int(page_index)) if base_config.unique_shot_per_page else 0
    shot_seed = _derive_shot_seed(int(doc_seed), eff_page_index)
    rng = np.random.default_rng(shot_seed)

    # Keep primary room lamp/window direction cohesive across a multi-page session
    sess_anchor = int(session_seed) if session_seed is not None else int(doc_seed)
    sess_rng = np.random.default_rng(_derive_shot_seed(sess_anchor, 0))
    session_light_side_x = -1.0 if int(sess_rng.integers(0, 5)) != 0 else 1.0

    wave_phase_1 = float(rng.uniform(0.0, 2.0 * math.pi))
    wave_phase_2 = float(rng.uniform(0.0, 2.0 * math.pi))
    wave_phase_3 = float(rng.uniform(0.0, 2.0 * math.pi))
    fabric_phase_1 = float(rng.uniform(0.0, 2.0 * math.pi))
    fabric_phase_2 = float(rng.uniform(0.0, 2.0 * math.pi))

    corners: tuple[CornerId, ...] = ("top_left", "top_right", "bottom_left", "bottom_right")

    if base_config.unique_shot_per_page:
        pitch_delta_deg = float(rng.uniform(-3.5, 3.5))
        yaw_delta_deg = float(rng.uniform(-4.0, 4.0))
        roll_delta_deg = float(rng.uniform(-2.5, 2.5))
        framing_margin_scale = float(rng.uniform(0.96, 1.04))
        target_offset_x_mm = float(rng.uniform(-4.5, 4.5))
        target_offset_y_mm = float(rng.uniform(-5.2, 5.2))

        wave_freq_scale_1 = float(rng.uniform(0.82, 1.22))
        wave_freq_scale_2 = float(rng.uniform(0.82, 1.22))
        wave_ang_offset_rad = float(rng.uniform(-0.55, 0.55))
        c1_idx = int(rng.integers(0, 4))
        c2_idx = (c1_idx + int(rng.choice((1, 2, 3)))) % 4
        primary_curl_corner = corners[c1_idx]
        secondary_curl_corner = corners[c2_idx]
        primary_curl_gain = float(rng.uniform(0.75, 1.32))
        secondary_curl_gain = float(rng.uniform(0.55, 1.25))
        center_bulge_mm = float(rng.uniform(-1.6, 2.6))
        spine_bend_gain = float(rng.uniform(0.80, 1.24))
        notebook_arch_peak = float(rng.uniform(0.22, 0.31))

        surface_shift_x_mm = float(rng.uniform(-95.0, 95.0))
        surface_shift_y_mm = float(rng.uniform(-95.0, 95.0))
        surface_rot_rad = float(rng.uniform(-0.24, 0.24))

        exposure_mult = float(rng.uniform(0.96, 1.04))
        kelvin_shift = float(rng.uniform(-150.0, 150.0))
        light_azimuth_shift_deg = float(rng.uniform(-16.0, 16.0))
        light_elev_shift_mm = float(rng.uniform(-28.0, 28.0))
        shadow_softness_mult = float(rng.uniform(0.88, 1.18))
    else:
        pitch_delta_deg = 0.0
        yaw_delta_deg = 0.0
        roll_delta_deg = 0.0
        framing_margin_scale = 1.0
        target_offset_x_mm = 0.0
        target_offset_y_mm = 0.0

        wave_freq_scale_1 = 1.0
        wave_freq_scale_2 = 1.0
        wave_ang_offset_rad = 0.0
        primary_curl_corner = "bottom_right"
        secondary_curl_corner = "top_left"
        primary_curl_gain = 1.0
        secondary_curl_gain = 1.0
        center_bulge_mm = 0.0
        spine_bend_gain = 1.0
        notebook_arch_peak = 0.26

        surface_shift_x_mm = 0.0
        surface_shift_y_mm = 0.0
        surface_rot_rad = 0.0

        exposure_mult = 1.0
        kelvin_shift = 0.0
        light_azimuth_shift_deg = 0.0
        light_elev_shift_mm = 0.0
        shadow_softness_mult = 1.0

    # Optional Subtle Natural Desk Details (strictly in outer margins, never over handwriting)
    amb_mode: AmbientDetailsMode = base_config.ambient_details
    show_pen_prop = False
    show_stacked_sheet = False
    show_hand_shadow = False

    is_desk_surface = base_config.surface in ("study_desk_wood", "hostel_table_matte", "dark_desk_mat")
    if amb_mode == "subtle":
        show_stacked_sheet = base_config.posture != "notebook_curve" and float(rng.random()) < 0.60
        show_pen_prop = is_desk_surface and float(rng.random()) < 0.45
        show_hand_shadow = float(rng.random()) < 0.30
    elif amb_mode == "natural":
        show_stacked_sheet = base_config.posture != "notebook_curve" and float(rng.random()) < 0.85
        show_pen_prop = float(rng.random()) < (0.72 if is_desk_surface else 0.35)
        show_hand_shadow = float(rng.random()) < 0.50

    pen_corners: tuple[Literal["bottom_right", "top_right", "bottom_left"], ...] = (
        "bottom_right",
        "top_right",
        "bottom_left",
    )
    pen_corner = pen_corners[int(rng.integers(0, len(pen_corners)))]
    pen_angle_deg = float(rng.uniform(18.0, 44.0))
    pen_edge_gap_mm = float(rng.uniform(7.5, 13.5))
    pen_along_frac = float(rng.uniform(0.45, 0.85))
    pen_variant = int(rng.integers(0, 3))

    stack_dir_x = -1.0 if float(rng.random()) < 0.45 else 1.0
    stack_dir_y = -1.0 if float(rng.random()) < 0.40 else 1.0
    stack_shift_x_mm = stack_dir_x * float(rng.uniform(3.6, 8.2))
    stack_shift_y_mm = stack_dir_y * float(rng.uniform(3.2, 7.2))
    stack_rot_deg = float(rng.choice((-1.0, 1.0))) * float(rng.uniform(1.1, 3.4))

    hand_shadow_x_frac = float(rng.uniform(0.42, 0.72))
    hand_shadow_strength = float(rng.uniform(0.08, 0.11) if amb_mode == "subtle" else rng.uniform(0.11, 0.15))

    return DeskPhotoShotParams(
        shot_seed=shot_seed,
        page_index=eff_page_index,
        doc_seed=int(doc_seed),
        unique_applied=bool(base_config.unique_shot_per_page),
        pitch_delta_deg=pitch_delta_deg,
        yaw_delta_deg=yaw_delta_deg,
        roll_delta_deg=roll_delta_deg,
        framing_margin_scale=framing_margin_scale,
        target_offset_x_mm=target_offset_x_mm,
        target_offset_y_mm=target_offset_y_mm,
        wave_phase_1=wave_phase_1,
        wave_phase_2=wave_phase_2,
        wave_phase_3=wave_phase_3,
        wave_freq_scale_1=wave_freq_scale_1,
        wave_freq_scale_2=wave_freq_scale_2,
        wave_ang_offset_rad=wave_ang_offset_rad,
        primary_curl_corner=primary_curl_corner,
        secondary_curl_corner=secondary_curl_corner,
        primary_curl_gain=primary_curl_gain,
        secondary_curl_gain=secondary_curl_gain,
        center_bulge_mm=center_bulge_mm,
        spine_bend_gain=spine_bend_gain,
        notebook_arch_peak=notebook_arch_peak,
        surface_shift_x_mm=surface_shift_x_mm,
        surface_shift_y_mm=surface_shift_y_mm,
        surface_rot_rad=surface_rot_rad,
        fabric_phase_1=fabric_phase_1,
        fabric_phase_2=fabric_phase_2,
        session_light_side_x=session_light_side_x,
        exposure_mult=exposure_mult,
        kelvin_shift=kelvin_shift,
        light_azimuth_shift_deg=light_azimuth_shift_deg,
        light_elev_shift_mm=light_elev_shift_mm,
        shadow_softness_mult=shadow_softness_mult,
        ambient_details=amb_mode,
        show_pen_prop=show_pen_prop,
        pen_corner=pen_corner,
        pen_angle_deg=pen_angle_deg,
        pen_edge_gap_mm=pen_edge_gap_mm,
        pen_along_frac=pen_along_frac,
        pen_variant=pen_variant,
        show_stacked_sheet=show_stacked_sheet,
        stack_shift_x_mm=stack_shift_x_mm,
        stack_shift_y_mm=stack_shift_y_mm,
        stack_rot_deg=stack_rot_deg,
        show_hand_shadow=show_hand_shadow,
        hand_shadow_x_frac=hand_shadow_x_frac,
        hand_shadow_strength=hand_shadow_strength,
    )


@dataclass
class LightingRig:
    """3D directional/point light definition paired with room color temperature."""

    light_pos_mm: tuple[float, float, float]
    ambient: float
    diffuse: float
    specular: float
    falloff_strength: float
    tint_rgb: tuple[float, float, float]
    exposure: float
    shadow_cool_tint: tuple[float, float, float]
    dim_noise_boost: float


def _apply_kelvin_shift_rgb(
    base_tint: tuple[float, float, float],
    kelvin_shift: float,
) -> tuple[float, float, float]:
    """Convert subtle ±150K auto-white-balance drift into RGB gain multipliers."""
    k_norm = max(-1.2, min(1.2, float(kelvin_shift) / 150.0))
    return (
        base_tint[0] * (1.0 - 0.022 * k_norm),
        base_tint[1] * (1.0 + 0.002 * k_norm),
        base_tint[2] * (1.0 + 0.028 * k_norm),
    )


def _rotate_light_xy(x: float, y: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return (x * c - y * s, x * s + y * c)


def _build_lighting_rig(
    lighting: LightingPreset,
    rng: np.random.Generator,
    shot: DeskPhotoShotParams,
) -> LightingRig:
    side_x = shot.session_light_side_x
    jitter_x = float(rng.uniform(-16.0, 16.0))
    jitter_y = float(rng.uniform(-16.0, 16.0))

    if lighting == "study_lamp":
        bx, by, bz = side_x * 165.0 + jitter_x, -210.0 + jitter_y, 325.0
        base_tint = (1.035, 1.000, 0.915)
        base_exp = 1.00
        amb, diff, spec, falloff = 0.66, 0.46, 0.045, 0.22
        cool_tint, noise_b = (0.93, 0.95, 1.00), 1.0
    elif lighting == "overhead_tube":
        bx, by, bz = jitter_x * 1.4, -75.0 + jitter_y, 560.0
        base_tint = (0.975, 1.002, 1.035)
        base_exp = 1.01
        amb, diff, spec, falloff = 0.76, 0.31, 0.025, 0.09
        cool_tint, noise_b = (0.96, 0.97, 1.00), 0.85
    elif lighting == "window_daylight":
        bx, by, bz = side_x * 310.0 + jitter_x, -105.0 + jitter_y, 355.0
        base_tint = (0.985, 1.002, 1.045)
        base_exp = 1.02
        amb, diff, spec, falloff = 0.63, 0.52, 0.035, 0.18
        cool_tint, noise_b = (0.90, 0.94, 1.02), 0.85
    else:
        # "dim_room": late-night low-key warm desk ambiance
        bx, by, bz = -side_x * 140.0 + jitter_x, -185.0 + jitter_y, 280.0
        base_tint = (1.045, 0.970, 0.855)
        base_exp = 0.77
        amb, diff, spec, falloff = 0.54, 0.48, 0.040, 0.34
        cool_tint, noise_b = (0.91, 0.92, 0.98), 1.85

    lx_rot, ly_rot = _rotate_light_xy(bx, by, shot.light_azimuth_shift_deg)
    lz_shift = max(180.0, bz + shot.light_elev_shift_mm)
    return LightingRig(
        light_pos_mm=(lx_rot, ly_rot, lz_shift),
        ambient=amb,
        diffuse=diff,
        specular=spec,
        falloff_strength=falloff,
        tint_rgb=_apply_kelvin_shift_rgb(base_tint, shot.kelvin_shift),
        exposure=base_exp * shot.exposure_mult,
        shadow_cool_tint=cool_tint,
        dim_noise_boost=noise_b,
    )


# ---------------------------------------------------------------------------
# Stage 1: Real Paper Base & Subtle Imperfections (Pre-Warp)
# ---------------------------------------------------------------------------

def _prepare_paper_base(
    page_rgb: np.ndarray,
    config: DeskPhotoConfig,
    rng: np.random.Generator,
    is_preview: bool,
) -> np.ndarray:
    """Normalize paper reflectance (~225-242 RGB), soften ink edges, add bleed-through & fiber grain."""
    target_w = 1050 if is_preview else min(page_rgb.shape[1], 2000)
    if page_rgb.shape[1] != target_w:
        scale = target_w / float(page_rgb.shape[1])
        target_h = max(32, int(round(page_rgb.shape[0] * scale)))
        src = cv2.resize(page_rgb, (target_w, target_h), interpolation=cv2.INTER_AREA)
    else:
        src = page_rgb

    h, w = src.shape[:2]
    img_f = src.astype(np.float32)

    # 1a. Eliminate pure digital white (#FFFFFF): compress highlights smoothly into matte 225-235 range
    over = np.maximum(img_f - 196.0, 0.0)
    matte = np.minimum(img_f, 196.0) + over * (36.0 / 59.0)  # 255 -> 232.0
    luma = 0.299 * matte[:, :, 0] + 0.587 * matte[:, :, 1] + 0.114 * matte[:, :, 2]

    # 1b. Tiny 0.45-0.55px ink edge softening so strokes feel absorbed into paper fibers
    ink_darkness = np.clip((218.0 - luma) / 145.0, 0.0, 1.0)
    edge_zone = cv2.dilate((ink_darkness > 0.06).astype(np.float32), np.ones((3, 3), np.uint8), iterations=1)
    sigma_absorb = 0.44 if is_preview else 0.56
    blurred_ink = cv2.GaussianBlur(matte, (0, 0), sigmaX=sigma_absorb)
    edge_blend = (edge_zone * 0.62)[:, :, None]
    absorbed = matte * (1.0 - edge_blend) + blurred_ink * edge_blend

    # 1c. Faint back-side bleed-through / ruled-line ghosting (~2-4% opacity)
    ghost_amt = float(np.clip(config.backside_ghosting, 0.0, 1.0))
    if ghost_amt > 0.02:
        flipped = cv2.flip(ink_darkness, 1)
        shift_y = int(round(h * 0.018))
        shift_x = int(round(w * 0.014))
        M_ghost = np.float32([[1.0, 0.0, shift_x], [0.0, 1.0, shift_y]])
        ghost_shifted = cv2.warpAffine(flipped, M_ghost, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
        ghost_blur = cv2.GaussianBlur(ghost_shifted, (0, 0), sigmaX=max(1.8, w * 0.0024))
        # Subtle back-side ink bleed opacity strictly within ~2-3.8%
        bleed_opacity = 0.036 * ghost_amt
        absorbed *= (1.0 - ghost_blur * bleed_opacity)[:, :, None]

    # 1d. High-frequency matte cellulose paper fiber grain multiplied over BOTH paper and ink
    low_var = cv2.resize(
        rng.normal(0.0, 1.0, size=(12, 9)).astype(np.float32),
        (w, h),
        interpolation=cv2.INTER_CUBIC,
    )
    mid_fiber = cv2.resize(
        rng.normal(0.0, 1.0, size=(max(64, h // 4), max(48, w // 4))).astype(np.float32),
        (w, h),
        interpolation=cv2.INTER_LINEAR,
    )
    fine_fiber = cv2.resize(
        rng.normal(0.0, 1.0, size=(max(128, h // 2), max(96, w // 2))).astype(np.float32),
        (w, h),
        interpolation=cv2.INTER_LINEAR,
    )
    # Subtle warm/cool fiber micro-tint
    grain_scalar = 1.0 + low_var * 0.009 + mid_fiber * 0.008 + fine_fiber * 0.009
    grain_rgb = np.empty((h, w, 3), dtype=np.float32)
    grain_rgb[:, :, 0] = grain_scalar + low_var * 0.0025
    grain_rgb[:, :, 1] = grain_scalar
    grain_rgb[:, :, 2] = grain_scalar - low_var * 0.0030

    return np.clip(absorbed * grain_rgb, 0.0, 255.0)


# ---------------------------------------------------------------------------
# Stage 2: 3D Paper Heightfield Z(x, y) in Millimeters
# ---------------------------------------------------------------------------

def _corner_lift(
    u: np.ndarray,
    v: np.ndarray,
    corner: CornerId,
    radius: float,
    power: float,
    height_mm: float,
) -> np.ndarray:
    cx, cy = _CORNER_UV[corner]
    dist = np.sqrt(((u - cx) * 1.04) ** 2 + ((v - cy) * 1.22) ** 2)
    return np.power(np.clip(1.0 - dist / radius, 0.0, 1.0), power) * height_mm


def _build_heightfield_mm(
    shape_hw: tuple[int, int],
    config: DeskPhotoConfig,
    rng: np.random.Generator,
    shot: DeskPhotoShotParams,
) -> tuple[np.ndarray, float]:
    """Generate smooth C^2 physical 3D elevation Z(x, y) in mm and optional stack thickness."""
    h, w = shape_hw
    gh = max(140, h // 3)
    gw = max(100, w // 3)

    u = np.linspace(0.0, 1.0, gw, dtype=np.float32).reshape(1, gw)
    v = np.linspace(0.0, 1.0, gh, dtype=np.float32).reshape(gh, 1)
    uc = u - 0.5
    vc = v - 0.5

    wav = float(np.clip(config.waviness, 0.0, 1.0))
    amp = 0.14 + 1.35 * wav
    stack_mm = 0.0

    p1 = shot.wave_phase_1
    p2 = shot.wave_phase_2
    p3 = shot.wave_phase_3
    f1 = shot.wave_freq_scale_1
    f2 = shot.wave_freq_scale_2

    if config.posture == "natural_wave":
        # Low-frequency multi-octave smooth waves + visible upward lift at 1-2 varied corners
        ang1 = 0.15 + shot.wave_ang_offset_rad
        ang2 = ang1 + 1.35 + 0.35 * math.sin(p2)
        r1 = uc * math.cos(ang1) + vc * math.sin(ang1)
        r2 = uc * math.cos(ang2) + vc * math.sin(ang2)

        z = (
            2.6 * np.sin(r1 * (5.6 * f1) + p1)
            + 1.65 * np.cos(r2 * (8.0 * f2) + p2)
            + 0.85 * np.sin((uc - vc) * 9.8 + p3)
            + shot.center_bulge_mm * np.cos(uc * math.pi * 0.92) * np.cos(vc * math.pi * 0.86)
        ) * amp

        curl1 = _corner_lift(u, v, shot.primary_curl_corner, 0.47, 2.15, 11.5 * amp * shot.primary_curl_gain)
        curl2 = _corner_lift(u, v, shot.secondary_curl_corner, 0.39, 2.20, 5.6 * amp * shot.secondary_curl_gain)
        z = z + curl1 + curl2

    elif config.posture == "bed_soft":
        # Broad undulating mattress/blanket contour underneath + soft edge droop & subtle corner tilt
        ang = shot.wave_ang_offset_rad * 1.1
        t_axis = uc * math.cos(ang) + vc * math.sin(ang)
        o_axis = -uc * math.sin(ang) + vc * math.cos(ang)

        broad_sag = (-6.8 + shot.center_bulge_mm * 0.9) * np.exp(-((uc * 1.28) ** 2 + (vc * 1.10) ** 2) * 2.0)
        mattress_roll = (
            5.6 * np.sin(t_axis * (4.4 * f1) + p1)
            + 3.6 * np.cos(o_axis * (3.5 * f2) + p2)
            + 1.8 * np.sin((uc * 0.7 + vc * 0.9) * 6.8 + p3)
        )
        edge_droop = -3.2 * (np.power(np.abs(uc) * 2.0, 2.5) + 0.75 * np.power(np.abs(vc) * 2.0, 2.7))
        corner_lift = _corner_lift(u, v, shot.primary_curl_corner, 0.42, 2.1, 4.2 * amp * shot.primary_curl_gain)
        z = (broad_sag + mattress_roll + edge_droop) * amp + corner_lift

    elif config.posture == "curled_edges":
        # Pronounced corner curls shifting naturally across pages + gentle belly lift
        other_corners: list[CornerId] = [
            c for c in ("top_left", "top_right", "bottom_left", "bottom_right")
            if c not in (shot.primary_curl_corner, shot.secondary_curl_corner)
        ]
        third_corner = other_corners[0]
        curl1 = _corner_lift(u, v, shot.primary_curl_corner, 0.50, 2.10, 13.8 * amp * shot.primary_curl_gain)
        curl2 = _corner_lift(u, v, shot.secondary_curl_corner, 0.45, 2.15, 10.5 * amp * shot.secondary_curl_gain)
        curl3 = _corner_lift(u, v, third_corner, 0.34, 2.20, 4.8 * amp)
        belly = (2.8 + shot.center_bulge_mm * 0.85) * amp * np.cos(uc * math.pi * 0.85) * np.cos(vc * math.pi * 0.75)
        ripple = 0.95 * amp * np.sin(u * (6.5 * f1) + p1) * np.cos(v * (5.2 * f2) + p2)
        z = curl1 + curl2 + curl3 + belly + ripple

    elif config.posture == "notebook_curve":
        # Open notebook right page: steep C^inf gutter dip on left (u=0), smooth arch peaking ~26%, flattening right
        stack_mm = (4.6 + 3.2 * wav) * (0.90 + 0.20 * (shot.spine_bend_gain - 0.8) / 0.44)
        spine_dip = stack_mm * (1.0 - 0.86 * np.exp(-u / 0.095))
        u_peak = shot.notebook_arch_peak
        t_arch = u / u_peak
        smooth_arch = (4.8 + 4.4 * wav) * shot.spine_bend_gain * t_arch * np.exp(1.0 - t_arch)
        vert_flex = (1.15 * amp) * np.cos(vc * math.pi * (1.10 * f1) + p1 * 0.45) * (0.35 + 0.65 * u)
        right_corner: CornerId = "top_right" if shot.primary_curl_corner in ("top_left", "top_right") else "bottom_right"
        edge_lift = _corner_lift(u, v, right_corner, 0.40, 2.2, 3.0 * amp * shot.primary_curl_gain)
        z = spine_dip + smooth_arch + vert_flex + edge_lift

    elif config.posture == "folded_sheet":
        # Subtle horizontal mid-page fold line: two subtly pitched halves meeting at a soft V-ridge
        v_fold = 0.50 + (0.022 * math.sin(p1) if shot.unique_applied else 0.0)
        slope_tilt = 0.022 * math.cos(p2) if shot.unique_applied else 0.0
        d = v - (v_fold + slope_tilt * uc) + 0.0025 * np.sin(u * (8.0 * f1) + p1)
        abs_hinge = np.sqrt(d * d + 0.0065 * 0.0065)

        crease_tent = (11.5 * amp) * np.exp(-abs_hinge / 0.42)
        sharp_crease = (1.8 * amp) * np.exp(-((d / 0.011) ** 2))
        half_asymm = (4.2 * amp) * np.clip(-d, 0.0, 0.6)
        mild_wave = (0.9 * amp) * np.sin(u * (5.6 * f1) + p2) * np.cos(v * (4.0 * f2) + p3)
        corner_lift = _corner_lift(u, v, shot.primary_curl_corner, 0.39, 2.1, 3.8 * amp * shot.primary_curl_gain)
        z = crease_tent + sharp_crease + half_asymm + mild_wave + corner_lift

    else:
        raise ValueError(f"Unsupported paper posture: {config.posture}")

    if config.posture != "notebook_curve":
        z = z - float(np.min(z))
    else:
        z = np.maximum(z, 0.35)

    # Upsample cleanly and apply C^2 Gaussian smooth so surface normals never stair-step
    z_up = cv2.resize(z.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    sigma_z = max(3.0, w * 0.0048 if config.posture != "folded_sheet" else w * 0.0032)
    z_smooth = cv2.GaussianBlur(z_up, (0, 0), sigmaX=sigma_z)
    if config.posture != "notebook_curve":
        z_smooth = np.maximum(z_smooth - float(np.min(z_smooth)), 0.0)
    return z_smooth, stack_mm


# ---------------------------------------------------------------------------
# Stage 3: Physically Coupled 3D Shading (Normals from the Same Heightfield)
# ---------------------------------------------------------------------------

def _apply_3d_shading(
    paper_f: np.ndarray,
    z_mm: np.ndarray,
    rig: LightingRig,
    config: DeskPhotoConfig,
) -> np.ndarray:
    """Compute surface normals N = normalize(-dz/dx, -dz/dy, 1) and shade paper + ink together."""
    h, w = paper_f.shape[:2]
    dx_mm = A4_W_MM / float(w)
    dy_mm = A4_H_MM / float(h)

    dz_dy, dz_dx = np.gradient(z_mm, dy_mm, dx_mm)
    denom = np.sqrt(dz_dx * dz_dx + dz_dy * dz_dy + 1.0)
    nx = -dz_dx / denom
    ny = -dz_dy / denom
    nz = 1.0 / denom

    # World coordinates on sheet (X in [-105, 105], Y in [-148.5, 148.5])
    xs = np.linspace(-A4_HALF_W, A4_HALF_W, w, dtype=np.float32).reshape(1, w)
    ys = np.linspace(-A4_HALF_H, A4_HALF_H, h, dtype=np.float32).reshape(h, 1)

    lx0, ly0, lz0 = rig.light_pos_mm
    vx = lx0 - xs
    vy = ly0 - ys
    vz = lz0 - z_mm
    dist2 = vx * vx + vy * vy + vz * vz
    inv_dist = 1.0 / np.sqrt(np.maximum(dist2, 1.0))
    lx = vx * inv_dist
    ly = vy * inv_dist
    lz = vz * inv_dist

    ndotl = np.clip(nx * lx + ny * ly + nz * lz, 0.0, 1.0)

    # Center normalization so brightness sits around baseline regardless of lamp angle
    dist2_center = lx0 * lx0 + ly0 * ly0 + lz0 * lz0
    falloff_raw = np.power(dist2_center / np.maximum(dist2, 1.0), 0.72)
    falloff = 1.0 + (falloff_raw - 1.0) * rig.falloff_strength

    flat_ndotl_center = lz0 / math.sqrt(dist2_center)
    norm_ref = rig.ambient + rig.diffuse * flat_ndotl_center
    diffuse_term = (rig.ambient + rig.diffuse * ndotl) / max(norm_ref, 0.25)

    # Subtle matte paper directional sheen along grazing highlights
    vz_cam = 410.0 - z_mm
    cx_dir = -xs
    cy_dir = -ys
    c_inv = 1.0 / np.sqrt(cx_dir * cx_dir + cy_dir * cy_dir + vz_cam * vz_cam)
    hx = lx + cx_dir * c_inv
    hy = ly + cy_dir * c_inv
    hz = lz + vz_cam * c_inv
    h_inv = 1.0 / np.sqrt(np.maximum(hx * hx + hy * hy + hz * hz, 1e-6))
    ndoth = np.clip((nx * hx + ny * hy + nz * hz) * h_inv, 0.0, 1.0)
    spec_term = rig.specular * np.power(ndoth, 10.0)

    # Concavity / spine gutter self-occlusion for natural crease & binding shadows
    lap = cv2.Laplacian(z_mm, cv2.CV_32F, ksize=5)
    concave_ao = np.clip(lap * 0.045, 0.0, 0.14)
    if config.posture == "notebook_curve":
        u_grid = np.linspace(0.0, 1.0, w, dtype=np.float32).reshape(1, w)
        spine_shadow = 0.26 * np.exp(-u_grid / 0.055)
        concave_ao = np.clip(concave_ao + spine_shadow, 0.0, 0.34)

    total_light = diffuse_term * falloff * (1.0 - concave_ao)
    # Apply multiplicative shading across ENTIRE sheet (paper + ink) + additive micro-sheen
    shaded = paper_f * total_light[:, :, None] + spec_term[:, :, None] * 215.0
    return np.clip(shaded, 0.0, 255.0)


# ---------------------------------------------------------------------------
# Stage 4: True 3D Smartphone Pinhole Camera Projection via cv2.remap
# ---------------------------------------------------------------------------

def _build_camera_frame(
    z_mm: np.ndarray,
    out_w: int,
    out_h: int,
    config: DeskPhotoConfig,
    shot: DeskPhotoShotParams,
) -> dict[str, np.ndarray | float | tuple[float, float, float]]:
    """Solve camera framing and vectorized ray-heightfield intersection for cv2.remap."""
    h_p, w_p = z_mm.shape
    ca = float(np.clip(config.camera_angle, 0.0, 1.0))

    # Handheld smartphone angles: base tilt + organic per-page pose drift (±3.5° pitch, ±4° yaw, ±2.5° roll)
    pitch_deg = max(0.4, 3.8 + ca * 14.5 + shot.pitch_delta_deg)
    yaw_deg = shot.yaw_delta_deg
    roll_deg = shot.roll_delta_deg

    pitch = math.radians(pitch_deg)
    yaw = math.radians(yaw_deg)
    roll = math.radians(roll_deg)

    # Orthonormal camera basis looking toward desk (-Z), pitch rotating camera backward toward +Y
    # so bottom of page is closer to lens than top of page.
    fwd = np.array([0.0, -math.sin(pitch), -math.cos(pitch)], dtype=np.float64)
    right = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    down = np.array([0.0, math.cos(pitch), -math.sin(pitch)], dtype=np.float64)

    # Apply subtle yaw around world Z
    cz, sz = math.cos(yaw), math.sin(yaw)
    Rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    fwd = Rz @ fwd
    right = Rz @ right
    down = Rz @ down

    # Apply subtle roll in image plane
    cr, sr = math.cos(roll), math.sin(roll)
    right_r = right * cr + down * sr
    down_r = -right * sr + down * cr
    right, down = right_r, down_r

    f_px = 1.16 * float(out_h)  # ~27mm eq smartphone main lens
    cx0 = out_w * 0.5
    cy0 = out_h * 0.5

    # Closed-form 8-point auto-framing on the tilted 3D page bounds
    sample_pts = np.array(
        [
            [-A4_HALF_W, -A4_HALF_H, float(z_mm[0, 0])],
            [A4_HALF_W, -A4_HALF_H, float(z_mm[0, -1])],
            [A4_HALF_W, A4_HALF_H, float(z_mm[-1, -1])],
            [-A4_HALF_W, A4_HALF_H, float(z_mm[-1, 0])],
            [0.0, -A4_HALF_H, float(z_mm[0, w_p // 2])],
            [0.0, A4_HALF_H, float(z_mm[-1, w_p // 2])],
            [-A4_HALF_W, 0.0, float(z_mm[h_p // 2, 0])],
            [A4_HALF_W, 0.0, float(z_mm[h_p // 2, -1])],
        ],
        dtype=np.float64,
    )

    z_mid = float(np.median(z_mm))
    cam_dist = 420.0
    target = np.array([0.0, 0.0, z_mid], dtype=np.float64)
    fill_w = 0.85 * shot.framing_margin_scale
    fill_h = 0.84 * shot.framing_margin_scale

    for _ in range(3):
        cam_pos = target - fwd * cam_dist
        rel = sample_pts - cam_pos[None, :]
        zc = rel @ fwd
        xc = rel @ right
        yc = rel @ down
        u_proj = cx0 + f_px * (xc / np.maximum(zc, 10.0))
        v_proj = cy0 + f_px * (yc / np.maximum(zc, 10.0))

        span_w = float(np.max(u_proj) - np.min(u_proj))
        span_h = float(np.max(v_proj) - np.min(v_proj))
        # Target sheet spanning ~84% (±4%) so curved borders + shadow show cleanly without clipping
        ratio = max(span_w / (out_w * fill_w), span_h / (out_h * fill_h))
        cam_dist *= ratio

        # Center projected bounding box gracefully inside viewport
        err_u = (0.5 * (float(np.max(u_proj)) + float(np.min(u_proj))) - cx0) * (cam_dist / f_px)
        err_v = (0.5 * (float(np.max(v_proj)) + float(np.min(v_proj))) - cy0) * (cam_dist / f_px)
        target = target + right * err_u + down * err_v
        target[2] = z_mid

    # Apply subtle handheld framing offset after centering so consecutive pages aren't frozen identically
    target = target + right * shot.target_offset_x_mm + down * shot.target_offset_y_mm
    target[2] = z_mid
    cam_pos = target - fwd * cam_dist

    # Build normalized ray grid (H_out, W_out, 3)
    px = ((np.arange(out_w, dtype=np.float32) - float(cx0)) / float(f_px)).reshape(1, out_w)
    py = ((np.arange(out_h, dtype=np.float32) - float(cy0)) / float(f_px)).reshape(out_h, 1)

    rx = float(fwd[0]) + px * float(right[0]) + py * float(down[0])
    ry = float(fwd[1]) + px * float(right[1]) + py * float(down[1])
    rz = np.minimum(float(fwd[2]) + px * float(right[2]) + py * float(down[2]), -0.05)

    # Exact desk-plane (Z=0) intersection for surface backdrop & shadow ray origin
    t_desk = (-float(cam_pos[2])) / rz
    x_desk = float(cam_pos[0]) + t_desk * rx
    y_desk = float(cam_pos[1]) + t_desk * ry

    # Fixed-point ray-heightfield intersection (solve on <=1050px grid, then refine 1 exact full-res step)
    sx = float(w_p - 1) / A4_W_MM
    sy = float(h_p - 1) / A4_H_MM
    if out_w > 1200:
        sw_g, sh_g = out_w // 2, out_h // 2
        px_g = ((np.linspace(0.0, out_w - 1.0, sw_g, dtype=np.float32) - float(cx0)) / float(f_px)).reshape(1, sw_g)
        py_g = ((np.linspace(0.0, out_h - 1.0, sh_g, dtype=np.float32) - float(cy0)) / float(f_px)).reshape(sh_g, 1)
        rx_g = float(fwd[0]) + px_g * float(right[0]) + py_g * float(down[0])
        ry_g = float(fwd[1]) + px_g * float(right[1]) + py_g * float(down[1])
        rz_g = np.minimum(float(fwd[2]) + px_g * float(right[2]) + py_g * float(down[2]), -0.05)
        z_g = np.full((sh_g, sw_g), z_mid, dtype=np.float32)
        for _ in range(5):
            t_cur = (z_g - float(cam_pos[2])) / rz_g
            xh = float(cam_pos[0]) + t_cur * rx_g
            yh = float(cam_pos[1]) + t_cur * ry_g
            z_g = cv2.remap(
                z_mm,
                (xh + A4_HALF_W) * sx,
                (yh + A4_HALF_H) * sy,
                cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            )
        z_est = cv2.resize(z_g, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
    else:
        z_est = np.full((out_h, out_w), z_mid, dtype=np.float32)
        for _ in range(5):
            t_cur = (z_est - float(cam_pos[2])) / rz
            xh = float(cam_pos[0]) + t_cur * rx
            yh = float(cam_pos[1]) + t_cur * ry
            map_u = (xh + A4_HALF_W) * sx
            map_v = (yh + A4_HALF_H) * sy
            z_est = cv2.remap(z_mm, map_u, map_v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    t_hit = (z_est - float(cam_pos[2])) / rz
    x_hit = float(cam_pos[0]) + t_hit * rx
    y_hit = float(cam_pos[1]) + t_hit * ry

    map_u_final = (x_hit + A4_HALF_W) * sx
    map_v_final = (y_hit + A4_HALF_H) * sy

    # World mm per pixel footprint for crisp curved boundary AA
    grad_x = np.abs(np.gradient(x_hit, axis=1))
    grad_y = np.abs(np.gradient(y_hit, axis=0))
    px_mm = np.maximum(0.5 * (grad_x + grad_y), 0.08)

    return {
        "cam_pos": (float(cam_pos[0]), float(cam_pos[1]), float(cam_pos[2])),
        "pitch_rad": pitch,
        "x_desk": x_desk,
        "y_desk": y_desk,
        "x_hit": x_hit,
        "y_hit": y_hit,
        "z_hit": z_est,
        "rx": rx,
        "ry": ry,
        "rz": rz,
        "t_hit": t_hit,
        "map_u": map_u_final,
        "map_v": map_v_final,
        "px_mm": px_mm,
        "focus_t": float(np.median(t_hit)),
    }


def _project_paper_and_rim(
    paper_shaded: np.ndarray,
    cam: dict[str, object],
    rig: LightingRig,
    stack_mm: float,
    z_mm: np.ndarray,
) -> dict[str, np.ndarray]:
    """Warp shaded 3D paper via cv2.remap(..., INTER_CUBIC) + edge rim highlight + notebook stack."""
    map_u = cam["map_u"]  # type: ignore[assignment]
    map_v = cam["map_v"]  # type: ignore[assignment]
    x_hit = cam["x_hit"]  # type: ignore[assignment]
    y_hit = cam["y_hit"]  # type: ignore[assignment]
    z_hit = cam["z_hit"]  # type: ignore[assignment]
    px_mm = cam["px_mm"]  # type: ignore[assignment]

    warped = cv2.remap(
        paper_shaded.astype(np.float32),
        map_u,
        map_v,
        cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )

    dx_out = np.abs(x_hit) - A4_HALF_W
    dy_out = np.abs(y_hit) - A4_HALF_H
    edge_dist_mm = np.maximum(dx_out, dy_out)

    # Anti-aliased curved border coverage
    alpha_paper = np.clip(0.5 - edge_dist_mm / px_mm, 0.0, 1.0)

    # Subtle 1-2px bright/dark edge thickness rim where light catches paper border
    rim_band = np.clip(1.0 - np.abs(edge_dist_mm) / (px_mm * 1.35), 0.0, 1.0)
    lx0, ly0, _ = rig.light_pos_mm
    is_horiz_edge = np.abs(dy_out) > np.abs(dx_out)
    out_nx = np.where(is_horiz_edge, 0.0, np.sign(x_hit))
    out_ny = np.where(is_horiz_edge, np.sign(y_hit), 0.0)
    l_len = math.hypot(lx0, ly0) + 1e-6
    edge_lit = (out_nx * lx0 + out_ny * ly0) / l_len
    warped = np.clip(warped + (rim_band * (4.0 + 7.5 * edge_lit))[:, :, None], 0.0, 255.0)

    # Stacked pages edge thickness for notebook_curve along right & bottom outer edges
    stack_alpha = np.zeros_like(alpha_paper)
    stack_rgb = np.zeros_like(warped)
    if stack_mm > 0.5:
        splay_r = max(2.2, stack_mm * 0.42)
        splay_b = max(1.8, stack_mm * 0.34)
        in_right_stack = (dx_out > 0.0) & (dx_out <= splay_r) & (dy_out <= splay_b * 0.6)
        in_bottom_stack = (dy_out > 0.0) & (dy_out <= splay_b) & (x_hit >= -A4_HALF_W + 4.0) & (dx_out <= splay_r * 0.6)
        side_dist = np.where(in_right_stack & (~in_bottom_stack), dx_out / splay_r, np.where(in_bottom_stack, dy_out / splay_b, 2.0))
        if float(np.min(side_dist)) <= 1.0:
            # Fine horizontal page-leaf layers stepped outward beneath the open top page
            leaf_phase = np.maximum(np.where(in_right_stack, dx_out, 0.0), np.where(in_bottom_stack, dy_out, 0.0))
            strata = 0.5 + 0.5 * np.sin((leaf_phase / 0.34) * 2.0 * math.pi)
            depth_fade = np.clip(1.0 - side_dist * 0.22, 0.72, 1.0)
            edge_dir_shade = np.where(in_right_stack, 0.86 if lx0 < 0 else 0.96, 0.78 if ly0 < 0 else 0.90)
            edge_tint = (204.0 + 22.0 * strata) * depth_fade * edge_dir_shade
            stack_rgb[:, :, 0] = edge_tint * 1.01
            stack_rgb[:, :, 1] = edge_tint * 0.99
            stack_rgb[:, :, 2] = edge_tint * 0.94
            spine_taper = np.where(in_bottom_stack & (~in_right_stack), np.clip((x_hit + A4_HALF_W) / 24.0, 0.0, 1.0), 1.0)
            raw_sa = np.clip((1.0 - side_dist) / 0.22, 0.0, 1.0) * spine_taper
            stack_alpha = np.clip(raw_sa * (1.0 - alpha_paper), 0.0, 1.0)

    return {
        "warped_paper": warped,
        "alpha_paper": alpha_paper,
        "stack_rgb": stack_rgb,
        "stack_alpha": stack_alpha,
    }


# ---------------------------------------------------------------------------
# Stage 5: Surface Backdrops & Height-Driven Shadow Physics
# ---------------------------------------------------------------------------

def _draw_stacked_sheet_edge(
    desk_base: np.ndarray,
    x_desk: np.ndarray,
    y_desk: np.ndarray,
    shot: DeskPhotoShotParams,
    px_mm_avg: float,
) -> np.ndarray:
    """Render a faint secondary sheet corner/edge peeking slightly beneath the active A4 page."""
    ang = math.radians(shot.stack_rot_deg)
    ca_s, sa_s = math.cos(ang), math.sin(ang)
    dx = x_desk - shot.stack_shift_x_mm
    dy = y_desk - shot.stack_shift_y_mm
    xu = dx * ca_s + dy * sa_s
    yu = -dx * sa_s + dy * ca_s

    d_under = np.maximum(np.abs(xu) - A4_HALF_W, np.abs(yu) - A4_HALF_H)
    active_sheet_mask = np.maximum(np.abs(x_desk) - A4_HALF_W, np.abs(y_desk) - A4_HALF_H) < -0.5

    # Only evaluate pixels near the peeking margin outside the active footprint
    near_mask = (d_under <= 6.0) & (~active_sheet_mask)
    if not bool(np.any(near_mask)):
        return desk_base

    out = desk_base.copy()
    # Soft contact shadow cast onto the desk just outside the under-sheet
    under_shad = np.exp(-np.clip(d_under, 0.0, 5.5) / 1.05) * (d_under > -0.4) * 0.24
    out *= (1.0 - under_shad[:, :, None])

    # Subtle shaded off-white secondary paper edge (dimmed slightly under top page)
    sheet_cov = np.clip(0.5 - d_under / max(px_mm_avg, 0.12), 0.0, 1.0)
    sheet_cov = np.where(active_sheet_mask, 0.0, sheet_cov)
    d_active = np.maximum(np.abs(x_desk) - A4_HALF_W, np.abs(y_desk) - A4_HALF_H)
    seam_shade = np.clip(0.84 + 0.14 * (d_active / 7.5), 0.80, 0.96)
    under_rgb = np.array([216.0, 213.0, 205.0], dtype=np.float32).reshape(1, 1, 3) * seam_shade[:, :, None]
    a_u = sheet_cov[:, :, None]
    return out * (1.0 - a_u) + under_rgb * a_u


def _draw_margin_pen_prop(
    desk_lit: np.ndarray,
    x_desk: np.ndarray,
    y_desk: np.ndarray,
    rig: LightingRig,
    shot: DeskPhotoShotParams,
    px_mm_avg: float,
) -> np.ndarray:
    """Render a subtle out-of-focus ballpoint pen resting strictly in the outer desk margin."""
    out_h, out_w = desk_lit.shape[:2]
    ang_deg = shot.pen_angle_deg
    if shot.pen_corner == "bottom_right":
        tip_x = A4_HALF_W + shot.pen_edge_gap_mm
        tip_y = 68.0 + shot.pen_along_frac * 65.0
        dir_x, dir_y = math.sin(math.radians(ang_deg)), math.cos(math.radians(ang_deg))
    elif shot.pen_corner == "top_right":
        tip_x = A4_HALF_W + shot.pen_edge_gap_mm
        tip_y = -(62.0 + shot.pen_along_frac * 68.0)
        dir_x, dir_y = math.sin(math.radians(ang_deg)), -math.cos(math.radians(ang_deg))
    else:
        # "bottom_left"
        tip_x = -(A4_HALF_W + shot.pen_edge_gap_mm)
        tip_y = 70.0 + shot.pen_along_frac * 65.0
        dir_x, dir_y = -math.sin(math.radians(ang_deg)), math.cos(math.radians(ang_deg))

    pen_len_mm = 115.0
    end_x = tip_x + dir_x * pen_len_mm
    end_y = tip_y + dir_y * pen_len_mm

    # Restrict work to the minimal bounding ROI around the pen segment + shadow
    pad_mm = 18.0
    min_x, max_x = min(tip_x, end_x) - pad_mm, max(tip_x, end_x) + pad_mm
    min_y, max_y = min(tip_y, end_y) - pad_mm, max(tip_y, end_y) + pad_mm
    roi_mask = (x_desk >= min_x) & (x_desk <= max_x) & (y_desk >= min_y) & (y_desk <= max_y)
    ys_idx, xs_idx = np.where(roi_mask)
    if len(ys_idx) == 0:
        return desk_lit

    y0, y1 = int(ys_idx.min()), int(ys_idx.max()) + 1
    x0, x1 = int(xs_idx.min()), int(xs_idx.max()) + 1
    xr = x_desk[y0:y1, x0:x1]
    yr = y_desk[y0:y1, x0:x1]

    # Never paint inside or within 2.5mm of the A4 paper bounds
    d_sheet = np.maximum(np.abs(xr) - A4_HALF_W, np.abs(yr) - A4_HALF_H)
    outer_only = np.clip((d_sheet - 2.5) / max(px_mm_avg, 0.15), 0.0, 1.0)

    # Local pen frame: s along pen axis from tip (0 -> pen_len), t perpendicular
    vx = xr - tip_x
    vy = yr - tip_y
    s = vx * dir_x + vy * dir_y
    perp_x, perp_y = -dir_y, dir_x
    t = vx * perp_x + vy * perp_y

    # Pen radius profile: 0.45mm nib -> 1.6mm metal tip -> 4.1mm cylindrical barrel
    radius_mm = np.where(
        s < 2.4,
        0.45 + 0.55 * np.clip(s / 2.4, 0.0, 1.0),
        np.where(s < 16.5, 1.6 + 2.5 * np.clip((s - 2.4) / 14.1, 0.0, 1.0), 4.1),
    )
    in_len = (s >= 0.0) & (s <= pen_len_mm)
    pen_cov = np.where(in_len, np.clip(0.5 - (np.abs(t) - radius_mm) / max(px_mm_avg * 1.1, 0.2), 0.0, 1.0), 0.0)
    pen_cov *= outer_only

    # Soft cast shadow onto desk opposite primary light vector
    lx0, ly0, lz0 = rig.light_pos_mm
    shad_off_x = -lx0 / max(lz0, 140.0) * 4.5
    shad_off_y = -ly0 / max(lz0, 140.0) * 4.5
    svx = (xr - shad_off_x) - tip_x
    svy = (yr - shad_off_y) - tip_y
    ss = svx * dir_x + svy * dir_y
    st = svx * perp_x + svy * perp_y
    shad_r = radius_mm + 2.4
    shad_raw = np.where(
        (ss >= -1.0) & (ss <= pen_len_mm),
        np.clip(1.0 - np.abs(st) / np.maximum(shad_r, 1.0), 0.0, 1.0),
        0.0,
    )
    k_sh = max(5, int(round((out_w / 990.0) * 15)) | 1)
    shad_soft = cv2.GaussianBlur(shad_raw.astype(np.float32), (k_sh, k_sh), 0) * outer_only * 0.42

    # Cylindrical barrel & metal tip shading
    if shot.pen_variant == 0:
        barrel_col = np.array([34.0, 56.0, 114.0], dtype=np.float32)
    elif shot.pen_variant == 1:
        barrel_col = np.array([42.0, 44.0, 50.0], dtype=np.float32)
    else:
        barrel_col = np.array([62.0, 88.0, 82.0], dtype=np.float32)
    tip_col = np.array([162.0, 166.0, 174.0], dtype=np.float32)
    nib_col = np.array([48.0, 50.0, 56.0], dtype=np.float32)

    t_norm = np.clip(t / np.maximum(radius_mm, 0.5), -1.0, 1.0)
    l_len = math.hypot(lx0, ly0) + 1e-6
    light_perp = (perp_x * lx0 + perp_y * ly0) / l_len
    cyl_shade = 0.72 + 0.30 * np.sqrt(np.maximum(1.0 - t_norm * t_norm, 0.0)) + 0.14 * t_norm * light_perp
    spec_band = np.exp(-(((t_norm - 0.35 * light_perp) / 0.22) ** 2)) * 34.0

    is_nib = (s < 2.4)[:, :, None]
    is_cone = ((s >= 2.4) & (s < 14.5))[:, :, None]
    base_pen = np.where(is_nib, nib_col, np.where(is_cone, tip_col, barrel_col))
    pen_rgb = np.clip(base_pen * cyl_shade[:, :, None] + spec_band[:, :, None], 0.0, 255.0)

    # Apply subtle optical defocus to both shadow and pen edge (peripheral DoF)
    blur_sigma = max(1.1, 2.0 * (out_w / 990.0))
    roi_out = desk_lit[y0:y1, x0:x1].copy()
    roi_with_shad = roi_out * (1.0 - shad_soft[:, :, None])
    pen_cov_blur = cv2.GaussianBlur(pen_cov.astype(np.float32), (0, 0), sigmaX=blur_sigma)
    pen_rgb_blur = cv2.GaussianBlur(pen_rgb.astype(np.float32), (0, 0), sigmaX=blur_sigma)
    roi_final = roi_with_shad * (1.0 - pen_cov_blur[:, :, None]) + pen_rgb_blur * pen_cov_blur[:, :, None]

    out = desk_lit.copy()
    out[y0:y1, x0:x1] = np.clip(roi_final, 0.0, 255.0)
    return out


def _render_surface_and_shadows(
    cam: dict[str, object],
    z_mm: np.ndarray,
    rig: LightingRig,
    config: DeskPhotoConfig,
    shot: DeskPhotoShotParams,
    paper_proj: dict[str, np.ndarray],
) -> np.ndarray:
    """Project 3D desk backdrop onto Z=0 and cast Z-driven variable penumbra + contact AO shadow."""
    x_desk = cam["x_desk"]  # type: ignore[assignment]
    y_desk = cam["y_desk"]  # type: ignore[assignment]
    px_mm = cam["px_mm"]    # type: ignore[assignment]
    out_h, out_w = x_desk.shape
    h_p, w_p = z_mm.shape

    # 5a. Map surface texture cleanly in world desk (X_desk, Y_desk) coordinates with per-page crop & rotation
    tex = get_surface_texture(config.surface).astype(np.float32)
    tex_s = tex.shape[0]
    desk_angle = shot.surface_rot_rad
    off_x = shot.surface_shift_x_mm
    off_y = shot.surface_shift_y_mm

    ca_d, sa_d = math.cos(desk_angle), math.sin(desk_angle)
    xr = (x_desk + off_x) * ca_d - (y_desk + off_y) * sa_d
    yr = (x_desk + off_x) * sa_d + (y_desk + off_y) * ca_d

    tex_scale = float(tex_s) / SURFACE_SPAN_MM
    map_tx = xr * tex_scale + (tex_s * 0.5)
    map_ty = yr * tex_scale + (tex_s * 0.5)
    desk_base = cv2.remap(tex, map_tx, map_ty, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)

    # Extra 3D cloth drape shading on bedsheet_fabric so mattress folds surround the page naturally
    if config.surface == "bedsheet_fabric":
        ph_b1 = shot.fabric_phase_1
        ph_b2 = shot.fabric_phase_2
        fold_wave = (
            0.095 * np.sin((xr * 0.032 + yr * 0.022) + ph_b1)
            + 0.068 * np.cos((yr * 0.027 - xr * 0.015) + ph_b2)
            + 0.032 * np.sin((xr * 0.068 - yr * 0.045) + ph_b1 * 0.5)
        )
        desk_base *= (1.0 + fold_wave)[:, :, None]

    # Optional faint stacked sheet peeking underneath active page (receives active page shadow!)
    px_mm_avg = float(np.median(px_mm))
    if shot.show_stacked_sheet:
        desk_base = _draw_stacked_sheet_edge(desk_base, x_desk, y_desk, shot, px_mm_avg)

    # Match directional lamp falloff across the surface backdrop
    lx0, ly0, lz0 = rig.light_pos_mm
    dvx = lx0 - x_desk
    dvy = ly0 - y_desk
    dvz = lz0
    d_dist2 = dvx * dvx + dvy * dvy + dvz * dvz
    d_ref2 = lx0 * lx0 + ly0 * ly0 + lz0 * lz0
    d_falloff = 1.0 + (np.power(d_ref2 / np.maximum(d_dist2, 1.0), 0.72) - 1.0) * (rig.falloff_strength * 1.08)
    desk_lit = desk_base * d_falloff[:, :, None]

    # Optional out-of-focus pen resting in outer desk margin
    if shot.show_pen_prop:
        desk_lit = _draw_margin_pen_prop(desk_lit, x_desk, y_desk, rig, shot, px_mm_avg)

    # 5b. Height-Driven Cast Shadow (solve smooth cast shadow on <=1050px grid for fast full-res export)
    shadow_str = float(np.clip(config.shadow_strength, 0.0, 1.0))
    if shadow_str > 0.01:
        sx = float(w_p - 1) / A4_W_MM
        sy = float(h_p - 1) / A4_H_MM

        if out_w > 1200:
            sh_w, sh_h = out_w // 2, out_h // 2
            xd_s = cv2.resize(x_desk, (sh_w, sh_h), interpolation=cv2.INTER_AREA)
            yd_s = cv2.resize(y_desk, (sh_w, sh_h), interpolation=cv2.INTER_AREA)
            lsx = (lx0 - xd_s) / max(lz0, 80.0)
            lsy = (ly0 - yd_s) / max(lz0, 80.0)
        else:
            sh_w, sh_h = out_w, out_h
            xd_s, yd_s = x_desk, y_desk
            lsx = dvx / max(lz0, 80.0)
            lsy = dvy / max(lz0, 80.0)

        xs = xd_s.copy()
        ys = yd_s.copy()
        z_occ = np.zeros_like(xd_s)

        # 3 vectorized iterations solve intersection with lifted paper edge Z(X_s, Y_s)
        for _ in range(3):
            u_idx = (xs + A4_HALF_W) * sx
            v_idx = (ys + A4_HALF_H) * sy
            z_occ = cv2.remap(z_mm, u_idx, v_idx, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            xs = xd_s + z_occ * lsx
            ys = yd_s + z_occ * lsy

        d_shad = np.maximum(np.abs(xs) - A4_HALF_W, np.abs(ys) - A4_HALF_H)

        # Variable penumbra width proportional to Z curl height off table & per-page softness
        penumbra_mm = (0.45 + z_occ * (0.48 + 0.25 * shadow_str)) * shot.shadow_softness_mult
        raw_t = np.clip(0.5 - d_shad / np.maximum(penumbra_mm, 0.25), 0.0, 1.0)
        shad_sd = raw_t * raw_t * (3.0 - 2.0 * raw_t)

        # Multi-band Gaussian pyramid for natural wide bounce under lifted corners
        k_small = max(3, int(round(sh_w * 0.005)) | 1)
        k_wide = max(11, int(round(sh_w * 0.030 * shot.shadow_softness_mult)) | 1)
        shad_near = cv2.GaussianBlur(shad_sd, (k_small, k_small), 0)
        ds_w, ds_h = max(64, sh_w // 4), max(64, sh_h // 4)
        shad_ds = cv2.resize(shad_sd, (ds_w, ds_h), interpolation=cv2.INTER_AREA)
        k_ds = max(5, int(round(k_wide * 0.25)) | 1)
        shad_far = cv2.resize(
            cv2.GaussianBlur(shad_ds, (k_ds, k_ds), 0),
            (sh_w, sh_h),
            interpolation=cv2.INTER_LINEAR,
        )

        # Height weight: near 0mm -> tight contact shadow; higher mm -> soft diffused wide penumbra
        h_weight = np.clip(z_occ / 10.5, 0.0, 1.0)
        shad_field = shad_near * (1.0 - 0.68 * h_weight) + shad_far * (0.68 * h_weight)

        # Tight dark ambient occlusion seam right where Z_occ is close to desk
        d_edge_desk = np.maximum(np.abs(xd_s) - A4_HALF_W, np.abs(yd_s) - A4_HALF_H)
        ao_contact = np.exp(-np.clip(d_edge_desk, 0.0, 6.0) / 0.95) * np.exp(-z_occ / 3.2) * (d_edge_desk > -1.0)

        # Shadows spread thinner as paper lifts off table, while touching seams stay darker & crisp
        surface_gain = 1.15 if config.surface in ("study_desk_wood", "hostel_table_matte", "bedsheet_fabric") else 1.28
        drop_opacity = np.clip((0.40 - 0.14 * h_weight) * shad_field + 0.30 * ao_contact, 0.0, 0.72) * shadow_str * surface_gain
        if sh_w != out_w:
            drop_opacity = cv2.resize(drop_opacity, (out_w, out_h), interpolation=cv2.INTER_LINEAR)

        cool = np.array(rig.shadow_cool_tint, dtype=np.float32).reshape(1, 1, 3)
        shadow_mul = (1.0 - drop_opacity[:, :, None]) + drop_opacity[:, :, None] * (cool - 1.0) * 0.22
        desk_lit = desk_lit * np.clip(shadow_mul, 0.18, 1.0)

    # Composite stacked notebook edges, then warped curved sheet
    scene = desk_lit
    stack_a = paper_proj["stack_alpha"][:, :, None]
    if float(np.max(stack_a)) > 0.01:
        scene = scene * (1.0 - stack_a) + paper_proj["stack_rgb"] * stack_a

    p_a = paper_proj["alpha_paper"][:, :, None]
    scene = scene * (1.0 - p_a) + paper_proj["warped_paper"] * p_a
    return np.clip(scene, 0.0, 255.0)


# ---------------------------------------------------------------------------
# Stage 6: Natural Room Lighting & Subtle Phone/Hand Shadow Cue
# ---------------------------------------------------------------------------

def _apply_room_lighting_and_cues(
    scene_f: np.ndarray,
    rig: LightingRig,
    config: DeskPhotoConfig,
    shot: DeskPhotoShotParams,
) -> np.ndarray:
    """Apply cohesive indoor white-balance tint, exposure, and optional bottom phone/hand shadow."""
    out = scene_f * (np.array(rig.tint_rgb, dtype=np.float32).reshape(1, 1, 3) * rig.exposure)

    if config.phone_shadow or shot.show_hand_shadow:
        h, w = out.shape[:2]
        # Compute soft hand/phone bottom silhouette on downsampled grid for <1ms runtime even at 3000px
        sw_p, sh_p = 180, max(180, int(round(180 * (h / float(w)))))
        cx_frac = shot.hand_shadow_x_frac
        y_norm = np.linspace(0.0, 1.0, sh_p, dtype=np.float32).reshape(sh_p, 1)
        x_norm = np.linspace(0.0, 1.0, sw_p, dtype=np.float32).reshape(1, sw_p)
        dist_center = np.abs((x_norm - cx_frac) - 0.12 * (1.0 - y_norm))
        half_span = 0.22 + 0.14 * np.clip((y_norm - 0.65) / 0.35, 0.0, 1.0)
        horz_mask = np.clip(1.0 - np.maximum(dist_center - half_span, 0.0) / 0.18, 0.0, 1.0)
        vert_start = 0.68 if config.phone_shadow else 0.72
        vert_mask = np.clip((y_norm - vert_start) / (1.0 - vert_start - 0.04), 0.0, 1.0)
        sigma_s = max(5.0, sw_p * (0.048 if config.phone_shadow else 0.062))
        sil_s = cv2.GaussianBlur(horz_mask * vert_mask, (0, 0), sigmaX=sigma_s)
        sil = cv2.resize(sil_s, (w, h), interpolation=cv2.INTER_LINEAR)
        strength = 0.16 if config.phone_shadow else shot.hand_shadow_strength
        mul_vec = np.array([strength, strength * 0.94, strength * 0.75], dtype=np.float32).reshape(1, 1, 3)
        phone_mul = 1.0 - sil[:, :, None] * mul_vec
        out = out * phone_mul

    return np.clip(out, 0.0, 255.0)


# ---------------------------------------------------------------------------
# Stage 7: Smartphone Camera Optics & Post-Sensor ISP Pipeline
# ---------------------------------------------------------------------------

def _apply_camera_optics(
    scene_f: np.ndarray,
    cam: dict[str, object],
    rig: LightingRig,
    config: DeskPhotoConfig,
    rng: np.random.Generator,
) -> np.ndarray:
    """Apply tilt-plane DoF, wide-angle barrel lens warp, shadow ISO noise, vignette & ISP curve."""
    realism = float(np.clip(config.camera_realism, 0.0, 1.0))
    if realism <= 0.01:
        return np.clip(scene_f, 0.0, 255.0).astype(np.uint8)

    h, w = scene_f.shape[:2]
    ca = float(np.clip(config.camera_angle, 0.0, 1.0))

    # 7a. Angle-aware Tilt-Plane Depth of Field (center band sharp, upper/lower edges gently soft)
    y_norm = np.linspace(-1.0, 1.0, h, dtype=np.float32).reshape(h, 1)
    x_norm = np.linspace(-1.0, 1.0, w, dtype=np.float32).reshape(1, w)
    # Use world focus-plane depth mismatch + edge distance so center handwriting stays sharp
    band_dist = np.clip((np.abs(y_norm) - 0.22) / 0.72, 0.0, 1.0)
    corner_dist = np.clip((np.sqrt(x_norm * x_norm + y_norm * y_norm) - 0.65) / 0.75, 0.0, 1.0)
    dof_weight = np.clip(band_dist * (0.28 + 0.72 * ca) + corner_dist * 0.40, 0.0, 1.0) * realism

    scale_px = w / 990.0
    dof_sigma = (0.52 + 0.95 * realism) * scale_px
    if w > 1200:
        half_blur = cv2.GaussianBlur(
            cv2.resize(scene_f, (w // 2, h // 2), interpolation=cv2.INTER_AREA),
            (0, 0),
            sigmaX=max(0.45, dof_sigma * 0.5),
        )
        blurred_dof = cv2.resize(half_blur, (w, h), interpolation=cv2.INTER_LINEAR)
    else:
        blurred_dof = cv2.GaussianBlur(scene_f, (0, 0), sigmaX=max(0.45, dof_sigma))
    opt = scene_f * (1.0 - dof_weight[:, :, None]) + blurred_dof * dof_weight[:, :, None]

    # 7b. Subtle wide-angle smartphone barrel distortion (k1 in -0.015 .. -0.028)
    k1 = -0.026 * realism
    r2 = x_norm * x_norm + y_norm * y_norm
    radial_factor = 1.0 + k1 * r2
    map_bx = ((x_norm * radial_factor) * 0.5 + 0.5) * float(w - 1)
    map_by = ((y_norm * radial_factor) * 0.5 + 0.5) * float(h - 1)
    opt = cv2.remap(opt, map_bx, map_by, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    # 7c. Optical lens vignette (subtle corner darkening)
    vign_strength = 0.11 * realism + (0.04 if config.lighting == "dim_room" else 0.0)
    vign = 1.0 - vign_strength * np.clip(r2 * 0.78, 0.0, 1.3)
    opt *= vign[:, :, None]

    # 7d. Shadow-weighted ISO sensor micro-noise (luminance + milder chroma)
    luma = 0.299 * opt[:, :, 0] + 0.587 * opt[:, :, 1] + 0.114 * opt[:, :, 2]
    shadow_w = np.clip((185.0 - luma) / 145.0, 0.18, 1.0)
    iso_sigma = (1.6 + 2.4 * realism) * rig.dim_noise_boost
    luma_noise = rng.normal(0.0, iso_sigma, size=(h, w)).astype(np.float32) * shadow_w
    chroma_noise = cv2.resize(
        rng.normal(0.0, iso_sigma * 0.42, size=(max(64, h // 2), max(64, w // 2), 3)).astype(np.float32),
        (w, h),
        interpolation=cv2.INTER_LINEAR,
    ) * shadow_w[:, :, None]
    opt += luma_noise[:, :, None] + chroma_noise

    # 7e. Smartphone ISP gentle S-curve & highlight protection (no blown flat digital white)
    norm = np.clip(opt / 255.0, 0.0, 1.0)
    s_amp = 0.028 * realism
    curved = np.clip(norm - s_amp * np.sin(2.0 * math.pi * norm), 0.0, 1.0)
    # Soft highlight roll-off above 0.93
    over_hi = np.maximum(curved - 0.93, 0.0)
    curved = np.minimum(curved, 0.93) + over_hi * 0.72
    out_u8 = np.clip(curved * 255.0, 0.0, 255.0).astype(np.uint8)

    # 7f. Subtle JPEG compression realism pass (Q 87..92) to eliminate synthetic PNG smoothness
    if realism > 0.18:
        q = int(round(93 - 6 * realism))
        buf = io.BytesIO()
        Image.fromarray(out_u8, mode="RGB").save(buf, format="JPEG", quality=q, subsampling=1)
        buf.seek(0)
        out_u8 = np.array(Image.open(buf).convert("RGB"), dtype=np.uint8)

    return out_u8


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------

def render_desk_photo(
    page_rgb: np.ndarray,
    config: Optional[DeskPhotoConfig] = None,
    preview: bool = True,
    page_index: Optional[int] = None,
    doc_seed: Optional[int] = None,
    shot_params: Optional[DeskPhotoShotParams] = None,
) -> np.ndarray:
    """
    Non-destructively render an A4 page into a physically realistic smartphone Desk Photo.

    Runs strictly in physical order:
      1. Matte paper reflectance, edge ink absorption, bleed-through & fiber grain
      2. 3D paper heightfield Z(x, y) in mm
      3. Normals N = normalize(-dz/dx, -dz/dy, 1) & directional lighting on paper + ink
      4. Pinhole camera projection via cv2.remap + rim highlight + notebook stack
      5. Z-driven cast shadow / contact AO + 3D perspective surface backdrop (+ outer-margin details)
      6. Indoor room light temperature, auto-exposure drift & optional phone/hand shadow
      7. Smartphone tilt-DoF, barrel distortion, shadow ISO noise, vignette & ISP curve
    """
    cfg = config or DeskPhotoConfig()
    eff_page_index = cfg.page_index if page_index is None else int(page_index)
    eff_doc_seed = cfg.seed if doc_seed is None else int(doc_seed)
    shot = shot_params or generate_page_shot_params(
        cfg,
        page_index=eff_page_index,
        doc_seed=eff_doc_seed,
        session_seed=cfg.session_seed,
    )
    rng = np.random.default_rng(shot.shot_seed)
    rig = _build_lighting_rig(cfg.lighting, rng, shot)

    out_w, out_h = PREVIEW_OUT_SIZE if preview else EXPORT_OUT_SIZE

    # Stage 1: Real Paper Base & Pre-Warp Imperfections
    paper_f = _prepare_paper_base(page_rgb, cfg, rng, is_preview=preview)

    # Stage 2: 3D Paper Heightfield Z(x, y) in Millimeters
    z_mm, stack_mm = _build_heightfield_mm(paper_f.shape[:2], cfg, rng, shot)

    # Stage 3: Physically Coupled 3D Shading (Paper + Ink Together)
    paper_shaded = _apply_3d_shading(paper_f, z_mm, rig, cfg)

    # Stage 4: True 3D Smartphone Camera Projection (cv2.remap)
    cam = _build_camera_frame(z_mm, out_w, out_h, cfg, shot)
    paper_proj = _project_paper_and_rim(paper_shaded, cam, rig, stack_mm, z_mm)

    # Stage 5: Height-Driven Shadow Physics & World-Space Surface Backdrop
    scene_f = _render_surface_and_shadows(cam, z_mm, rig, cfg, shot, paper_proj)

    # Stage 6: Natural Room Lighting & Subtle Environmental Cues
    scene_lit = _apply_room_lighting_and_cues(scene_f, rig, cfg, shot)

    # Stage 7: Authentic Smartphone Camera Optics & Post-Sensor Pipeline
    return _apply_camera_optics(scene_lit, cam, rig, cfg, rng)


def get_desk_photo_catalog() -> dict[str, list[dict[str, str]]]:
    """Return surface, posture, lighting, and ambient detail preset metadata for API/UI."""
    return {
        "surfaces": SURFACE_CATALOG,
        "postures": POSTURE_CATALOG,
        "lightings": LIGHTING_CATALOG,
        "ambient_details": AMBIENT_DETAILS_CATALOG,
    }
