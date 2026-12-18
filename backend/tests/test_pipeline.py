"""Comprehensive end-to-end tests for assets, input parsing, CV style extraction, synthesis, and A4 composition."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import cv2
import pymupdf as fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.assets.asset_builder import (
    A4_DPI,
    A4_H,
    A4_W,
    build_calibration_assets,
    build_paper_texture,
    get_calibration_grid_spec,
)
from app.config import FONTS_DIR
from app.main import app
from app.models.schemas import HumanizeSettings
from app.services.a4_compositor import A4CompositorService
from app.services.equation_renderer import render_equation_box
from app.services.input_parser import InputParserService, blocks_to_markdown, parse_markdown_to_blocks
from app.services.style_extractor import StyleExtractorService, build_preset_style
from app.services.synthesizer import get_synthesis_engine


def _find_any_ttf() -> Path:
    fonts = sorted(FONTS_DIR.glob("*.ttf"))
    assert fonts, "Expected bundled OFL handwriting TTF fonts in assets/fonts"
    return fonts[0]


def test_assets_and_fonts_integrity() -> None:
    for ptype in ("ruled", "plain", "grid", "dotgrid", "vintage"):
        p = build_paper_texture(ptype)
        assert p.exists()
        with Image.open(p) as im:
            assert im.size == (A4_W, A4_H)

    cal_png, cal_pdf, cal_spec = build_calibration_assets()
    assert cal_png.exists() and cal_pdf.exists() and cal_spec.exists()
    spec = json.loads(cal_spec.read_text(encoding="utf-8"))
    assert spec["version"] == 2
    assert spec["page_count"] == 2
    assert spec["unique_glyph_count"] == 94
    assert len(spec["pages"]) == 2
    assert len(spec["pages"][0]["cells"]) == 70
    assert len(spec["pages"][1]["cells"]) == 35
    assert len(spec["cells"]) == 105
    cal_doc = fitz.open(str(cal_pdf))
    assert len(cal_doc) == 2
    cal_doc.close()

    for font_path in FONTS_DIR.glob("*.ttf"):
        loaded = ImageFont.truetype(str(font_path), size=48)
        assert loaded is not None


def test_markdown_and_pdf_parser() -> None:
    md = "# Lecture 1\n\n## Key Points\n- First bullet\n  - Nested bullet\n1. Step one\n> Important quote\n---\nParagraph **bold** and ==highlighted== text."
    blocks = parse_markdown_to_blocks(md)
    types = [b.type for b in blocks]
    assert "heading" in types
    assert "bullet_item" in types
    assert "numbered_item" in types
    assert "quote" in types
    assert "divider" in types

    # Create a real multi-font PDF in memory and verify layout-aware extraction
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 80), "Quantum Mechanics Summary", fontsize=22)
    page.insert_text((72, 120), "Core Postulates", fontsize=16)
    page.insert_text((72, 150), "• Wavefunction encodes system state.", fontsize=11)
    page.insert_text((72, 170), "• Observables correspond to Hermitian operators.", fontsize=11)
    pdf_bytes = doc.tobytes()

    import asyncio

    parser = InputParserService()
    parsed = asyncio.run(parser.parse_pdf(pdf_bytes))
    assert parsed.source_type == "pdf"
    assert "# Quantum Mechanics Summary" in parsed.markdown
    assert "## Core Postulates" in parsed.markdown
    assert "- Wavefunction encodes system state." in parsed.markdown


def test_calibration_sheet_skewed_extraction() -> None:
    cal_png, _, _ = build_calibration_assets(page=1)
    spec = get_calibration_grid_spec(page=1)
    img = Image.open(cal_png).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(_find_any_ttf()), size=56)

    target_chars = list("ABaegpy01")
    for cell in spec["cells"]:
        if cell["label"] in target_chars:
            bx = cell["x"] + int(cell["w"] * 0.25)
            by = cell["y"] + int(cell["h"] * cell["baseline_y_frac"])
            draw.text((bx, by), cell["label"], fill=(22, 54, 148), font=font, anchor="ls")

    # Apply realistic camera perspective skew + slight shadow
    arr = np.array(img)
    h, w = arr.shape[:2]
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    dst = np.array([[45, 30], [w - 25, 65], [w - 50, h - 25], [20, h - 55]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(src, dst)
    skewed = cv2.warpPerspective(arr, M, (w, h), borderValue=(232, 229, 224))

    buf = io.BytesIO()
    Image.fromarray(skewed).save(buf, format="PNG")

    extractor = StyleExtractorService()
    style_data = extractor.analyze_reference_image(buf.getvalue(), mode="auto", sample_name="Test Cal Sheet")
    prof = style_data.profile

    assert prof.mode_detected == "calibration"
    assert prof.calibration_pages == [1]
    assert prof.extracted_glyph_count >= len(target_chars)
    assert "g" in style_data.glyph_bank and "a" in style_data.glyph_bank
    assert len(style_data.glyph_bank["e"]) == 2  # Primary + duplicate 'e' variant extracted
    # Descender 'g' should extend noticeably further below baseline than 'a'
    assert style_data.glyph_bank["g"][0].baseline_offset > style_data.glyph_bank["a"][0].baseline_offset
    # Blue ink should have dominant blue channel
    r, g, b = prof.ink_rgb
    assert b > r + 40


def test_freeform_sample_and_transcript_alignment() -> None:
    img = Image.new("RGB", (1100, 420), (249, 246, 238))
    draw = ImageDraw.Draw(img)
    # Add ruled lines to test line suppression
    for y in (120, 220, 320):
        draw.line([(40, y), (1060, y)], fill=(185, 205, 225), width=2)
    font = ImageFont.truetype(str(_find_any_ttf()), size=52)
    draw.text((90, 120), "quick brown fox", fill=(25, 45, 115), font=font, anchor="ls")
    draw.text((90, 220), "jumps over dog", fill=(25, 45, 115), font=font, anchor="ls")

    buf = io.BytesIO()
    img.save(buf, format="PNG")

    extractor = StyleExtractorService()
    style_data = extractor.analyze_reference_image(
        buf.getvalue(),
        mode="freeform",
        transcript="quick brown fox jumps over dog",
        sample_name="Freeform Note",
    )
    prof = style_data.profile
    assert prof.mode_detected == "freeform"
    assert prof.stroke_width_px > 1.5
    assert prof.ink_rgb[2] > prof.ink_rgb[0] + 20
    assert prof.extracted_glyph_count >= 5


def test_end_to_end_api_multipage_generation_and_export() -> None:
    long_paragraphs = "\n\n".join(
        [
            f"## Section {i}: Adaptive Handwriting Synthesis\n"
            f"- Point A: **Ink density** varies naturally along ==every stroke== on A4 paper.\n"
            f"- Point B: Baseline jitter, _slant consistency_, and __margin wobble__ keep pages realistic.\n"
            f"1. Paragraph {i}: Computer vision extracts glyph geometry, stroke width, and ink tone directly from your sample."
            for i in range(1, 14)
        ]
    )

    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_presets = client.get("/api/presets")
        assert r_presets.status_code == 200
        assert len(r_presets.json()["papers"]) == 5

        r_cal = client.get("/api/calibration/template?format=pdf")
        assert r_cal.status_code == 200
        assert r_cal.headers["content-type"] == "application/pdf"

        r_gen = client.post(
            "/api/generate",
            json={
                "markdown": f"# Personal Study Notes\n\n{long_paragraphs}",
                "preset_style": "natural_cursive",
                "settings": {
                    "paper_type": "ruled",
                    "ink_mode": "fountain_indigo",
                    "realism_mode": "scanned",
                    "font_size": 56.0,
                    "seed": 123,
                },
            },
        )
        assert r_gen.status_code == 200
        data = r_gen.json()
        assert data["page_count"] >= 2
        assert len(data["pages"]) == data["page_count"]

        # Verify 300 DPI A4 PNG download
        r_png = client.get(data["pages"][0]["download_png_url"])
        assert r_png.status_code == 200
        with Image.open(io.BytesIO(r_png.content)) as page_im:
            assert page_im.size == (A4_W, A4_H)

        # Verify multi-page A4 PDF export
        r_pdf = client.get(data["pdf_download_url"])
        assert r_pdf.status_code == 200
        pdf_doc = fitz.open(stream=r_pdf.content, filetype="pdf")
        assert len(pdf_doc) == data["page_count"]
        rect = pdf_doc[0].rect
        assert abs(rect.width - 595.28) < 2.0
        assert abs(rect.height - 841.89) < 2.0

        # Verify ZIP export
        r_zip = client.get(data["zip_download_url"])
        assert r_zip.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
            assert len(zf.namelist()) == data["page_count"]


def test_api_parse_style_analyze_and_engine_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.input_parser import GeminiVisionOCRAdapter
    from app.services.style_extractor import build_preset_style
    from app.services.synthesizer import get_synthesis_engine

    # 1. Verify FewShotTorchEngine and ExternalInferenceEngine instantiate and fall back cleanly
    preset = build_preset_style("neat_print")
    compositor = A4CompositorService()
    for eng in ("fewshot_torch", "external_api"):
        engine_obj = get_synthesis_engine(eng)
        assert engine_obj is not None
        res = compositor.generate(
            "# Engine Check\n- Fallback verified",
            preset,
            HumanizeSettings(engine=eng, paper_type="grid", realism_mode="desk_photo"),
        )
        assert res.page_count == 1

    # 2. Verify /api/parse with .md, .pdf, and mocked Gemini image OCR
    async def _fake_gemini(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return "# Transcribed Note\n- Item 1\n- Item 2"

    monkeypatch.setattr(GeminiVisionOCRAdapter, "is_available", lambda self: True)
    monkeypatch.setattr(GeminiVisionOCRAdapter, "extract_markdown", _fake_gemini)

    tiny_img = io.BytesIO()
    Image.new("RGB", (120, 80), (255, 255, 255)).save(tiny_img, format="PNG")

    with TestClient(app) as client:
        r_md = client.post(
            "/api/parse",
            files={"file": ("notes.md", b"# Quick Title\n- Alpha\n- Beta", "text/markdown")},
        )
        assert r_md.status_code == 200
        assert r_md.json()["source_type"] == "text"

        r_img = client.post(
            "/api/parse",
            files={"file": ("note.png", tiny_img.getvalue(), "image/png")},
            data={"ocr_provider": "gemini"},
        )
        assert r_img.status_code == 200
        assert r_img.json()["ocr_engine_used"] == "gemini"
        assert "# Transcribed Note" in r_img.json()["markdown"]

        # 3. Analyze style image via HTTP and generate A4 note from returned style_id
        cal_png, _, _ = build_calibration_assets(page=1)
        spec = get_calibration_grid_spec(page=1)
        cal_im = Image.open(cal_png).convert("RGB")
        draw = ImageDraw.Draw(cal_im)
        font = ImageFont.truetype(str(_find_any_ttf()), size=52)
        for cell in spec["cells"]:
            if cell["label"] in {"H", "e", "l", "o", "W", "r", "d"}:
                draw.text(
                    (cell["x"] + 25, cell["y"] + int(cell["h"] * cell["baseline_y_frac"])),
                    cell["label"],
                    fill=(20, 48, 136),
                    font=font,
                    anchor="ls",
                )
        cal_buf = io.BytesIO()
        cal_im.save(cal_buf, format="PNG")

        r_style = client.post(
            "/api/style/analyze",
            files={"file": ("my_cal.png", cal_buf.getvalue(), "image/png")},
            data={"mode": "auto"},
        )
        assert r_style.status_code == 200
        style_id = r_style.json()["style_id"]
        assert r_style.json()["mode_detected"] == "calibration"

        r_gen = client.post(
            "/api/generate",
            json={
                "markdown": "# Hello World\n\n- Testing personal **calibrated** glyphs.",
                "style_id": style_id,
                "settings": {"paper_type": "ruled", "ink_mode": "sampled", "realism_mode": "clean"},
            },
        )
        assert r_gen.status_code == 200
        assert r_gen.json()["style_id"] == style_id


def test_hebrew_dataset_rtl_ttf_export_and_scan_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.a4_compositor import get_job_store
    from app.services.dataset_loader import get_dataset_manager
    from app.services.style_extractor import get_style_store

    dm = get_dataset_manager()
    heb_bank, priors = dm.get_hebrew_glyphs_and_priors(variants_per_char=12)
    assert len(heb_bank) == 28
    assert all(len(v) >= 8 for v in heb_bank.values())
    assert priors.samples_analyzed >= 1000

    emnist_bank = dm.get_emnist_glyphs(variants_per_char=8)
    assert len(emnist_bank) == 62

    hebrew_md = (
        "# סיכום שיעור: אלגברה לינארית\n\n"
        "- וקטור עצמי נשמר תחת העתקה לינארית.\n"
        "- ערך עצמי מתאר את מקדם המתיחה.\n"
        "> חשוב לבדוק תלות לינארית לפני חישוב הבסיס."
    )

    with TestClient(app) as client:
        # 1. Generate Hebrew RTL A4 page
        r_heb = client.post(
            "/api/generate",
            json={
                "markdown": hebrew_md,
                "preset_style": "natural_cursive",
                "settings": {
                    "paper_type": "ruled",
                    "ink_mode": "fountain_indigo",
                    "realism_mode": "desk_photo",
                    "hebrew_rtl_auto": True,
                },
            },
        )
        assert r_heb.status_code == 200
        heb_data = r_heb.json()
        assert heb_data["script_detected"] == "hebrew"
        assert heb_data["priors_applied"] is True
        job_id = heb_data["job_id"]

        # 2. Apply all Adobe Scan filters non-destructively
        for preset in ("auto_color", "black_white", "grayscale", "whiteboard", "original"):
            r_flt = client.post(
                f"/api/jobs/{job_id}/filter",
                json={"preset": preset, "intensity": 1.0, "contrast": 0.05, "brightness": 0.0, "sharpness": 0.25},
            )
            assert r_flt.status_code == 200
            fdata = r_flt.json()
            assert fdata["preset"] == preset
            r_prev = client.get(fdata["pages"][0]["preview_url"])
            assert r_prev.status_code == 200

        # Verify filtered 300 DPI black_white PDF export
        r_bw_pdf = client.get(f"/api/jobs/{job_id}/export/pdf?filter=black_white&intensity=1.0")
        assert r_bw_pdf.status_code == 200
        bw_doc = fitz.open(stream=r_bw_pdf.content, filetype="pdf")
        assert len(bw_doc) == heb_data["page_count"]

        # 3. Export custom TTF font and verify PIL loads it cleanly
        r_ttf = client.get(f"/api/style/{heb_data['style_id']}/export-font")
        assert r_ttf.status_code == 200
        loaded_ttf = ImageFont.truetype(io.BytesIO(r_ttf.content), size=44)
        assert loaded_ttf is not None

        # 4. Verify job persistence across memory store clear & 404 on unknown explicit style_id
        get_job_store()._jobs.clear()
        r_after_clear = client.get(f"/api/jobs/{job_id}/pages/1?format=webp")
        assert r_after_clear.status_code == 200

        r_missing_style = client.post(
            "/api/generate",
            json={"markdown": "hello", "style_id": "sty_does_not_exist_123"},
        )
        assert r_missing_style.status_code == 404

        # 5. Live unmocked EasyOCR image parsing test
        note_img = Image.new("RGB", (680, 220), (255, 255, 255))
        d = ImageDraw.Draw(note_img)
        sys_font = None
        for cand in ("/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            if Path(cand).exists():
                sys_font = ImageFont.truetype(cand, size=34)
                break
        if sys_font is None:
            sys_font = ImageFont.truetype(str(_find_any_ttf()), size=38)
        d.text((32, 32), "PROJECT NOTES", fill=(15, 15, 20), font=sys_font)
        d.text((32, 100), "Review calibration accuracy", fill=(20, 20, 25), font=sys_font)
        img_buf = io.BytesIO()
        note_img.save(img_buf, format="PNG")

        r_ocr = client.post(
            "/api/parse",
            files={"file": ("printed_note.png", img_buf.getvalue(), "image/png")},
            data={"ocr_provider": "easyocr"},
        )
        assert r_ocr.status_code == 200
        assert r_ocr.json()["ocr_engine_used"] == "easyocr"
        assert "NOTES" in r_ocr.json()["markdown"].upper()


def test_3d_desk_photo_pipeline_and_multipage_export() -> None:
    import time

    from app.assets.surfaces import build_all_surface_textures
    from app.services.desk_photo import DeskPhotoConfig, render_desk_photo

    surfaces = build_all_surface_textures()
    assert set(surfaces.keys()) == {
        "study_desk_wood",
        "bedsheet_fabric",
        "hostel_table_matte",
        "dark_desk_mat",
    }

    # Build a crisp flat test page first
    flat_img = Image.new("RGB", (2480, 3508), (255, 255, 255))
    d = ImageDraw.Draw(flat_img)
    font = ImageFont.truetype(str(_find_any_ttf()), size=52)
    for idx in range(18):
        d.text((220, 280 + idx * 140), f"3D Physics Paper Check Line {idx + 1}", fill=(22, 48, 128), font=font)
    flat_arr = np.array(flat_img, dtype=np.uint8)

    # 1. Verify curled_edges on dark_desk_mat: non-white matte reflectance + non-rectangular curved border
    # Warm texture cache
    _ = render_desk_photo(flat_arr, DeskPhotoConfig(), preview=True)

    t0 = time.perf_counter()
    curled = render_desk_photo(
        flat_arr,
        DeskPhotoConfig(
            surface="dark_desk_mat",
            posture="curled_edges",
            lighting="window_daylight",
            waviness=0.85,
            camera_angle=0.55,
            shadow_strength=0.70,
            camera_realism=0.55,
            seed=77,
        ),
        preview=True,
    )
    dt_prev = time.perf_counter() - t0
    assert curled.shape == (1400, 990, 3)
    assert dt_prev < 1.2

    # Paper interior must be matte (not blown digital #FFFFFF) and outer border dark desk mat
    center_patch = curled[600:800, 420:580]
    assert float(np.mean(center_patch)) < 245.0
    assert float(np.mean(curled[:30, :30])) < 95.0

    # Measure curved edge non-linearity along bottom paper boundary against straight chord
    gray_c = curled.mean(axis=2)
    bottom_ys = []
    xs_sample = range(180, 810, 15)
    for x in xs_sample:
        bright_rows = np.where(gray_c[850:, x] > 155.0)[0]
        if len(bright_rows) > 0:
            bottom_ys.append(float(850 + bright_rows[-1]))
    assert len(bottom_ys) >= 20
    xs_arr = np.arange(len(bottom_ys), dtype=np.float32)
    ys_arr = np.array(bottom_ys, dtype=np.float32)
    fit = np.poly1d(np.polyfit(xs_arr, ys_arr, 1))
    max_curve_dev = float(np.max(np.abs(ys_arr - fit(xs_arr))))
    assert max_curve_dev > 1.8

    # Also verify notebook_curve and folded_sheet render cleanly
    for posture, surface in (("notebook_curve", "hostel_table_matte"), ("folded_sheet", "study_desk_wood")):
        out_p = render_desk_photo(
            flat_arr,
            DeskPhotoConfig(surface=surface, posture=posture, waviness=0.7, seed=19),
            preview=True,
        )
        assert out_p.shape == (1400, 990, 3)

    # 2. Multi-page HTTP workflow: /api/generate -> /api/desk-photo/render -> filter -> /api/export PDF & ZIP
    long_lines = "\n".join(
        [f"- Point {i}: Non-destructive 3D smartphone desk simulation across multi-page notes." for i in range(1, 56)]
    )
    md = f"# Multi-Page Desk Photo Study\n\n{long_lines}"

    with TestClient(app) as client:
        r_presets = client.get("/api/presets")
        assert r_presets.status_code == 200
        assert "desk_photo" in r_presets.json()
        assert len(r_presets.json()["desk_photo"]["surfaces"]) == 4

        r_gen = client.post(
            "/api/generate",
            json={
                "markdown": md,
                "preset_style": "natural_cursive",
                "settings": {"paper_type": "ruled", "realism_mode": "clean", "font_size": 62},
            },
        )
        assert r_gen.status_code == 200
        job_data = r_gen.json()
        assert job_data["page_count"] >= 2
        job_id = job_data["job_id"]

        # Apply bedsheet + dim room + phone shadow via /api/desk-photo/render
        r_dp1 = client.post(
            "/api/desk-photo/render",
            json={
                "job_id": job_id,
                "page_number": 1,
                "surface": "bedsheet_fabric",
                "posture": "bed_soft",
                "lighting": "dim_room",
                "waviness": 0.68,
                "camera_angle": 0.52,
                "shadow_strength": 0.72,
                "phone_shadow": True,
                "camera_realism": 0.65,
                "seed": 101,
                "apply_to_all_pages": True,
                "preview": True,
            },
        )
        assert r_dp1.status_code == 200
        dp1 = r_dp1.json()
        assert dp1["width_px"] == 990 and dp1["height_px"] == 1400
        assert len(dp1["pages"]) == job_data["page_count"]

        r_p1_img = client.get(dp1["pages"][0]["preview_url"])
        r_p2_img = client.get(dp1["pages"][1]["preview_url"])
        assert r_p1_img.status_code == 200 and r_p2_img.status_code == 200
        assert r_p1_img.content != r_p2_img.content

        # Shuffle seed -> output must update
        r_dp2 = client.post(
            "/api/desk-photo/render",
            json={
                "job_id": job_id,
                "page_number": 1,
                "surface": "study_desk_wood",
                "posture": "folded_sheet",
                "lighting": "study_lamp",
                "waviness": 0.65,
                "camera_angle": 0.48,
                "shadow_strength": 0.65,
                "phone_shadow": False,
                "camera_realism": 0.60,
                "seed": 238,
                "apply_to_all_pages": True,
                "preview": True,
            },
        )
        assert r_dp2.status_code == 200
        dp2 = r_dp2.json()
        r_p1_shuf = client.get(dp2["pages"][0]["preview_url"])
        assert r_p1_shuf.status_code == 200
        assert r_p1_shuf.content != r_p1_img.content

        # Apply Adobe Scan filter non-destructively over active Desk Photo & verify /api/export PDF
        r_flt = client.post(
            f"/api/jobs/{job_id}/filter",
            json={"preset": "auto_color", "intensity": 1.0, "contrast": 0.05, "brightness": 0.0, "sharpness": 0.2},
        )
        assert r_flt.status_code == 200

        r_pdf = client.get(r_flt.json()["pdf_download_url"])
        assert r_pdf.status_code == 200
        doc = fitz.open(stream=r_pdf.content, filetype="pdf")
        assert len(doc) == job_data["page_count"]

        r_export = client.post(
            "/api/export",
            json={
                "job_id": job_id,
                "format": "zip",
                "realism_mode": "desk_photo",
            },
        )
        assert r_export.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_export.content)) as zf:
            assert len(zf.namelist()) == job_data["page_count"]


def test_paper_templates_registry_and_render_background() -> None:
    from app.assets.paper_templates import PAPER_TEMPLATES, resolve_paper_template

    expected_ids = {
        "plain_a4",
        "assignment_ruled",
        "assignment_bordered",
        "three_hole_ruled",
        "spiral_notebook",
        "lab_record_grid",
        "dotted_journal",
        "exam_ivory",
    }
    assert set(PAPER_TEMPLATES.keys()) == expected_ids

    for tid, tpl in PAPER_TEMPLATES.items():
        assert tpl.id == tid
        assert tpl.name and tpl.category
        assert tpl.margins.top > 0 and tpl.margins.right > 0 and tpl.margins.bottom > 0 and tpl.margins.left > 0
        assert tpl.line_height_px > 0
        assert isinstance(tpl.ruled, bool)

        # Arbitrary resolution/DPI rendering check
        small_bg = tpl.render_background(620, 877, 75)
        assert small_bg.shape == (877, 620, 3)
        assert small_bg.dtype == np.uint8

        full_bg = tpl.render_background(A4_W, A4_H, A4_DPI)
        assert full_bg.shape == (A4_H, A4_W, 3)

    # Verify assignment_ruled has NO binder holes on left margin unlike three_hole_ruled
    assign_bg = PAPER_TEMPLATES["assignment_ruled"].render_background(A4_W, A4_H, A4_DPI)
    three_hole_bg = PAPER_TEMPLATES["three_hole_ruled"].render_background(A4_W, A4_H, A4_DPI)
    assert float(assign_bg[500:540, 76:116].mean()) > 244.0
    assert float(three_hole_bg[500:540, 76:116].min()) < 225.0

    # Verify spiral_notebook has dark metallic punched spiral holes along left edge
    spiral_bg = PAPER_TEMPLATES["spiral_notebook"].render_background(A4_W, A4_H, A4_DPI)
    assert float(spiral_bg[120:400, 40:95].min()) < 75.0

    # Verify exam_ivory warm cream tint
    ivory_bg = PAPER_TEMPLATES["exam_ivory"].render_background(A4_W, A4_H, A4_DPI)
    assert float(ivory_bg[:, :, 0].mean()) > float(ivory_bg[:, :, 2].mean()) + 12.0

    # Verify line_opacity toggles visible lines/grid/dots cleanly
    for tid in ("assignment_ruled", "lab_record_grid", "dotted_journal"):
        tpl = PAPER_TEMPLATES[tid]
        full = tpl.render_background(A4_W, A4_H, A4_DPI, line_opacity=1.0)
        hidden = tpl.render_background(A4_W, A4_H, A4_DPI, line_opacity=0.0)
        assert not np.array_equal(full, hidden)

    # Verify legacy aliases resolve seamlessly
    assert resolve_paper_template("ruled").id == "three_hole_ruled"
    assert resolve_paper_template("plain").id == "plain_a4"
    assert resolve_paper_template("grid").id == "lab_record_grid"
    assert resolve_paper_template("dotgrid").id == "dotted_journal"
    assert resolve_paper_template("vintage").id == "vintage"


def test_paper_templates_api_margins_baselines_and_pdf_export() -> None:
    from app.assets.paper_templates import PAPER_TEMPLATES

    two_page_md = "\n\n".join(
        [
            f"## Topic {i}: Quantitative Mechanics & Lab Notes\n"
            f"- Observation {i}.1: Measured waveform amplitude across bounded interval.\n"
            f"- Observation {i}.2: Verified baseline stability and margin alignment on A4 sheet.\n"
            f"1. Step {i}: Record data points neatly before exporting 300 DPI PDF."
            for i in range(1, 18)
        ]
    )

    with TestClient(app) as client:
        r_tpl = client.get("/api/paper-templates")
        assert r_tpl.status_code == 200
        payload = r_tpl.json()
        assert payload["default_template"] == "three_hole_ruled"
        assert len(payload["templates"]) == 8
        for item in payload["templates"]:
            assert {"id", "name", "category", "margins", "line_height_px", "ruled", "preview_spec"}.issubset(
                item.keys()
            )

        # Verification across plain_a4, assignment_bordered, lab_record_grid
        for tid in ("plain_a4", "assignment_bordered", "lab_record_grid"):
            r_gen = client.post(
                "/api/generate",
                json={
                    "markdown": two_page_md,
                    "preset_style": "neat_print",
                    "settings": {
                        "paper_type": tid,
                        "ink_mode": "gel_black",
                        "realism_mode": "clean",
                        "font_size": 52.0,
                        "line_opacity": 0.9,
                        "seed": 42,
                    },
                },
            )
            assert r_gen.status_code == 200
            data = r_gen.json()
            assert data["page_count"] >= 2, f"Expected 2+ pages for {tid}"

            # Check full-res 300 DPI PNG matches dimensions & margins
            r_png = client.get(data["pages"][0]["download_png_url"])
            assert r_png.status_code == 200
            page_arr = np.array(Image.open(io.BytesIO(r_png.content)).convert("RGB"))
            assert page_arr.shape == (A4_H, A4_W, 3)

            # Compare against pure paper background to isolate ink pixels
            bg_arr = PAPER_TEMPLATES[tid].render_background(A4_W, A4_H, A4_DPI, line_opacity=0.9)
            diff = np.abs(page_arr.astype(np.int16) - bg_arr.astype(np.int16)).max(axis=2)
            ink_mask = diff > 35

            # Ensure ink pixels stay strictly inside safe left/right margins (no bleed onto border/left margin)
            tpl = PAPER_TEMPLATES[tid]
            safe_left_px = int(round(tpl.margins.left * (A4_DPI / 25.4))) - 24
            assert int(ink_mask[: A4_H - 120, : max(10, safe_left_px)].sum()) == 0

            # For ruled/grid templates, verify ink peaks align near printed rule/grid lines
            if tpl.ruled:
                row_ink = ink_mask[tpl.first_line_y_px - 90 : A4_H - 350, safe_left_px:].sum(axis=1)
                first_y = tpl.first_line_y_px
                pitch = tpl.line_height_px
                # Sample first 5 line windows centered slightly above each printed baseline
                hits = 0
                for k in range(5):
                    ly = first_y + k * pitch
                    rel_y = ly - (tpl.first_line_y_px - 90)
                    band = row_ink[max(0, rel_y - 36) : rel_y + 12]
                    if len(band) and int(band.max()) > 40:
                        hits += 1
                assert hits >= 4, f"Expected baselines on {tid} to align cleanly with ruled/grid lines"

            # Verify 300 DPI PDF export matches preview page count & A4 dimensions
            r_pdf = client.get(data["pdf_download_url"])
            assert r_pdf.status_code == 200
            pdf_doc = fitz.open(stream=r_pdf.content, filetype="pdf")
            assert len(pdf_doc) == data["page_count"]
            rect = pdf_doc[0].rect
            assert abs(rect.width - 595.28) < 2.0
            assert abs(rect.height - 841.89) < 2.0

            # Render PDF page 1 at preview width and confirm visual alignment with preview webp
            r_webp = client.get(data["pages"][0]["preview_url"])
            assert r_webp.status_code == 200
            prev_im = np.array(Image.open(io.BytesIO(r_webp.content)).convert("RGB"))
            pix = pdf_doc[0].get_pixmap(dpi=150)
            pdf_im = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
            pdf_resized = cv2.resize(pdf_im, (prev_im.shape[1], prev_im.shape[0]), interpolation=cv2.INTER_AREA)
            mean_abs_err = float(np.abs(pdf_resized.astype(np.float32) - prev_im.astype(np.float32)).mean())
            assert mean_abs_err < 6.0, f"PDF export diverged from preview on {tid}: MAE={mean_abs_err}"

        # Verify show_paper_lines=False & legacy paper_type values via /api/generate
        r_nolines = client.post(
            "/api/generate",
            json={
                "markdown": "# Unlined Guide Check\n- Clean sheet without printed horizontal lines.",
                "preset_style": "neat_print",
                "settings": {
                    "paper_type": "assignment_ruled",
                    "show_paper_lines": False,
                    "realism_mode": "clean",
                },
            },
        )
        assert r_nolines.status_code == 200
        nolines_png = client.get(r_nolines.json()["pages"][0]["download_png_url"])
        assert nolines_png.status_code == 200
        nl_arr = np.array(Image.open(io.BytesIO(nolines_png.content)).convert("RGB"))
        # Right margin edge strip has no blue rule pixels when show_paper_lines=False
        assert float(nl_arr[:, -80:, :].min()) > 238.0

        for legacy_ptype in ("ruled", "plain", "grid", "dotgrid", "vintage"):
            r_leg = client.post(
                "/api/generate",
                json={
                    "markdown": "# Legacy Alias Check\n- Backwards compatible.",
                    "preset_style": "natural_cursive",
                    "settings": {"paper_type": legacy_ptype, "realism_mode": "clean"},
                },
            )
            assert r_leg.status_code == 200
            assert r_leg.json()["page_count"] == 1


def _isolate_ink_mask(page_rgb: np.ndarray, bg_rgb: np.ndarray, thresh: int = 30) -> np.ndarray:
    diff = np.abs(page_rgb.astype(np.int16) - bg_rgb.astype(np.int16)).max(axis=2)
    return diff > thresh


def test_assignment_header_layouts_no_overlap_and_ink_consistency() -> None:
    from app.assets.paper_templates import PAPER_TEMPLATES
    from app.models.schemas import HeaderConfig, HeaderCustomField, HeaderFields
    from app.services.header_renderer import compute_body_start_y, render_page_header
    from app.services.humanizer import LineDynamicsPlanner
    from app.services.style_extractor import build_preset_style
    from app.services.synthesizer import get_synthesis_engine

    preset = build_preset_style("natural_cursive")
    engine = get_synthesis_engine("hybrid")
    settings = HumanizeSettings(
        paper_type="three_hole_ruled",
        ink_mode="fountain_indigo",
        realism_mode="clean",
        font_size=54.0,
        seed=42,
    )
    prepared = engine.prepare_style(preset, settings)
    planner = LineDynamicsPlanner(preset.profile, settings, settings.seed, priors=prepared.priors)

    fields = HeaderFields(
        title="Cloud Computing Assignment – 2",
        student_name="Tushar Kalyani",
        registration_no="22BCE0145",
        subject="CSE4001 – Distributed Systems",
        date="09 Dec 2026",
        custom_fields=[
            HeaderCustomField(label="Slot", value="L11+L12"),
            HeaderCustomField(label="Section", value="B2"),
        ],
    )

    tpl_3h = PAPER_TEMPLATES["three_hole_ruled"]
    margin_l = int(round(tpl_3h.margins.left * (A4_DPI / 25.4)))
    margin_r = int(round(tpl_3h.margins.right * (A4_DPI / 25.4)))
    margin_t = int(round(tpl_3h.margins.top * (A4_DPI / 25.4)))
    base_xh = settings.font_size * 0.72
    base_slant = preset.profile.slant_angle_deg - prepared.font_natural_slant

    # 1. Verify each layout renders cleanly & compute_body_start_y guarantees strict vertical clearance
    for layout_id in (
        "academic_top_margin",
        "classic_assignment",
        "top_right_block",
        "ruled_margin_header",
    ):
        hcfg = HeaderConfig(
            enabled=True,
            scope="first_page_only",
            layout=layout_id,
            fields=fields,
            underline_title=True,
            page_number_style="top_right",
        )
        plan = render_page_header(
            hcfg,
            page_num=1,
            total_pages=2,
            template=tpl_3h,
            engine=engine,
            prepared=prepared,
            settings=settings,
            planner=planner,
            margin_l=margin_l,
            margin_r=margin_r,
            margin_t=margin_t,
            first_baseline_y=float(tpl_3h.first_line_y_px),
            base_xh=base_xh,
            base_slant=base_slant,
        )
        assert plan.items, f"Expected rendered items for {layout_id}"
        assert plan.bottom_ink_y is not None

        body_y = compute_body_start_y(
            plan.bottom_ink_y,
            first_body_xh=base_xh * 1.38,  # H1 heading on first body line
            default_first_baseline_y=float(tpl_3h.first_line_y_px),
            line_pitch=float(tpl_3h.line_height_px),
            template=tpl_3h,
        )
        # Body baseline must be strictly below header ink by > 1.65 * H1 x-height + gap
        assert body_y >= plan.bottom_ink_y + (base_xh * 1.38) * 1.65 + 20.0
        # And snapped cleanly onto a printed ruled line
        offset_from_first = body_y - float(tpl_3h.first_line_y_px)
        assert abs(offset_from_first % float(tpl_3h.line_height_px)) < 1e-3

        # Verify horizontal bounds stay inside safe writing margins
        for item in plan.items:
            assert item.x >= margin_l - 8
            assert item.x + item.alpha.shape[1] <= A4_W - margin_r + 12

    # 2. Verify ruled_margin_header with standard fields fits strictly above first blue rule (y < 254 on 3-hole)
    compact_fields = HeaderFields(
        title="Cloud Computing Assignment – 2",
        student_name="Tushar Kalyani",
        registration_no="22BCE0145",
        subject="CSE4001",
        date="09 Dec 2026",
    )
    plan_margin = render_page_header(
        HeaderConfig(
            enabled=True,
            layout="ruled_margin_header",
            fields=compact_fields,
            underline_title=True,
            page_number_style="bottom_right",
        ),
        page_num=1,
        total_pages=1,
        template=tpl_3h,
        engine=engine,
        prepared=prepared,
        settings=settings,
        planner=planner,
        margin_l=margin_l,
        margin_r=margin_r,
        margin_t=margin_t,
        first_baseline_y=float(tpl_3h.first_line_y_px),
        base_xh=base_xh,
        base_slant=base_slant,
    )
    assert plan_margin.bottom_ink_y is not None
    assert plan_margin.bottom_ink_y <= 252.0, f"Expected ruled_margin_header above first rule (254), got {plan_margin.bottom_ink_y}"

    # 2b. Verify default layout is academic_top_margin and renders Left(custom), Center(course up + title down), Right(name up + reg down) strictly above top rule
    default_cfg = HeaderConfig(enabled=True, fields=fields)
    assert default_cfg.layout == "academic_top_margin"
    plan_atm = render_page_header(
        default_cfg,
        page_num=1,
        total_pages=1,
        template=tpl_3h,
        engine=engine,
        prepared=prepared,
        settings=settings,
        planner=planner,
        margin_l=margin_l,
        margin_r=margin_r,
        margin_t=margin_t,
        first_baseline_y=float(tpl_3h.first_line_y_px),
        base_xh=base_xh,
        base_slant=base_slant,
    )
    assert plan_atm.bottom_ink_y is not None
    assert plan_atm.bottom_ink_y <= 248.0, f"Expected academic_top_margin strictly above top rule (254), got {plan_atm.bottom_ink_y}"

    # Verify spatial separation of all 3 horizontal zones (Left custom fields, Center course/title, Right name/reg)
    atm_canvas = np.zeros((300, A4_W), dtype=np.float32)
    for item in plan_atm.items:
        y0, y1 = item.y, item.y + item.alpha.shape[0]
        x0, x1 = item.x, item.x + item.alpha.shape[1]
        if y1 > 0 and y0 < 300:
            sy0 = max(0, -y0)
            sy1 = item.alpha.shape[0] - max(0, y1 - 300)
            dy0, dy1 = max(0, y0), min(300, y1)
            atm_canvas[dy0:dy1, x0:x1] = np.maximum(atm_canvas[dy0:dy1, x0:x1], item.alpha[sy0:sy1, :])

    # Left zone has custom fields; Center upper & lower bands have Course & Title; Right upper & lower bands have Name & Reg. No.
    assert float(atm_canvas[60:248, margin_l : margin_l + 540].sum()) > 80.0
    assert float(atm_canvas[60:145, 900:1720].sum()) > 80.0   # Course name (up)
    assert float(atm_canvas[165:248, 900:1720].sum()) > 80.0  # Assignment title + underline (down)
    assert float(atm_canvas[60:145, A4_W - margin_r - 540 : A4_W - margin_r].sum()) > 80.0   # Name (up)
    assert float(atm_canvas[165:248, A4_W - margin_r - 540 : A4_W - margin_r].sum()) > 80.0  # Reg. No. (down)
    assert float(atm_canvas[250:300, :].sum()) == 0.0

    # 3. Verify compositor backwards-compatibility when header_config.enabled=False
    compositor = A4CompositorService()
    sample_md = "# Wavefunction Postulates\n\n- Every state belongs to Hilbert space.\n- Observables are Hermitian."
    res_none = compositor.generate(sample_md, preset, settings)
    res_disabled = compositor.generate(
        sample_md,
        preset,
        settings,
        header_config=HeaderConfig(enabled=False, fields=fields),
    )
    assert res_none.page_count == res_disabled.page_count
    assert res_none.pages[0].line_count == res_disabled.pages[0].line_count


def test_assignment_header_multipage_scopes_and_page_numbers() -> None:
    from app.assets.paper_templates import PAPER_TEMPLATES

    # Multi-page note (just over 1 full page without header so header cleanly causes / reshapes Page 2 overflow)
    body_md = "\n\n".join(
        [
            f"## Topic {i}: Distributed Consensus & Replication\n"
            f"- Point {i}.A: State machine replication preserves **linearizability** across replica quorums.\n"
            f"- Point {i}.B: Leader election timeouts avoid split-brain votes during transient network partitions.\n"
            f"1. Step {i}: Persist term metadata and append log entries monotonically before committing."
            for i in range(1, 10)
        ]
    )

    header_payload_base = {
        "enabled": True,
        "layout": "classic_assignment",
        "underline_title": True,
        "fields": {
            "title": "Cloud Computing Assignment – 2",
            "student_name": "Tushar Kalyani",
            "registration_no": "22BCE0145",
            "subject": "Distributed Systems (CSE4001)",
            "date": "09 Dec 2026",
            "custom_fields": [
                {"label": "Slot", "value": "L11+L12"},
                {"label": "Section", "value": "B"},
            ],
        },
    }

    with TestClient(app) as client:
        # Baseline without header
        r_base = client.post(
            "/api/generate",
            json={
                "markdown": body_md,
                "preset_style": "natural_cursive",
                "settings": {"paper_type": "three_hole_ruled", "realism_mode": "clean", "font_size": 54.0, "seed": 42},
            },
        )
        assert r_base.status_code == 200
        base_data = r_base.json()
        base_p1_lines = base_data["pages"][0]["line_count"]

        # 1. Scope: first_page_only + page_number_style: none
        r_fpo = client.post(
            "/api/generate",
            json={
                "markdown": body_md,
                "preset_style": "natural_cursive",
                "settings": {
                    "paper_type": "three_hole_ruled",
                    "ink_mode": "fountain_indigo",
                    "realism_mode": "clean",
                    "font_size": 54.0,
                    "show_page_numbers": True,
                    "seed": 42,
                },
                "header_config": {
                    **header_payload_base,
                    "scope": "first_page_only",
                    "page_number_style": "none",
                },
            },
        )
        assert r_fpo.status_code == 200
        fpo_data = r_fpo.json()
        assert fpo_data["page_count"] >= 2
        # Header pushes Page 1 down, so fewer body lines fit on Page 1 and extra lines overflow to Page 2
        assert fpo_data["pages"][0]["line_count"] < base_p1_lines

        bg_3h = PAPER_TEMPLATES["three_hole_ruled"].render_background(A4_W, A4_H, A4_DPI, line_opacity=1.0)
        p1_arr = np.array(Image.open(io.BytesIO(client.get(fpo_data["pages"][0]["download_png_url"]).content)).convert("RGB"))
        p2_arr = np.array(Image.open(io.BytesIO(client.get(fpo_data["pages"][1]["download_png_url"]).content)).convert("RGB"))
        p1_ink = _isolate_ink_mask(p1_arr, bg_3h)
        p2_ink = _isolate_ink_mask(p2_arr, bg_3h)

        # Page 1 must have header ink above line 254, AND Page 2 must NOT have header ink in top margin zone
        assert int(p1_ink[180:254, 320:2250].sum()) > 150
        assert int(p2_ink[:248, 320:2250].sum()) == 0
        # page_number_style="none" must suppress bottom-right page number even when settings.show_page_numbers=True
        assert int(p1_ink[A4_H - 170 : A4_H - 40, A4_W - 500 : A4_W - 100].sum()) == 0
        assert int(p2_ink[A4_H - 170 : A4_H - 40, A4_W - 500 : A4_W - 100].sum()) == 0

        # Verify Page 1 has a clean zero-ink gap between header separator/title and body start
        row_counts_p1 = p1_ink[:, 320:2250].sum(axis=1)
        # Body text starts at or below ~734; find clean whitespace band between y=630..820
        gap_rows = np.where(row_counts_p1[600:860] == 0)[0]
        assert len(gap_rows) >= 18, "Expected clean zero-ink separation between header and first body line on Page 1"

        # 2. Scope: running_minimal + top_right_block on assignment_ruled + page_number_style="bottom_right"
        r_min = client.post(
            "/api/generate",
            json={
                "markdown": body_md,
                "preset_style": "neat_print",
                "settings": {
                    "paper_type": "assignment_ruled",
                    "ink_mode": "gel_black",
                    "realism_mode": "clean",
                    "font_size": 54.0,
                    "seed": 42,
                },
                "header_config": {
                    **header_payload_base,
                    "layout": "top_right_block",
                    "scope": "running_minimal",
                    "page_number_style": "bottom_right",
                    "page_number_format": "fraction",
                },
            },
        )
        assert r_min.status_code == 200
        min_data = r_min.json()
        assert min_data["page_count"] >= 2

        bg_ar = PAPER_TEMPLATES["assignment_ruled"].render_background(A4_W, A4_H, A4_DPI, line_opacity=1.0)
        m_p1 = np.array(Image.open(io.BytesIO(client.get(min_data["pages"][0]["download_png_url"]).content)).convert("RGB"))
        m_p2 = np.array(Image.open(io.BytesIO(client.get(min_data["pages"][1]["download_png_url"]).content)).convert("RGB"))
        m_p1_ink = _isolate_ink_mask(m_p1, bg_ar)
        m_p2_ink = _isolate_ink_mask(m_p2, bg_ar)

        # Page 1 top-right corner block has ink on top-right rules; bottom-right page number has ink
        assert int(m_p1_ink[320:980, A4_W // 2 : A4_W - 150].sum()) > 150
        assert int(m_p1_ink[320:980, 320 : A4_W // 2 - 40].sum()) == 0
        assert int(m_p1_ink[A4_H - 180 : A4_H - 40, A4_W - 520 : A4_W - 140].sum()) > 40

        # Page 2 running_minimal must have compact Title (left) + Page No. (right) in top zone above y=276
        assert int(m_p2_ink[180:276, 320 : A4_W // 2].sum()) > 100
        assert int(m_p2_ink[180:276, A4_W - 650 : A4_W - 140].sum()) > 40
        # And clean whitespace gap between running header (<=276) and first body line on line 386
        p2_gap_rows = np.where(m_p2_ink[276:345, 320:2250].sum(axis=1) == 0)[0]
        assert len(p2_gap_rows) >= 20

        # Verify PDF export succeeds with all pages
        r_pdf = client.get(min_data["pdf_download_url"])
        assert r_pdf.status_code == 200
        pdf_doc = fitz.open(stream=r_pdf.content, filetype="pdf")
        assert len(pdf_doc) == min_data["page_count"]

        # 3. Scope: all_pages + page_number_style: top_right + dash format
        r_all = client.post(
            "/api/generate",
            json={
                "markdown": body_md,
                "preset_style": "student_ballpoint",
                "settings": {"paper_type": "plain_a4", "realism_mode": "clean", "font_size": 52.0, "seed": 42},
                "header_config": {
                    **header_payload_base,
                    "layout": "classic_assignment",
                    "scope": "all_pages",
                    "page_number_style": "top_right",
                    "page_number_format": "dash",
                },
            },
        )
        assert r_all.status_code == 200
        all_data = r_all.json()
        assert all_data["page_count"] >= 2
        # Page 2 also gets full header so its capacity stays reduced just like Page 1
        assert abs(all_data["pages"][0]["line_count"] - all_data["pages"][1]["line_count"]) <= 3

        # 4. Omitted layout uses default 'academic_top_margin' strictly above top horizontal rule
        r_def = client.post(
            "/api/generate",
            json={
                "markdown": body_md,
                "preset_style": "natural_cursive",
                "settings": {"paper_type": "three_hole_ruled", "realism_mode": "clean", "font_size": 54.0, "seed": 42},
                "header_config": {
                    "enabled": True,
                    "fields": header_payload_base["fields"],
                },
            },
        )
        assert r_def.status_code == 200
        def_data = r_def.json()
        assert def_data["page_count"] >= 2
        d_p1 = np.array(Image.open(io.BytesIO(client.get(def_data["pages"][0]["download_png_url"]).content)).convert("RGB"))
        d_p1_ink = _isolate_ink_mask(d_p1, bg_3h)
        # All 3 zones (Left custom, Center course/title, Right name/reg) have ink above y=250
        assert int(d_p1_ink[60:248, 320:860].sum()) > 100
        assert int(d_p1_ink[60:248, 900:1720].sum()) > 100
        assert int(d_p1_ink[60:248, 1750:2295].sum()) > 100


def test_expanded_scanner_filter_suite_channels_latency_and_preview_api() -> None:
    import base64
    import time

    from app.services.scan_filters import (
        CANONICAL_FILTER_IDS,
        ScanFilterConfig,
        apply_scan_filter,
    )
    from app.services.style_extractor import build_preset_style

    expected_presets = (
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
    )
    assert set(CANONICAL_FILTER_IDS) == set(expected_presets)

    # Render a real sample A4 page and downscale to standard 150 DPI preview (1240x1754)
    preset = build_preset_style("natural_cursive")
    compositor = A4CompositorService()
    gen = compositor.generate(
        "# Scanner Filter Suite Verification\n\n"
        "- Primary blue ink stroke on ruled paper.\n"
        "- Faint pencil and **bold emphasis** check.\n"
        "> Quoted block with uneven corner lighting.",
        preset,
        HumanizeSettings(paper_type="three_hole_ruled", realism_mode="scanned", seed=42),
    )
    with TestClient(app) as client:
        r_presets = client.get("/api/presets")
        assert r_presets.status_code == 200
        scan_filter_ids = [item["id"] for item in r_presets.json()["scan_filters"]]
        assert scan_filter_ids == list(expected_presets)

        r_prev_raw = client.get(gen.pages[0].preview_url)
        assert r_prev_raw.status_code == 200
        preview_rgb = np.array(Image.open(io.BytesIO(r_prev_raw.content)).convert("RGB"), dtype=np.uint8)
        assert preview_rgb.shape == (1754, 1240, 3)

        # Warm OpenCV/NumPy kernels once before latency timing
        _ = apply_scan_filter(preview_rgb, ScanFilterConfig(preset="auto_color"))

        # 1. All 12 canonical presets on preview-size rendered page (< 400ms each) + legacy aliases
        outputs: dict[str, np.ndarray] = {}
        for pid in expected_presets:
            t0 = time.perf_counter()
            out = apply_scan_filter(preview_rgb, ScanFilterConfig(preset=pid))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert out.shape == preview_rgb.shape
            assert out.dtype == np.uint8
            assert not np.isnan(out).any()
            assert elapsed_ms < 400.0, f"Filter '{pid}' exceeded 400ms preview budget: {elapsed_ms:.1f}ms"
            outputs[pid] = out

        assert np.array_equal(outputs["original"], preview_rgb)
        for pid in expected_presets:
            if pid != "original":
                assert not np.array_equal(outputs[pid], preview_rgb), f"Preset '{pid}' produced no visual change"

        # Legacy IDs must map cleanly to canonical equivalents
        assert np.array_equal(
            apply_scan_filter(preview_rgb, ScanFilterConfig(preset="black_white")),
            outputs["bw_crisp"],
        )
        assert np.array_equal(
            apply_scan_filter(preview_rgb, ScanFilterConfig(preset="grayscale")),
            outputs["grayscale_clean"],
        )

        # 2. Channel safety across 2D grayscale, (H,W,1), RGB, and RGBA (preserving alpha)
        small_rgb = cv2.resize(preview_rgb, (310, 438), interpolation=cv2.INTER_AREA)
        small_gray_2d = cv2.cvtColor(small_rgb, cv2.COLOR_RGB2GRAY)
        small_gray_3d = small_gray_2d[:, :, None]
        alpha_ch = np.full(small_rgb.shape[:2], 195, dtype=np.uint8)
        alpha_ch[:40, :40] = 0
        small_rgba = np.dstack([small_rgb, alpha_ch])

        for pid in expected_presets:
            cfg = ScanFilterConfig(preset=pid, shadow_cleanup=0.45, brightness=0.05, contrast=0.1, sharpness=0.3)
            out_g2 = apply_scan_filter(small_gray_2d, cfg)
            out_g3 = apply_scan_filter(small_gray_3d, cfg)
            out_rgba = apply_scan_filter(small_rgba, cfg)
            assert out_g2.shape == (438, 310, 3) and out_g2.dtype == np.uint8
            assert out_g3.shape == (438, 310, 3) and out_g3.dtype == np.uint8
            assert out_rgba.shape == (438, 310, 4) and out_rgba.dtype == np.uint8
            assert np.array_equal(out_rgba[:, :, 3], alpha_ch)

        # 3. Verify Shadow Cleanup lifts dark shaded corners on 'original' cleanly
        shaded = small_rgb.astype(np.float32)
        shaded[:160, :160] *= 0.55
        shaded_u8 = np.clip(shaded, 0, 255).astype(np.uint8)
        cleaned = apply_scan_filter(shaded_u8, ScanFilterConfig(preset="original", shadow_cleanup=0.9))
        assert float(cleaned[:120, :120].mean()) > float(shaded_u8[:120, :120].mean()) + 35.0

        # 4. Verify POST /api/filter/preview (single preview, batch 12 thumbnails, and RGBA image_b64)
        r_batch = client.post(
            "/api/filter/preview",
            json={
                "job_id": gen.job_id,
                "page_number": 1,
                "presets": list(expected_presets),
                "max_edge": 240,
            },
        )
        assert r_batch.status_code == 200
        bdata = r_batch.json()
        assert set(bdata["thumbnails"].keys()) == set(expected_presets)
        assert bdata["render_time_ms"] < 1500.0
        for pid, data_uri in bdata["thumbnails"].items():
            assert data_uri.startswith("data:image/webp;base64,")
            raw_bytes = base64.b64decode(data_uri.split(",", 1)[1])
            with Image.open(io.BytesIO(raw_bytes)) as th_im:
                assert th_im.width > 0 and th_im.height > 0

        # Fallback sample thumbnail batch before job generation
        r_sample_batch = client.post(
            "/api/filter/preview",
            json={"presets": list(expected_presets), "max_edge": 200},
        )
        assert r_sample_batch.status_code == 200
        assert set(r_sample_batch.json()["thumbnails"].keys()) == set(expected_presets)

        # Single fast preview with sliders + shadow_cleanup + Before/After raw URL & 300 DPI export parity
        r_single = client.post(
            "/api/filter/preview",
            json={
                "job_id": gen.job_id,
                "page_number": 1,
                "preset": "magic_color",
                "intensity": 1.0,
                "brightness": 0.08,
                "contrast": 0.12,
                "sharpness": 0.35,
                "shadow_cleanup": 0.65,
                "max_edge": 1240,
            },
        )
        assert r_single.status_code == 200
        sdata = r_single.json()
        assert sdata["preset"] == "magic_color"
        assert sdata["image_b64"].startswith("data:image/webp;base64,")
        assert "raw_preview_url" in sdata
        assert "shadow_cleanup=0.65" in sdata["pdf_download_url"]
        assert "shadow_cleanup=0.65" in sdata["pages"][0]["download_png_url"]

        # Verify 300 DPI PNG & PDF export apply the exact same filter config cleanly
        r_300_png = client.get(sdata["pages"][0]["download_png_url"])
        assert r_300_png.status_code == 200
        with Image.open(io.BytesIO(r_300_png.content)) as png_300:
            assert png_300.size == (A4_W, A4_H)

        r_300_pdf = client.get(sdata["pdf_download_url"])
        assert r_300_pdf.status_code == 200
        pdf_doc = fitz.open(stream=r_300_pdf.content, filetype="pdf")
        assert len(pdf_doc) == 1

        # Verify standalone RGBA base64 image preview doesn't crash
        rgba_buf = io.BytesIO()
        Image.fromarray(small_rgba, mode="RGBA").save(rgba_buf, format="PNG")
        rgba_b64 = f"data:image/png;base64,{base64.b64encode(rgba_buf.getvalue()).decode('ascii')}"
        r_rgba = client.post(
            "/api/filter/preview",
            json={"image_b64": rgba_b64, "preset": "vintage_paper", "shadow_cleanup": 0.4},
        )
        assert r_rgba.status_code == 200
        assert r_rgba.json()["image_b64"].startswith("data:image/webp;base64,")


def test_per_page_overrides_single_page_render_and_multipage_export() -> None:
    three_page_md = "\n\n".join(
        [
            f"## Section {i}: Per-Page Rendering Verification\n"
            f"- Observation {i}.A: Each A4 sheet supports independent paper templates, scanner filters, headers, and desk surfaces.\n"
            f"- Observation {i}.B: Single-page preview updates avoid regenerating unchanged pages.\n"
            f"1. Step {i}: Export preserves distinct appearance across all three A4 pages."
            for i in range(1, 10)
        ]
    )

    base_settings = {
        "paper_type": "three_hole_ruled",
        "ink_mode": "ballpoint_blue",
        "realism_mode": "clean",
        "font_size": 56.0,
        "seed": 42,
    }

    with TestClient(app) as client:
        # 1. Generate initial 3-page document with global defaults only
        r_init = client.post(
            "/api/generate",
            json={
                "markdown": three_page_md,
                "preset_style": "neat_print",
                "settings": base_settings,
            },
        )
        assert r_init.status_code == 200
        init_data = r_init.json()
        assert init_data["page_count"] == 3, f"Expected 3 pages, got {init_data['page_count']}"
        job_id = init_data["job_id"]
        assert all(not pg["has_overrides"] for pg in init_data["pages"])

        # 2. Incrementally customize Page 1 -> assignment_bordered + auto_color
        overrides: dict[str, object] = {
            "0": {
                "paper_type": "assignment_bordered",
                "filter": {"preset": "auto_color"},
            }
        }
        r_p1 = client.post(
            "/api/generate",
            json={
                "job_id": job_id,
                "page_index": 0,
                "markdown": three_page_md,
                "preset_style": "neat_print",
                "settings": base_settings,
                "page_overrides": overrides,
            },
        )
        assert r_p1.status_code == 200
        p1_data = r_p1.json()
        assert p1_data["job_id"] == job_id
        assert p1_data["page_count"] == 3
        assert p1_data["pages"][0]["has_overrides"] is True

        # 3. Customize Page 2 -> plain_a4 + bw_crisp
        overrides["1"] = {
            "paper_type": "plain_a4",
            "filter": {"preset": "bw_crisp"},
        }
        r_p2 = client.post(
            "/api/generate",
            json={
                "job_id": job_id,
                "page_index": 1,
                "markdown": three_page_md,
                "preset_style": "neat_print",
                "settings": base_settings,
                "page_overrides": overrides,
            },
        )
        assert r_p2.status_code == 200
        p2_data = r_p2.json()
        assert 0 not in p2_data["rendered_page_indices"]

        # 4. Customize Page 3 -> lab_record_grid + magic_color (only Page 3 should re-render!)
        overrides["2"] = {
            "paper_type": "lab_record_grid",
            "filter": {"preset": "magic_color"},
        }
        r_p3 = client.post(
            "/api/generate",
            json={
                "job_id": job_id,
                "page_index": 2,
                "markdown": three_page_md,
                "preset_style": "neat_print",
                "settings": base_settings,
                "page_overrides": overrides,
            },
        )
        assert r_p3.status_code == 200
        p3_data = r_p3.json()
        assert p3_data["rendered_page_indices"] == [2]
        assert all(pg["has_overrides"] for pg in p3_data["pages"])

        # 5. Re-roll seed + ink override on Page 2 ONLY -> only Page 2 re-renders
        overrides["1"] = {
            "paper_type": "plain_a4",
            "ink_mode": "gel_black",
            "seed": 777,
            "filter": {"preset": "bw_crisp"},
        }
        r_p2_reroll = client.post(
            "/api/generate",
            json={
                "job_id": job_id,
                "page_index": 1,
                "markdown": three_page_md,
                "preset_style": "neat_print",
                "settings": base_settings,
                "page_overrides": overrides,
            },
        )
        assert r_p2_reroll.status_code == 200
        assert r_p2_reroll.json()["rendered_page_indices"] == [1]

        # 6. Verify /api/filter/preview honors page_index + page_overrides
        r_flt_p2 = client.post(
            "/api/filter/preview",
            json={
                "job_id": job_id,
                "page_index": 1,
                "preset": "bw_crisp",
                "page_overrides": overrides,
            },
        )
        assert r_flt_p2.status_code == 200
        flt_p2_data = r_flt_p2.json()
        assert "filter=auto_color" in flt_p2_data["pages"][0]["preview_url"]
        assert "filter=bw_crisp" in flt_p2_data["pages"][1]["preview_url"]
        assert "filter=magic_color" in flt_p2_data["pages"][2]["preview_url"]

        # 7. Verify exported 3-page PDF preserves each page's distinct look
        r_pdf = client.post(
            "/api/export",
            json={
                "job_id": job_id,
                "format": "pdf",
                "page_overrides": overrides,
            },
        )
        assert r_pdf.status_code == 200
        pdf_doc = fitz.open(stream=r_pdf.content, filetype="pdf")
        assert len(pdf_doc) == 3

        page_imgs: list[np.ndarray] = []
        for idx in range(3):
            pix = pdf_doc[idx].get_pixmap(dpi=150)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
            page_imgs.append(arr)

            # Verify alignment against served page preview WebP
            r_prev = client.get(flt_p2_data["pages"][idx]["preview_url"])
            assert r_prev.status_code == 200
            prev_im = np.array(Image.open(io.BytesIO(r_prev.content)).convert("RGB"))
            resized_pdf = cv2.resize(arr, (prev_im.shape[1], prev_im.shape[0]), interpolation=cv2.INTER_AREA)
            mae = float(np.abs(resized_pdf.astype(np.float32) - prev_im.astype(np.float32)).mean())
            assert mae < 6.0, f"Page {idx + 1} PDF diverged from preview: MAE={mae}"

        # Page 1: assignment_bordered has rectangular border near left edge x=60 (150 DPI) and color ink
        p1_border_band = page_imgs[0][400:1200, 56:66, :]
        assert float(p1_border_band.min()) < 190.0
        p1_chroma = np.abs(page_imgs[0].astype(np.int16)[:, :, 0] - page_imgs[0].astype(np.int16)[:, :, 2]).max()
        assert int(p1_chroma) > 35

        # Page 2: plain_a4 + bw_crisp is strictly monochrome with clean margins
        p2_chroma = np.abs(page_imgs[1].astype(np.int16)[:, :, 0] - page_imgs[1].astype(np.int16)[:, :, 2]).max()
        assert int(p2_chroma) <= 2

        # Page 3: lab_record_grid + magic_color has crisp colored grid & blue ink (outer grid frame at x~103 at 150 DPI)
        p3_chroma = np.abs(page_imgs[2].astype(np.int16)[:, :, 0] - page_imgs[2].astype(np.int16)[:, :, 2]).max()
        assert int(p3_chroma) > 40
        assert float(page_imgs[2][300:1300, 95:115, :].min()) < 245.0

        # 8. Verify /api/desk-photo/render + /api/export ZIP for per-page Desk Photo override on Page 2 ONLY
        overrides["1"]["realism_mode"] = "desk_photo"
        overrides["1"]["filter"] = {"preset": "original"}
        overrides["1"]["desk_photo"] = {"surface": "dark_desk_mat", "posture": "curled_edges", "seed": 123}
        r_dp_p2 = client.post(
            "/api/desk-photo/render",
            json={
                "job_id": job_id,
                "page_index": 1,
                "surface": "dark_desk_mat",
                "posture": "curled_edges",
                "seed": 123,
                "preview": True,
                "page_overrides": overrides,
            },
        )
        assert r_dp_p2.status_code == 200
        dp_p2_data = r_dp_p2.json()
        assert "realism=clean" in dp_p2_data["pages"][0]["preview_url"]
        assert "realism=desk_photo" in dp_p2_data["pages"][1]["preview_url"]
        assert "realism=clean" in dp_p2_data["pages"][2]["preview_url"]

        r_zip = client.post(
            "/api/export",
            json={"job_id": job_id, "format": "zip", "page_overrides": overrides},
        )
        assert r_zip.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
            assert len(zf.namelist()) == 3
            z_p1 = np.array(Image.open(io.BytesIO(zf.read("page_001.png"))).convert("RGB"))
            z_p2 = np.array(Image.open(io.BytesIO(zf.read("page_002.png"))).convert("RGB"))
            assert z_p1.shape == (A4_H, A4_W, 3)
            assert z_p2.shape == (2800, 1980, 3)
            # Page 1 remains crisp bright flat paper in corners; Page 2 has dark desk mat backdrop in corners
            assert float(z_p1[:30, :30, :].mean()) > 235.0
            assert float(z_p2[:30, :30, :].mean()) < 100.0


def test_auto_randomized_unique_desk_photo_per_page_and_pdf_parity() -> None:
    from app.services.desk_photo import (
        DeskPhotoConfig,
        generate_page_shot_params,
        render_desk_photo,
    )

    # 1. Deterministic per-page shot parameter generation & bounds validation
    base_cfg = DeskPhotoConfig(
        surface="study_desk_wood",
        posture="natural_wave",
        lighting="study_lamp",
        seed=42,
        unique_shot_per_page=True,
        ambient_details="subtle",
    )
    shots = [generate_page_shot_params(base_cfg, p_idx, doc_seed=42) for p_idx in range(4)]
    assert shots == [generate_page_shot_params(base_cfg, p_idx, doc_seed=42) for p_idx in range(4)]
    assert len({s.shot_seed for s in shots}) == 4

    for s in shots:
        assert -3.5 <= s.pitch_delta_deg <= 3.5
        assert -4.0 <= s.yaw_delta_deg <= 4.0
        assert -2.5 <= s.roll_delta_deg <= 2.5
        assert 0.96 <= s.framing_margin_scale <= 1.04
        assert 0.96 <= s.exposure_mult <= 1.04
        assert -150.0 <= s.kelvin_shift <= 150.0
        assert -95.0 <= s.surface_shift_x_mm <= 95.0
        assert -95.0 <= s.surface_shift_y_mm <= 95.0

    # Different session seeds yield different shots while preserving cohesive session light side
    assert len({s.session_light_side_x for s in shots}) == 1
    alt_shot_0 = generate_page_shot_params(base_cfg, 0, doc_seed=909, session_seed=42)
    assert alt_shot_0.shot_seed != shots[0].shot_seed
    assert alt_shot_0.session_light_side_x == shots[0].session_light_side_x

    # Turning unique_shot_per_page=False locks identical shot parameters & rendered output across pages
    flat_img = Image.new("RGB", (1050, 1485), (255, 255, 255))
    draw = ImageDraw.Draw(flat_img)
    font = ImageFont.truetype(str(_find_any_ttf()), size=32)
    for idx in range(10):
        draw.text((120, 160 + idx * 100), f"Locked Shot Parity Check {idx + 1}", fill=(24, 52, 128), font=font)
    flat_arr = np.array(flat_img, dtype=np.uint8)

    locked_cfg = DeskPhotoConfig(
        surface="study_desk_wood",
        posture="curled_edges",
        lighting="study_lamp",
        seed=42,
        unique_shot_per_page=False,
        ambient_details="none",
    )
    locked_0 = render_desk_photo(flat_arr, locked_cfg, preview=True, page_index=0)
    locked_3 = render_desk_photo(flat_arr, locked_cfg, preview=True, page_index=3)
    assert np.array_equal(locked_0, locked_3)

    # Ambient desk details ('none', 'subtle', 'natural') render cleanly without covering center paper
    for amb_mode in ("none", "subtle", "natural"):
        amb_cfg = DeskPhotoConfig(
            surface="study_desk_wood",
            posture="natural_wave",
            lighting="study_lamp",
            seed=777,
            unique_shot_per_page=True,
            ambient_details=amb_mode,
        )
        out_amb = render_desk_photo(flat_arr, amb_cfg, preview=True, page_index=2)
        assert out_amb.shape == (1400, 990, 3)
        # Paper center remains clean light paper (never occluded by pen/props)
        assert float(out_amb[580:780, 380:580].mean()) > 190.0

    # 2. Full 4-page Desk Photo generation, distinct per-page shots, Shuffle This/All, and PDF export parity
    four_page_md = "\n\n".join(
        [
            f"## Module {i}: Natural Desk Photo Multi-Page Session\n"
            f"- Concept {i}.A: Each consecutive sheet photographed by hand exhibits slight camera tilt, framing shift, curl phase, and surface pan.\n"
            f"- Concept {i}.B: Ambient lighting stays cohesive across the same desk while auto-exposure and white balance drift subtly.\n"
            f"1. Verification {i}: Exported 300 DPI PDF matches every preview frame deterministically."
            for i in range(1, 17)
        ]
    )

    with TestClient(app) as client:
        r_gen = client.post(
            "/api/generate",
            json={
                "markdown": four_page_md,
                "preset_style": "natural_cursive",
                "settings": {
                    "paper_type": "three_hole_ruled",
                    "ink_mode": "ballpoint_blue",
                    "realism_mode": "desk_photo",
                    "font_size": 58.0,
                    "seed": 42,
                    "desk_photo": {
                        "surface": "study_desk_wood",
                        "posture": "natural_wave",
                        "lighting": "study_lamp",
                        "waviness": 0.65,
                        "camera_angle": 0.50,
                        "shadow_strength": 0.68,
                        "camera_realism": 0.60,
                        "seed": 42,
                        "unique_shot_per_page": True,
                        "ambient_details": "subtle",
                    },
                },
            },
        )
        assert r_gen.status_code == 200
        gen_data = r_gen.json()
        assert gen_data["page_count"] >= 4, f"Expected >= 4 pages, got {gen_data['page_count']}"
        job_id = gen_data["job_id"]

        preview_bytes: list[bytes] = []
        preview_imgs: list[np.ndarray] = []
        for idx in range(4):
            r_prev = client.get(gen_data["pages"][idx]["preview_url"])
            assert r_prev.status_code == 200
            preview_bytes.append(r_prev.content)
            im = np.array(Image.open(io.BytesIO(r_prev.content)).convert("RGB"), dtype=np.uint8)
            assert im.shape == (1400, 990, 3)
            preview_imgs.append(im)

        # Every pair among Pages 1-4 must have visibly distinct framing/curl/surface crop (not copied!)
        for i in range(4):
            for j in range(i + 1, 4):
                pair_mae = float(np.abs(preview_imgs[i].astype(np.float32) - preview_imgs[j].astype(np.float32)).mean())
                assert pair_mae > 2.5, f"Pages {i + 1} and {j + 1} look overly similar (MAE={pair_mae:.2f})"

        # Verify 300 DPI PDF export matches all 4 preview pages
        r_pdf = client.get(gen_data["pdf_download_url"])
        assert r_pdf.status_code == 200
        pdf_doc = fitz.open(stream=r_pdf.content, filetype="pdf")
        assert len(pdf_doc) == gen_data["page_count"]
        for idx in range(4):
            pix = pdf_doc[idx].get_pixmap(dpi=150)
            pdf_arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
            pdf_resized = cv2.resize(pdf_arr, (990, 1400), interpolation=cv2.INTER_AREA)
            mae = float(np.abs(pdf_resized.astype(np.float32) - preview_imgs[idx].astype(np.float32)).mean())
            assert mae < 6.5, f"Page {idx + 1} PDF diverged from Desk Photo preview (MAE={mae:.2f})"

        # "Shuffle This Page" on Page 2 ONLY -> Page 2 updates while Pages 1, 3, 4 remain identical
        shuf_p2_overrides = {"1": {"desk_photo": {"seed": 88421}}}
        r_shuf_p2 = client.post(
            "/api/desk-photo/render",
            json={
                "job_id": job_id,
                "page_index": 1,
                "surface": "study_desk_wood",
                "posture": "natural_wave",
                "lighting": "study_lamp",
                "waviness": 0.65,
                "camera_angle": 0.50,
                "shadow_strength": 0.68,
                "camera_realism": 0.60,
                "seed": 88421,
                "unique_shot_per_page": True,
                "ambient_details": "subtle",
                "preview": True,
                "page_overrides": shuf_p2_overrides,
            },
        )
        assert r_shuf_p2.status_code == 200
        shuf_p2_data = r_shuf_p2.json()
        for idx in range(4):
            cur_bytes = client.get(shuf_p2_data["pages"][idx]["preview_url"]).content
            if idx == 1:
                assert cur_bytes != preview_bytes[1], "Shuffle This Page did not update Page 2"
            else:
                assert cur_bytes == preview_bytes[idx], f"Shuffle This Page unexpectedly altered Page {idx + 1}"

        # "Shuffle All Pages" -> clears seed overrides & updates all 4 pages cleanly
        r_shuf_all = client.post(
            "/api/desk-photo/render",
            json={
                "job_id": job_id,
                "page_number": 1,
                "surface": "study_desk_wood",
                "posture": "natural_wave",
                "lighting": "study_lamp",
                "waviness": 0.65,
                "camera_angle": 0.50,
                "shadow_strength": 0.68,
                "camera_realism": 0.60,
                "seed": 314159,
                "unique_shot_per_page": True,
                "ambient_details": "natural",
                "preview": True,
                "page_overrides": {},
            },
        )
        assert r_shuf_all.status_code == 200
        shuf_all_data = r_shuf_all.json()
        for idx in range(4):
            new_bytes = client.get(shuf_all_data["pages"][idx]["preview_url"]).content
            assert new_bytes != preview_bytes[idx], f"Shuffle All Pages did not update Page {idx + 1}"


def test_table_and_equation_parser_markdown_tsv_pdf_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Markdown/TSV/PDF/OCR table parsing and inline/block LaTeX equation parsing."""
    from app.services.input_parser import GeminiVisionOCRAdapter

    sample = (
        "# Physics Lecture\n\n"
        "Energy satisfies $E = mc^2$ and cost was $50 and $20 for lab tape.\n\n"
        "$a_{n+1} = \\alpha a_n + \\beta$\n\n"
        "$$\n\\int_0^\\infty e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}\n$$\n\n"
        "| Parameter | Symbol | Value | Unit |\n"
        "| :--- | :---: | ---: | :--- |\n"
        "| Speed of light | $c$ | 3.0e8 | m/s |\n"
        "| Planck \\| reduced | $\\hbar$ | 1.05e-34 | J s |\n\n"
        "Col A\tCol B\tCol C\n"
        "10\t20\t30\n"
        "40\t50\t60\n"
    )
    blocks = parse_markdown_to_blocks(sample)
    types = [b.type for b in blocks]
    assert "heading" in types
    assert "equation_inline" in types
    assert "equation_block" in types
    assert types.count("table") == 2

    # Currency '$50 and $20' must NOT become equation_inline; '$E = mc^2$' MUST become equation_inline
    para_blocks = [b for b in blocks if b.type == "paragraph"]
    assert para_blocks
    math_spans = [sp for sp in para_blocks[0].spans if sp.get("type") == "equation_inline"]
    assert len(math_spans) == 1
    assert math_spans[0]["latex"] == "E = mc^2"

    tables = [b for b in blocks if b.type == "table"]
    assert tables[0].headers == ["Parameter", "Symbol", "Value", "Unit"]
    assert tables[0].alignments == ["left", "center", "right", "left"]
    assert len(tables[0].rows) == 2
    assert tables[0].rows[1][0] == "Planck | reduced"
    assert tables[1].headers == ["Col A", "Col B", "Col C"]
    assert tables[1].rows == [["10", "20", "30"], ["40", "50", "60"]]

    # Round-trip serialization preserves structured tables & equations
    round_trip = blocks_to_markdown(blocks)
    assert "| Parameter | Symbol | Value | Unit |" in round_trip
    assert "\\int_0^\\infty e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}" in round_trip

    # Native PDF bordered table extraction
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 60), "Lab Data Sheet", fontsize=18)
    x_cols = [72, 200, 340, 480]
    y_rows = [100, 130, 160, 190]
    for y in y_rows:
        page.draw_line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        page.draw_line((x, y_rows[0]), (x, y_rows[-1]))
    pdf_grid = [
        ["Trial", "Mass", "Energy"],
        ["1", "2.0 kg", "1.8e17 J"],
        ["2", "3.5 kg", "3.1e17 J"],
    ]
    for r_idx, row in enumerate(pdf_grid):
        for c_idx, cell in enumerate(row):
            page.insert_text((x_cols[c_idx] + 8, y_rows[r_idx] + 20), cell, fontsize=11)

    import asyncio

    parser = InputParserService()
    parsed_pdf = asyncio.run(parser.parse_pdf(doc.tobytes()))
    pdf_tables = [b for b in parsed_pdf.blocks if b.type == "table"]
    assert len(pdf_tables) == 1
    assert pdf_tables[0].headers == ["Trial", "Mass", "Energy"]
    assert len(pdf_tables[0].rows) == 2

    # OCR image extraction with Markdown table + LaTeX math
    async def _fake_gemini_math_table(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return (
            "# OCR Physics\n\n"
            "Given $v = \\lambda f$:\n\n"
            "| Wave | Freq |\n| --- | --- |\n| Red | 430 THz |\n"
        )

    monkeypatch.setattr(GeminiVisionOCRAdapter, "is_available", lambda self: True)
    monkeypatch.setattr(GeminiVisionOCRAdapter, "extract_markdown", _fake_gemini_math_table)
    tiny_img = io.BytesIO()
    Image.new("RGB", (64, 64), (255, 255, 255)).save(tiny_img, format="PNG")
    parsed_img = asyncio.run(parser.parse_image(tiny_img.getvalue(), ocr_provider="gemini"))
    assert any(b.type == "table" for b in parsed_img.blocks)
    assert any(any(sp.get("type") == "equation_inline" for sp in b.spans) for b in parsed_img.blocks)


def test_handdrawn_table_and_equation_rendering_and_verification_note() -> None:
    """Verify STEM math notation, malformed LaTeX fallback, hand-drawn table realism, ink match, and multi-page PDF."""
    style_data = build_preset_style("natural_cursive")
    engine = get_synthesis_engine("hybrid")
    settings = HumanizeSettings(
        paper_type="three_hole_ruled",
        ink_mode="ballpoint_blue",
        realism_mode="clean",
        font_size=54.0,
        seed=42,
    )
    prepared = engine.prepare_style(style_data, settings)

    # 1. Core STEM notation + Greek + matrices + malformed LaTeX safety
    expressions = [
        r"\frac{a+1}{b-2}",
        r"x^2 + e^{-x} + a_i + x_{n+1}",
        r"\sqrt{x+1} + \sqrt[3]{27}",
        r"\sum_{i=1}^n \alpha_i \cdot \beta_i \le \infty",
        r"\lim_{x \to 0} \frac{\sin(x)}{x} = 1",
        r"\begin{pmatrix} \theta & \pi \\ \lambda & \Delta \end{pmatrix}",
        r"\sigma != 0 -> \alpha >= \beta",
        r"\frac{unclosed + \unknowncmd{test",  # malformed LaTeX must never crash
    ]
    for expr in expressions:
        box = render_equation_box(expr, engine, prepared, settings, target_x_height_px=40.0, seed=42, display_mode=True)
        assert box.width_px > 10 and box.height_px > 10
        assert float(box.alpha.max()) > 0.25

    # 2. Full verification sample note: heading + inline $E = mc^2$ + block integral + 4-col x 5-row Markdown table
    verification_md = (
        "# Relativistic Mechanics & Gaussian Integral\n\n"
        "Einstein showed $E = mc^2$ relates mass directly to rest energy across inertial frames.\n\n"
        "$$\n\\int_0^\\infty e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}\n$$\n\n"
        "| Quantity | Symbol | Expression & Notes | SI Unit |\n"
        "| :--- | :---: | :--- | :--- |\n"
        "| Rest Energy | $E$ | $E = mc^2$ for stationary mass | Joules |\n"
        "| Wavelength | $\\lambda$ | $\\lambda = \\frac{h}{p}$ (de Broglie relation) | Meters |\n"
        "| Uncertainty | $\\Delta x$ | $\\Delta x \\cdot \\Delta p \\ge \\frac{\\hbar}{2}$ | m kg/s |\n"
        "| Decay Law | $N(t)$ | $N(t) = N_0 e^{-\\lambda t}$ exponential curve | Count |\n"
        "| Gaussian | $I$ | $\\int_0^\\infty e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}$ | Scalar |\n"
    )

    with TestClient(app) as client:
        # Live equation preview endpoint check
        r_mprev = client.post(
            "/api/math/preview",
            json={
                "latex": r"\int_0^\infty e^{-x^2} dx = \frac{\sqrt{\pi}}{2}",
                "display_mode": True,
                "preset_style": "natural_cursive",
                "ink_mode": "ballpoint_blue",
            },
        )
        assert r_mprev.status_code == 200
        mp_data = r_mprev.json()
        assert mp_data["image_b64"].startswith("data:image/webp;base64,")
        assert mp_data["width_px"] > 40 and mp_data["height_px"] > 40

        # Render full verification note
        r_gen = client.post(
            "/api/generate",
            json={
                "markdown": verification_md,
                "preset_style": "natural_cursive",
                "settings": {
                    "paper_type": "three_hole_ruled",
                    "ink_mode": "ballpoint_blue",
                    "realism_mode": "clean",
                    "font_size": 54.0,
                    "seed": 42,
                },
            },
        )
        assert r_gen.status_code == 200
        gen_data = r_gen.json()
        assert gen_data["page_count"] >= 1

        r_png = client.get(gen_data["pages"][0]["download_png_url"])
        assert r_png.status_code == 200
        page_arr = np.array(Image.open(io.BytesIO(r_png.content)).convert("RGB"), dtype=np.uint8)
        assert page_arr.shape == (A4_H, A4_W, 3)

        # Verify ink color parity (ballpoint blue ink has dominant blue channel across rendered ink pixels)
        # Exclude red margin line on left (x < 300); focus inside body writing zone
        body_crop = page_arr[300:2600, 325:2280]
        dark_mask = body_crop.mean(axis=2) < 175
        assert int(dark_mask.sum()) > 5000
        ink_pixels = body_crop[dark_mask]
        assert float(ink_pixels[:, 2].mean()) > float(ink_pixels[:, 0].mean()) + 30.0

        # Verify right margin stays clean (no cell text or table border overflowing past right margin)
        right_edge = page_arr[300:3200, A4_W - 140 : A4_W - 20]
        assert float(right_edge.min()) > 165.0

        # Verify table lines are organically wobbly (not razor-straight 1px horizontal/vertical lines)
        # Find table region in lower half of body and verify vertical y-centroid varies along horizontal span
        lower_body = body_crop[500:1800, 100:1700]
        blue_ink = (lower_body[:, :, 2].astype(np.int16) - lower_body[:, :, 0].astype(np.int16)) > 35
        row_sums = blue_ink.sum(axis=1)
        top_border_candidates = np.where(row_sums > 900)[0]
        assert len(top_border_candidates) >= 1, "Expected hand-drawn horizontal table strokes"
        band_y = int(top_border_candidates[0])
        y0_b = max(0, band_y - 6)
        y1_b = min(blue_ink.shape[0], band_y + 8)
        band = blue_ink[y0_b:y1_b, :]
        col_centroids = [
            float(np.where(band[:, c])[0].mean())
            for c in range(0, band.shape[1], 12)
            if band[:, c].any()
        ]
        assert len(col_centroids) > 20
        assert max(col_centroids) - min(col_centroids) >= 1.2, "Table border appears too rigidly straight"

        # 3. Multi-page table splitting + 300 DPI PDF export verification
        many_rows = "\n".join(
            f"| Row {i} | $x_{{{i}}} = {i}^2$ | Sample measurement description wrapping across cell width cleanly | {i * 10} ms |"
            for i in range(1, 24)
        )
        multipage_table_md = (
            "# Multi-Page Experiment Log\n\n"
            "| ID | Formula | Observation Summary | Duration |\n"
            "| :--- | :---: | :--- | ---: |\n"
            f"{many_rows}"
        )
        r_mp = client.post(
            "/api/generate",
            json={
                "markdown": multipage_table_md,
                "preset_style": "neat_print",
                "settings": {
                    "paper_type": "assignment_ruled",
                    "ink_mode": "gel_black",
                    "realism_mode": "scanned",
                    "font_size": 56.0,
                    "seed": 99,
                },
            },
        )
        assert r_mp.status_code == 200
        mp_gen = r_mp.json()
        assert mp_gen["page_count"] >= 2, f"Expected multi-page split for 23-row table, got {mp_gen['page_count']}"

        r_pdf = client.get(mp_gen["pdf_download_url"])
        assert r_pdf.status_code == 200
        pdf_doc = fitz.open(stream=r_pdf.content, filetype="pdf")
        assert len(pdf_doc) == mp_gen["page_count"]
        assert abs(pdf_doc[0].rect.width - 595.28) < 2.0
        assert abs(pdf_doc[0].rect.height - 841.89) < 2.0


def test_coding_calibration_2page_pdf_and_backwards_compat() -> None:
    """Verify 2-page calibration PDF, coding symbol extraction, natural strip spacing/slant, and legacy profile fallback."""
    import img2pdf
    from app.models.schemas import HandwritingStyleProfile
    from app.services.style_extractor import ExtractedStyleData, GlyphTemplate, get_style_store

    p1_png, cal_pdf, _ = build_calibration_assets(force=True, page=1)
    p2_png, _, _ = build_calibration_assets(force=True, page=2)
    spec_p1 = get_calibration_grid_spec(page=1)
    spec_p2 = get_calibration_grid_spec(page=2)

    # Use Caveat-Regular (slanted cursive TTF) if present so slant measurement from natural strip is tested
    slant_ttf = FONTS_DIR / "Caveat-Regular.ttf"
    if not slant_ttf.exists():
        slant_ttf = _find_any_ttf()
    glyph_font = ImageFont.truetype(str(slant_ttf), size=52)
    strip_font = ImageFont.truetype(str(slant_ttf), size=62)

    im1 = Image.open(p1_png).convert("RGB")
    d1 = ImageDraw.Draw(im1)
    for cell in spec_p1["cells"]:
        bx = cell["x"] + int(cell["w"] * 0.24)
        by = cell["y"] + int(cell["h"] * cell["baseline_y_frac"])
        d1.text((bx, by), cell["label"], fill=(24, 48, 138), font=glyph_font, anchor="ls")

    im2 = Image.open(p2_png).convert("RGB")
    d2 = ImageDraw.Draw(im2)
    for cell in spec_p2["cells"]:
        if cell["kind"] == "glyph":
            bx = cell["x"] + int(cell["w"] * 0.24)
            by = cell["y"] + int(cell["h"] * cell["baseline_y_frac"])
            d2.text((bx, by), cell["label"], fill=(24, 48, 138), font=glyph_font, anchor="ls")
        else:
            bx = cell["x"] + 64
            by = cell["y"] + int(cell["h"] * cell["baseline_y_frac"])
            d2.text((bx, by), cell["label"], fill=(24, 48, 138), font=strip_font, anchor="ls")

    # Apply camera perspective skew to Page 2
    arr2 = np.array(im2)
    h2, w2 = arr2.shape[:2]
    m_skew = cv2.getPerspectiveTransform(
        np.array([[0, 0], [w2, 0], [w2, h2], [0, h2]], dtype=np.float32),
        np.array([[36, 28], [w2 - 22, 48], [w2 - 42, h2 - 24], [18, h2 - 44]], dtype=np.float32),
    )
    skewed2 = cv2.warpPerspective(arr2, m_skew, (w2, h2), borderValue=(232, 229, 224))

    buf1, buf2 = io.BytesIO(), io.BytesIO()
    im1.save(buf1, format="PNG")
    Image.fromarray(skewed2).save(buf2, format="PNG")
    two_page_pdf_bytes = img2pdf.convert([buf1.getvalue(), buf2.getvalue()])

    with TestClient(app) as client:
        # Verify template endpoints
        r_pdf_tpl = client.get("/api/calibration/template?format=pdf")
        assert r_pdf_tpl.status_code == 200
        tpl_doc = fitz.open(stream=r_pdf_tpl.content, filetype="pdf")
        assert len(tpl_doc) == 2
        tpl_doc.close()

        r_p2_tpl = client.get("/api/calibration/template?format=png&page=2")
        assert r_p2_tpl.status_code == 200
        assert r_p2_tpl.headers["content-type"] == "image/png"

        # Upload 2-page calibration PDF -> single merged HandwritingStyleProfile
        r_ana = client.post(
            "/api/style/analyze",
            files={"file": ("filled_2page.pdf", two_page_pdf_bytes, "application/pdf")},
            data={"mode": "calibration"},
        )
        assert r_ana.status_code == 200
        prof = r_ana.json()
        assert prof["mode_detected"] == "calibration"
        assert prof["calibration_pages"] == [1, 2]
        assert prof["natural_strip_measured"] is True
        assert prof["extracted_glyph_count"] == 94
        assert prof["total_target_glyphs"] == 94

        expected_coding = list("()[]{}<>=+-*/%^~!&|;:_#@$\\\"'`.,?")
        for sym in expected_coding:
            assert sym in prof["extracted_chars"], f"Missing extracted coding symbol {sym!r}"

        style_data = get_style_store().get(prof["style_id"])
        assert style_data is not None
        assert "Hello" in style_data.word_samples
        assert "if (x == 0)" in style_data.word_samples
        for dup_ch in "etaoinsr":
            assert len(style_data.glyph_bank[dup_ch]) == 2

        # Render code-heavy notes using the newly calibrated 2-page profile
        code_md = (
            "# Coding Syntax Check\n\n"
            "Verify `if (x == 0) { arr[i] = (a & b) | ~c; }` renders cleanly.\n\n"
            "```\n"
            "def parse_tag(s: str) -> dict:\n"
            "    return {\"key\": s.strip('#@!$%^*+-/\\\\')}\n"
            "```\n"
        )
        r_gen_new = client.post(
            "/api/generate",
            json={
                "markdown": code_md,
                "style_id": prof["style_id"],
                "settings": {"paper_type": "plain_a4", "ink_mode": "sampled", "realism_mode": "clean"},
            },
        )
        assert r_gen_new.status_code == 200
        assert r_gen_new.json()["page_count"] == 1

        # Backwards compatibility: older profile lacking all coding symbols still renders coding snippets cleanly
        legacy_id = "sty_legacy_compat_test"
        legacy_glyphs = {
            "a": [
                GlyphTemplate(
                    char="a",
                    alpha=np.ones((24, 20), dtype=np.float32) * 0.85,
                    intensity=np.ones((24, 20), dtype=np.float32) * 0.85,
                    baseline_offset=0.0,
                    height_ratio=1.0,
                    width_ratio=0.82,
                    source="calibration",
                )
            ]
        }
        legacy_prof = HandwritingStyleProfile(
            style_id=legacy_id,
            name="Legacy Profile Without Coding Glyphs",
            mode_detected="calibration",
            extracted_glyph_count=1,
            total_target_glyphs=76,
            extracted_chars=["a"],
        )
        get_style_store().put(ExtractedStyleData(profile=legacy_prof, glyph_bank=legacy_glyphs))

        r_gen_leg = client.post(
            "/api/generate",
            json={
                "markdown": code_md,
                "style_id": legacy_id,
                "settings": {"paper_type": "plain_a4", "ink_mode": "ballpoint_blue", "realism_mode": "clean"},
            },
        )
        assert r_gen_leg.status_code == 200
        assert r_gen_leg.json()["page_count"] == 1


def test_human_margin_imperfections_and_right_edge_squeeze() -> None:
    """Verify organic left-margin drift, bullet jitter, right-edge excess/squeeze, and zero physical clipping."""
    from app.services.a4_compositor import get_job_store

    md = (
        "# Margin Realism Verification\n\n"
        "When writing handwritten study notes across a ruled notebook page, human writers never start every line "
        "at the exact same horizontal pixel coordinate. Over four to six consecutive lines, the hand tends to drift "
        "gently inward or slightly across the red margin line before subconsciously correcting back toward the anchor column.\n\n"
        "On the right edge of the sheet, natural handwriting does not bounce cleanly off an invisible laser-printed "
        "vertical wall. Shorter words near the end of a line occasionally spill slightly past the soft right margin, "
        "while longer words that almost fit get gently squeezed and angled slightly downward to avoid wrapping onto a new line.\n\n"
        "- Bullet item one testing organic marker jitter and start offset\n"
        "- Bullet item two checking stacked list alignment independence\n"
        "- Bullet item three ensuring wrapped list lines avoid rigid walls\n"
        "1. Numbered step one verifying numeric gutter jitter\n"
        "2. Numbered step two verifying non-identical start columns\n\n"
        "```\n"
        "if (x == 0) {\n"
        "    value = arr[idx] & mask | flag; // check: a + b * c != 0\n"
        "}\n"
        "```\n"
    )

    with TestClient(app) as client:
        # 1. Neat mode (margin_realism=0.0): aligned left starts, zero squeeze
        r_neat = client.post(
            "/api/generate",
            json={
                "markdown": md,
                "preset_style": "student_ballpoint",
                "settings": {
                    "paper_type": "three_hole_ruled",
                    "ink_mode": "ballpoint_blue",
                    "realism_mode": "clean",
                    "font_size": 54.0,
                    "margin_realism": 0.0,
                    "seed": 42,
                },
            },
        )
        assert r_neat.status_code == 200
        rec_neat = get_job_store().get(r_neat.json()["job_id"])
        assert rec_neat is not None
        neat_entries = rec_neat.page_snapshots[0]["entries"]
        assert all(abs(float(e.get("left_offset_px", 0.0))) < 1e-4 for e in neat_entries)
        assert all(int(e.get("tail_squeeze_chars", 0)) == 0 for e in neat_entries)

        # 2. Natural mode (margin_realism=0.6): front-and-back starts, list jitter, tail squeeze / right variation
        r_nat = client.post(
            "/api/generate",
            json={
                "markdown": md,
                "preset_style": "student_ballpoint",
                "settings": {
                    "paper_type": "three_hole_ruled",
                    "ink_mode": "ballpoint_blue",
                    "realism_mode": "clean",
                    "font_size": 54.0,
                    "margin_realism": 0.6,
                    "seed": 42,
                },
            },
        )
        assert r_nat.status_code == 200
        nat_data = r_nat.json()
        rec_nat = get_job_store().get(nat_data["job_id"])
        assert rec_nat is not None
        nat_entries = rec_nat.page_snapshots[0]["entries"]

        para_lefts = [float(e["left_offset_px"]) for e in nat_entries if e["kind"] == "paragraph"]
        assert len(para_lefts) >= 8
        assert max(para_lefts) - min(para_lefts) >= 8.0, f"Expected front-and-back left margin variation, got {para_lefts}"

        list_gutters = [float(e["gutter_offset_px"]) for e in nat_entries if e.get("gutter_marker")]
        assert len(list_gutters) >= 4
        assert max(list_gutters) - min(list_gutters) >= 2.5, f"Expected stacked list marker jitter, got {list_gutters}"

        squeezed = [e for e in nat_entries if int(e.get("tail_squeeze_chars", 0)) > 0]
        assert len(squeezed) >= 1, "Expected at least one end-of-line squeezed word at margin_realism=0.6"
        for sq in squeezed:
            assert 0.87 <= float(sq["squeeze_scale_x"]) <= 0.96
            assert float(sq["squeeze_slope_deg"]) >= 0.5

        # Verify zero text clipped off the physical right edge of the A4 PNG
        r_png = client.get(nat_data["pages"][0]["download_png_url"])
        assert r_png.status_code == 200
        arr = np.array(Image.open(io.BytesIO(r_png.content)).convert("RGB"))
        assert arr.shape == (A4_H, A4_W, 3)
        assert float(arr[260:3300, A4_W - 32 :, :].min()) > 175.0









