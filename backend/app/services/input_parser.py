"""Layout-aware input parsing for plain text/Markdown, PDF documents, and note images."""

from __future__ import annotations

import base64
import io
import logging
import re
import shutil
import statistics
from typing import Any, Optional

import cv2
import pymupdf as fitz  # PyMuPDF
import httpx
import numpy as np
from PIL import Image, ImageOps

from app.config import Settings, detect_compute_device, get_settings
from app.models.schemas import DocumentBlock, ParseResponse, TableAlignment

logger = logging.getLogger(__name__)

_BULLET_RE = re.compile(r"^(\s*)([-*•●○◦▪‣∙·▸➢➤–—])\s+(.*)$")
_NUMBERED_RE = re.compile(r"^(\s*)((?:\d{1,3}|[a-zA-Z])[.)])\s+(.*)$")
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
_QUOTE_RE = re.compile(r"^>\s?(.*)$")
_DIVIDER_RE = re.compile(r"^\s*(?:[-*_]){3,}\s*$")
_SEP_CELL_RE = re.compile(r"^:?-{1,}:?$")
_MATH_OP_CHARS = set("\\^_=+*/<>|(){}[]αβγδεζηθικλμνξπρστυφχψωΔΣΩ∞≤≥≠→←±×·≈∂∇")


def _looks_like_currency_gap(inner: str) -> bool:
    """Reject currency ranges like '$50 and $20' while allowing '$ E = mc^2 $' or '$x + 1$'."""
    s = inner.strip()
    if not s or "\n" in s:
        return True
    has_math_sig = any(ch in _MATH_OP_CHARS for ch in s)
    if re.match(r"^\d+(?:[.,]\d+)?(?:\s+[a-zA-Z]{2,}|\s*$)", s) and not has_math_sig:
        return True
    # Wide multi-word English prose between two '$' with zero math characters
    words = s.split()
    if len(words) >= 4 and not has_math_sig and all(w.isalpha() for w in words):
        return True
    return False


def extract_inline_math_spans(text: str) -> list[dict[str, Any]]:
    """Split text into ordered text and equation_inline segments, preserving backticks & currency."""
    if not text or ("$" not in text and "\\(" not in text):
        return []

    spans: list[dict[str, Any]] = []
    buf: list[str] = []
    n = len(text)
    i = 0

    def _flush_text() -> None:
        if buf:
            txt = "".join(buf)
            if spans and spans[-1]["type"] == "text":
                spans[-1]["text"] += txt
            else:
                spans.append({"type": "text", "text": txt})
            buf.clear()

    while i < n:
        ch = text[i]
        # Escaped dollar: preserve as literal '$' outside math
        if ch == "\\" and i + 1 < n and text[i + 1] == "$":
            buf.append("\\$")
            i += 2
            continue

        # Inline code backticks: never parse math inside `...`
        if ch == "`":
            end_tick = text.find("`", i + 1)
            if end_tick != -1:
                buf.append(text[i : end_tick + 1])
                i = end_tick + 1
                continue

        # LaTeX inline \( ... \)
        if ch == "\\" and i + 1 < n and text[i + 1] == "(":
            end_paren = text.find("\\)", i + 2)
            if end_paren != -1:
                expr = text[i + 2 : end_paren].strip()
                if expr:
                    _flush_text()
                    spans.append({"type": "equation_inline", "text": expr, "latex": expr})
                    i = end_paren + 2
                    continue

        # Single '$' inline math (skip '$$')
        if ch == "$":
            if i + 1 < n and text[i + 1] == "$":
                buf.append("$$")
                i += 2
                continue
            j = i + 1
            found_end = -1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "$":
                    if j + 1 < n and text[j + 1] == "$":
                        j += 2
                        continue
                    found_end = j
                    break
                j += 1
            if found_end != -1:
                inner = text[i + 1 : found_end]
                if not _looks_like_currency_gap(inner):
                    expr = inner.strip()
                    _flush_text()
                    spans.append({"type": "equation_inline", "text": expr, "latex": expr})
                    i = found_end + 1
                    continue

        buf.append(ch)
        i += 1

    _flush_text()
    if not any(sp["type"] == "equation_inline" for sp in spans):
        return []
    return spans


def _split_pipe_row(line: str) -> list[str]:
    """Split a Markdown pipe-table row cleanly while honoring escaped '\\|' pipes."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    parts = re.split(r"(?<!\\)\|", s)
    return [p.replace("\\|", "|").strip() for p in parts]


def _parse_separator_row(line: str) -> Optional[list[TableAlignment]]:
    """Parse a Markdown table separator row like '| :--- | :---: | ---: |'."""
    s = line.strip()
    if "|" not in s:
        return None
    cells = _split_pipe_row(s)
    if not cells:
        return None
    if not (s.startswith("|") or s.endswith("|")) and len(cells) < 2:
        return None
    alignments: list[TableAlignment] = []
    for cell in cells:
        c = cell.replace(" ", "")
        if not _SEP_CELL_RE.match(c):
            return None
        if c.startswith(":") and c.endswith(":"):
            alignments.append("center")
        elif c.endswith(":"):
            alignments.append("right")
        else:
            alignments.append("left")
    return alignments


def _is_tsv_row_cells(raw_line: str) -> Optional[list[str]]:
    """Return stripped cells if raw_line is a real tab-separated table row (>=2 cols)."""
    if "\t" not in raw_line:
        return None
    if _BULLET_RE.match(raw_line) or _NUMBERED_RE.match(raw_line):
        return None
    stripped_line = raw_line.strip(" \r\n")
    if "\t" not in stripped_line:
        return None
    cells = [c.strip() for c in stripped_line.split("\t")]
    if len(cells) < 2:
        return None
    if sum(1 for c in cells if c) < 2:
        return None
    return cells


def _normalize_row_cells(cells: list[str], ncols: int) -> list[str]:
    if len(cells) < ncols:
        return cells + [""] * (ncols - len(cells))
    if len(cells) > ncols:
        return cells[: ncols - 1] + [" ".join(c for c in cells[ncols - 1 :] if c)]
    return cells


def _table_to_markdown(
    headers: list[str],
    rows: list[list[str]],
    alignments: Optional[list[TableAlignment]] = None,
) -> str:
    """Serialize headers/rows/alignments to normalized Markdown pipe-table text."""
    ncols = max([len(headers), *(len(r) for r in rows)], default=0)
    if ncols <= 0:
        return ""
    norm_headers = _normalize_row_cells([str(h).replace("|", "\\|").replace("\n", " ").strip() for h in headers], ncols)
    alns = list(alignments or [])
    if len(alns) < ncols:
        alns.extend(["left"] * (ncols - len(alns)))
    sep_tokens: list[str] = []
    for aln in alns[:ncols]:
        if aln == "center":
            sep_tokens.append(":---:")
        elif aln == "right":
            sep_tokens.append("---:")
        else:
            sep_tokens.append("---")
    lines = [
        "| " + " | ".join(norm_headers) + " |",
        "| " + " | ".join(sep_tokens) + " |",
    ]
    for r in rows:
        norm_r = _normalize_row_cells([str(c).replace("|", "\\|").replace("\n", " ").strip() for c in r], ncols)
        lines.append("| " + " | ".join(norm_r) + " |")
    return "\n".join(lines)


class OCRBackendUnavailableError(RuntimeError):
    """Raised when image OCR is requested but no OCR backend is configured/available."""


def parse_markdown_to_blocks(markdown_text: str) -> list[DocumentBlock]:
    """Convert structured Markdown text into typed DocumentBlock records (with tables & equations)."""
    blocks: list[DocumentBlock] = []
    lines = markdown_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    n = len(lines)
    i = 0
    in_code = False
    code_lines: list[str] = []
    in_math_block = False
    math_block_close_token = "$$"
    math_lines: list[str] = []
    prev_blank = False

    def _make_text_block(
        btype: str,
        content: str,
        level: int = 0,
        marker: str = "",
    ) -> DocumentBlock:
        clean = content.strip()
        spans = extract_inline_math_spans(clean)
        if btype == "paragraph" and len(spans) == 1 and spans[0]["type"] == "equation_inline":
            expr = spans[0]["latex"]
            return DocumentBlock(type="equation_inline", text=expr, latex=expr, level=0, spans=spans)
        return DocumentBlock(type=btype, text=clean, level=level, marker=marker, spans=spans)  # type: ignore[arg-type]

    while i < n:
        raw_line = lines[i]
        stripped_end = raw_line.rstrip()
        stripped = stripped_end.strip()

        if stripped.startswith("```") and not in_math_block:
            if in_code:
                blocks.append(DocumentBlock(type="code", text="\n".join(code_lines), level=0))
                code_lines = []
                in_code = False
                prev_blank = False
            else:
                in_code = True
                code_lines = []
            i += 1
            continue

        if in_code:
            code_lines.append(stripped_end)
            i += 1
            continue

        # Multi-line display equation accumulation ($$ ... $$ or \[ ... \])
        if in_math_block:
            close_pos = stripped.find(math_block_close_token)
            if close_pos != -1:
                before_close = stripped[:close_pos].strip()
                if before_close:
                    math_lines.append(before_close)
                expr = "\n".join(ln for ln in math_lines).strip()
                if expr:
                    blocks.append(DocumentBlock(type="equation_block", text=expr, latex=expr, level=0))
                after_close = stripped[close_pos + len(math_block_close_token) :].strip()
                if after_close:
                    blocks.append(_make_text_block("paragraph", after_close))
                math_lines = []
                in_math_block = False
                prev_blank = False
            else:
                math_lines.append(stripped_end)
            i += 1
            continue

        if not stripped:
            if blocks and not prev_blank:
                blocks.append(DocumentBlock(type="blank", text="", level=0))
                prev_blank = True
            i += 1
            continue

        prev_blank = False

        # Display equation block opening: $$ ... $$ or \[ ... \]
        if stripped.startswith("$$") or stripped.startswith("\\["):
            open_tok = "$$" if stripped.startswith("$$") else "\\["
            close_tok = "$$" if open_tok == "$$" else "\\]"
            rest = stripped[len(open_tok) :]
            close_idx = rest.find(close_tok)
            if close_idx != -1:
                expr = rest[:close_idx].strip()
                if expr:
                    blocks.append(DocumentBlock(type="equation_block", text=expr, latex=expr, level=0))
                trailing = rest[close_idx + len(close_tok) :].strip()
                if trailing:
                    blocks.append(_make_text_block("paragraph", trailing))
            else:
                in_math_block = True
                math_block_close_token = close_tok
                math_lines = [rest.strip()] if rest.strip() else []
            i += 1
            continue

        # Standard Markdown pipe table: header row + separator row
        if "|" in stripped and i + 1 < n:
            sep_alns = _parse_separator_row(lines[i + 1])
            if sep_alns is not None:
                raw_headers = _split_pipe_row(stripped)
                ncols = max(len(raw_headers), len(sep_alns))
                headers = _normalize_row_cells(raw_headers, ncols)
                alignments = list(sep_alns)
                if len(alignments) < ncols:
                    alignments.extend(["left"] * (ncols - len(alignments)))
                alignments = alignments[:ncols]

                rows: list[list[str]] = []
                j = i + 2
                while j < n:
                    r_str = lines[j].strip()
                    if (
                        not r_str
                        or r_str.startswith("```")
                        or r_str.startswith("$$")
                        or r_str.startswith("\\[")
                        or _DIVIDER_RE.match(r_str)
                        or _HEADING_RE.match(r_str)
                        or "|" not in r_str
                    ):
                        break
                    rows.append(_normalize_row_cells(_split_pipe_row(r_str), ncols))
                    j += 1

                blocks.append(
                    DocumentBlock(
                        type="table",
                        text=_table_to_markdown(headers, rows, alignments),
                        headers=headers,
                        rows=rows,
                        alignments=alignments,
                        level=0,
                    )
                )
                i = j
                continue

        # Headerless pipe grid (2+ consecutive '|...|' rows with consistent >=2 cols)
        if stripped.startswith("|") and stripped.endswith("|") and i + 1 < n:
            next_str = lines[i + 1].strip()
            if next_str.startswith("|") and next_str.endswith("|"):
                c0 = _split_pipe_row(stripped)
                c1 = _split_pipe_row(next_str)
                if len(c0) >= 2 and len(c0) == len(c1):
                    ncols = len(c0)
                    headers = c0
                    rows = [c1]
                    j = i + 2
                    while j < n:
                        rj = lines[j].strip()
                        if not (rj.startswith("|") and rj.endswith("|")):
                            break
                        cj = _split_pipe_row(rj)
                        if len(cj) < 2:
                            break
                        rows.append(_normalize_row_cells(cj, ncols))
                        j += 1
                    alignments: list[TableAlignment] = ["left"] * ncols
                    blocks.append(
                        DocumentBlock(
                            type="table",
                            text=_table_to_markdown(headers, rows, alignments),
                            headers=headers,
                            rows=rows,
                            alignments=alignments,
                            level=0,
                        )
                    )
                    i = j
                    continue

        # Tab-separated (TSV) table: >=2 consecutive rows with >=2 compatible columns
        tsv0 = _is_tsv_row_cells(raw_line)
        if tsv0 is not None and i + 1 < n:
            tsv1 = _is_tsv_row_cells(lines[i + 1])
            if tsv1 is not None and abs(len(tsv0) - len(tsv1)) <= 1:
                base_cols = max(len(tsv0), len(tsv1))
                tsv_rows_raw = [tsv0, tsv1]
                j = i + 2
                while j < n:
                    tsvk = _is_tsv_row_cells(lines[j])
                    if tsvk is None or abs(len(tsvk) - base_cols) > 1:
                        break
                    base_cols = max(base_cols, len(tsvk))
                    tsv_rows_raw.append(tsvk)
                    j += 1
                headers = _normalize_row_cells(tsv_rows_raw[0], base_cols)
                rows = [_normalize_row_cells(r, base_cols) for r in tsv_rows_raw[1:]]
                alignments = ["left"] * base_cols
                blocks.append(
                    DocumentBlock(
                        type="table",
                        text=_table_to_markdown(headers, rows, alignments),
                        headers=headers,
                        rows=rows,
                        alignments=alignments,
                        level=0,
                    )
                )
                i = j
                continue

        if _DIVIDER_RE.match(stripped_end):
            blocks.append(DocumentBlock(type="divider", text="", level=0))
            i += 1
            continue

        h_match = _HEADING_RE.match(stripped)
        if h_match:
            hashes, content = h_match.groups()
            blocks.append(_make_text_block("heading", content, level=len(hashes)))
            i += 1
            continue

        q_match = _QUOTE_RE.match(stripped)
        if q_match:
            blocks.append(_make_text_block("quote", q_match.group(1), level=0))
            i += 1
            continue

        b_match = _BULLET_RE.match(stripped_end)
        if b_match:
            indent, marker, content = b_match.groups()
            indent_lvl = min(3, len(indent.replace("\t", "    ")) // 2)
            blocks.append(
                _make_text_block(
                    "bullet_item",
                    content,
                    level=indent_lvl,
                    marker=marker if marker not in {"-", "*"} else "•",
                )
            )
            i += 1
            continue

        n_match = _NUMBERED_RE.match(stripped_end)
        if n_match:
            indent, marker, content = n_match.groups()
            indent_lvl = min(3, len(indent.replace("\t", "    ")) // 2)
            blocks.append(
                _make_text_block(
                    "numbered_item",
                    content,
                    level=indent_lvl,
                    marker=marker,
                )
            )
            i += 1
            continue

        blocks.append(_make_text_block("paragraph", stripped, level=0))
        i += 1

    if in_code and code_lines:
        blocks.append(DocumentBlock(type="code", text="\n".join(code_lines), level=0))
    if in_math_block and math_lines:
        expr = "\n".join(ln for ln in math_lines).strip()
        if expr:
            blocks.append(DocumentBlock(type="equation_block", text=expr, latex=expr, level=0))

    while blocks and blocks[-1].type == "blank":
        blocks.pop()

    return blocks


def blocks_to_markdown(blocks: list[DocumentBlock]) -> str:
    """Serialize DocumentBlock list cleanly back to normalized Markdown."""
    out: list[str] = []
    for blk in blocks:
        if blk.type == "blank":
            if out and out[-1] != "":
                out.append("")
        elif blk.type == "divider":
            out.append("---")
        elif blk.type == "heading":
            out.append(f"{'#' * max(1, min(3, blk.level))} {blk.text}")
        elif blk.type == "quote":
            out.append(f"> {blk.text}")
        elif blk.type == "bullet_item":
            pad = "  " * blk.level
            out.append(f"{pad}- {blk.text}")
        elif blk.type == "numbered_item":
            pad = "  " * blk.level
            out.append(f"{pad}{blk.marker or '1.'} {blk.text}")
        elif blk.type == "code":
            out.append(f"```\n{blk.text}\n```")
        elif blk.type == "table":
            md_tbl = _table_to_markdown(blk.headers, blk.rows, blk.alignments)
            if md_tbl:
                out.append(md_tbl)
            elif blk.text:
                out.append(blk.text)
        elif blk.type == "equation_block":
            expr = (blk.latex or blk.text).strip()
            if "\n" in expr:
                out.append(f"$$\n{expr}\n$$")
            else:
                out.append(f"$$ {expr} $$")
        elif blk.type == "equation_inline":
            expr = (blk.latex or blk.text).strip()
            out.append(f"${expr}$")
        else:
            out.append(blk.text)
    return "\n".join(out).strip()


class BaseOCRAdapter:
    """Interface for image-to-layout-aware-Markdown OCR engines."""

    name: str = "base"

    def is_available(self) -> bool:
        return False

    async def extract_markdown(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        raise NotImplementedError


class GeminiVisionOCRAdapter(BaseOCRAdapter):
    """Primary OCR adapter using Gemini Vision REST API for layout-aware extraction."""

    name = "gemini"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_available(self) -> bool:
        return bool(self.settings.gemini_api_key.strip())

    async def extract_markdown(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        if not self.is_available():
            raise OCRBackendUnavailableError("GEMINI_API_KEY is not configured.")

        encoded = base64.b64encode(image_bytes).decode("ascii")
        prompt = (
            "Transcribe every visible word, table, and mathematical expression from this image of notes/documents "
            "into clean, faithful Markdown. Preserve structure accurately: use #, ##, ### for headings/titles, "
            "`- ` for bullet points (with two-space indentation for nested items), `1. ` for numbered lists, "
            "`> ` for callouts/quotes, and `**bold**` where clearly emphasized. Format any tables as standard "
            "Markdown pipe tables (`| Col 1 | Col 2 |\\n| --- | --- |\\n| ... |`). Format mathematical equations "
            "and formulas using LaTeX syntax: `$ ... $` for inline math and `$$ ... $$` on its own lines for "
            "standalone display equations. Output ONLY the transcribed Markdown with no extra commentary."
        )
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": encoded}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.1},
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                url,
                params={"key": self.settings.gemini_api_key.strip()},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini Vision API returned no transcription candidates.")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
        # Strip accidental markdown code fences if the model wrapped the output
        if text.startswith("```markdown"):
            text = text[len("```markdown") :].strip()
        if text.startswith("```") and text.endswith("```"):
            text = text[3:-3].strip()
        return text


def _preprocess_for_local_ocr(image_bytes: bytes) -> np.ndarray:
    """Decode, auto-orient, gently deskew, and normalize illumination for OCR."""
    pil_img = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    rgb = np.array(pil_img)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    # Estimate subtle tilt angle from text foreground pixels
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    thresh = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15
    )
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) > 200:
        rect = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))
        angle = rect[-1]
        if angle < -45:
            angle = 90 + angle
        elif angle > 45:
            angle = angle - 90
        if 0.6 < abs(angle) < 12.0:
            h, w = rgb.shape[:2]
            M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
            rgb = cv2.warpAffine(rgb, M, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))

    # Illumination normalization
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    norm_rgb = cv2.cvtColor(cv2.merge([l_eq, a_ch, b_ch]), cv2.COLOR_LAB2RGB)
    return norm_rgb


def _reconstruct_markdown_from_boxes(items: list[dict[str, Any]]) -> str:
    """Group OCR word/line boxes into layout-aware Markdown blocks."""
    if not items:
        return ""

    # Sort top-to-bottom, then left-to-right
    sorted_items = sorted(items, key=lambda d: (d["cy"], d["x0"]))
    heights = [d["h"] for d in sorted_items if d["h"] > 4]
    median_h = statistics.median(heights) if heights else 20.0

    lines: list[list[dict[str, Any]]] = []
    for item in sorted_items:
        placed = False
        for line in reversed(lines[-5:]):
            ref_cy = statistics.mean(x["cy"] for x in line)
            ref_h = statistics.mean(x["h"] for x in line)
            if abs(item["cy"] - ref_cy) <= max(8.0, 0.55 * min(item["h"], ref_h)):
                line.append(item)
                placed = True
                break
        if not placed:
            lines.append([item])

    lines.sort(key=lambda ln: min(x["y0"] for x in ln))
    line_records: list[dict[str, Any]] = []
    for ln in lines:
        ln.sort(key=lambda x: x["x0"])
        text = " ".join(x["text"].strip() for x in ln if x["text"].strip()).strip()
        if not text:
            continue
        line_records.append(
            {
                "text": text,
                "x0": min(x["x0"] for x in ln),
                "y0": min(x["y0"] for x in ln),
                "y1": max(x["y1"] for x in ln),
                "h": statistics.median(x["h"] for x in ln),
            }
        )

    if not line_records:
        return ""

    left_margin = min(r["x0"] for r in line_records)
    md_lines: list[str] = []
    prev_y1: Optional[float] = None

    for rec in line_records:
        txt = rec["text"]
        h = rec["h"]
        gap = (rec["y0"] - prev_y1) if prev_y1 is not None else 0.0
        if prev_y1 is not None and gap > median_h * 1.15:
            md_lines.append("")

        if _BULLET_RE.match(txt):
            indent_lvl = max(0, min(3, int((rec["x0"] - left_margin) / max(12.0, median_h * 1.4))))
            cleaned = _BULLET_RE.sub(r"\3", txt).strip()
            md_lines.append(f"{'  ' * indent_lvl}- {cleaned}")
        elif _NUMBERED_RE.match(txt):
            indent_lvl = max(0, min(3, int((rec["x0"] - left_margin) / max(12.0, median_h * 1.4))))
            md_lines.append(f"{'  ' * indent_lvl}{txt}")
        elif h >= median_h * 1.42 and len(txt) <= 90:
            md_lines.append(f"# {txt}")
        elif h >= median_h * 1.20 and len(txt) <= 100:
            md_lines.append(f"## {txt}")
        else:
            md_lines.append(txt)
        prev_y1 = rec["y1"]

    return "\n".join(md_lines).strip()


class EasyOCRAdapter(BaseOCRAdapter):
    """Local OCR fallback using EasyOCR (supports MPS/CUDA/CPU)."""

    name = "easyocr"
    _reader: Any = None

    def is_available(self) -> bool:
        try:
            import easyocr  # noqa: F401
            return True
        except Exception:
            return False

    def _get_reader(self) -> Any:
        if EasyOCRAdapter._reader is None:
            import easyocr

            dev = detect_compute_device()
            use_gpu = dev["device"] in {"cuda", "mps"}
            try:
                EasyOCRAdapter._reader = easyocr.Reader(["en"], gpu=use_gpu, verbose=False)
            except Exception as exc:
                logger.warning("EasyOCR GPU init failed (%s); falling back to CPU.", exc)
                EasyOCRAdapter._reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        return EasyOCRAdapter._reader

    async def extract_markdown(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        if not self.is_available():
            raise OCRBackendUnavailableError("easyocr package is not installed.")
        img = _preprocess_for_local_ocr(image_bytes)
        reader = self._get_reader()
        results = reader.readtext(img, detail=1, paragraph=False)
        boxes: list[dict[str, Any]] = []
        for bbox, text, conf in results:
            if not str(text).strip() or float(conf) < 0.15:
                continue
            xs = [pt[0] for pt in bbox]
            ys = [pt[1] for pt in bbox]
            x0, x1 = float(min(xs)), float(max(xs))
            y0, y1 = float(min(ys)), float(max(ys))
            boxes.append(
                {
                    "text": str(text),
                    "x0": x0,
                    "x1": x1,
                    "y0": y0,
                    "y1": y1,
                    "cy": (y0 + y1) / 2.0,
                    "h": max(1.0, y1 - y0),
                }
            )
        return _reconstruct_markdown_from_boxes(boxes)


class TesseractOCRAdapter(BaseOCRAdapter):
    """Local OCR fallback using pytesseract + tesseract binary."""

    name = "tesseract"

    def is_available(self) -> bool:
        if shutil.which("tesseract") is None:
            return False
        try:
            import pytesseract  # noqa: F401
            return True
        except Exception:
            return False

    async def extract_markdown(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        if not self.is_available():
            raise OCRBackendUnavailableError("tesseract binary or pytesseract is unavailable.")
        import pytesseract

        img = _preprocess_for_local_ocr(image_bytes)
        pil = Image.fromarray(img)
        data = pytesseract.image_to_data(pil, output_type=pytesseract.Output.DICT)
        boxes: list[dict[str, Any]] = []
        n = len(data.get("text", []))
        for i in range(n):
            txt = str(data["text"][i]).strip()
            conf = float(data["conf"][i]) if str(data["conf"][i]).lstrip("-").isdigit() else 0.0
            if not txt or conf < 20:
                continue
            x0 = float(data["left"][i])
            y0 = float(data["top"][i])
            w = float(data["width"][i])
            h = float(data["height"][i])
            boxes.append(
                {
                    "text": txt,
                    "x0": x0,
                    "x1": x0 + w,
                    "y0": y0,
                    "y1": y0 + h,
                    "cy": y0 + h / 2.0,
                    "h": max(1.0, h),
                }
            )
        return _reconstruct_markdown_from_boxes(boxes)


class InputParserService:
    """Unified entry point converting text, PDF, or image files into structured Markdown."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.adapters: dict[str, BaseOCRAdapter] = {
            "gemini": GeminiVisionOCRAdapter(self.settings),
            "easyocr": EasyOCRAdapter(),
            "tesseract": TesseractOCRAdapter(),
        }

    def get_available_ocr_backends(self) -> dict[str, bool]:
        return {name: adapter.is_available() for name, adapter in self.adapters.items()}

    def _select_adapter(self, preferred: Optional[str] = None) -> BaseOCRAdapter:
        pref = (preferred or self.settings.ocr_provider or "auto").lower()
        if pref != "auto":
            adapter = self.adapters.get(pref)
            if adapter and adapter.is_available():
                return adapter
            raise OCRBackendUnavailableError(
                f"Requested OCR provider '{pref}' is not available in this environment."
            )

        for candidate in ("gemini", "easyocr", "tesseract"):
            if self.adapters[candidate].is_available():
                return self.adapters[candidate]

        raise OCRBackendUnavailableError(
            "No image OCR backend is available. Configure GEMINI_API_KEY in backend/.env "
            "or install EasyOCR (`pip install easyocr`) / Tesseract (`brew install tesseract`)."
        )

    def parse_plain_text(self, text: str) -> ParseResponse:
        blocks = parse_markdown_to_blocks(text)
        normalized = blocks_to_markdown(blocks)
        return ParseResponse(
            markdown=normalized,
            blocks=blocks,
            source_type="text",
            ocr_engine_used="markdown-parser",
            page_count=1,
        )

    async def parse_image(
        self,
        image_bytes: bytes,
        mime_type: str = "image/png",
        ocr_provider: Optional[str] = None,
    ) -> ParseResponse:
        adapter = self._select_adapter(ocr_provider)
        try:
            md = await adapter.extract_markdown(image_bytes, mime_type=mime_type)
        except Exception as exc:
            # If primary gemini failed at runtime and auto was selected, try local fallbacks
            if (ocr_provider or self.settings.ocr_provider) == "auto" and adapter.name == "gemini":
                logger.warning("Gemini OCR failed (%s); falling back to local OCR.", exc)
                for fb_name in ("easyocr", "tesseract"):
                    fb = self.adapters[fb_name]
                    if fb.is_available():
                        md = await fb.extract_markdown(image_bytes, mime_type=mime_type)
                        blocks = parse_markdown_to_blocks(md)
                        return ParseResponse(
                            markdown=blocks_to_markdown(blocks),
                            blocks=blocks,
                            source_type="image",
                            ocr_engine_used=fb.name,
                            page_count=1,
                            warnings=[f"Primary Gemini OCR failed ({exc}); used {fb.name} fallback."],
                        )
            raise

        blocks = parse_markdown_to_blocks(md)
        return ParseResponse(
            markdown=blocks_to_markdown(blocks),
            blocks=blocks,
            source_type="image",
            ocr_engine_used=adapter.name,
            page_count=1,
        )

    async def parse_pdf(
        self,
        pdf_bytes: bytes,
        ocr_provider: Optional[str] = None,
    ) -> ParseResponse:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page_count = len(doc)
        all_md_parts: list[str] = []
        warnings: list[str] = []
        engines_used: set[str] = set()

        for page_idx in range(page_count):
            page = doc[page_idx]
            page_dict = page.get_text("dict")
            raw_text = page.get_text("text").strip()

            # Check if scanned PDF page (negligible selectable text)
            alnum_count = sum(1 for ch in raw_text if ch.isalnum())
            if alnum_count < 20:
                pix = page.get_pixmap(dpi=220)
                png_bytes = pix.tobytes("png")
                try:
                    ocr_res = await self.parse_image(
                        png_bytes, mime_type="image/png", ocr_provider=ocr_provider
                    )
                    if ocr_res.markdown:
                        all_md_parts.append(ocr_res.markdown)
                    engines_used.add(f"pdf-ocr:{ocr_res.ocr_engine_used}")
                    warnings.extend(ocr_res.warnings)
                except OCRBackendUnavailableError as exc:
                    warnings.append(f"Page {page_idx + 1} appears scanned and could not be OCR'd: {exc}")
                continue

            engines_used.add("pymupdf-layout")
            detected_tables: list[dict[str, Any]] = []
            try:
                tf = page.find_tables()
                for tbl in getattr(tf, "tables", []) or []:
                    raw_rows = tbl.extract() or []
                    if len(raw_rows) < 2:
                        continue
                    cleaned_rows = [
                        [(str(cell).replace("\n", " ").strip() if cell is not None else "") for cell in row]
                        for row in raw_rows
                    ]
                    ncols = max((len(r) for r in cleaned_rows), default=0)
                    if ncols < 2:
                        continue
                    keep_cols = [
                        c_idx for c_idx in range(ncols) if any(c_idx < len(r) and r[c_idx] for r in cleaned_rows)
                    ]
                    if len(keep_cols) < 2:
                        continue
                    cleaned_rows = [
                        [r[c_idx] if c_idx < len(r) else "" for c_idx in keep_cols]
                        for r in cleaned_rows
                    ]
                    cleaned_rows = [r for r in cleaned_rows if any(cell for cell in r)]
                    if len(cleaned_rows) < 2:
                        continue
                    eff_cols = len(keep_cols)
                    headers = _normalize_row_cells(cleaned_rows[0], eff_cols)
                    body = [_normalize_row_cells(r, eff_cols) for r in cleaned_rows[1:]]
                    md_tbl = _table_to_markdown(headers, body, ["left"] * eff_cols)
                    if md_tbl:
                        bx0, by0, bx1, by1 = tbl.bbox
                        detected_tables.append(
                            {
                                "bbox": (float(bx0), float(by0), float(bx1), float(by1)),
                                "y0": float(by0),
                                "y1": float(by1),
                                "md": md_tbl,
                            }
                        )
            except Exception as exc:
                logger.debug("PDF table detection skipped on page %s: %s", page_idx + 1, exc)

            spans_sizes: list[float] = []
            extracted_lines: list[dict[str, Any]] = []

            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    line_txt = "".join(s.get("text", "") for s in spans).strip()
                    if not line_txt:
                        continue
                    x0, y0, x1, y1 = line.get("bbox", (0, 0, 0, 0))
                    cx = (float(x0) + float(x1)) * 0.5
                    cy = (float(y0) + float(y1)) * 0.5
                    if any(
                        (t["bbox"][0] - 2.0 <= cx <= t["bbox"][2] + 2.0 and t["bbox"][1] - 2.0 <= cy <= t["bbox"][3] + 2.0)
                        for t in detected_tables
                    ):
                        continue
                    sizes = [float(s.get("size", 11.0)) for s in spans if s.get("text", "").strip()]
                    flags = [int(s.get("flags", 0)) for s in spans if s.get("text", "").strip()]
                    spans_sizes.extend(sizes)
                    avg_size = statistics.mean(sizes) if sizes else 11.0
                    is_bold = any(bool(f & 16) for f in flags)
                    extracted_lines.append(
                        {
                            "kind": "line",
                            "text": line_txt,
                            "size": avg_size,
                            "bold": is_bold,
                            "x0": float(x0),
                            "y0": float(y0),
                            "y1": float(y1),
                        }
                    )

            if not extracted_lines and not detected_tables:
                continue

            body_size = statistics.median(spans_sizes) if spans_sizes else 11.0
            left_margin = min((ln["x0"] for ln in extracted_lines), default=0.0)
            flow_items: list[dict[str, Any]] = [*extracted_lines]
            for dt in detected_tables:
                flow_items.append({"kind": "table", "y0": dt["y0"], "y1": dt["y1"], "md": dt["md"]})
            flow_items.sort(key=lambda it: it["y0"])

            page_md: list[str] = []
            prev_y1: Optional[float] = None

            for ln in flow_items:
                gap = (ln["y0"] - prev_y1) if prev_y1 is not None else 0.0
                if ln["kind"] == "table":
                    if page_md and page_md[-1] != "":
                        page_md.append("")
                    page_md.append(ln["md"])
                    page_md.append("")
                    prev_y1 = ln["y1"]
                    continue

                txt = ln["text"]
                sz = ln["size"]
                if prev_y1 is not None and gap > body_size * 1.1 and (not page_md or page_md[-1] != ""):
                    page_md.append("")

                if _BULLET_RE.match(txt):
                    indent_lvl = max(0, min(3, int((ln["x0"] - left_margin) / max(10.0, body_size * 1.3))))
                    cleaned = _BULLET_RE.sub(r"\3", txt).strip()
                    page_md.append(f"{'  ' * indent_lvl}- {cleaned}")
                elif _NUMBERED_RE.match(txt):
                    indent_lvl = max(0, min(3, int((ln["x0"] - left_margin) / max(10.0, body_size * 1.3))))
                    page_md.append(f"{'  ' * indent_lvl}{txt}")
                elif sz >= body_size * 1.42 and len(txt) < 110:
                    page_md.append(f"# {txt}")
                elif sz >= body_size * 1.18 and len(txt) < 120:
                    page_md.append(f"## {txt}")
                elif (sz >= body_size * 1.06 or ln["bold"]) and len(txt) < 80 and not txt.endswith("."):
                    page_md.append(f"### {txt}")
                else:
                    page_md.append(txt)
                prev_y1 = ln["y1"]

            all_md_parts.append("\n".join(page_md).strip())

        combined_md = "\n\n".join(part for part in all_md_parts if part).strip()
        blocks = parse_markdown_to_blocks(combined_md)
        return ParseResponse(
            markdown=blocks_to_markdown(blocks),
            blocks=blocks,
            source_type="pdf",
            ocr_engine_used="+".join(sorted(engines_used)) or "pymupdf-layout",
            page_count=page_count,
            warnings=warnings,
        )
