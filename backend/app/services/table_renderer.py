"""Hand-drawn ink table layout, organic border stroke rendering, and page-splitting helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

import cv2
import numpy as np

from app.models.schemas import HumanizeSettings
from app.services.dataset_loader import contains_hebrew
from app.services.humanizer import LineDynamicsPlanner, blit_alpha_layer
from app.services.synthesizer import (
    HandwritingEngine,
    InlineSpan,
    PreparedStyle,
    RenderedLine,
    estimate_word_width,
    parse_inline_spans,
    wrap_spans_to_lines,
)


@dataclass
class _RenderedCell:
    lines: list[RenderedLine]
    line_heights: list[int]
    line_ascents: list[int]
    content_height: int


@dataclass
class TableLayoutResult:
    """Computed column widths and rendered cell/row dimensions for a table on a target width."""

    col_widths: list[int]
    alignments: list[str]
    pad_x: int
    pad_y: int
    cell_xh: float
    header_height: int
    header_cells: list[_RenderedCell]
    row_heights: list[int]
    row_cells: list[list[_RenderedCell]]
    total_width: int


@dataclass
class TableSliceSpec:
    """Single-page slice of a table ready to render onto an A4 sheet."""

    headers: list[str]
    rows: list[list[str]]
    alignments: list[str]
    col_widths: list[int]
    repeat_header: bool = True
    is_continuation: bool = False
    show_top_border: bool = True
    show_bottom_border: bool = True
    seed_offset: int = 0


def draw_handdrawn_table_line(
    ink_layer: np.ndarray,
    pool_layer: np.ndarray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    thickness: float,
    seed: int,
    wobble_amp: float = 1.6,
    overshoot_range: tuple[float, float] = (2.0, 4.0),
    pressure_variance: float = 0.45,
    alpha_base: float = 0.88,
) -> None:
    """Draw a multi-segment wobbly pen stroke with natural corner overshoot and ink pressure variation."""
    dx = x1 - x0
    dy = y1 - y0
    length = math.hypot(dx, dy)
    if length < 2.0:
        return

    rng = np.random.default_rng(seed)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux  # Unit normal perpendicular to stroke

    # Natural 2-4px overshoot past corners at both ends
    ov_start = float(rng.uniform(overshoot_range[0], overshoot_range[1]))
    ov_end = float(rng.uniform(overshoot_range[0], overshoot_range[1]))
    sx = x0 - ux * ov_start
    sy = y0 - uy * ov_start
    ex = x1 + ux * ov_end
    ey = y1 + uy * ov_end
    total_len = length + ov_start + ov_end

    # Low-frequency bow + secondary harmonic + gently smoothed hand tremor
    n_pts = max(10, min(140, int(round(total_len / 18.0)) + 2))
    phase1 = float(rng.uniform(0.0, math.tau))
    phase2 = float(rng.uniform(0.0, math.tau))
    freq1 = float(rng.uniform(0.65, 1.35))
    freq2 = float(rng.uniform(1.8, 3.2))
    bow_dir = float(rng.choice([-1.0, 1.0]))
    bow_amp = min(2.8, wobble_amp * (0.7 + 0.35 * min(1.0, total_len / 650.0)))

    raw_jitter = rng.normal(0.0, wobble_amp * 0.24, size=n_pts).astype(np.float32)
    if n_pts >= 5:
        kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
        raw_jitter = np.convolve(raw_jitter, kernel, mode="same")

    pts: list[tuple[float, float]] = []
    ts: list[float] = []
    for idx in range(n_pts):
        t = idx / float(n_pts - 1)
        envelope = math.sin(math.pi * t) * 0.65 + 0.35
        offset = (
            bow_dir * bow_amp * math.sin(math.pi * freq1 * t + phase1) * envelope
            + (bow_amp * 0.38) * math.sin(math.pi * freq2 * t + phase2)
            + float(raw_jitter[idx])
        )
        px = sx + (ex - sx) * t + nx * offset
        py = sy + (ey - sy) * t + ny * offset
        pts.append((px, py))
        ts.append(t)

    min_x = max(0, int(math.floor(min(p[0] for p in pts) - thickness - 4)))
    max_x = min(ink_layer.shape[1], int(math.ceil(max(p[0] for p in pts) + thickness + 4)))
    min_y = max(0, int(math.floor(min(p[1] for p in pts) - thickness - 4)))
    max_y = min(ink_layer.shape[0], int(math.ceil(max(p[1] for p in pts) + thickness + 4)))
    if max_x <= min_x or max_y <= min_y:
        return

    patch_w = max_x - min_x
    patch_h = max_y - min_y
    patch = np.zeros((patch_h, patch_w), dtype=np.float32)

    press_phase = float(rng.uniform(0.0, math.tau))
    press_freq = float(rng.uniform(2.0, 4.5))
    thick_i = max(2, int(round(thickness)))

    for idx in range(len(pts) - 1):
        p0 = (int(round(pts[idx][0] - min_x)), int(round(pts[idx][1] - min_y)))
        p1 = (int(round(pts[idx + 1][0] - min_x)), int(round(pts[idx + 1][1] - min_y)))
        t_mid = 0.5 * (ts[idx] + ts[idx + 1])

        # Gentle fade at the 2-4px overshoot tips + natural mid-stroke pressure wave
        tip_taper = 1.0
        if t_mid < 0.03:
            tip_taper = 0.68 + 0.32 * (t_mid / 0.03)
        elif t_mid > 0.97:
            tip_taper = 0.68 + 0.32 * ((1.0 - t_mid) / 0.03)

        p_wave = 1.0 + math.sin(t_mid * math.pi * press_freq + press_phase) * 0.14 * pressure_variance
        seg_alpha = float(np.clip(alpha_base * tip_taper * p_wave, 0.38, 0.98))
        seg_t = max(2, thick_i + (1 if (p_wave > 1.06 and thickness > 2.6) else 0))

        seg_buf = np.zeros((patch_h, patch_w), dtype=np.float32)
        cv2.line(seg_buf, p0, p1, color=seg_alpha, thickness=seg_t, lineType=cv2.LINE_AA)
        patch = np.maximum(patch, seg_buf)

    # Subtle fiber edge softness & pooling at start/end junctions
    core = cv2.GaussianBlur(patch, (3, 3), 0.45)
    pool_patch = np.clip((core - 0.72) / 0.25, 0.0, 1.0).astype(np.float32)
    blit_alpha_layer(ink_layer, patch, min_x, min_y)
    blit_alpha_layer(pool_layer, pool_patch, min_x, min_y)


def _fit_rendered_line_to_width(rl: RenderedLine, max_w: int) -> RenderedLine:
    if rl.width_px <= max_w or max_w <= 16:
        return rl
    scale_f = float(max_w) / float(rl.width_px)
    new_w = max(16, int(max_w))
    new_h = max(4, int(round(rl.alpha.shape[0] * scale_f)))
    return RenderedLine(
        alpha=cv2.resize(rl.alpha, (new_w, new_h), interpolation=cv2.INTER_AREA),
        highlight_mask=cv2.resize(rl.highlight_mask, (new_w, new_h), interpolation=cv2.INTER_AREA),
        baseline_y=max(2, int(round(rl.baseline_y * scale_f))),
        width_px=new_w,
        pooling_mask=(
            cv2.resize(rl.pooling_mask, (new_w, new_h), interpolation=cv2.INTER_AREA)
            if rl.pooling_mask is not None
            else None
        ),
    )


def _measure_cell_natural_widths(
    text: str,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    cell_xh: float,
    thickness_mult: float,
    base_slant: float,
) -> tuple[float, float]:
    """Return (full_single_line_width, max_unbreakable_token_width) for a cell."""
    spans = parse_inline_spans(text)
    if not spans:
        return cell_xh * 1.2, cell_xh * 0.8
    prof = prepared.style_data.profile
    word_sp = prof.word_spacing_ratio * cell_xh * 1.05
    total = 0.0
    max_tok = 0.0
    for sp in spans:
        if getattr(sp, "is_math", False):
            w = estimate_word_width(
                sp.text,
                engine,
                prepared,
                cell_xh,
                thickness_mult,
                base_slant,
                is_math=True,
                settings=settings,
            )
            total += w + word_sp * 0.35
            max_tok = max(max_tok, w)
            continue
        words = [w for w in sp.text.split(" ") if w]
        for idx, word in enumerate(words):
            tok_slant = base_slant + (7.5 if sp.italic else 0.0)
            w = estimate_word_width(word, engine, prepared, cell_xh, thickness_mult, tok_slant, settings=settings)
            total += w + (word_sp if idx < len(words) - 1 else 0.0)
            max_tok = max(max_tok, w)
        if sp.text.endswith(" "):
            total += word_sp
    return max(cell_xh * 1.2, total), max(cell_xh * 0.8, max_tok)


def compute_table_col_widths(
    headers: list[str],
    rows: list[list[str]],
    content_w: int,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    base_xh: float,
    base_slant: float,
) -> list[int]:
    """Compute balanced proportional column widths fitting cleanly inside content_w."""
    ncols = max([len(headers), *(len(r) for r in rows)], default=0)
    if ncols <= 0:
        return []

    cell_xh = max(18.0, base_xh * 0.90)
    pad_x = max(16, int(round(base_xh * 0.54)))
    avail_w = max(240, int(content_w) - 12)

    min_ws = [0.0] * ncols
    nat_ws = [0.0] * ncols

    for c_idx in range(ncols):
        h_txt = headers[c_idx] if c_idx < len(headers) else ""
        hw, htok = _measure_cell_natural_widths(
            h_txt, engine, prepared, settings, cell_xh, settings.stroke_thickness * 1.18, base_slant
        )
        max_line_w = hw
        max_word_w = htok
        for row in rows:
            c_txt = row[c_idx] if c_idx < len(row) else ""
            cw, ctok = _measure_cell_natural_widths(
                c_txt, engine, prepared, settings, cell_xh, settings.stroke_thickness, base_slant
            )
            max_line_w = max(max_line_w, cw)
            max_word_w = max(max_word_w, ctok)

        floor_w = max(96.0, cell_xh * 3.0)
        min_ws[c_idx] = max(floor_w, min(avail_w * 0.45, max_word_w + 2.0 * pad_x + 12.0))
        nat_ws[c_idx] = max(min_ws[c_idx], max_line_w + 2.0 * pad_x + 18.0)

    sum_nat = sum(nat_ws)
    sum_min = sum(min_ws)

    if sum_nat <= avail_w:
        # Expand moderately so multi-column tables feel balanced on A4 rather than cramped
        target_total = min(float(avail_w), max(sum_nat * 1.16, avail_w * (0.70 if ncols <= 2 else 0.88)))
        extra = max(0.0, target_total - sum_nat)
        weights = [max(1.0, nw) for nw in nat_ws]
        w_sum = sum(weights)
        widths = [int(round(nat_ws[i] + extra * (weights[i] / w_sum))) for i in range(ncols)]
    elif sum_min <= avail_w:
        rem = avail_w - sum_min
        grow = [max(0.0, nat_ws[i] - min_ws[i]) ** 0.75 for i in range(ncols)]
        g_sum = sum(grow) or 1.0
        widths = [int(round(min_ws[i] + rem * (grow[i] / g_sum))) for i in range(ncols)]
    else:
        scale = avail_w / max(1.0, sum_min)
        widths = [max(64, int(round(w * scale))) for w in min_ws]

    # Clamp exact sum <= avail_w
    diff = sum(widths) - avail_w
    if diff > 0 and widths:
        widest = max(range(ncols), key=lambda idx: widths[idx])
        widths[widest] = max(56, widths[widest] - diff)
    return widths


def _render_cell(
    text: str,
    col_w: int,
    pad_x: int,
    pad_y: int,
    cell_xh: float,
    line_pitch: float,
    is_header: bool,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    base_slant: float,
    seed: int,
) -> _RenderedCell:
    inner_w = max(36, col_w - 2 * pad_x)
    raw_spans = parse_inline_spans(text or "")
    if is_header:
        spans = [
            InlineSpan(
                text=s.text,
                bold=True,
                italic=s.italic,
                underline=s.underline,
                highlight=s.highlight,
                code=s.code,
                is_math=s.is_math,
            )
            for s in raw_spans
        ]
    else:
        spans = raw_spans

    thick_mult = settings.stroke_thickness * (1.18 if is_header else 1.0)
    wrapped = wrap_spans_to_lines(
        spans,
        float(inner_w),
        engine,
        prepared,
        cell_xh,
        thick_mult,
        base_slant,
        settings=settings,
    )

    rendered_lines: list[RenderedLine] = []
    line_heights: list[int] = []
    line_ascents: list[int] = []
    base_pitch = max(int(round(line_pitch * 0.86)), int(round(cell_xh * 1.95)))

    for l_idx, w_spans in enumerate(wrapped):
        rl = engine.render_line(
            w_spans,
            prepared,
            settings,
            planner,
            cell_xh,
            float(inner_w + 40),
            seed + l_idx * 19,
        )
        rl = _fit_rendered_line_to_width(rl, inner_w)
        rendered_lines.append(rl)

        ys = np.where(rl.alpha > 0.02)[0]
        if len(ys) > 0:
            ink_above = max(int(round(cell_xh * 1.08)), rl.baseline_y - int(ys.min()) + 4)
            ink_below = max(int(round(cell_xh * 0.34)), int(ys.max()) - rl.baseline_y + 4)
            actual_h = ink_above + ink_below + 6
        else:
            ink_above = int(round(cell_xh * 1.10))
            actual_h = base_pitch
        line_ascents.append(ink_above)
        line_heights.append(max(base_pitch, actual_h))

    content_h = sum(line_heights) + 2 * pad_y + (6 if is_header else 0)
    return _RenderedCell(
        lines=rendered_lines,
        line_heights=line_heights,
        line_ascents=line_ascents,
        content_height=max(int(round(base_pitch + 2 * pad_y)), content_h),
    )


def layout_table_content(
    headers: list[str],
    rows: list[list[str]],
    alignments: list[str],
    content_w: int,
    line_pitch: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    base_xh: float,
    base_slant: float,
    seed: int,
    precomputed_col_widths: Optional[list[int]] = None,
) -> TableLayoutResult:
    """Measure and pre-render all cells to compute exact row heights & column geometry."""
    ncols = max([len(headers), *(len(r) for r in rows)], default=0)
    if ncols <= 0:
        return TableLayoutResult([], [], 18, 12, base_xh * 0.9, 0, [], [], [], 0)

    col_widths = (
        list(precomputed_col_widths)
        if precomputed_col_widths and len(precomputed_col_widths) == ncols and sum(precomputed_col_widths) <= content_w
        else compute_table_col_widths(headers, rows, content_w, engine, prepared, settings, base_xh, base_slant)
    )
    alns = list(alignments) + ["left"] * max(0, ncols - len(alignments))
    alns = alns[:ncols]

    cell_xh = max(18.0, base_xh * 0.90)
    pad_x = max(16, int(round(base_xh * 0.54)))
    pad_y = max(12, int(round(base_xh * 0.36)))

    header_cells: list[_RenderedCell] = []
    if headers:
        for c_idx in range(ncols):
            txt = headers[c_idx] if c_idx < len(headers) else ""
            header_cells.append(
                _render_cell(
                    txt,
                    col_widths[c_idx],
                    pad_x,
                    pad_y,
                    cell_xh,
                    line_pitch,
                    True,
                    engine,
                    prepared,
                    settings,
                    planner,
                    base_slant,
                    seed + c_idx * 37,
                )
            )
    header_height = max((c.content_height for c in header_cells), default=0)

    row_cells: list[list[_RenderedCell]] = []
    row_heights: list[int] = []
    for r_idx, row in enumerate(rows):
        r_rendered: list[_RenderedCell] = []
        for c_idx in range(ncols):
            txt = row[c_idx] if c_idx < len(row) else ""
            r_rendered.append(
                _render_cell(
                    txt,
                    col_widths[c_idx],
                    pad_x,
                    pad_y,
                    cell_xh,
                    line_pitch,
                    False,
                    engine,
                    prepared,
                    settings,
                    planner,
                    base_slant,
                    seed + (r_idx + 1) * 193 + c_idx * 37,
                )
            )
        row_cells.append(r_rendered)
        shared_asc = max((c.line_ascents[0] for c in r_rendered if c.line_ascents), default=0)
        max_h = max((c.content_height for c in r_rendered), default=int(round(line_pitch + 2 * pad_y)))
        for c in r_rendered:
            if len(c.line_heights) > 1 and c.line_ascents:
                needed_h = shared_asc + int(round(cell_xh * 0.45)) + sum(c.line_heights[1:]) + 2 * pad_y
                max_h = max(max_h, needed_h)
        row_heights.append(max_h)

    return TableLayoutResult(
        col_widths=col_widths,
        alignments=alns,
        pad_x=pad_x,
        pad_y=pad_y,
        cell_xh=cell_xh,
        header_height=header_height,
        header_cells=header_cells,
        row_heights=row_heights,
        row_cells=row_cells,
        total_width=sum(col_widths),
    )


def split_table_slice_for_remaining_height(
    headers: list[str],
    rows: list[list[str]],
    alignments: list[str],
    remaining_height_px: float,
    at_top_of_page: bool,
    content_w: int,
    line_pitch: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    base_xh: float,
    base_slant: float,
    seed: int,
    is_continuation: bool = False,
    repeat_header: bool = True,
) -> tuple[Optional[TableSliceSpec], list[list[str]], int]:
    """Fit header + maximum rows within remaining_height_px; returns (slice_or_None, remaining_rows, slice_height)."""
    eff_headers = headers if (not is_continuation or repeat_header) else []
    layout = layout_table_content(
        eff_headers,
        rows,
        alignments,
        content_w,
        line_pitch,
        engine,
        prepared,
        settings,
        planner,
        base_xh,
        base_slant,
        seed,
    )
    if not layout.col_widths:
        return None, [], 0

    hdr_h = layout.header_height
    if not rows:
        if hdr_h > remaining_height_px and not at_top_of_page:
            return None, rows, 0
        return (
            TableSliceSpec(
                headers=eff_headers,
                rows=[],
                alignments=layout.alignments,
                col_widths=layout.col_widths,
                repeat_header=repeat_header,
                is_continuation=is_continuation,
                show_top_border=True,
                show_bottom_border=True,
                seed_offset=seed,
            ),
            [],
            hdr_h,
        )

    first_needed = hdr_h + layout.row_heights[0]
    if first_needed > remaining_height_px and not at_top_of_page:
        return None, rows, 0

    used_h = hdr_h
    fit_count = 0
    for rh in layout.row_heights:
        if fit_count == 0 or (used_h + rh <= remaining_height_px):
            used_h += rh
            fit_count += 1
        else:
            break

    rem_rows = rows[fit_count:]
    spec = TableSliceSpec(
        headers=eff_headers,
        rows=rows[:fit_count],
        alignments=layout.alignments,
        col_widths=layout.col_widths,
        repeat_header=repeat_header,
        is_continuation=is_continuation,
        show_top_border=True,
        show_bottom_border=True,
        seed_offset=seed,
    )
    return spec, rem_rows, used_h


def render_table_slice_to_layers(
    spec: TableSliceSpec,
    table_x0: int,
    table_top_y: int,
    content_w: int,
    line_pitch: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    base_xh: float,
    base_slant: float,
    ink_layer: np.ndarray,
    hl_layer: np.ndarray,
    pool_layer: np.ndarray,
    seed: int,
) -> int:
    """Render a TableSliceSpec directly onto ink/highlight/pooling layers; return rendered bottom Y."""
    eff_headers = spec.headers if (not spec.is_continuation or spec.repeat_header) else []
    layout = layout_table_content(
        eff_headers,
        spec.rows,
        spec.alignments,
        content_w,
        line_pitch,
        engine,
        prepared,
        settings,
        planner,
        base_xh,
        base_slant,
        seed,
        precomputed_col_widths=spec.col_widths,
    )
    if not layout.col_widths:
        return table_top_y

    ncols = len(layout.col_widths)
    col_xs = [table_x0]
    for cw in layout.col_widths:
        col_xs.append(col_xs[-1] + cw)

    row_ys: list[int] = [int(table_top_y)]
    if layout.header_cells:
        row_ys.append(row_ys[-1] + layout.header_height)
    for rh in layout.row_heights:
        row_ys.append(row_ys[-1] + rh)
    table_bottom_y = row_ys[-1]

    rng = np.random.default_rng(seed + 17)
    is_rtl_table = settings.hebrew_rtl_auto and contains_hebrew(
        " ".join(eff_headers + [c for r in spec.rows for c in r])
    )

    def _blit_cell_row(cells: list[_RenderedCell], ry0: int, rh: int, r_seed: int) -> None:
        shared_first_asc = max((c.line_ascents[0] for c in cells if c.line_ascents), default=int(round(layout.cell_xh * 1.1)))
        for c_idx, cell in enumerate(cells):
            x_left = col_xs[c_idx] + layout.pad_x
            x_right = col_xs[c_idx + 1] - layout.pad_x
            inner_w = max(24, x_right - x_left)
            aln = layout.alignments[c_idx] if c_idx < len(layout.alignments) else "left"
            if is_rtl_table and aln == "left":
                aln = "right"

            cur_line_top = ry0 + layout.pad_y
            for l_idx, rl in enumerate(cell.lines):
                lh = cell.line_heights[l_idx]
                asc = shared_first_asc if l_idx == 0 else cell.line_ascents[l_idx]
                base_y = cur_line_top + asc
                jitter_x = float(rng.normal(0.0, 1.5))
                jitter_y = float(rng.normal(0.0, 1.2))
                if aln == "center":
                    px = int(round(x_left + max(0, (inner_w - rl.width_px) * 0.5) + jitter_x))
                elif aln == "right":
                    px = int(round(max(x_left, x_right - rl.width_px) + jitter_x))
                else:
                    px = int(round(x_left + jitter_x))
                py = int(round(base_y - rl.baseline_y + jitter_y))
                blit_alpha_layer(ink_layer, rl.alpha, px, py)
                blit_alpha_layer(hl_layer, rl.highlight_mask, px, py)
                if rl.pooling_mask is not None:
                    blit_alpha_layer(pool_layer, rl.pooling_mask, px, py)
                step_h = max(lh, shared_first_asc + int(round(layout.cell_xh * 0.45))) if l_idx == 0 else lh
                cur_line_top += step_h

    cur_row_cursor = 0
    if layout.header_cells:
        _blit_cell_row(layout.header_cells, row_ys[0], layout.header_height, seed + 101)
        cur_row_cursor = 1

    for r_idx, r_cells in enumerate(layout.row_cells):
        ry = row_ys[cur_row_cursor + r_idx]
        _blit_cell_row(r_cells, ry, layout.row_heights[r_idx], seed + 300 + r_idx * 41)

    # Hand-drawn borders & dividers matched to user's pen thickness
    prof = prepared.style_data.profile
    nib_px = max(2.2, prof.stroke_width_ratio * base_xh * settings.stroke_thickness * 0.92)
    pv = settings.pressure_variance
    x_start = float(col_xs[0])
    x_end = float(col_xs[-1])

    # Top border
    if spec.show_top_border:
        draw_handdrawn_table_line(
            ink_layer,
            pool_layer,
            x_start,
            float(row_ys[0]),
            x_end,
            float(row_ys[0]),
            thickness=nib_px * 1.08,
            seed=seed + 701,
            wobble_amp=1.75,
            overshoot_range=(2.2, 4.0),
            pressure_variance=pv,
            alpha_base=0.90,
        )

    # Header double-underline or first row boundary
    body_y_start_idx = 1 if layout.header_cells else 0
    if layout.header_cells:
        hy = float(row_ys[1])
        draw_handdrawn_table_line(
            ink_layer,
            pool_layer,
            x_start,
            hy - 3.5,
            x_end,
            hy - 3.5,
            thickness=nib_px * 1.12,
            seed=seed + 711,
            wobble_amp=1.65,
            overshoot_range=(2.0, 3.8),
            pressure_variance=pv,
            alpha_base=0.92,
        )
        draw_handdrawn_table_line(
            ink_layer,
            pool_layer,
            x_start,
            hy + 3.5,
            x_end,
            hy + 3.5,
            thickness=nib_px * 0.90,
            seed=seed + 719,
            wobble_amp=1.55,
            overshoot_range=(1.8, 3.4),
            pressure_variance=pv,
            alpha_base=0.84,
        )

    # Inner row horizontal dividers
    for idx in range(body_y_start_idx + 1, len(row_ys) - 1):
        ry = float(row_ys[idx])
        draw_handdrawn_table_line(
            ink_layer,
            pool_layer,
            x_start,
            ry,
            x_end,
            ry,
            thickness=nib_px * 0.85,
            seed=seed + 750 + idx * 17,
            wobble_amp=1.55,
            overshoot_range=(1.5, 3.2),
            pressure_variance=pv,
            alpha_base=0.78,
        )

    # Bottom border
    if spec.show_bottom_border and len(row_ys) > 1:
        draw_handdrawn_table_line(
            ink_layer,
            pool_layer,
            x_start,
            float(table_bottom_y),
            x_end,
            float(table_bottom_y),
            thickness=nib_px * 1.08,
            seed=seed + 809,
            wobble_amp=1.75,
            overshoot_range=(2.2, 4.0),
            pressure_variance=pv,
            alpha_base=0.90,
        )

    # Vertical borders & column dividers
    for c_idx, vx in enumerate(col_xs):
        is_outer = c_idx == 0 or c_idx == len(col_xs) - 1
        draw_handdrawn_table_line(
            ink_layer,
            pool_layer,
            float(vx),
            float(row_ys[0]),
            float(vx),
            float(table_bottom_y),
            thickness=nib_px * (1.06 if is_outer else 0.84),
            seed=seed + 901 + c_idx * 23,
            wobble_amp=1.45 if is_outer else 1.30,
            overshoot_range=(2.2, 4.0) if is_outer else (1.5, 3.0),
            pressure_variance=pv,
            alpha_base=0.90 if is_outer else 0.78,
        )

    return int(table_bottom_y)
