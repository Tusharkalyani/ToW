"""Hugging Face dataset loader for Hebrew handwriting (sivan22/hebrew-handwritten-dataset),
real human stroke priors, and EMNIST ByClass English handwritten glyph supplement."""

from __future__ import annotations

import json
import logging
import math
import statistics
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

import cv2
import numpy as np
from bidi.algorithm import get_display

from app.config import DATASETS_CACHE_DIR, Settings, get_settings
from app.services.style_extractor import GlyphTemplate

logger = logging.getLogger(__name__)

_EMNIST_BYCLASS_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

_HEBREW_DESCENDERS = {"ך": 0.42, "ן": 0.44, "ף": 0.48, "ץ": 0.42, "ק": 0.36}
_HEBREW_ASCENDERS = {"ל": 1.46}
_HEBREW_TOP_SMALL = {"י": (0.50, -0.46)}  # (height_ratio, baseline_offset)
_HEBREW_COMMA = {",": (0.34, 0.18)}
_LATIN_DESCENDERS = {"g": 0.35, "j": 0.36, "p": 0.36, "q": 0.36, "y": 0.35}
_LATIN_ASCENDERS = set("bdfhkltABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


@dataclass
class HumanStrokePriors:
    """Empirical human handwriting variance priors measured across real handwritten samples."""

    stroke_width_cv: float = 0.21
    ink_density_std: float = 0.16
    edge_roughness_amp: float = 0.18
    tilt_std_deg: float = 3.2
    aspect_jitter_cv: float = 0.085
    baseline_offset_std: float = 0.065
    samples_analyzed: int = 0


def contains_hebrew(text: str) -> bool:
    return any("\u0590" <= ch <= "\u05FF" for ch in text)


def detect_text_script(text: str) -> Literal["latin", "hebrew", "mixed"]:
    heb = sum(1 for ch in text if "\u0590" <= ch <= "\u05FF")
    lat = sum(1 for ch in text if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
    if heb > 0 and lat > 0:
        return "mixed"
    if heb > 0:
        return "hebrew"
    return "latin"


def to_visual_bidi_line(logical_line: str) -> str:
    """Convert a logical RTL/mixed string into visual left-to-right glyph sequence."""
    if not contains_hebrew(logical_line):
        return logical_line
    try:
        return get_display(logical_line, base_dir="R")
    except Exception:
        return logical_line[::-1]


def _clean_hebrew_sample(img_arr: np.ndarray, ch: str) -> Optional[tuple[GlyphTemplate, dict[str, float]]]:
    """Clean, gently deskew, normalize, and measure one raw crop from sivan22/hebrew-handwritten-dataset."""
    if img_arr.ndim == 3:
        gray = cv2.cvtColor(img_arr, cv2.COLOR_RGB2GRAY)
    else:
        gray = img_arr.copy()

    h, w = gray.shape[:2]
    if h < 10 or w < 8:
        return None

    # Bright white paper background -> extract normalized ink darkness
    bg_luma = float(np.percentile(gray, 90))
    darkness = np.clip(bg_luma - gray.astype(np.float32), 0.0, 255.0)
    if float(darkness.max()) < 35.0:
        return None

    u8 = np.clip(darkness, 0, 255).astype(np.uint8)
    otsu_val, _ = cv2.threshold(u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thresh = max(28.0, float(otsu_val) * 0.72)
    mask = (darkness >= thresh).astype(np.uint8)

    # Remove tiny corner speckles
    num_cc, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    clean_mask = np.zeros_like(mask)
    min_area = 6 if ch == "," else 14
    for lbl in range(1, num_cc):
        if int(stats[lbl, cv2.CC_STAT_AREA]) >= min_area:
            clean_mask[labels == lbl] = 1

    ys, xs = np.where(clean_mask > 0)
    if len(ys) < 12:
        return None

    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop_d = darkness[y0:y1, x0:x1]
    crop_m = clean_mask[y0:y1, x0:x1]

    # Measure raw stroke metrics for HumanStrokePriors before resizing
    dist = cv2.distanceTransform(crop_m, cv2.DIST_L2, 5)
    nz_dist = dist[crop_m > 0]
    stroke_w = float(np.percentile(nz_dist, 82) * 2.0) if len(nz_dist) else 4.0
    p92 = max(40.0, float(np.percentile(crop_d[crop_m > 0], 92)))
    dil = cv2.dilate(crop_m, np.ones((3, 3), np.uint8), iterations=1)
    alpha = np.clip((crop_d / p92) * dil.astype(np.float32), 0.0, 1.0).astype(np.float32)
    intensity = np.clip(crop_d / 255.0, 0.0, 1.0).astype(np.float32)

    # Measure orientation / slant angle via image moments for tilt distribution prior
    m = cv2.moments(crop_m)
    tilt_deg = 0.0
    if abs(m["mu02"]) > 1e-3:
        tilt_deg = float(np.clip(math.degrees(math.atan2(m["mu11"], m["mu02"])), -22.0, 22.0))

    core = cv2.erode(crop_m, np.ones((3, 3), np.uint8), iterations=1)
    core_vals = intensity[core > 0] if int(core.sum()) >= 8 else intensity[crop_m > 0]
    density_std = float(np.std(core_vals)) if len(core_vals) else 0.14

    # Typographic Hebrew baseline & height calibration
    ch_h, ch_w = alpha.shape
    raw_aspect = ch_w / max(8.0, float(ch_h))

    if ch in _HEBREW_COMMA:
        h_ratio, b_off = _HEBREW_COMMA[ch]
    elif ch in _HEBREW_TOP_SMALL:
        h_ratio, b_off = _HEBREW_TOP_SMALL[ch]
    elif ch in _HEBREW_ASCENDERS:
        h_ratio = _HEBREW_ASCENDERS[ch]
        b_off = 0.02
    elif ch in _HEBREW_DESCENDERS:
        b_off = _HEBREW_DESCENDERS[ch]
        h_ratio = 1.0 + b_off
    else:
        h_ratio = 1.02
        b_off = 0.02

    # Preserve organic width variation relative to normalized target height
    w_ratio = float(np.clip(raw_aspect * h_ratio, 0.24, 1.45))

    # Normalize bitmap to canonical resolution (~96px height) for fast crisp compositing
    target_h = max(24, min(140, int(round(88.0 * h_ratio))))
    target_w = max(14, min(140, int(round(88.0 * w_ratio))))
    interp = cv2.INTER_AREA if target_h < ch_h else cv2.INTER_CUBIC
    alpha_n = np.clip(cv2.resize(alpha, (target_w, target_h), interpolation=interp), 0.0, 1.0).astype(np.float32)
    inten_n = np.clip(cv2.resize(intensity, (target_w, target_h), interpolation=interp), 0.0, 1.0).astype(np.float32)

    tmpl = GlyphTemplate(
        char=ch,
        alpha=alpha_n,
        intensity=inten_n,
        baseline_offset=b_off,
        height_ratio=h_ratio,
        width_ratio=w_ratio,
        source="dataset",
    )
    stats_out = {
        "stroke_w_norm": stroke_w / max(10.0, float(ch_h)),
        "density_std": density_std,
        "tilt_deg": tilt_deg,
        "raw_aspect": raw_aspect,
    }
    return tmpl, stats_out


def _clean_emnist_sample(img_arr: np.ndarray, ch: str) -> Optional[GlyphTemplate]:
    """Convert upright 28x28 white-on-black EMNIST ByClass crop to crisp high-res GlyphTemplate."""
    arr = img_arr.astype(np.float32)
    if float(arr.max()) < 60.0:
        return None

    # Smoothly upscale 28x28 -> 84x84 with mild stroke edge sharpening for crisp 300 DPI synthesis
    up = cv2.resize(arr, (84, 84), interpolation=cv2.INTER_CUBIC)
    up = cv2.GaussianBlur(up, (3, 3), 0.55)
    # Soft threshold ramp eliminating fuzzy 28px JPEG/interpolation haze
    norm = np.clip((up - 42.0) / 168.0, 0.0, 1.0).astype(np.float32)

    ys, xs = np.where(norm > 0.08)
    if len(ys) < 25:
        return None
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    alpha = norm[y0:y1, x0:x1]
    gh, gw = alpha.shape
    raw_aspect = gw / max(8.0, float(gh))

    if ch in _LATIN_DESCENDERS:
        b_off = _LATIN_DESCENDERS[ch]
        h_ratio = 1.0 + b_off
    elif ch in _LATIN_ASCENDERS:
        b_off = 0.0
        h_ratio = 1.38
    else:
        b_off = 0.0
        h_ratio = 1.0

    w_ratio = float(np.clip(raw_aspect * h_ratio, 0.25, 1.35))
    return GlyphTemplate(
        char=ch,
        alpha=alpha,
        intensity=np.clip(alpha * 0.94, 0.0, 1.0).astype(np.float32),
        baseline_offset=b_off,
        height_ratio=h_ratio,
        width_ratio=w_ratio,
        source="dataset",
    )


class DatasetManager:
    """Manages cached real handwritten glyph banks (Hebrew HF dataset & EMNIST ByClass) + human priors."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.cache_dir = DATASETS_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._hebrew_bank: Optional[dict[str, list[GlyphTemplate]]] = None
        self._emnist_bank: Optional[dict[str, list[GlyphTemplate]]] = None
        self._priors: Optional[HumanStrokePriors] = None

    def _save_glyph_pack(self, prefix: str, bank: dict[str, list[GlyphTemplate]]) -> None:
        arrays: dict[str, np.ndarray] = {}
        manifest: dict[str, list[dict[str, Any]]] = {}
        for ch, variants in bank.items():
            items = []
            for tmpl in variants:
                ka = f"g_{len(arrays)}_a"
                ki = f"g_{len(arrays)}_i"
                arrays[ka] = tmpl.alpha
                arrays[ki] = tmpl.intensity
                items.append(
                    {
                        "a": ka,
                        "i": ki,
                        "baseline_offset": tmpl.baseline_offset,
                        "height_ratio": tmpl.height_ratio,
                        "width_ratio": tmpl.width_ratio,
                    }
                )
            manifest[ch] = items
        (self.cache_dir / f"{prefix}_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        np.savez_compressed(self.cache_dir / f"{prefix}_bank.npz", **arrays)

    def _load_glyph_pack(self, prefix: str) -> Optional[dict[str, list[GlyphTemplate]]]:
        man_path = self.cache_dir / f"{prefix}_manifest.json"
        npz_path = self.cache_dir / f"{prefix}_bank.npz"
        if not (man_path.exists() and npz_path.exists()):
            return None
        try:
            manifest = json.loads(man_path.read_text(encoding="utf-8"))
            bank: dict[str, list[GlyphTemplate]] = {}
            with np.load(npz_path) as data:
                for ch, items in manifest.items():
                    bank[ch] = [
                        GlyphTemplate(
                            char=ch,
                            alpha=data[item["a"]].astype(np.float32),
                            intensity=data[item["i"]].astype(np.float32),
                            baseline_offset=float(item["baseline_offset"]),
                            height_ratio=float(item["height_ratio"]),
                            width_ratio=float(item["width_ratio"]),
                            source="dataset",
                        )
                        for item in items
                    ]
            return bank
        except Exception as exc:
            logger.warning("Failed to load cached %s glyph pack: %s", prefix, exc)
            return None

    def get_hebrew_glyphs_and_priors(
        self, variants_per_char: int = 12
    ) -> tuple[dict[str, list[GlyphTemplate]], HumanStrokePriors]:
        """Load cached multi-variant Hebrew glyph bank (28 classes) & measured human priors."""
        priors_path = self.cache_dir / "human_priors.json"
        if self._hebrew_bank is not None and self._priors is not None:
            return self._hebrew_bank, self._priors

        cached_bank = self._load_glyph_pack("hebrew")
        if cached_bank is not None and priors_path.exists():
            try:
                p_dict = json.loads(priors_path.read_text(encoding="utf-8"))
                self._hebrew_bank = cached_bank
                self._priors = HumanStrokePriors(**p_dict)
                return self._hebrew_bank, self._priors
            except Exception:
                pass

        # Build from sivan22/hebrew-handwritten-dataset via Hugging Face datasets
        try:
            from datasets import load_dataset

            ds = load_dataset("sivan22/hebrew-handwritten-dataset", split="train")
            names: list[str] = list(ds.features["label"].names)

            bank: dict[str, list[GlyphTemplate]] = {n: [] for n in names}
            stroke_ws: list[float] = []
            density_stds: list[float] = []
            tilts: list[float] = []
            aspects_by_char: dict[str, list[float]] = {n: [] for n in names}
            sample_cap = max(variants_per_char, 14)

            for row in ds:
                ch = names[int(row["label"])]
                if len(bank[ch]) >= sample_cap:
                    if all(len(v) >= variants_per_char for v in bank.values()):
                        break
                    continue
                cleaned = _clean_hebrew_sample(np.array(row["image"]), ch)
                if cleaned is None:
                    continue
                tmpl, st = cleaned
                if len(bank[ch]) < variants_per_char:
                    bank[ch].append(tmpl)
                stroke_ws.append(st["stroke_w_norm"])
                density_stds.append(st["density_std"])
                tilts.append(st["tilt_deg"])
                aspects_by_char[ch].append(st["raw_aspect"])

            # Compute empirical human statistical priors across real writers
            sw_cv = float(np.std(stroke_ws) / max(0.02, np.mean(stroke_ws))) if len(stroke_ws) > 10 else 0.21
            d_std = float(np.median(density_stds)) if density_stds else 0.16
            t_std = float(np.std(tilts)) if len(tilts) > 10 else 3.2
            aspect_cvs = [
                float(np.std(vals) / max(0.2, np.mean(vals)))
                for vals in aspects_by_char.values()
                if len(vals) >= 4
            ]
            asp_cv = float(statistics.median(aspect_cvs)) if aspect_cvs else 0.085

            priors = HumanStrokePriors(
                stroke_width_cv=round(float(np.clip(sw_cv, 0.08, 0.38)), 4),
                ink_density_std=round(float(np.clip(d_std, 0.06, 0.35)), 4),
                edge_roughness_amp=round(float(np.clip(d_std * 1.15, 0.08, 0.35)), 4),
                tilt_std_deg=round(float(np.clip(t_std, 1.2, 6.5)), 3),
                aspect_jitter_cv=round(float(np.clip(asp_cv, 0.03, 0.16)), 4),
                baseline_offset_std=0.068,
                samples_analyzed=len(stroke_ws),
            )
            self._save_glyph_pack("hebrew", bank)
            priors_path.write_text(json.dumps(asdict(priors), indent=2), encoding="utf-8")
            self._hebrew_bank = bank
            self._priors = priors
            logger.info(
                "Cached sivan22/hebrew-handwritten-dataset: %d classes, %d priors samples",
                len(bank),
                priors.samples_analyzed,
            )
            return bank, priors
        except Exception as exc:
            logger.warning("Could not load sivan22/hebrew-handwritten-dataset (%s); using default priors.", exc)
            self._hebrew_bank = {}
            self._priors = HumanStrokePriors()
            return self._hebrew_bank, self._priors

    def get_emnist_glyphs(self, variants_per_char: int = 8) -> dict[str, list[GlyphTemplate]]:
        """Stream and cache multi-variant EMNIST ByClass real handwritten Latin/digit crops."""
        if self._emnist_bank is not None:
            return self._emnist_bank

        cached = self._load_glyph_pack("emnist_byclass")
        if cached is not None:
            self._emnist_bank = cached
            return cached

        try:
            from datasets import load_dataset

            ds = load_dataset("nik662/emnist-byclass-processed", split="test", streaming=True)
            bank: dict[str, list[GlyphTemplate]] = {c: [] for c in _EMNIST_BYCLASS_CHARS}
            # Scan bounded stream until all 62 classes have enough variants (or max rows)
            for idx, row in enumerate(ds):
                lbl = int(row["label"])
                if not (0 <= lbl < len(_EMNIST_BYCLASS_CHARS)):
                    continue
                ch = _EMNIST_BYCLASS_CHARS[lbl]
                if len(bank[ch]) >= variants_per_char:
                    if all(len(v) >= variants_per_char for v in bank.values()):
                        break
                    continue
                tmpl = _clean_emnist_sample(np.array(row["image"], dtype=np.uint8), ch)
                if tmpl is not None:
                    bank[ch].append(tmpl)
                if idx >= 18000:
                    break

            non_empty = {k: v for k, v in bank.items() if v}
            if non_empty:
                self._save_glyph_pack("emnist_byclass", non_empty)
            self._emnist_bank = non_empty
            logger.info("Cached EMNIST ByClass glyph bank: %d/%d classes", len(non_empty), len(_EMNIST_BYCLASS_CHARS))
            return non_empty
        except Exception as exc:
            logger.warning("Could not load EMNIST ByClass dataset (%s).", exc)
            self._emnist_bank = {}
            return {}


@lru_cache(maxsize=1)
def get_dataset_manager() -> DatasetManager:
    return DatasetManager(get_settings())
