"""Computer vision pipeline for handwriting reference analysis, ink sampling, and glyph extraction."""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import shutil
import statistics
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

import cv2
import numpy as np
import pymupdf as fitz
from PIL import Image, ImageOps

from app.assets.asset_builder import (
    CAL_FIDUCIAL_CENTERS,
    CAL_FIDUCIAL_SIZE,
    CAL_H,
    CAL_PAGE_ARUCO_IDS,
    CAL_W,
    CALIBRATION_GLYPHS,
    get_calibration_grid_spec,
    get_legacy_v1_grid_spec,
)
from app.config import STYLES_DIR, Settings, get_settings
from app.models.schemas import HandwritingStyleProfile

logger = logging.getLogger(__name__)

_XHEIGHT_CHARS = set("acemnorsuvwxz")
_ASCENDER_CHARS = set("bdfhkltABCDEFGHIJKLMNOPQRSTUVWXYZ")
_DESCENDER_CHARS = set("gjpqy")
_PUNCT_SMALL = set(".,:;!?'\"-*~`^_=+")


def _compute_bleed_rgb(ink_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Derive soft outer edge ink-bleed RGB (slightly lighter, desaturated feather color)."""
    return tuple(int(np.clip(c + (255 - c) * 0.34, 0, 245)) for c in ink_rgb)  # type: ignore[return-value]


@dataclass
class GlyphTemplate:
    """Extracted or synthesized character glyph template with baseline anchoring."""

    char: str
    alpha: np.ndarray            # float32 [H, W] in [0, 1]
    intensity: np.ndarray        # float32 [H, W] in [0, 1] (stroke darkness/pressure profile)
    baseline_offset: float       # (y_bottom - baseline_y) / ref_x_height (+ means descender below baseline)
    height_ratio: float          # H / ref_x_height
    width_ratio: float           # W / ref_x_height
    source: Literal["calibration", "freeform_aligned", "synthesized", "dataset"] = "calibration"


@dataclass
class ExtractedStyleData:
    """Full in-memory style bundle stored per style_id."""

    profile: HandwritingStyleProfile
    glyph_bank: dict[str, list[GlyphTemplate]] = field(default_factory=dict)
    word_samples: dict[str, GlyphTemplate] = field(default_factory=dict)
    ink_texture_patch: Optional[np.ndarray] = None
    fallback_font_hint: str = "natural_cursive"


class StyleStore:
    """Bounded LRU store of analyzed handwriting styles with disk persistence."""

    def __init__(self, max_items: int = 32) -> None:
        self._items: OrderedDict[str, ExtractedStyleData] = OrderedDict()
        self.max_items = max_items

    def _save_to_disk(self, style_data: ExtractedStyleData) -> None:
        sid = style_data.profile.style_id
        if sid.startswith("preset_"):
            return
        try:
            sdir = STYLES_DIR / sid
            sdir.mkdir(parents=True, exist_ok=True)
            (sdir / "profile.json").write_text(
                style_data.profile.model_dump_json(indent=2), encoding="utf-8"
            )
            arrays: dict[str, np.ndarray] = {}
            manifest: dict[str, Any] = {
                "fallback_font_hint": style_data.fallback_font_hint,
                "glyphs": {},
                "words": {},
                "has_ink_patch": style_data.ink_texture_patch is not None,
            }
            if style_data.ink_texture_patch is not None:
                arrays["ink_patch"] = style_data.ink_texture_patch
            for ch, variants in style_data.glyph_bank.items():
                v_meta = []
                for vi, tmpl in enumerate(variants):
                    key_a = f"g_{len(arrays)}_a"
                    key_i = f"g_{len(arrays)}_i"
                    arrays[key_a] = tmpl.alpha
                    arrays[key_i] = tmpl.intensity
                    v_meta.append(
                        {
                            "a": key_a,
                            "i": key_i,
                            "baseline_offset": tmpl.baseline_offset,
                            "height_ratio": tmpl.height_ratio,
                            "width_ratio": tmpl.width_ratio,
                            "source": tmpl.source,
                        }
                    )
                manifest["glyphs"][ch] = v_meta
            for w_str, tmpl in style_data.word_samples.items():
                key_a = f"w_{len(arrays)}_a"
                key_i = f"w_{len(arrays)}_i"
                arrays[key_a] = tmpl.alpha
                arrays[key_i] = tmpl.intensity
                manifest["words"][w_str] = {
                    "a": key_a,
                    "i": key_i,
                    "baseline_offset": tmpl.baseline_offset,
                    "height_ratio": tmpl.height_ratio,
                    "width_ratio": tmpl.width_ratio,
                    "source": tmpl.source,
                }
            (sdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            np.savez_compressed(sdir / "glyphs.npz", **arrays)
        except Exception as exc:
            logger.warning("Failed to persist style %s to disk: %s", sid, exc)

    def _load_from_disk(self, style_id: str) -> Optional[ExtractedStyleData]:
        sdir = STYLES_DIR / style_id
        prof_path = sdir / "profile.json"
        man_path = sdir / "manifest.json"
        npz_path = sdir / "glyphs.npz"
        if not (prof_path.exists() and man_path.exists() and npz_path.exists()):
            return None
        try:
            profile = HandwritingStyleProfile.model_validate_json(prof_path.read_text(encoding="utf-8"))
            manifest = json.loads(man_path.read_text(encoding="utf-8"))
            with np.load(npz_path) as data:
                ink_patch = data["ink_patch"] if manifest.get("has_ink_patch") and "ink_patch" in data else None
                glyph_bank: dict[str, list[GlyphTemplate]] = {}
                for ch, v_list in manifest.get("glyphs", {}).items():
                    glyph_bank[ch] = [
                        GlyphTemplate(
                            char=ch,
                            alpha=data[item["a"]].astype(np.float32),
                            intensity=data[item["i"]].astype(np.float32),
                            baseline_offset=float(item["baseline_offset"]),
                            height_ratio=float(item["height_ratio"]),
                            width_ratio=float(item["width_ratio"]),
                            source=item.get("source", "calibration"),
                        )
                        for item in v_list
                    ]
                word_samples: dict[str, GlyphTemplate] = {}
                for w_str, item in manifest.get("words", {}).items():
                    word_samples[w_str] = GlyphTemplate(
                        char=w_str,
                        alpha=data[item["a"]].astype(np.float32),
                        intensity=data[item["i"]].astype(np.float32),
                        baseline_offset=float(item["baseline_offset"]),
                        height_ratio=float(item["height_ratio"]),
                        width_ratio=float(item["width_ratio"]),
                        source=item.get("source", "calibration"),
                    )
            return ExtractedStyleData(
                profile=profile,
                glyph_bank=glyph_bank,
                word_samples=word_samples,
                ink_texture_patch=ink_patch,
                fallback_font_hint=manifest.get("fallback_font_hint", "natural_cursive"),
            )
        except Exception as exc:
            logger.warning("Failed to reload style %s from disk: %s", style_id, exc)
            return None

    def put(self, style_data: ExtractedStyleData) -> None:
        sid = style_data.profile.style_id
        if sid in self._items:
            self._items.move_to_end(sid)
        self._items[sid] = style_data
        self._save_to_disk(style_data)
        while len(self._items) > self.max_items:
            self._items.popitem(last=False)

    def get(self, style_id: str) -> Optional[ExtractedStyleData]:
        item = self._items.get(style_id)
        if item is not None:
            self._items.move_to_end(style_id)
            return item
        loaded = self._load_from_disk(style_id)
        if loaded is not None:
            self._items[style_id] = loaded
            return loaded
        return None

    def prune_disk_cache(self, max_styles: Optional[int] = None) -> int:
        """Delete oldest on-disk style directories beyond max_styles across restarts."""
        limit = self.max_items if max_styles is None else max(1, int(max_styles))
        if not STYLES_DIR.exists():
            return 0
        try:
            style_dirs = [
                d for d in STYLES_DIR.iterdir() if d.is_dir() and not d.name.startswith("preset_")
            ]
            style_dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
        except Exception as exc:
            logger.warning("Could not scan STYLES_DIR for pruning: %s", exc)
            return 0

        removed = 0
        for stale_dir in style_dirs[limit:]:
            try:
                shutil.rmtree(stale_dir, ignore_errors=True)
                self._items.pop(stale_dir.name, None)
                removed += 1
            except Exception as exc:
                logger.warning("Could not prune old style dir %s: %s", stale_dir.name, exc)
        return removed


_STYLE_STORE = StyleStore(max_items=get_settings().max_cached_styles)


def get_style_store() -> StyleStore:
    return _STYLE_STORE


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 points consistently as [top-left, top-right, bottom-left, bottom-right]."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    diff = pts[:, 1] - pts[:, 0]
    tl = pts[int(np.argmin(s))]
    br = pts[int(np.argmax(s))]
    tr = pts[int(np.argmin(diff))]
    bl = pts[int(np.argmax(diff))]
    return np.array([tl, tr, bl, br], dtype=np.float32)


def _detect_aruco_calibration_page(rgb: np.ndarray) -> Optional[tuple[int, np.ndarray]]:
    """Detect page 1 (IDs 0-3) or page 2 (IDs 4-7) ArUco markers and warp to canonical CAL_W x CAL_H."""
    if not hasattr(cv2, "aruco"):
        return None
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(aruco_dict, params)

    corners, ids, _ = detector.detectMarkers(gray)
    if ids is None or len(ids) < 2:
        # Retry after illumination normalization in case of uneven smartphone shadow
        h, w = gray.shape[:2]
        sigma = max(21.0, min(w, h) / 18.0)
        bg = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), sigmaX=sigma)
        norm = np.clip(255.0 - np.clip(bg - gray.astype(np.float32), 0.0, 255.0), 0.0, 255.0).astype(np.uint8)
        corners, ids, _ = detector.detectMarkers(norm)

    if ids is None or len(ids) < 2:
        return None

    detected_map: dict[int, np.ndarray] = {}
    for c, mid in zip(corners, ids.flatten()):
        detected_map[int(mid)] = np.asarray(c[0], dtype=np.float32).reshape(4, 2)

    best_page: Optional[int] = None
    best_matches: list[tuple[int, int]] = []
    for p_num, page_ids in CAL_PAGE_ARUCO_IDS.items():
        matches = [(slot_idx, m_id) for slot_idx, m_id in enumerate(page_ids) if m_id in detected_map]
        if len(matches) > len(best_matches):
            best_matches = matches
            best_page = p_num

    if best_page is None or len(best_matches) < 2:
        return None

    half = CAL_FIDUCIAL_SIZE // 2
    src_pts: list[np.ndarray] = []
    dst_pts: list[np.ndarray] = []
    for slot_idx, m_id in best_matches:
        cx, cy = CAL_FIDUCIAL_CENTERS[slot_idx]
        x0 = float(cx - half) - 0.5
        y0 = float(cy - half) - 0.5
        x1 = x0 + float(CAL_FIDUCIAL_SIZE)
        y1 = y0 + float(CAL_FIDUCIAL_SIZE)
        canonical_corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float32)
        src_pts.append(detected_map[m_id])
        dst_pts.append(canonical_corners)

    src_arr = np.concatenate(src_pts, axis=0)
    dst_arr = np.concatenate(dst_pts, axis=0)
    H, _ = cv2.findHomography(src_arr, dst_arr, method=0)
    if H is None or not np.isfinite(H).all():
        return None
    det = float(np.linalg.det(H[:2, :2]))
    if abs(det) < 1e-4:
        return None

    warped = cv2.warpPerspective(
        rgb,
        H,
        (CAL_W, CAL_H),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return best_page, warped


def _detect_calibration_fiducials(rgb: np.ndarray) -> Optional[np.ndarray]:
    """Detect the 4 nested concentric corner fiducial targets on a photographed Calibration Sheet."""
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    # Normalize illumination so uneven lighting doesn't break nested contour hierarchy
    sigma = max(21.0, min(w, h) / 18.0)
    bg = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), sigmaX=sigma)
    norm = np.clip(255.0 - np.clip(bg - gray.astype(np.float32), 0.0, 255.0), 0.0, 255.0).astype(np.uint8)
    _, binary = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    contours, hierarchy = cv2.findContours(binary, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None or len(contours) < 12:
        return None

    hier = hierarchy[0]
    img_area = float(h * w)
    candidates: list[tuple[float, float, float, float]] = []  # (cx, cy, area, score)

    for idx, cnt in enumerate(contours):
        child = int(hier[idx][2])
        if child < 0:
            continue
        grandchild = int(hier[child][2])
        if grandchild < 0:
            continue

        area0 = cv2.contourArea(cnt)
        if area0 < img_area * 0.00012 or area0 > img_area * 0.04:
            continue

        x, y, bw, bh = cv2.boundingRect(cnt)
        aspect = bw / max(1.0, float(bh))
        if not (0.62 <= aspect <= 1.60):
            continue
        extent = area0 / max(1.0, float(bw * bh))
        if extent < 0.45:
            continue

        area1 = cv2.contourArea(contours[child])
        area2 = cv2.contourArea(contours[grandchild])
        if area1 <= 4.0 or area2 <= 2.0:
            continue

        r01 = area0 / area1
        r12 = area1 / area2
        if not (1.35 <= r01 <= 5.5 and 1.35 <= r12 <= 7.0):
            continue

        # Check concentric center alignment
        m0 = cv2.moments(cnt)
        m2 = cv2.moments(contours[grandchild])
        if m0["m00"] <= 1e-3 or m2["m00"] <= 1e-3:
            continue
        cx0, cy0 = m0["m10"] / m0["m00"], m0["m01"] / m0["m00"]
        cx2, cy2 = m2["m10"] / m2["m00"], m2["m01"] / m2["m00"]
        dist = math.hypot(cx0 - cx2, cy0 - cy2)
        if dist > max(bw, bh) * 0.25:
            continue

        # Prefer square-ish concentric targets
        score = abs(1.0 - aspect) + dist / max(1.0, float(bw))
        candidates.append((cx0, cy0, area0, score))

    if len(candidates) < 4:
        return None

    # Deduplicate overlapping outer/inner nested candidates near the same center
    deduped: list[tuple[float, float, float, float]] = []
    min_sep = min(w, h) * 0.05
    for cand in sorted(candidates, key=lambda item: -item[2]):
        if all(math.hypot(cand[0] - d[0], cand[1] - d[1]) > min_sep for d in deduped):
            deduped.append(cand)

    if len(deduped) < 4:
        return None

    # Select best candidate closest to each of the 4 image corners
    corners_target = [(0.0, 0.0), (float(w), 0.0), (0.0, float(h)), (float(w), float(h))]
    selected: list[tuple[float, float]] = []
    used_indices: set[int] = set()
    for tx, ty in corners_target:
        best_idx = -1
        best_metric = float("inf")
        for idx, (cx, cy, _area, score) in enumerate(deduped):
            if idx in used_indices:
                continue
            corner_dist = math.hypot(cx - tx, cy - ty) / max(w, h)
            metric = corner_dist + score * 0.15
            if metric < best_metric:
                best_metric = metric
                best_idx = idx
        if best_idx < 0:
            return None
        used_indices.add(best_idx)
        selected.append((deduped[best_idx][0], deduped[best_idx][1]))

    quad = _order_quad_points(np.array(selected, dtype=np.float32))
    # Verify non-degenerate convex quad covering reasonable area
    tl, tr, bl, br = quad
    hull = np.array([tl, tr, br, bl], dtype=np.float32)
    if not cv2.isContourConvex(hull.astype(np.int32)):
        return None
    quad_area = cv2.contourArea(hull)
    if quad_area < img_area * 0.25:
        return None
    return quad


def _warp_to_calibration_canvas(rgb: np.ndarray, src_quad: np.ndarray) -> np.ndarray:
    """Perspective-rectify photographed calibration sheet to canonical CAL_W x CAL_H."""
    dst_quad = np.array(CAL_FIDUCIAL_CENTERS, dtype=np.float32)
    H = cv2.getPerspectiveTransform(src_quad, dst_quad)
    warped = cv2.warpPerspective(
        rgb,
        H,
        (CAL_W, CAL_H),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return warped


def _segment_ink_from_cell(
    cell_rgb: np.ndarray,
    baseline_y_in_crop: float,
    is_small_punct: bool = False,
) -> Optional[tuple[np.ndarray, np.ndarray, tuple[int, int, int, int], np.ndarray]]:
    """Separate pen ink from white paper & pale-blue printed calibration lines inside one box."""
    ch, cw = cell_rgb.shape[:2]
    r = cell_rgb[:, :, 0].astype(np.float32)
    g = cell_rgb[:, :, 1].astype(np.float32)
    b = cell_rgb[:, :, 2].astype(np.float32)
    luma = 0.299 * r + 0.587 * g + 0.114 * b

    # Estimate local paper background cleanly
    bg_luma = float(np.percentile(luma, 88))
    darkness = np.clip(bg_luma - luma, 0.0, 255.0)

    # Identify faint pale-sky-blue guide lines printed on calibration sheet
    is_cyan_guide = (b - r > 10.0) & (g > 152.0) & (b > 178.0) & (darkness < 82.0)
    clean_dark = darkness.copy()
    clean_dark[is_cyan_guide] = 0.0

    # Zero out outer 2px rim just in case cyan box frame leaked inside
    clean_dark[:2, :] = 0.0
    clean_dark[-2:, :] = 0.0
    clean_dark[:, :2] = 0.0
    clean_dark[:, -2:] = 0.0

    max_dark = float(clean_dark.max())
    if max_dark < 26.0:
        return None

    dark_u8 = np.clip(clean_dark, 0, 255).astype(np.uint8)
    otsu_val, _ = cv2.threshold(dark_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thresh = max(24.0, float(otsu_val) * 0.72)
    fg = (clean_dark >= thresh).astype(np.uint8)

    # Remove faint residual 1px horizontal guide remnants if weakly connected
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    min_area = 4 if is_small_punct else 11
    filtered = np.zeros_like(fg)
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        lx = int(stats[lbl, cv2.CC_STAT_LEFT])
        ly = int(stats[lbl, cv2.CC_STAT_TOP])
        lw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        lh = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        if area < min_area:
            continue
        # Reject suspicious full-width 1-2px cyan guideline fragments
        if lw > cw * 0.85 and lh <= 3 and float(clean_dark[labels == lbl].mean()) < 58.0:
            continue
        # Reject isolated corner specks touching outer edge
        if (lx == 0 or ly == 0 or lx + lw >= cw or ly + lh >= ch) and area < 18:
            continue
        filtered[labels == lbl] = 1

    active_px = int(filtered.sum())
    if active_px < (4 if is_small_punct else 18):
        return None

    ys, xs = np.where(filtered > 0)
    gx, gy = int(xs.min()), int(ys.min())
    gw, gh = int(xs.max() - gx + 1), int(ys.max() - gy + 1)

    # Soft alpha matte around ink strokes
    fg_dark = clean_dark[filtered > 0]
    p92 = max(36.0, float(np.percentile(fg_dark, 92)))
    crop_dark = clean_dark[gy : gy + gh, gx : gx + gw]
    crop_mask = filtered[gy : gy + gh, gx : gx + gw]
    # Keep soft antialiased fringe 1px around foreground mask
    dilated = cv2.dilate(crop_mask, np.ones((3, 3), np.uint8), iterations=1)
    alpha = np.clip((crop_dark / p92) * dilated.astype(np.float32), 0.0, 1.0).astype(np.float32)
    intensity = np.clip(crop_dark / 255.0, 0.0, 1.0).astype(np.float32)

    ink_pixels_rgb = cell_rgb[filtered > 0]
    return alpha, intensity, (gx, gy, gw, gh), ink_pixels_rgb


def _measure_slant_and_metrics(
    ink_mask: np.ndarray,
    gray: np.ndarray,
    cell_rgb: np.ndarray,
) -> dict[str, float]:
    """Compute slant angle, stroke width, spacing, waviness, and pressure metrics from a binary ink mask."""
    h, w = ink_mask.shape[:2]
    fg_count = int(ink_mask.sum())
    if fg_count < 30:
        return {
            "stroke_width_px": 3.5,
            "slant_angle_deg": -4.0,
            "x_height_px": 42.0,
            "line_height_px": 96.0,
            "letter_aspect_ratio": 0.72,
            "char_spacing_ratio": 0.16,
            "word_spacing_ratio": 0.62,
            "baseline_waviness": 0.35,
            "cursive_index": 0.25,
            "pressure_contrast": 0.25,
        }

    # 1. Stroke width via distance transform on ink mask
    dist = cv2.distanceTransform(ink_mask, cv2.DIST_L2, 5)
    nz_dist = dist[ink_mask > 0]
    stroke_width = float(np.percentile(nz_dist, 85) * 2.0) if len(nz_dist) else 3.5
    stroke_width = float(np.clip(stroke_width, 1.4, 24.0))

    # 2. Slant angle via vertical projection column variance maximization
    # Downscale large images so slant sweep runs in <12ms
    scale = min(1.0, 900.0 / max(h, w))
    small_mask = (
        cv2.resize(ink_mask, (max(16, int(w * scale)), max(16, int(h * scale))), interpolation=cv2.INTER_NEAREST)
        if scale < 1.0
        else ink_mask
    )
    sh, sw = small_mask.shape[:2]
    best_angle = 0.0
    best_score = -1.0
    for angle in np.linspace(-22.0, 22.0, 31):
        shear = math.tan(math.radians(angle))
        M = np.array([[1.0, shear, -shear * sh * 0.5], [0.0, 1.0, 0.0]], dtype=np.float32)
        warped = cv2.warpAffine(small_mask, M, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
        col_proj = warped.sum(axis=0).astype(np.float64)
        score = float(np.sum(col_proj * col_proj))
        if score > best_score:
            best_score = score
            best_angle = float(angle)

    # Invert sign convention: positive shear brings rightward-tilted top strokes vertical,
    # so forward rightward handwriting slant corresponds to negative or positive angle consistently:
    # Here we store +angle = rightward forward tilt in degrees for intuitive UI display, or keep slant_deg
    # where +10 deg means top leans right by 10 deg.
    slant_deg = float(np.clip(best_angle, -22.0, 22.0))

    # 3. Line detection via horizontal projection profile
    row_proj = cv2.GaussianBlur(ink_mask.sum(axis=1).astype(np.float32).reshape(-1, 1), (1, 21), 0).flatten()
    peak_thresh = max(1.0, float(row_proj.max()) * 0.22)
    peaks: list[int] = []
    min_line_sep = max(16, int(stroke_width * 4.5))
    for y in range(1, len(row_proj) - 1):
        if row_proj[y] >= peak_thresh and row_proj[y] >= row_proj[y - 1] and row_proj[y] >= row_proj[y + 1]:
            if not peaks or (y - peaks[-1]) >= min_line_sep:
                peaks.append(y)
            elif row_proj[y] > row_proj[peaks[-1]]:
                peaks[-1] = y

    # 4. Connected components for x-height, aspect ratio, spacing, cursive index
    num_cc, _lbls, stats, _centroids = cv2.connectedComponentsWithStats(ink_mask, connectivity=8)
    valid_boxes: list[tuple[int, int, int, int]] = []
    for i in range(1, num_cc):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bx = int(stats[i, cv2.CC_STAT_LEFT])
        by = int(stats[i, cv2.CC_STAT_TOP])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 10 or bw < 2 or bh < 3:
            continue
        if bw > w * 0.85 or bh > h * 0.7:
            continue
        valid_boxes.append((bx, by, bw, bh))

    if valid_boxes:
        heights = sorted(b[3] for b in valid_boxes)
        # Filter tiny punctuation dots out when estimating x-height
        body_heights = [bh for bh in heights if bh >= max(8, stroke_width * 2.5)]
        x_height = float(np.percentile(body_heights, 45)) if body_heights else float(statistics.median(heights))
        x_height = float(np.clip(x_height, 12.0, 220.0))

        mid_boxes = [b for b in valid_boxes if 0.55 * x_height <= b[3] <= 1.75 * x_height]
        aspects = [b[2] / max(1.0, float(b[3])) for b in mid_boxes if b[2] < 1.6 * x_height]
        letter_aspect = float(np.clip(statistics.median(aspects), 0.40, 1.35)) if aspects else 0.72

        wide_ligatures = sum(1 for b in valid_boxes if b[2] > 1.45 * x_height and b[3] >= 0.45 * x_height)
        cursive_index = float(np.clip(wide_ligatures / max(1, len(valid_boxes)) * 2.2, 0.05, 0.95))
    else:
        x_height = 40.0
        letter_aspect = 0.72
        cursive_index = 0.28

    if len(peaks) >= 2:
        diffs = [peaks[i + 1] - peaks[i] for i in range(len(peaks) - 1)]
        line_height = float(np.clip(statistics.median(diffs), x_height * 1.4, x_height * 4.5))
    else:
        line_height = x_height * 2.25

    # Estimate char/word spacing and baseline waviness along detected line bands
    char_gaps: list[float] = []
    word_gaps: list[float] = []
    y_jitters: list[float] = []
    band_centers = peaks if peaks else [h // 2]

    for cy in band_centers:
        band_half = line_height * 0.48
        row_boxes = [
            b for b in valid_boxes if abs((b[1] + b[3] * 0.5) - cy) <= band_half and b[3] >= 0.45 * x_height
        ]
        row_boxes.sort(key=lambda b: b[0])
        if len(row_boxes) >= 3:
            bottoms = [b[1] + b[3] for b in row_boxes if b[3] <= 1.45 * x_height]
            if len(bottoms) >= 3:
                y_jitters.append(float(np.std(bottoms) / max(1.0, x_height)))
            for idx in range(len(row_boxes) - 1):
                gap = float(row_boxes[idx + 1][0] - (row_boxes[idx][0] + row_boxes[idx][2]))
                if 0.0 <= gap <= 0.42 * x_height:
                    char_gaps.append(gap / x_height)
                elif 0.42 * x_height < gap <= 2.4 * x_height:
                    word_gaps.append(gap / x_height)

    char_spacing_ratio = float(np.clip(statistics.median(char_gaps), 0.04, 0.35)) if char_gaps else 0.16
    word_spacing_ratio = float(np.clip(statistics.median(word_gaps), 0.35, 1.25)) if word_gaps else 0.62
    baseline_waviness = float(np.clip(statistics.median(y_jitters) * 2.2, 0.10, 0.95)) if y_jitters else 0.35

    # Pressure contrast from grayscale std inside core strokes
    core = cv2.erode(ink_mask, np.ones((3, 3), np.uint8), iterations=1)
    sample_mask = core if int(core.sum()) >= 40 else ink_mask
    core_luma = gray[sample_mask > 0].astype(np.float32)
    pressure_contrast = float(np.clip(np.std(core_luma) / 55.0, 0.08, 0.85)) if len(core_luma) else 0.25

    return {
        "stroke_width_px": stroke_width,
        "slant_angle_deg": slant_deg,
        "x_height_px": x_height,
        "line_height_px": line_height,
        "letter_aspect_ratio": letter_aspect,
        "char_spacing_ratio": char_spacing_ratio,
        "word_spacing_ratio": word_spacing_ratio,
        "baseline_waviness": baseline_waviness,
        "cursive_index": cursive_index,
        "pressure_contrast": pressure_contrast,
    }


def _measure_natural_strip_metrics(
    strips: list[tuple[str, np.ndarray, np.ndarray]],
) -> Optional[dict[str, float]]:
    """Measure true inter-letter spacing, word spacing, slant, cursive flow, and rhythm from natural strips."""
    if not strips:
        return None

    slant_samples: list[float] = []
    sw_samples: list[float] = []
    xh_samples: list[float] = []
    aspect_samples: list[float] = []
    char_gaps: list[float] = []
    word_gaps: list[float] = []
    waviness_samples: list[float] = []
    cursive_samples: list[float] = []

    for label, ink_mask, darkness in strips:
        if int(ink_mask.sum()) < 45:
            continue
        sh, sw = ink_mask.shape[:2]

        # Stroke width via distance transform
        dist = cv2.distanceTransform(ink_mask, cv2.DIST_L2, 5)
        nz_dist = dist[ink_mask > 0]
        stroke_w = float(np.clip(np.percentile(nz_dist, 85) * 2.0, 1.4, 24.0)) if len(nz_dist) else 3.5
        sw_samples.append(stroke_w)

        # Word-flow slant angle via vertical-projection variance sweep
        best_angle = 0.0
        best_score = -1.0
        for angle in np.linspace(-22.0, 22.0, 31):
            shear = math.tan(math.radians(angle))
            M = np.array([[1.0, shear, -shear * sh * 0.5], [0.0, 1.0, 0.0]], dtype=np.float32)
            warped = cv2.warpAffine(ink_mask, M, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
            col_proj = warped.sum(axis=0).astype(np.float64)
            score = float(np.sum(col_proj * col_proj))
            if score > best_score:
                best_score = score
                best_angle = float(angle)
        slant_samples.append(float(np.clip(best_angle, -22.0, 22.0)))

        # Connected components merged by horizontal overlap (keeps i-dots & '=' bars together)
        num_cc, _lbls, stats, _ = cv2.connectedComponentsWithStats(ink_mask, connectivity=8)
        raw_boxes: list[tuple[int, int, int, int]] = []
        for idx in range(1, num_cc):
            area = int(stats[idx, cv2.CC_STAT_AREA])
            bx = int(stats[idx, cv2.CC_STAT_LEFT])
            by = int(stats[idx, cv2.CC_STAT_TOP])
            bw = int(stats[idx, cv2.CC_STAT_WIDTH])
            bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
            if area < 5 or bw < 2 or bh < 2:
                continue
            raw_boxes.append((bx, by, bx + bw, by + bh))

        if not raw_boxes:
            continue
        raw_boxes.sort(key=lambda b: b[0])
        clusters: list[list[int]] = []
        for x0, y0, x1, y1 in raw_boxes:
            if clusters and x0 <= clusters[-1][2] - 1:
                clusters[-1][0] = min(clusters[-1][0], x0)
                clusters[-1][1] = min(clusters[-1][1], y0)
                clusters[-1][2] = max(clusters[-1][2], x1)
                clusters[-1][3] = max(clusters[-1][3], y1)
            else:
                clusters.append([x0, y0, x1, y1])

        heights = sorted((c[3] - c[1]) for c in clusters)
        body_heights = [ch for ch in heights if ch >= max(10, stroke_w * 2.5)]
        strip_xh = float(np.clip(np.percentile(body_heights, 42) if body_heights else statistics.median(heights), 14.0, 120.0))
        xh_samples.append(strip_xh)

        for x0, y0, x1, y1 in clusters:
            cw_c = float(x1 - x0)
            ch_c = float(y1 - y0)
            if 0.55 * strip_xh <= ch_c <= 1.75 * strip_xh and cw_c < 1.55 * strip_xh:
                aspect_samples.append(cw_c / max(1.0, ch_c))

        # Inter-cluster horizontal gaps -> true char spacing & word spacing
        n_expected_words = max(1, len(label.split()))
        n_expected_chars = max(1, len(label.replace(" ", "")))
        for k in range(len(clusters) - 1):
            gap = float(clusters[k + 1][0] - clusters[k][2])
            if 0.0 <= gap <= 0.45 * strip_xh:
                char_gaps.append(gap / strip_xh)
            elif 0.45 * strip_xh < gap <= 2.8 * strip_xh:
                word_gaps.append(gap / strip_xh)

        # Cursive index from merged cluster count vs expected character count
        if n_expected_chars >= 3:
            expected_gaps = max(1, n_expected_chars - n_expected_words)
            observed_clusters = len(clusters)
            ligature_clusters = sum(1 for c in clusters if (c[2] - c[0]) > 1.35 * strip_xh)
            merge_ratio = float(np.clip(1.0 - max(0, observed_clusters - n_expected_words) / expected_gaps, 0.0, 1.0))
            wide_ratio = float(np.clip(ligature_clusters / max(1, observed_clusters) * 1.4, 0.0, 1.0))
            cursive_samples.append(float(np.clip(0.60 * merge_ratio + 0.40 * wide_ratio, 0.06, 0.94)))

        # Baseline stroke rhythm from vertical jitter across letter bottoms
        bottoms = [float(c[3]) for c in clusters if (c[3] - c[1]) >= 0.45 * strip_xh and (c[3] - c[1]) <= 1.65 * strip_xh]
        if len(bottoms) >= 3:
            waviness_samples.append(float(np.clip((np.std(bottoms) / strip_xh) * 2.2, 0.08, 0.95)))

    if not xh_samples:
        return None

    return {
        "x_height_px": float(np.clip(statistics.median(xh_samples), 16.0, 110.0)),
        "stroke_width_px": float(np.clip(statistics.median(sw_samples), 1.4, 24.0)) if sw_samples else 3.5,
        "slant_angle_deg": float(np.clip(statistics.median(slant_samples), -22.0, 22.0)) if slant_samples else 0.0,
        "letter_aspect_ratio": float(np.clip(statistics.median(aspect_samples), 0.40, 1.35)) if aspect_samples else 0.72,
        "char_spacing_ratio": float(np.clip(statistics.median(char_gaps), 0.04, 0.36)) if char_gaps else 0.14,
        "word_spacing_ratio": float(np.clip(statistics.median(word_gaps), 0.35, 1.25)) if word_gaps else 0.60,
        "baseline_waviness": float(np.clip(statistics.median(waviness_samples), 0.08, 0.95)) if waviness_samples else 0.32,
        "cursive_index": float(np.clip(statistics.median(cursive_samples), 0.06, 0.94)) if cursive_samples else 0.25,
    }


def _sample_ink_color_and_patch(
    rgb: np.ndarray, ink_mask: np.ndarray
) -> tuple[tuple[int, int, int], float, Optional[np.ndarray]]:
    """Extract representative pen RGB, saturation, and a clean ink luminance tile."""
    core = cv2.erode(ink_mask, np.ones((3, 3), np.uint8), iterations=1)
    mask = core if int(core.sum()) >= 35 else ink_mask
    pixels = rgb[mask > 0]
    if len(pixels) == 0:
        return (24, 52, 128), 0.65, None

    med_rgb = tuple(int(np.clip(v, 0, 230)) for v in np.median(pixels, axis=0))
    hsv = cv2.cvtColor(np.array([[med_rgb]], dtype=np.uint8), cv2.COLOR_RGB2HSV)[0, 0]
    sat = float(hsv[1]) / 255.0

    # Build a small normalized 32x32 ink texture patch from high-density stroke pixels
    luma_vals = 0.299 * pixels[:, 0] + 0.587 * pixels[:, 1] + 0.114 * pixels[:, 2]
    med_luma = max(12.0, float(np.median(luma_vals)))
    rel = np.clip(luma_vals / med_luma, 0.72, 1.28).astype(np.float32)
    needed = 32 * 32
    if len(rel) >= needed:
        patch = rel[:needed].reshape(32, 32)
    else:
        tiled = np.resize(rel, needed)
        patch = tiled.reshape(32, 32)
    patch = cv2.GaussianBlur(patch, (3, 3), 0)
    return med_rgb, sat, patch


def _build_preview_strip(
    glyph_bank: dict[str, list[GlyphTemplate]],
    ink_rgb: tuple[int, int, int],
    sample_rgb: Optional[np.ndarray] = None,
) -> str:
    """Create a base64 PNG preview strip of extracted glyphs (or freeform crop)."""
    strip_w, strip_h = 640, 88
    canvas = np.full((strip_h, strip_w, 3), (251, 249, 243), dtype=np.uint8)
    # Draw subtle baseline
    cv2.line(canvas, (16, 62), (strip_w - 16, 62), (186, 206, 228), 1)

    sample_order = list("Abcdeghkmpqrtxy0123456789()[]{}=+-*/;:#@&?!")
    chars_to_draw = [c for c in sample_order if c in glyph_bank]
    if not chars_to_draw:
        chars_to_draw = list(glyph_bank.keys())[:22]

    if chars_to_draw:
        cursor_x = 18
        target_xh = 26.0
        for ch in chars_to_draw:
            tmpl = glyph_bank[ch][0]
            gh, gw = tmpl.alpha.shape
            scale = target_xh / max(8.0, tmpl.height_ratio * 26.0) * (tmpl.height_ratio * 26.0 / max(1.0, float(gh)))
            nh = max(4, int(round(tmpl.height_ratio * target_xh)))
            nw = max(3, int(round(tmpl.width_ratio * target_xh)))
            if nh > 68:
                ratio = 68.0 / nh
                nh = 68
                nw = max(3, int(round(nw * ratio)))
            if cursor_x + nw >= strip_w - 16:
                break
            a_rs = cv2.resize(tmpl.alpha, (nw, nh), interpolation=cv2.INTER_AREA)
            y_bottom = int(round(62 + tmpl.baseline_offset * target_xh))
            y_top = max(4, min(strip_h - nh - 2, y_bottom - nh))
            roi = canvas[y_top : y_top + nh, cursor_x : cursor_x + nw].astype(np.float32)
            ink = np.array(ink_rgb, dtype=np.float32).reshape(1, 1, 3)
            alpha_3 = a_rs[:, :, None] * 0.92
            canvas[y_top : y_top + nh, cursor_x : cursor_x + nw] = np.clip(
                roi * (1.0 - alpha_3) + ink * alpha_3, 0, 255
            ).astype(np.uint8)
            cursor_x += nw + 10
    elif sample_rgb is not None:
        # Place clean horizontal ink crop snippet from freeform image
        sh, sw = sample_rgb.shape[:2]
        scale = min((strip_w - 24) / max(1, sw), (strip_h - 16) / max(1, sh))
        nw, nh = max(16, int(sw * scale)), max(16, int(sh * scale))
        resized = cv2.resize(sample_rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        x0 = (strip_w - nw) // 2
        y0 = (strip_h - nh) // 2
        canvas[y0 : y0 + nh, x0 : x0 + nw] = resized

    pil = Image.fromarray(canvas, mode="RGB")
    buf = io.BytesIO()
    pil.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _harvest_aligned_freeform_glyphs(
    rgb: np.ndarray,
    ink_mask: np.ndarray,
    darkness: np.ndarray,
    transcript: str,
    x_height: float,
) -> dict[str, list[GlyphTemplate]]:
    """Align user-provided transcript words against ink blobs to harvest real glyphs from freeform writing."""
    clean_words = [w for w in transcript.strip().split() if w]
    if not clean_words:
        return {}

    # Remove full-page rulings and extract line bands via horizontal projection
    h, w = ink_mask.shape[:2]
    row_proj = cv2.GaussianBlur(ink_mask.sum(axis=1).astype(np.float32).reshape(-1, 1), (1, 17), 0).flatten()
    thresh = max(1.0, float(row_proj.max()) * 0.14)
    in_line = False
    line_spans: list[tuple[int, int]] = []
    start_y = 0
    for y, val in enumerate(row_proj):
        if val >= thresh and not in_line:
            in_line = True
            start_y = max(0, y - 6)
        elif val < thresh and in_line:
            in_line = False
            if y - start_y >= max(10, int(x_height * 0.6)):
                line_spans.append((start_y, min(h, y + 6)))
    if in_line and h - start_y >= max(10, int(x_height * 0.6)):
        line_spans.append((start_y, h))

    # Extract word segments across lines via horizontal dilation bridging inter-letter gaps
    k_w = max(5, int(round(x_height * 0.42)))
    kernel = np.ones((max(3, int(x_height * 0.25)), k_w), np.uint8)
    word_boxes: list[tuple[int, int, int, int]] = []
    for y0, y1 in line_spans:
        band_mask = ink_mask[y0:y1, :]
        bridged = cv2.dilate(band_mask, kernel, iterations=1)
        num_w, _, stats_w, _ = cv2.connectedComponentsWithStats(bridged, connectivity=8)
        band_words = []
        for idx in range(1, num_w):
            area = int(stats_w[idx, cv2.CC_STAT_AREA])
            bx = int(stats_w[idx, cv2.CC_STAT_LEFT])
            by = int(stats_w[idx, cv2.CC_STAT_TOP]) + y0
            bw = int(stats_w[idx, cv2.CC_STAT_WIDTH])
            bh = int(stats_w[idx, cv2.CC_STAT_HEIGHT])
            if area < 40 or bh < x_height * 0.45:
                continue
            band_words.append((bx, by, bw, bh))
        band_words.sort(key=lambda b: b[0])
        word_boxes.extend(band_words)

    if not word_boxes or abs(len(word_boxes) - len(clean_words)) > max(3, int(len(clean_words) * 0.45)):
        return {}

    bank: dict[str, list[GlyphTemplate]] = {}
    pair_count = min(len(word_boxes), len(clean_words))
    for w_idx in range(pair_count):
        word_str = clean_words[w_idx]
        bx, by, bw, bh = word_boxes[w_idx]
        sub_mask = ink_mask[by : by + bh, bx : bx + bw]
        sub_dark = darkness[by : by + bh, bx : bx + bw]
        col_sum = sub_mask.sum(axis=0).astype(np.float32)
        n_chars = len(word_str)
        if n_chars == 0 or bw < n_chars * 4:
            continue

        # Baseline estimate for word box
        ys_w = np.where(sub_mask > 0)[0]
        word_base_y = float(np.percentile(ys_w, 86)) if len(ys_w) else bh * 0.8

        # Locate valley cuts near expected proportional char boundaries
        cuts = [0]
        for ci in range(1, n_chars):
            nom = int(round(bw * (ci / n_chars)))
            win = max(2, int(bw / max(4, n_chars * 2.4)))
            lo = max(cuts[-1] + 2, nom - win)
            hi = min(bw - (n_chars - ci) * 2, nom + win)
            if lo < hi:
                best_x = lo + int(np.argmin(col_sum[lo:hi]))
            else:
                best_x = max(cuts[-1] + 1, min(bw - 1, nom))
            cuts.append(best_x)
        cuts.append(bw)

        for ci, ch in enumerate(word_str):
            x0, x1 = cuts[ci], cuts[ci + 1]
            if x1 - x0 < 3:
                continue
            cmask = sub_mask[:, x0:x1]
            cdark = sub_dark[:, x0:x1]
            cys, cxs = np.where(cmask > 0)
            if len(cys) < 8:
                continue
            gy0, gy1 = int(cys.min()), int(cys.max()) + 1
            gx0, gx1 = int(cxs.min()), int(cxs.max()) + 1
            crop_d = cdark[gy0:gy1, gx0:gx1]
            crop_m = cmask[gy0:gy1, gx0:gx1]
            p92 = max(32.0, float(np.percentile(cdark[cmask > 0], 92)))
            dil = cv2.dilate(crop_m, np.ones((3, 3), np.uint8), iterations=1)
            alpha = np.clip((crop_d / p92) * dil.astype(np.float32), 0.0, 1.0).astype(np.float32)
            intensity = np.clip(crop_d / 255.0, 0.0, 1.0).astype(np.float32)
            gh, gw = alpha.shape
            tmpl = GlyphTemplate(
                char=ch,
                alpha=alpha,
                intensity=intensity,
                baseline_offset=(gy1 - word_base_y) / max(8.0, x_height),
                height_ratio=gh / max(8.0, x_height),
                width_ratio=gw / max(8.0, x_height),
                source="freeform_aligned",
            )
            bank.setdefault(ch, []).append(tmpl)

    return bank


class StyleExtractorService:
    """Extracts handwriting profiles, ink characteristics, and glyph templates from uploaded samples."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def analyze_reference_image(
        self,
        image_bytes: bytes,
        mode: Literal["auto", "calibration", "freeform"] = "auto",
        transcript: Optional[str] = None,
        sample_name: str = "Uploaded Handwriting Sample",
        base_style: Optional[ExtractedStyleData] = None,
    ) -> ExtractedStyleData:
        pages = self.decode_reference_bytes(image_bytes)
        return self.analyze_reference_pages(
            pages_rgb=pages,
            mode=mode,
            transcript=transcript,
            sample_name=sample_name,
            base_style=base_style,
        )

    @staticmethod
    def decode_reference_bytes(file_bytes: bytes, filename: str = "") -> list[np.ndarray]:
        """Decode an image or multi-page PDF into ordered RGB numpy arrays."""
        is_pdf = filename.lower().endswith(".pdf") or file_bytes[:5] == b"%PDF-"
        if is_pdf:
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            try:
                pages: list[np.ndarray] = []
                for idx in range(min(len(doc), 6)):
                    pix = doc[idx].get_pixmap(dpi=200, alpha=False)
                    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                    if pix.n == 4:
                        arr = arr[:, :, :3]
                    elif pix.n == 1:
                        arr = np.repeat(arr, 3, axis=2)
                    pages.append(arr.copy())
                return pages
            finally:
                doc.close()

        pil_img = ImageOps.exif_transpose(Image.open(io.BytesIO(file_bytes))).convert("RGB")
        return [np.array(pil_img)]

    def analyze_reference_pages(
        self,
        pages_rgb: list[tuple[np.ndarray, str]] | list[np.ndarray],
        mode: Literal["auto", "calibration", "freeform"] = "auto",
        transcript: Optional[str] = None,
        sample_name: str = "Uploaded Handwriting Sample",
        base_style: Optional[ExtractedStyleData] = None,
    ) -> ExtractedStyleData:
        if not pages_rgb:
            raise ValueError("No valid pages or images provided.")
        norm_pages: list[np.ndarray] = [
            item[0] if isinstance(item, tuple) else item for item in pages_rgb
        ]
        warnings: list[str] = []

        if mode in {"auto", "calibration"}:
            detected_warps: list[tuple[int, np.ndarray, dict[str, Any]]] = []
            for rgb in norm_pages:
                aruco_res = _detect_aruco_calibration_page(rgb)
                if aruco_res is not None:
                    p_num, warped = aruco_res
                    detected_warps.append((p_num, warped, get_calibration_grid_spec(page=p_num)))
                    continue
                legacy_quad = _detect_calibration_fiducials(rgb)
                if legacy_quad is not None:
                    warped = _warp_to_calibration_canvas(rgb, legacy_quad)
                    detected_warps.append((1, warped, get_legacy_v1_grid_spec()))

            if detected_warps:
                return self._extract_from_calibration_pages(
                    detected_warps=detected_warps,
                    sample_name=sample_name,
                    warnings=warnings,
                    base_style=base_style,
                )

            if mode == "calibration":
                warnings.append(
                    "Could not locate corner calibration markers; falling back to freeform style analysis."
                )

        return self._extract_from_freeform(norm_pages[0], transcript, sample_name, warnings)

    def _extract_from_calibration_pages(
        self,
        detected_warps: list[tuple[int, np.ndarray, dict[str, Any]]],
        sample_name: str,
        warnings: list[str],
        base_style: Optional[ExtractedStyleData] = None,
    ) -> ExtractedStyleData:
        raw_glyphs: dict[str, list[dict[str, Any]]] = {}
        word_samples: dict[str, GlyphTemplate] = dict(base_style.word_samples) if base_style else {}
        all_ink_pixels: list[np.ndarray] = []
        xheight_samples: list[float] = []
        natural_strips: list[tuple[str, np.ndarray, np.ndarray]] = []
        natural_preview_crop: Optional[np.ndarray] = None
        pages_detected: set[int] = set(base_style.profile.calibration_pages) if base_style else set()

        for page_num, warped, spec in detected_warps:
            pages_detected.add(int(page_num))
            for cell in spec["cells"]:
                label = cell["label"]
                kind = cell["kind"]
                x, y, w, h = cell["x"], cell["y"], cell["w"], cell["h"]
                pad = 4
                crop = warped[y + pad : y + h - pad, x + pad : x + w - pad]
                base_y_crop = (cell["baseline_y_frac"] * h) - pad
                seg = _segment_ink_from_cell(crop, base_y_crop, is_small_punct=(label in _PUNCT_SMALL))
                if seg is None:
                    continue
                alpha, intensity, (gx, gy, gw, gh), ink_px = seg
                all_ink_pixels.append(ink_px)

                if kind == "glyph":
                    raw_glyphs.setdefault(label, []).append(
                        {
                            "alpha": alpha,
                            "intensity": intensity,
                            "gx": gx,
                            "gy": gy,
                            "gw": gw,
                            "gh": gh,
                            "base_y": base_y_crop,
                        }
                    )
                    if label in _XHEIGHT_CHARS:
                        xheight_samples.append(float(gh))
                else:
                    # Natural sample strip or word sample
                    word_samples[label] = GlyphTemplate(
                        char=label,
                        alpha=alpha,
                        intensity=intensity,
                        baseline_offset=(gy + gh - base_y_crop) / max(12.0, float(h) * 0.28),
                        height_ratio=gh / max(12.0, float(h) * 0.28),
                        width_ratio=gw / max(12.0, float(h) * 0.28),
                        source="calibration",
                    )
                    if kind == "natural_strip":
                        strip_mask = (alpha > 0.28).astype(np.uint8)
                        natural_strips.append((label, strip_mask, intensity))
                        if natural_preview_crop is None:
                            natural_preview_crop = crop[
                                max(0, gy - 6) : min(crop.shape[0], gy + gh + 6),
                                max(0, gx - 8) : min(crop.shape[1], gx + gw + 8),
                            ]

        strip_metrics = _measure_natural_strip_metrics(natural_strips)

        # Normalize against measured Page 1 x-height, else base profile, else Page 2 natural strip x-height, else ~45px
        if len(xheight_samples) >= 3:
            ref_x_height = float(statistics.median(xheight_samples))
        elif base_style is not None and base_style.profile.x_height_px >= 16.0:
            ref_x_height = float(base_style.profile.x_height_px)
        elif strip_metrics is not None:
            ref_x_height = float(strip_metrics["x_height_px"])
        else:
            ref_x_height = 45.0
        ref_x_height = float(np.clip(ref_x_height, 20.0, 90.0))

        glyph_bank: dict[str, list[GlyphTemplate]] = (
            {ch: list(tmpls) for ch, tmpls in base_style.glyph_bank.items()} if base_style else {}
        )
        combined_ink_mask = np.zeros((360, 720), dtype=np.uint8)
        combined_gray = np.full((360, 720), 255, dtype=np.uint8)
        combined_rgb = np.full((360, 720, 3), 255, dtype=np.uint8)
        cursor_x, cursor_y, row_max_h = 12, 12, 0
        asc_heights: list[float] = []
        desc_offsets: list[float] = []

        for ch, gdata_list in raw_glyphs.items():
            target_list = glyph_bank.setdefault(ch, [])
            for gdata in gdata_list:
                gh, gw = gdata["gh"], gdata["gw"]
                base_off = (gdata["gy"] + gh - gdata["base_y"]) / ref_x_height
                tmpl = GlyphTemplate(
                    char=ch,
                    alpha=gdata["alpha"],
                    intensity=gdata["intensity"],
                    baseline_offset=base_off,
                    height_ratio=gh / ref_x_height,
                    width_ratio=gw / ref_x_height,
                    source="calibration",
                )
                target_list.append(tmpl)
                if ch in _ASCENDER_CHARS:
                    asc_heights.append(gh / ref_x_height)
                if ch in _DESCENDER_CHARS and base_off > 0.05:
                    desc_offsets.append(base_off)

                if cursor_x + gw + 10 >= 704:
                    cursor_x = 12
                    cursor_y += row_max_h + 10
                    row_max_h = 0
                if cursor_y + gh < 350 and cursor_x + gw < 704:
                    combined_ink_mask[cursor_y : cursor_y + gh, cursor_x : cursor_x + gw] = (
                        gdata["alpha"] > 0.30
                    ).astype(np.uint8)
                    g_patch = np.clip(255.0 - gdata["intensity"] * 220.0, 15, 255).astype(np.uint8)
                    combined_gray[cursor_y : cursor_y + gh, cursor_x : cursor_x + gw] = g_patch
                    combined_rgb[cursor_y : cursor_y + gh, cursor_x : cursor_x + gw] = g_patch[:, :, None]
                    cursor_x += gw + 8
                    row_max_h = max(row_max_h, gh)
            if len(target_list) > 4:
                glyph_bank[ch] = target_list[-4:]

        if all_ink_pixels:
            merged_px = np.concatenate(all_ink_pixels, axis=0)
            med_rgb = tuple(int(np.clip(v, 0, 230)) for v in np.median(merged_px, axis=0))
            hsv = cv2.cvtColor(np.array([[med_rgb]], dtype=np.uint8), cv2.COLOR_RGB2HSV)[0, 0]
            ink_sat = float(hsv[1]) / 255.0
            luma_vals = 0.299 * merged_px[:, 0] + 0.587 * merged_px[:, 1] + 0.114 * merged_px[:, 2]
            pressure_contrast = float(np.clip(np.std(luma_vals) / 55.0, 0.10, 0.85))
            rel = np.clip(luma_vals / max(12.0, float(np.median(luma_vals))), 0.72, 1.28).astype(np.float32)
            ink_patch = cv2.GaussianBlur(np.resize(rel, 1024).reshape(32, 32), (3, 3), 0)
        elif base_style is not None:
            med_rgb = base_style.profile.ink_rgb
            ink_sat = base_style.profile.ink_saturation
            pressure_contrast = base_style.profile.pressure_contrast
            ink_patch = base_style.ink_texture_patch
        else:
            med_rgb = (24, 52, 128)
            ink_sat = 0.65
            pressure_contrast = 0.25
            ink_patch = None

        bleed_rgb = _compute_bleed_rgb(med_rgb)
        has_boxed_collage = int(combined_ink_mask.sum()) >= 30
        boxed_metrics = (
            _measure_slant_and_metrics(combined_ink_mask, combined_gray, combined_rgb)
            if has_boxed_collage
            else None
        )

        if strip_metrics is not None and boxed_metrics is not None:
            metrics = {
                "stroke_width_px": 0.65 * strip_metrics["stroke_width_px"] + 0.35 * boxed_metrics["stroke_width_px"],
                "slant_angle_deg": 0.75 * strip_metrics["slant_angle_deg"] + 0.25 * boxed_metrics["slant_angle_deg"],
                "letter_aspect_ratio": 0.55 * strip_metrics["letter_aspect_ratio"] + 0.45 * boxed_metrics["letter_aspect_ratio"],
                "char_spacing_ratio": strip_metrics["char_spacing_ratio"],
                "word_spacing_ratio": strip_metrics["word_spacing_ratio"],
                "baseline_waviness": strip_metrics["baseline_waviness"],
                "cursive_index": strip_metrics["cursive_index"],
            }
        elif strip_metrics is not None:
            metrics = strip_metrics
        elif boxed_metrics is not None:
            metrics = boxed_metrics
        else:
            metrics = _measure_slant_and_metrics(combined_ink_mask, combined_gray, combined_rgb)

        asc_ratio = float(np.clip(statistics.median(asc_heights), 1.15, 1.95)) if asc_heights else 1.42
        desc_ratio = float(np.clip(statistics.median(desc_offsets), 0.15, 0.85)) if desc_offsets else 0.36

        hint = _choose_fallback_font_hint(
            metrics["slant_angle_deg"], metrics["cursive_index"], metrics["stroke_width_px"]
        )
        preview_b64 = _build_preview_strip(
            glyph_bank,
            med_rgb,
            sample_rgb=natural_preview_crop if len(glyph_bank) < 6 else None,
        )

        if len(glyph_bank) < 16:
            warnings.append(
                f"Only {len(glyph_bank)} filled cells detected on the calibration sheet; missing characters will use style-matched synthesis."
            )

        style_id = base_style.profile.style_id if base_style is not None else f"sty_{uuid.uuid4().hex[:12]}"
        profile = HandwritingStyleProfile(
            style_id=style_id,
            name=sample_name,
            mode_detected="calibration",
            ink_rgb=med_rgb,
            ink_hex=_rgb_to_hex(med_rgb),
            ink_bleed_rgb=bleed_rgb,
            ink_bleed_hex=_rgb_to_hex(bleed_rgb),
            ink_saturation=round(ink_sat, 3),
            pressure_contrast=round(pressure_contrast, 3),
            stroke_width_px=round(metrics["stroke_width_px"], 2),
            stroke_width_ratio=round(metrics["stroke_width_px"] / max(12.0, ref_x_height), 3),
            slant_angle_deg=round(metrics["slant_angle_deg"], 2),
            x_height_px=round(ref_x_height, 1),
            line_height_px=round(ref_x_height * 2.25, 1),
            ascender_ratio=round(asc_ratio, 3),
            descender_ratio=round(desc_ratio, 3),
            letter_aspect_ratio=round(metrics["letter_aspect_ratio"], 3),
            char_spacing_ratio=round(metrics["char_spacing_ratio"], 3),
            word_spacing_ratio=round(metrics["word_spacing_ratio"], 3),
            baseline_waviness=round(metrics["baseline_waviness"], 3),
            cursive_index=round(metrics["cursive_index"], 3),
            extracted_glyph_count=len(glyph_bank),
            total_target_glyphs=len(CALIBRATION_GLYPHS),
            extracted_chars=sorted(glyph_bank.keys()),
            calibration_pages=sorted(pages_detected),
            natural_strip_measured=bool(strip_metrics is not None),
            preview_strip_b64=preview_b64,
            warnings=warnings,
        )
        style_data = ExtractedStyleData(
            profile=profile,
            glyph_bank=glyph_bank,
            word_samples=word_samples,
            ink_texture_patch=ink_patch,
            fallback_font_hint=hint,
        )
        _STYLE_STORE.put(style_data)
        return style_data

    def _extract_from_freeform(
        self,
        rgb: np.ndarray,
        transcript: Optional[str],
        sample_name: str,
        warnings: list[str],
    ) -> ExtractedStyleData:
        # Downscale huge smartphone photos (> 2200px) cleanly for fast, consistent CV analysis
        h, w = rgb.shape[:2]
        max_dim = max(h, w)
        if max_dim > 2200:
            scale = 2200.0 / max_dim
            rgb = cv2.resize(rgb, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            h, w = rgb.shape[:2]

        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        sigma = max(21.0, min(w, h) / 18.0)
        bg = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), sigmaX=sigma)
        darkness = np.clip(bg - gray.astype(np.float32), 0.0, 255.0)

        dark_u8 = np.clip(darkness, 0, 255).astype(np.uint8)
        otsu_t, _ = cv2.threshold(dark_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        thresh = max(22.0, float(otsu_t) * 0.78)
        ink_mask = (darkness >= thresh).astype(np.uint8)

        # Suppress long horizontal/vertical page ruling lines (> 40% of page dimension)
        horiz_k = np.ones((1, max(35, int(w * 0.35))), np.uint8)
        vert_k = np.ones((max(35, int(h * 0.35)), 1), np.uint8)
        horiz_lines = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, horiz_k)
        vert_lines = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, vert_k)
        ink_no_rules = np.where((horiz_lines > 0) | (vert_lines > 0), 0, ink_mask).astype(np.uint8)
        # Re-dilate tiny 1px breaks caused at line crossings
        if int(ink_no_rules.sum()) > 100:
            ink_mask = ink_no_rules

        metrics = _measure_slant_and_metrics(ink_mask, gray, rgb)
        med_rgb, ink_sat, ink_patch = _sample_ink_color_and_patch(rgb, ink_mask)

        glyph_bank: dict[str, list[GlyphTemplate]] = {}
        if transcript and transcript.strip():
            glyph_bank = _harvest_aligned_freeform_glyphs(
                rgb, ink_mask, darkness, transcript.strip(), metrics["x_height_px"]
            )
            if not glyph_bank:
                warnings.append(
                    "Freeform transcript alignment could not match word count cleanly; using CV style-transfer synthesis."
                )

        # Find a clean ink region crop for preview strip
        ys, xs = np.where(ink_mask > 0)
        crop_preview = None
        if len(ys) > 30:
            y0, y1 = int(ys.min()), min(h, int(ys.min() + metrics["line_height_px"] * 1.4))
            x0, x1 = int(xs.min()), min(w, int(xs.max()) + 1)
            crop_preview = rgb[y0:y1, x0:x1]

        hint = _choose_fallback_font_hint(
            metrics["slant_angle_deg"], metrics["cursive_index"], metrics["stroke_width_px"]
        )
        preview_b64 = _build_preview_strip(glyph_bank, med_rgb, sample_rgb=crop_preview)

        bleed_rgb = _compute_bleed_rgb(med_rgb)
        style_id = f"sty_{uuid.uuid4().hex[:12]}"
        profile = HandwritingStyleProfile(
            style_id=style_id,
            name=sample_name,
            mode_detected="freeform",
            ink_rgb=med_rgb,
            ink_hex=_rgb_to_hex(med_rgb),
            ink_bleed_rgb=bleed_rgb,
            ink_bleed_hex=_rgb_to_hex(bleed_rgb),
            ink_saturation=round(ink_sat, 3),
            pressure_contrast=round(metrics["pressure_contrast"], 3),
            stroke_width_px=round(metrics["stroke_width_px"], 2),
            stroke_width_ratio=round(metrics["stroke_width_px"] / max(12.0, metrics["x_height_px"]), 3),
            slant_angle_deg=round(metrics["slant_angle_deg"], 2),
            x_height_px=round(metrics["x_height_px"], 1),
            line_height_px=round(metrics["line_height_px"], 1),
            letter_aspect_ratio=round(metrics["letter_aspect_ratio"], 3),
            char_spacing_ratio=round(metrics["char_spacing_ratio"], 3),
            word_spacing_ratio=round(metrics["word_spacing_ratio"], 3),
            baseline_waviness=round(metrics["baseline_waviness"], 3),
            cursive_index=round(metrics["cursive_index"], 3),
            extracted_glyph_count=len(glyph_bank),
            total_target_glyphs=len(CALIBRATION_GLYPHS),
            extracted_chars=sorted(glyph_bank.keys()),
            preview_strip_b64=preview_b64,
            warnings=warnings,
        )
        style_data = ExtractedStyleData(
            profile=profile,
            glyph_bank=glyph_bank,
            word_samples={},
            ink_texture_patch=ink_patch,
            fallback_font_hint=hint,
        )
        _STYLE_STORE.put(style_data)
        return style_data


def _choose_fallback_font_hint(slant_deg: float, cursive_index: float, stroke_w: float) -> str:
    if cursive_index >= 0.48 or abs(slant_deg) >= 8.0:
        return "natural_cursive"
    if stroke_w <= 2.9 and cursive_index < 0.30:
        return "architect_caps"
    if cursive_index < 0.35:
        return "neat_print"
    return "student_ballpoint"


def build_preset_style(preset_name: str) -> ExtractedStyleData:
    """Create or retrieve a calibrated preset HandwritingStyleProfile without requiring an upload."""
    presets: dict[str, dict[str, Any]] = {
        "natural_cursive": {
            "name": "Natural Cursive (Fountain Pen)",
            "ink_rgb": (27, 47, 108),
            "slant": 7.5,
            "stroke_ratio": 0.095,
            "aspect": 0.72,
            "char_sp": 0.075,
            "word_sp": 0.56,
            "waviness": 0.38,
            "cursive": 0.58,
            "pressure": 0.42,
        },
        "neat_print": {
            "name": "Neat Study Print (Gel Pen)",
            "ink_rgb": (26, 29, 38),
            "slant": 2.5,
            "stroke_ratio": 0.088,
            "aspect": 0.74,
            "char_sp": 0.17,
            "word_sp": 0.62,
            "waviness": 0.24,
            "cursive": 0.18,
            "pressure": 0.22,
        },
        "student_ballpoint": {
            "name": "Everyday Ballpoint Notes",
            "ink_rgb": (24, 60, 148),
            "slant": 6.0,
            "stroke_ratio": 0.082,
            "aspect": 0.76,
            "char_sp": 0.15,
            "word_sp": 0.65,
            "waviness": 0.46,
            "cursive": 0.36,
            "pressure": 0.36,
        },
        "architect_caps": {
            "name": "Architectural Notebook",
            "ink_rgb": (48, 52, 60),
            "slant": -1.5,
            "stroke_ratio": 0.078,
            "aspect": 0.80,
            "char_sp": 0.20,
            "word_sp": 0.68,
            "waviness": 0.22,
            "cursive": 0.10,
            "pressure": 0.28,
        },
    }
    key = preset_name if preset_name in presets else "natural_cursive"
    cfg = presets[key]
    style_id = f"preset_{key}"
    existing = _STYLE_STORE.get(style_id)
    if existing is not None:
        return existing

    rgb = cfg["ink_rgb"]
    profile = HandwritingStyleProfile(
        style_id=style_id,
        name=cfg["name"],
        mode_detected="preset",
        ink_rgb=rgb,
        ink_hex=_rgb_to_hex(rgb),
        ink_saturation=0.72,
        pressure_contrast=cfg["pressure"],
        stroke_width_px=3.6,
        stroke_width_ratio=cfg["stroke_ratio"],
        slant_angle_deg=cfg["slant"],
        x_height_px=40.0,
        line_height_px=96.0,
        letter_aspect_ratio=cfg["aspect"],
        char_spacing_ratio=cfg["char_sp"],
        word_spacing_ratio=cfg["word_sp"],
        baseline_waviness=cfg["waviness"],
        cursive_index=cfg["cursive"],
        extracted_glyph_count=0,
        total_target_glyphs=len(CALIBRATION_GLYPHS),
        extracted_chars=[],
        preview_strip_b64="",
    )
    data = ExtractedStyleData(
        profile=profile,
        glyph_bank={},
        word_samples={},
        ink_texture_patch=None,
        fallback_font_hint=key,
    )
    _STYLE_STORE.put(data)
    return data
