"""Handwritten assignment header layout, synthesis, and dynamic A4 placement helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from app.assets.paper_templates import A4_H, A4_W, PaperTemplate
from app.models.schemas import HeaderConfig, HumanizeSettings, PageNumberFormat, PageNumberStyle
from app.services.dataset_loader import contains_hebrew
from app.services.humanizer import LineDynamicsPlanner, blit_alpha_layer, draw_handwritten_stroke_mask
from app.services.synthesizer import (
    HandwritingEngine,
    InlineSpan,
    PreparedStyle,
    RenderedLine,
    wrap_spans_to_lines,
)


@dataclass
class HeaderLayerItem:
    """Single rasterized handwriting or stroke patch positioned on the A4 canvas."""

    alpha: np.ndarray
    x: int
    y: int
    pooling: Optional[np.ndarray] = None
    opacity: float = 1.0

    def bottom_ink_y(self) -> Optional[int]:
        """Return the lowest canvas Y coordinate containing visible ink, or None if blank."""
        ys = np.where(self.alpha > 0.02)[0]
        if len(ys) == 0:
            return None
        return self.y + int(ys.max())


@dataclass
class HeaderRenderPlan:
    """Pre-rendered header elements and vertical extent for a single A4 page."""

    items: list[HeaderLayerItem] = field(default_factory=list)
    bottom_ink_y: Optional[float] = None
    pn_rendered_in_header: bool = False

    def composite_into(self, ink_layer: np.ndarray, pool_layer: np.ndarray) -> None:
        """Blit all header patches onto the unified page ink and pooling layers."""
        for item in self.items:
            patch = item.alpha if item.opacity >= 0.999 else item.alpha * item.opacity
            blit_alpha_layer(ink_layer, patch, item.x, item.y)
            if item.pooling is not None:
                p_patch = item.pooling if item.opacity >= 0.999 else item.pooling * item.opacity
                blit_alpha_layer(pool_layer, p_patch, item.x, item.y)


def format_page_number_text(page_num: int, total_pages: int, fmt: PageNumberFormat) -> str:
    """Format page numbers consistently as 'Page 1', '1/4', or '— 1 —'."""
    if fmt == "fraction":
        return f"{page_num}" if total_pages <= 1 else f"{page_num}/{total_pages}"
    if fmt == "dash":
        return f"— {page_num} —"
    return f"Page {page_num}" if total_pages <= 1 else f"Page {page_num} / {total_pages}"


def _fit_rendered_line(rl: RenderedLine, max_w: int) -> RenderedLine:
    """Downscale a rendered line only if a single unbreakable token exceeds max_w."""
    if rl.width_px <= max_w or max_w <= 24:
        return rl
    scale_f = max_w / float(rl.width_px)
    new_w = max(24, int(max_w))
    new_h = max(4, int(round(rl.alpha.shape[0] * scale_f)))
    return RenderedLine(
        alpha=cv2.resize(rl.alpha, (new_w, new_h), interpolation=cv2.INTER_AREA),
        highlight_mask=cv2.resize(rl.highlight_mask, (new_w, new_h), interpolation=cv2.INTER_AREA),
        baseline_y=int(round(rl.baseline_y * scale_f)),
        width_px=new_w,
        pooling_mask=(
            cv2.resize(rl.pooling_mask, (new_w, new_h), interpolation=cv2.INTER_AREA)
            if rl.pooling_mask is not None
            else None
        ),
    )


def _render_spans_line(
    spans: list[InlineSpan],
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    x_height_px: float,
    max_w: float,
    seed: int,
) -> RenderedLine:
    rl = engine.render_line(
        spans,
        prepared,
        settings,
        planner,
        x_height_px,
        max(240.0, max_w + 60.0),
        seed,
    )
    return _fit_rendered_line(rl, int(max_w))


def _make_kv_spans(label: str, value: str) -> list[InlineSpan]:
    lbl = label.strip()
    val = value.strip()
    if lbl and val:
        return [InlineSpan(text=f"{lbl}: ", bold=True), InlineSpan(text=val)]
    if lbl:
        return [InlineSpan(text=lbl, bold=True)]
    return [InlineSpan(text=val)]


def _make_stroke_item(
    x0: int,
    x1: int,
    y_center: int,
    thickness: float,
    opacity: float,
    seed: int,
    wobble: float = 1.3,
) -> Optional[HeaderLayerItem]:
    width = max(16, int(x1 - x0))
    if width < 16:
        return None
    height = 26
    mask = draw_handwritten_stroke_mask(
        width,
        height,
        [(4.0, height * 0.5), (width - 4.0, height * 0.5)],
        thickness=max(1.8, thickness),
        seed=seed,
        wobble=wobble,
    )
    return HeaderLayerItem(alpha=mask, x=int(x0), y=int(y_center - height // 2), opacity=opacity)


def _template_top_zone(template: PaperTemplate, margin_l: int) -> tuple[int, int, int, float]:
    """Return (zone_top_y, zone_bottom_y, zone_left_x, top_rule_y) for header placement."""
    tid = template.id
    if tid in {"three_hole_ruled", "spiral_notebook"}:
        return 66, 248, margin_l, float(template.first_line_y_px - template.line_height_px)
    if tid == "assignment_ruled":
        return 66, 274, margin_l, 282.0
    if tid == "exam_ivory":
        return 66, 248, margin_l, 256.0
    if tid == "assignment_bordered":
        # Inside the bordered top title box (bx0=120..bx1=2360, by0=120..title_y=320)
        return 136, 310, margin_l, 320.0
    if tid == "lab_record_grid":
        return 66, 252, margin_l, 260.0
    return 72, 248, margin_l, 256.0


def _snap_to_rule(template: PaperTemplate, min_y: float, anchor_y: float, step: float) -> float:
    """Advance anchor_y in exact step increments until >= min_y when template is ruled."""
    if not template.ruled:
        return min_y
    y = float(anchor_y)
    safe_step = max(24.0, float(step))
    while y < min_y - 0.5:
        y += safe_step
    return y


def _rule_step_for_template(template: PaperTemplate) -> float:
    if template.grid_pitch_px:
        return float(template.grid_pitch_px * 2)
    return float(template.line_height_px)


def _top_right_pn_baseline(template: PaperTemplate, margin_t: int) -> int:
    if template.id == "assignment_bordered":
        return 184
    return max(112, min(margin_t - 22, 152))


def render_standalone_page_number(
    page_num: int,
    total_pages: int,
    style: PageNumberStyle,
    fmt: PageNumberFormat,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_r: int,
    margin_t: int,
    margin_b: int,
) -> Optional[HeaderLayerItem]:
    """Render handwritten page number at top-right or bottom-right."""
    if style == "none":
        return None
    pn_text = format_page_number_text(page_num, total_pages, fmt)
    pn_xh = max(21.0, settings.font_size * 0.52)
    pn_line = _render_spans_line(
        [InlineSpan(text=pn_text)],
        engine,
        prepared,
        settings,
        planner,
        pn_xh,
        320.0,
        settings.seed + page_num * 777 + 19,
    )
    pn_x = max(24, A4_W - margin_r - pn_line.width_px)
    if style == "top_right":
        base_y = _top_right_pn_baseline(template, margin_t)
        pn_y = base_y - pn_line.baseline_y
    else:
        pn_y = A4_H - max(48, int(margin_b * 0.65)) - pn_line.baseline_y
        if template.border_bottom_y_px is not None:
            pn_y = min(pn_y, int(template.border_bottom_y_px - 34 - pn_line.baseline_y))
    return HeaderLayerItem(
        alpha=pn_line.alpha,
        pooling=pn_line.pooling_mask,
        x=int(pn_x),
        y=int(pn_y),
        opacity=0.80,
    )


def _compute_bottom_y(items: list[HeaderLayerItem]) -> Optional[float]:
    bottoms = [b for item in items if (b := item.bottom_ink_y()) is not None]
    return float(max(bottoms)) if bottoms else None


def _wrap_kv_entries(
    entries: list[tuple[str, str]],
    max_w: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    xh: float,
    thickness: float,
    base_slant: float,
) -> list[list[InlineSpan]]:
    wrapped_lines: list[list[InlineSpan]] = []
    for label, value in entries:
        spans = _make_kv_spans(label, value)
        lines = wrap_spans_to_lines(
            spans,
            max_w,
            engine,
            prepared,
            xh,
            thickness,
            base_slant,
        )
        wrapped_lines.extend(lines)
    return wrapped_lines


def _place_rendered_underlined_heading(
    items: list[HeaderLayerItem],
    lines_spans: list[list[InlineSpan]],
    start_y: float,
    row_pitch: float,
    x_left: int,
    x_right: int,
    centered: bool,
    is_rtl: bool,
    underline: bool,
    xh: float,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    seed_base: int,
) -> float:
    """Render one or more wrapped heading lines + optional hand-drawn underline; return last baseline."""
    usable_w = max(200, x_right - x_left)
    cur_y = float(start_y)
    last_rl: Optional[RenderedLine] = None
    last_x = x_left
    last_base_y = cur_y

    for idx, line_spans in enumerate(lines_spans):
        if not line_spans:
            continue
        rl = _render_spans_line(
            line_spans,
            engine,
            prepared,
            settings,
            planner,
            xh,
            float(usable_w),
            seed_base + idx * 43,
        )
        if centered:
            lx = x_left + max(0, (usable_w - rl.width_px) // 2)
        elif is_rtl:
            lx = max(x_left, x_right - rl.width_px)
        else:
            lx = x_left
        paste_y = int(round(cur_y - rl.baseline_y))
        items.append(HeaderLayerItem(alpha=rl.alpha, pooling=rl.pooling_mask, x=lx, y=paste_y))
        last_rl = rl
        last_x = lx
        last_base_y = cur_y
        cur_y += row_pitch

    if underline and last_rl is not None and last_rl.width_px > 20:
        u_w = min(usable_w, max(24, last_rl.width_px + 12))
        u_x0 = max(x_left, last_x - 4) if not centered else max(x_left, last_x - 6)
        u_x1 = min(x_right, u_x0 + u_w)
        u_item = _make_stroke_item(
            u_x0,
            u_x1,
            int(round(last_base_y + xh * 0.28)),
            thickness=max(2.0, xh * 0.068),
            opacity=0.82,
            seed=seed_base + 509,
            wobble=1.4,
        )
        if u_item is not None:
            items.append(u_item)

    return last_base_y


def _render_classic_assignment(
    header_cfg: HeaderConfig,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_l: int,
    margin_r: int,
    margin_t: int,
    first_baseline_y: float,
    base_xh: float,
    base_slant: float,
    page_num: int,
    total_pages: int,
) -> HeaderRenderPlan:
    fields = header_cfg.fields
    items: list[HeaderLayerItem] = []
    x_left = margin_l
    x_right = A4_W - margin_r
    usable_w = max(420, x_right - x_left)
    seed_base = settings.seed * 1009 + page_num * 389

    meta_xh = max(20.0, min(33.0, base_xh * 0.76))
    course_xh = max(22.0, min(36.0, base_xh * 0.88))
    title_xh = max(26.0, min(46.0, base_xh * 1.08))

    left_entries: list[tuple[str, str]] = []
    if fields.student_name.strip():
        left_entries.append(("Name", fields.student_name.strip()))
    if fields.registration_no.strip():
        left_entries.append(("Reg. No.", fields.registration_no.strip()))

    right_entries: list[tuple[str, str]] = []
    if fields.date.strip():
        right_entries.append(("Date", fields.date.strip()))

    for cf in fields.custom_fields:
        lbl = cf.label.strip()
        val = cf.value.strip()
        if not lbl and not val:
            continue
        if len(right_entries) <= len(left_entries):
            right_entries.append((lbl, val))
        else:
            left_entries.append((lbl, val))

    # Optional top-right page number placed first to reserve top-right vertical clearance
    pn_bottom_y: Optional[float] = None
    if header_cfg.page_number_style == "top_right":
        pn_item = render_standalone_page_number(
            page_num,
            total_pages,
            "top_right",
            header_cfg.page_number_format,
            template,
            engine,
            prepared,
            settings,
            planner,
            margin_r,
            margin_t,
            0,
        )
        if pn_item is not None:
            items.append(pn_item)
            pn_b = pn_item.bottom_ink_y()
            if pn_b is not None:
                pn_bottom_y = float(pn_b)

    if template.id == "assignment_bordered":
        start_y = max(float(margin_t), float(template.first_line_y_px))
    elif template.id in {"three_hole_ruled", "spiral_notebook"} and margin_t <= 300:
        start_y = float(template.first_line_y_px - template.line_height_px)
    elif template.ruled:
        start_y = first_baseline_y
    else:
        start_y = max(float(margin_t) + meta_xh * 1.15, 190.0)

    rule_step = _rule_step_for_template(template)
    row_pitch = rule_step if template.ruled else max(48.0, meta_xh * 1.95)
    rule_anchor = start_y

    if pn_bottom_y is not None and right_entries:
        min_right_y = pn_bottom_y + meta_xh * 1.45 + 18.0
        if template.ruled:
            right_start_y = _snap_to_rule(template, min_right_y, rule_anchor, rule_step)
        else:
            right_start_y = max(start_y, min_right_y)
    else:
        right_start_y = start_y

    has_left = bool(left_entries)
    has_right = bool(right_entries)
    left_max_w = usable_w * (0.53 if has_right else 0.92)
    right_max_w = usable_w * (0.41 if has_left else 0.92)

    left_wrapped = _wrap_kv_entries(
        left_entries, left_max_w, engine, prepared, meta_xh, settings.stroke_thickness, base_slant
    )
    right_wrapped = _wrap_kv_entries(
        right_entries, right_max_w, engine, prepared, meta_xh, settings.stroke_thickness, base_slant
    )

    left_rendered: list[RenderedLine] = []
    for idx, line_spans in enumerate(left_wrapped):
        left_rendered.append(
            _render_spans_line(
                line_spans, engine, prepared, settings, planner, meta_xh, left_max_w, seed_base + idx * 29
            )
        )

    right_rendered: list[RenderedLine] = []
    for idx, line_spans in enumerate(right_wrapped):
        right_rendered.append(
            _render_spans_line(
                line_spans, engine, prepared, settings, planner, meta_xh, right_max_w, seed_base + 200 + idx * 29
            )
        )

    actual_left_w = max((rl.width_px for rl in left_rendered), default=0)
    actual_right_w = max((rl.width_px for rl in right_rendered), default=0)

    meta_items: list[HeaderLayerItem] = []
    cur_ly = start_y
    for rl in left_rendered:
        lx = max(x_left, x_right - rl.width_px) if (settings.hebrew_rtl_auto and not has_right and contains_hebrew("".join(v for _, v in left_entries))) else x_left
        meta_items.append(HeaderLayerItem(alpha=rl.alpha, pooling=rl.pooling_mask, x=lx, y=int(round(cur_ly - rl.baseline_y))))
        cur_ly += row_pitch

    if right_rendered:
        min_rx = (x_left + actual_left_w + 56) if has_left else x_left
        col_rx = max(min_rx, x_right - actual_right_w)
        col_rx = min(col_rx, max(x_left, x_right - actual_right_w))
        cur_ry = right_start_y
        for rl in right_rendered:
            rx = min(col_rx, max(x_left, x_right - rl.width_px))
            meta_items.append(HeaderLayerItem(alpha=rl.alpha, pooling=rl.pooling_mask, x=rx, y=int(round(cur_ry - rl.baseline_y))))
            cur_ry += row_pitch

    items.extend(meta_items)

    subject_txt = fields.subject.strip()
    title_txt = fields.title.strip()
    has_meta = bool(meta_items)
    has_center = bool(subject_txt or title_txt)

    meta_bottom = _compute_bottom_y(meta_items)
    sep_y: Optional[float] = None
    if has_meta and has_center and meta_bottom is not None:
        last_meta_base = max(
            (start_y + (len(left_rendered) - 1) * row_pitch) if left_rendered else start_y,
            (right_start_y + (len(right_rendered) - 1) * row_pitch) if right_rendered else right_start_y,
        )
        if template.ruled:
            sep_y = max(meta_bottom + 14.0, last_meta_base + row_pitch * 0.42)
        else:
            sep_y = meta_bottom + 24.0
        sep_item = _make_stroke_item(
            x_left + 12,
            x_right - 12,
            int(round(sep_y)),
            thickness=max(2.0, meta_xh * 0.085),
            opacity=0.62,
            seed=seed_base + 401,
            wobble=1.2,
        )
        if sep_item is not None:
            items.append(sep_item)

    if has_center:
        first_center_xh = course_xh if subject_txt else title_xh
        if sep_y is not None:
            center_min_y = sep_y + first_center_xh * 1.55 + 22.0
        elif pn_bottom_y is not None:
            center_min_y = max(start_y, pn_bottom_y + first_center_xh * 1.50 + 22.0)
        else:
            center_min_y = start_y + first_center_xh * 0.45

        center_y = _snap_to_rule(template, center_min_y, rule_anchor, rule_step) if template.ruled else center_min_y

        if subject_txt:
            subj_spans = [InlineSpan(text=subject_txt, bold=True)]
            subj_lines = wrap_spans_to_lines(
                subj_spans, usable_w * 0.90, engine, prepared, course_xh, settings.stroke_thickness * 1.2, base_slant
            )
            subj_pitch = row_pitch if template.ruled else max(52.0, course_xh * 1.80)
            last_subj_base = _place_rendered_underlined_heading(
                items,
                subj_lines,
                center_y,
                subj_pitch,
                x_left,
                x_right,
                centered=True,
                is_rtl=settings.hebrew_rtl_auto and contains_hebrew(subject_txt),
                underline=(header_cfg.underline_title and not title_txt),
                xh=course_xh,
                engine=engine,
                prepared=prepared,
                settings=settings,
                planner=planner,
                seed_base=seed_base + 600,
            )
            center_y = last_subj_base + (row_pitch if template.ruled else max(58.0, title_xh * 1.65))
            if template.ruled:
                center_y = _snap_to_rule(
                    template,
                    last_subj_base + course_xh * 0.45 + title_xh * 1.55 + 12.0,
                    rule_anchor,
                    rule_step,
                )

        if title_txt:
            title_spans = [InlineSpan(text=title_txt, bold=True)]
            title_lines = wrap_spans_to_lines(
                title_spans, usable_w * 0.90, engine, prepared, title_xh, settings.stroke_thickness * 1.25, base_slant
            )
            title_pitch = row_pitch if template.ruled else max(58.0, title_xh * 1.85)
            _place_rendered_underlined_heading(
                items,
                title_lines,
                center_y,
                title_pitch,
                x_left,
                x_right,
                centered=True,
                is_rtl=settings.hebrew_rtl_auto and contains_hebrew(title_txt),
                underline=header_cfg.underline_title,
                xh=title_xh,
                engine=engine,
                prepared=prepared,
                settings=settings,
                planner=planner,
                seed_base=seed_base + 800,
            )

    return HeaderRenderPlan(
        items=items,
        bottom_ink_y=_compute_bottom_y(items),
        pn_rendered_in_header=(header_cfg.page_number_style == "top_right"),
    )


def _render_top_right_block(
    header_cfg: HeaderConfig,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_l: int,
    margin_r: int,
    margin_t: int,
    first_baseline_y: float,
    base_xh: float,
    base_slant: float,
    page_num: int,
    total_pages: int,
) -> HeaderRenderPlan:
    fields = header_cfg.fields
    items: list[HeaderLayerItem] = []
    x_left = margin_l
    x_right = A4_W - margin_r
    usable_w = max(420, x_right - x_left)
    seed_base = settings.seed * 1009 + page_num * 431

    meta_xh = max(19.0, min(31.0, base_xh * 0.72))
    title_xh = max(27.0, min(54.0, base_xh * 1.20))

    pn_bottom_y: Optional[float] = None
    if header_cfg.page_number_style == "top_right":
        pn_item = render_standalone_page_number(
            page_num,
            total_pages,
            "top_right",
            header_cfg.page_number_format,
            template,
            engine,
            prepared,
            settings,
            planner,
            margin_r,
            margin_t,
            0,
        )
        if pn_item is not None:
            items.append(pn_item)
            pn_b = pn_item.bottom_ink_y()
            if pn_b is not None:
                pn_bottom_y = float(pn_b)

    block_entries: list[tuple[str, str]] = []
    if fields.student_name.strip():
        block_entries.append(("Name", fields.student_name.strip()))
    if fields.registration_no.strip():
        block_entries.append(("Reg. No.", fields.registration_no.strip()))
    if fields.subject.strip():
        block_entries.append(("Subject", fields.subject.strip()))
    if fields.date.strip():
        block_entries.append(("Date", fields.date.strip()))
    for cf in fields.custom_fields:
        lbl = cf.label.strip()
        val = cf.value.strip()
        if lbl or val:
            block_entries.append((lbl, val))

    block_max_w = usable_w * 0.46
    wrapped_block = _wrap_kv_entries(
        block_entries, block_max_w, engine, prepared, meta_xh, settings.stroke_thickness, base_slant
    )
    rendered_block = [
        _render_spans_line(
            line_spans, engine, prepared, settings, planner, meta_xh, block_max_w, seed_base + idx * 31
        )
        for idx, line_spans in enumerate(wrapped_block)
    ]

    rule_step = _rule_step_for_template(template)
    zone_top, zone_bottom, _, _ = _template_top_zone(template, margin_l)

    meta_items: list[HeaderLayerItem] = []
    if rendered_block:
        actual_w = max(rl.width_px for rl in rendered_block)
        block_x = max(int(x_left + usable_w * 0.46), int(x_right - actual_w))
        block_x = min(block_x, max(x_left, x_right - actual_w))

        compact_pitch = max(44.0, meta_xh * 1.75)
        compact_needed_h = meta_xh * 1.35 + (len(rendered_block) - 1) * compact_pitch
        top_ceiling = zone_top + int(meta_xh * 1.35)
        if pn_bottom_y is not None:
            top_ceiling = max(top_ceiling, int(round(pn_bottom_y + meta_xh * 1.35 + 16)))

        # Fit neatly inside the top corner box when ruled lines won't cut across text; otherwise align to ruled lines
        if template.ruled:
            if top_ceiling + (len(rendered_block) - 1) * compact_pitch <= zone_bottom - 10:
                meta_y = float(top_ceiling)
                meta_pitch = compact_pitch
            else:
                if template.id in {"three_hole_ruled", "spiral_notebook"} and margin_t <= 300:
                    anchor = float(template.first_line_y_px - template.line_height_px)
                else:
                    anchor = first_baseline_y
                meta_y = _snap_to_rule(template, float(top_ceiling), anchor, rule_step)
                meta_pitch = rule_step
        else:
            meta_y = float(max(top_ceiling, margin_t if pn_bottom_y is None else top_ceiling))
            meta_pitch = compact_pitch

        for rl in rendered_block:
            rx = min(block_x, max(x_left, x_right - rl.width_px))
            meta_items.append(
                HeaderLayerItem(alpha=rl.alpha, pooling=rl.pooling_mask, x=rx, y=int(round(meta_y - rl.baseline_y)))
            )
            meta_y += meta_pitch

    items.extend(meta_items)

    title_txt = fields.title.strip()
    if title_txt:
        meta_bottom = _compute_bottom_y(meta_items)
        if meta_bottom is not None:
            min_title_y = meta_bottom + title_xh * 1.55 + 24.0
        elif pn_bottom_y is not None:
            min_title_y = pn_bottom_y + title_xh * 1.55 + 24.0
        else:
            min_title_y = first_baseline_y if template.ruled else max(float(margin_t) + title_xh * 1.2, 200.0)

        if template.ruled:
            title_y = _snap_to_rule(template, min_title_y, first_baseline_y, rule_step)
        else:
            title_y = max(first_baseline_y, min_title_y)

        title_spans = [InlineSpan(text=title_txt, bold=True)]
        title_lines = wrap_spans_to_lines(
            title_spans, usable_w * 0.90, engine, prepared, title_xh, settings.stroke_thickness * 1.25, base_slant
        )
        title_pitch = rule_step if template.ruled else max(58.0, title_xh * 1.85)
        _place_rendered_underlined_heading(
            items,
            title_lines,
            title_y,
            title_pitch,
            x_left,
            x_right,
            centered=False,
            is_rtl=settings.hebrew_rtl_auto and contains_hebrew(title_txt),
            underline=header_cfg.underline_title,
            xh=title_xh,
            engine=engine,
            prepared=prepared,
            settings=settings,
            planner=planner,
            seed_base=seed_base + 700,
        )

    return HeaderRenderPlan(
        items=items,
        bottom_ink_y=_compute_bottom_y(items),
        pn_rendered_in_header=(header_cfg.page_number_style == "top_right"),
    )


def _render_ruled_margin_header(
    header_cfg: HeaderConfig,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_l: int,
    margin_r: int,
    margin_t: int,
    first_baseline_y: float,
    base_xh: float,
    base_slant: float,
    page_num: int,
    total_pages: int,
) -> HeaderRenderPlan:
    """Render header compactly inside the top header space above the first blue rule."""
    fields = header_cfg.fields
    items: list[HeaderLayerItem] = []
    zone_top, zone_bottom, zone_x_left, _top_rule_y = _template_top_zone(template, margin_l)
    x_left = zone_x_left
    x_right = A4_W - margin_r
    usable_w = max(420, x_right - x_left)
    seed_base = settings.seed * 1009 + page_num * 463

    meta_xh = max(18.0, min(25.0, base_xh * 0.60))
    title_xh = max(21.0, min(30.0, base_xh * 0.74))

    row1_y = float(zone_top + int(meta_xh * 1.42) + 4)
    row2_y = float(zone_bottom - 14)

    pn_left_edge = x_right
    pn_item: Optional[HeaderLayerItem] = None
    if header_cfg.page_number_style == "top_right":
        pn_txt = format_page_number_text(page_num, total_pages, header_cfg.page_number_format)
        pn_rl = _render_spans_line(
            [InlineSpan(text=pn_txt)],
            engine,
            prepared,
            settings,
            planner,
            meta_xh,
            320.0,
            seed_base + 77,
        )
        pn_x = max(x_left + 120, x_right - pn_rl.width_px)
        pn_item = HeaderLayerItem(
            alpha=pn_rl.alpha,
            pooling=pn_rl.pooling_mask,
            x=int(pn_x),
            y=max(zone_top - 6, int(round(row1_y - pn_rl.baseline_y))),
            opacity=0.80,
        )
        items.append(pn_item)
        pn_left_edge = pn_x - 36

    left_row1_parts: list[tuple[str, str]] = []
    if fields.student_name.strip():
        left_row1_parts.append(("Name", fields.student_name.strip()))
    if fields.registration_no.strip():
        left_row1_parts.append(("Reg. No.", fields.registration_no.strip()))

    date_txt = fields.date.strip()
    row1_right_limit = pn_left_edge if pn_item is not None else x_right

    row1_right_rl: Optional[RenderedLine] = None
    row1_right_x = row1_right_limit
    if date_txt:
        row1_right_rl = _render_spans_line(
            _make_kv_spans("Date", date_txt),
            engine,
            prepared,
            settings,
            planner,
            meta_xh,
            min(440.0, usable_w * 0.34),
            seed_base + 51,
        )
        row1_right_x = max(x_left + 120, row1_right_limit - row1_right_rl.width_px)

    if left_row1_parts:
        r1_spans: list[InlineSpan] = []
        for idx, (lbl, val) in enumerate(left_row1_parts):
            if idx > 0:
                r1_spans.append(InlineSpan(text="   |   "))
            r1_spans.extend(_make_kv_spans(lbl, val))
        r1_avail = max(240.0, float((row1_right_x - 32 if row1_right_rl else row1_right_limit) - x_left))
        r1_rl = _render_spans_line(
            r1_spans, engine, prepared, settings, planner, meta_xh, r1_avail, seed_base + 11
        )
        items.append(HeaderLayerItem(alpha=r1_rl.alpha, pooling=r1_rl.pooling_mask, x=x_left, y=int(round(row1_y - r1_rl.baseline_y))))

    if row1_right_rl is not None:
        items.append(
            HeaderLayerItem(
                alpha=row1_right_rl.alpha,
                pooling=row1_right_rl.pooling_mask,
                x=int(row1_right_x),
                y=int(round(row1_y - row1_right_rl.baseline_y)),
            )
        )

    # Build Row 2 right above the first blue rule: Left = Title, Right = Subject (+ custom fields)
    title_txt = fields.title.strip()
    right_row2_parts: list[tuple[str, str]] = []
    if fields.subject.strip():
        right_row2_parts.append(("Subject", fields.subject.strip()))

    overflow_custom: list[tuple[str, str]] = []
    for idx, cf in enumerate(fields.custom_fields):
        lbl, val = cf.label.strip(), cf.value.strip()
        if not lbl and not val:
            continue
        if idx < 1 and len(right_row2_parts) < 2:
            right_row2_parts.append((lbl, val))
        else:
            overflow_custom.append((lbl, val))

    row2_right_rl: Optional[RenderedLine] = None
    row2_right_x = x_right
    if right_row2_parts:
        r2r_spans: list[InlineSpan] = []
        for idx, (lbl, val) in enumerate(right_row2_parts):
            if idx > 0:
                r2r_spans.append(InlineSpan(text="  ·  "))
            r2r_spans.extend(_make_kv_spans(lbl, val))
        r2r_max_w = usable_w * (0.42 if title_txt else 0.90)
        row2_right_rl = _render_spans_line(
            r2r_spans, engine, prepared, settings, planner, meta_xh, r2r_max_w, seed_base + 151
        )
        row2_right_x = max(x_left, x_right - row2_right_rl.width_px)

    if title_txt:
        title_avail = max(240.0, float((row2_right_x - 36 if row2_right_rl else x_right) - x_left))
        t_rl = _render_spans_line(
            [InlineSpan(text=title_txt, bold=True)],
            engine,
            prepared,
            settings,
            planner,
            title_xh,
            title_avail,
            seed_base + 211,
        )
        t_x = max(x_left, x_right - t_rl.width_px) if (settings.hebrew_rtl_auto and contains_hebrew(title_txt) and not row2_right_rl) else x_left
        items.append(HeaderLayerItem(alpha=t_rl.alpha, pooling=t_rl.pooling_mask, x=t_x, y=int(round(row2_y - t_rl.baseline_y))))
        if header_cfg.underline_title and t_rl.width_px > 20:
            u_y = min(zone_bottom - 4, int(round(row2_y + title_xh * 0.24)))
            u_item = _make_stroke_item(
                t_x,
                min(x_right, t_x + t_rl.width_px + 6),
                u_y,
                thickness=max(1.8, title_xh * 0.068),
                opacity=0.80,
                seed=seed_base + 251,
                wobble=1.1,
            )
            if u_item is not None:
                items.append(u_item)

    if row2_right_rl is not None:
        items.append(
            HeaderLayerItem(
                alpha=row2_right_rl.alpha,
                pooling=row2_right_rl.pooling_mask,
                x=int(row2_right_x),
                y=int(round(row2_y - row2_right_rl.baseline_y)),
            )
        )

    # Place any additional custom fields cleanly on ruled lines below the top rule
    if overflow_custom:
        rule_step = _rule_step_for_template(template)
        ov_y = first_baseline_y if template.ruled else max(first_baseline_y, zone_bottom + meta_xh * 1.8)
        ov_x = margin_l
        ov_usable = max(320.0, float(x_right - ov_x))
        ov_wrapped = _wrap_kv_entries(
            overflow_custom, ov_usable * 0.90, engine, prepared, meta_xh, settings.stroke_thickness, base_slant
        )
        ov_pitch = rule_step if template.ruled else max(46.0, meta_xh * 1.85)
        for idx, line_spans in enumerate(ov_wrapped):
            rl = _render_spans_line(
                line_spans, engine, prepared, settings, planner, meta_xh, ov_usable * 0.92, seed_base + 300 + idx * 19
            )
            items.append(HeaderLayerItem(alpha=rl.alpha, pooling=rl.pooling_mask, x=ov_x, y=int(round(ov_y - rl.baseline_y))))
            ov_y += ov_pitch

    return HeaderRenderPlan(
        items=items,
        bottom_ink_y=_compute_bottom_y(items),
        pn_rendered_in_header=(header_cfg.page_number_style == "top_right"),
    )


def _render_academic_top_margin(
    header_cfg: HeaderConfig,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_l: int,
    margin_r: int,
    base_xh: float,
    page_num: int,
    total_pages: int,
) -> HeaderRenderPlan:
    """Default 3-zone header strictly above the top horizontal margin:
    Left = custom fields (+ optional Date), Center = Course (up) + Assignment Title (down),
    Right = Name (up) + Reg. No. (down).
    """
    fields = header_cfg.fields
    items: list[HeaderLayerItem] = []
    zone_top, zone_bottom, zone_x_left, _top_rule_y = _template_top_zone(template, margin_l)
    x_left = zone_x_left
    x_right = A4_W - margin_r
    usable_w = max(480, x_right - x_left)
    zone_h = max(140, zone_bottom - zone_top)
    seed_base = settings.seed * 1009 + page_num * 503

    meta_xh = max(18.0, min(23.5, base_xh * 0.58))
    course_xh = max(19.0, min(25.0, base_xh * 0.64))
    title_xh = max(21.0, min(29.0, base_xh * 0.74))

    y_upper = float(zone_top + zone_h * 0.30)
    y_lower = float(zone_top + zone_h * 0.84)

    # 1. Top-Right: Optional top_right page number + Name (upside) & Reg. No. (downside)
    right_entries: list[tuple[str, str]] = []
    if fields.student_name.strip():
        right_entries.append(("Name", fields.student_name.strip()))
    if fields.registration_no.strip():
        right_entries.append(("Reg. No.", fields.registration_no.strip()))

    right_max_w = usable_w * 0.28
    right_rls: list[tuple[RenderedLine, float]] = []
    right_pn_item: Optional[HeaderLayerItem] = None

    if header_cfg.page_number_style == "top_right":
        pn_txt = format_page_number_text(page_num, total_pages, header_cfg.page_number_format)
        pn_xh = max(17.0, meta_xh * 0.86)
        pn_rl = _render_spans_line(
            [InlineSpan(text=pn_txt)],
            engine,
            prepared,
            settings,
            planner,
            pn_xh,
            260.0,
            seed_base + 77,
        )
        pn_base_y = float(zone_top + 28)
        pn_x = max(x_left + int(usable_w * 0.72), x_right - pn_rl.width_px)
        right_pn_item = HeaderLayerItem(
            alpha=pn_rl.alpha,
            pooling=pn_rl.pooling_mask,
            x=int(pn_x),
            y=max(zone_top - 6, int(round(pn_base_y - pn_rl.baseline_y))),
            opacity=0.80,
        )
        items.append(right_pn_item)
        r_xh = max(16.5, meta_xh * 0.88)
        r_ys = [float(zone_top + zone_h * 0.52), float(zone_top + zone_h * 0.88)]
    else:
        r_xh = meta_xh
        r_ys = [y_upper, y_lower] if len(right_entries) >= 2 else [y_upper]

    for idx, (lbl, val) in enumerate(right_entries):
        rl = _render_spans_line(
            _make_kv_spans(lbl, val),
            engine,
            prepared,
            settings,
            planner,
            r_xh,
            right_max_w,
            seed_base + 11 + idx * 29,
        )
        target_y = r_ys[idx] if idx < len(r_ys) else y_lower
        right_rls.append((rl, target_y))

    right_col_w = max((rl.width_px for rl, _ in right_rls), default=0)
    if right_pn_item is not None:
        right_bound_x = min(right_pn_item.x, x_right - right_col_w) if right_rls else right_pn_item.x
    else:
        right_bound_x = x_right - right_col_w

    right_col_x = max(x_left + int(usable_w * 0.70), x_right - right_col_w)
    for rl, ty in right_rls:
        rx = min(right_col_x, max(x_left, x_right - rl.width_px))
        items.append(
            HeaderLayerItem(
                alpha=rl.alpha,
                pooling=rl.pooling_mask,
                x=int(rx),
                y=max(zone_top - 6, int(round(ty - rl.baseline_y))),
            )
        )

    # 2. Top-Left: Custom fields (+ optional Date) packed strictly inside [zone_top .. zone_bottom]
    left_entries: list[tuple[str, str]] = []
    for cf in fields.custom_fields:
        lbl, val = cf.label.strip(), cf.value.strip()
        if lbl or val:
            left_entries.append((lbl, val))
    if fields.date.strip():
        left_entries.append(("Date", fields.date.strip()))

    left_max_w = usable_w * 0.28
    left_rls: list[RenderedLine] = []
    left_ys: list[float] = []
    n_left = len(left_entries)

    if n_left > 0:
        # Pair excess entries into compact rows if user adds > 4 custom fields so everything fits above top rule
        grouped_rows: list[list[InlineSpan]] = []
        if n_left <= 4:
            for lbl, val in left_entries:
                grouped_rows.append(_make_kv_spans(lbl, val))
        else:
            for i in range(0, n_left, 2):
                row_spans = _make_kv_spans(*left_entries[i])
                if i + 1 < n_left:
                    row_spans.append(InlineSpan(text="  ·  "))
                    row_spans.extend(_make_kv_spans(*left_entries[i + 1]))
                grouped_rows.append(row_spans)

        row_count = len(grouped_rows)
        if row_count <= 2:
            l_xh = meta_xh
            left_ys = [y_upper, y_lower][:row_count]
        elif row_count == 3:
            l_xh = max(16.0, min(20.0, meta_xh * 0.86))
            y_start = float(zone_top + 38)
            y_end = float(zone_bottom - 14)
            step = (y_end - y_start) / 2.0
            left_ys = [y_start + i * step for i in range(3)]
        else:
            l_xh = max(14.5, min(17.5, meta_xh * 0.76))
            y_start = float(zone_top + 32)
            y_end = float(zone_bottom - 14)
            step = (y_end - y_start) / float(row_count - 1)
            left_ys = [y_start + i * step for i in range(row_count)]

        for idx, row_spans in enumerate(grouped_rows):
            rl = _render_spans_line(
                row_spans,
                engine,
                prepared,
                settings,
                planner,
                l_xh,
                left_max_w,
                seed_base + 111 + idx * 23,
            )
            left_rls.append(rl)
            items.append(
                HeaderLayerItem(
                    alpha=rl.alpha,
                    pooling=rl.pooling_mask,
                    x=x_left,
                    y=max(zone_top - 6, int(round(left_ys[idx] - rl.baseline_y))),
                )
            )

    left_end_x = x_left + max((rl.width_px for rl in left_rls), default=0)

    # 3. Top-Center: Course Name (up) and Assignment Title (down + optional underline)
    course_txt = fields.subject.strip()
    title_txt = fields.title.strip()
    has_left = bool(left_rls)
    has_right = bool(right_rls or right_pn_item is not None)

    c_left_bound = (left_end_x + 40) if has_left else x_left
    c_right_bound = (right_bound_x - 40) if has_right else x_right
    avail_center_w = max(220, int(c_right_bound - c_left_bound))

    x_mid = (x_left + x_right) * 0.5
    sym_half = min(
        (x_mid - c_left_bound) if has_left else (x_mid - x_left),
        (c_right_bound - x_mid) if has_right else (x_right - x_mid),
    )
    sym_max_w = max(220, int(sym_half * 2.0))

    def _center_x_for_line(line_w: int) -> int:
        if line_w <= sym_max_w:
            return int(round(x_mid - line_w * 0.5))
        return int(c_left_bound + max(0, (avail_center_w - line_w) // 2))

    if course_txt:
        c_rl = _render_spans_line(
            [InlineSpan(text=course_txt, bold=True)],
            engine,
            prepared,
            settings,
            planner,
            course_xh,
            float(avail_center_w),
            seed_base + 211,
        )
        c_x = _center_x_for_line(c_rl.width_px)
        c_y = y_upper if title_txt else float(zone_top + zone_h * 0.56)
        items.append(
            HeaderLayerItem(
                alpha=c_rl.alpha,
                pooling=c_rl.pooling_mask,
                x=c_x,
                y=max(zone_top - 6, int(round(c_y - c_rl.baseline_y))),
            )
        )
        if header_cfg.underline_title and not title_txt and c_rl.width_px > 20:
            u_y = min(zone_bottom - 4, int(round(c_y + course_xh * 0.24)))
            u_item = _make_stroke_item(
                c_x,
                min(c_right_bound, c_x + c_rl.width_px + 6),
                u_y,
                thickness=max(1.8, course_xh * 0.068),
                opacity=0.80,
                seed=seed_base + 241,
                wobble=1.1,
            )
            if u_item is not None:
                items.append(u_item)

    if title_txt:
        t_rl = _render_spans_line(
            [InlineSpan(text=title_txt, bold=True)],
            engine,
            prepared,
            settings,
            planner,
            title_xh,
            float(avail_center_w),
            seed_base + 311,
        )
        t_x = _center_x_for_line(t_rl.width_px)
        t_y = (y_lower - 2.0) if course_txt else float(zone_top + zone_h * 0.56)
        items.append(
            HeaderLayerItem(
                alpha=t_rl.alpha,
                pooling=t_rl.pooling_mask,
                x=t_x,
                y=max(zone_top - 6, int(round(t_y - t_rl.baseline_y))),
            )
        )
        if header_cfg.underline_title and t_rl.width_px > 20:
            u_y = min(zone_bottom - 4, int(round(t_y + title_xh * 0.24)))
            u_item = _make_stroke_item(
                t_x,
                min(c_right_bound, t_x + t_rl.width_px + 6),
                u_y,
                thickness=max(1.8, title_xh * 0.068),
                opacity=0.82,
                seed=seed_base + 341,
                wobble=1.1,
            )
            if u_item is not None:
                items.append(u_item)

    return HeaderRenderPlan(
        items=items,
        bottom_ink_y=_compute_bottom_y(items),
        pn_rendered_in_header=(header_cfg.page_number_style == "top_right"),
    )


def _render_running_minimal_header(
    header_cfg: HeaderConfig,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_l: int,
    margin_r: int,
    base_xh: float,
    page_num: int,
    total_pages: int,
) -> HeaderRenderPlan:
    """Render compact Title + Page No. running header on Page 2+ for 'running_minimal' scope."""
    fields = header_cfg.fields
    items: list[HeaderLayerItem] = []
    zone_top, zone_bottom, zone_x_left, _ = _template_top_zone(template, margin_l)
    x_left = zone_x_left
    x_right = A4_W - margin_r
    usable_w = max(420, x_right - x_left)
    seed_base = settings.seed * 1009 + page_num * 541

    min_xh = max(19.0, min(28.0, base_xh * 0.68))
    bar_base_y = float(zone_bottom - 16)

    pn_item: Optional[HeaderLayerItem] = None
    pn_left_edge = x_right
    if header_cfg.page_number_style != "none":
        pn_txt = format_page_number_text(page_num, total_pages, header_cfg.page_number_format)
        pn_rl = _render_spans_line(
            [InlineSpan(text=pn_txt)],
            engine,
            prepared,
            settings,
            planner,
            min_xh * 0.92,
            340.0,
            seed_base + 77,
        )
        pn_x = max(x_left + 120, x_right - pn_rl.width_px)
        pn_item = HeaderLayerItem(
            alpha=pn_rl.alpha,
            pooling=pn_rl.pooling_mask,
            x=int(pn_x),
            y=int(round(bar_base_y - pn_rl.baseline_y)),
            opacity=0.82,
        )
        items.append(pn_item)
        pn_left_edge = pn_x - 36

    running_title = fields.title.strip() or fields.subject.strip() or fields.student_name.strip()
    if running_title:
        title_avail = max(220.0, float(pn_left_edge - x_left))
        t_rl = _render_spans_line(
            [InlineSpan(text=running_title, bold=True)],
            engine,
            prepared,
            settings,
            planner,
            min_xh,
            title_avail,
            seed_base + 13,
        )
        t_x = max(x_left, x_right - t_rl.width_px) if (settings.hebrew_rtl_auto and contains_hebrew(running_title) and pn_item is None) else x_left
        items.append(
            HeaderLayerItem(
                alpha=t_rl.alpha,
                pooling=t_rl.pooling_mask,
                x=int(t_x),
                y=int(round(bar_base_y - t_rl.baseline_y)),
                opacity=0.88,
            )
        )

    if not template.ruled and items:
        sep_item = _make_stroke_item(
            x_left,
            x_right,
            int(round(zone_bottom - 3)),
            thickness=1.8,
            opacity=0.45,
            seed=seed_base + 99,
            wobble=0.9,
        )
        if sep_item is not None:
            items.append(sep_item)

    return HeaderRenderPlan(
        items=items,
        bottom_ink_y=_compute_bottom_y(items),
        pn_rendered_in_header=(header_cfg.page_number_style != "none"),
    )


def render_page_header(
    header_cfg: Optional[HeaderConfig],
    page_num: int,
    total_pages: int,
    template: PaperTemplate,
    engine: HandwritingEngine,
    prepared: PreparedStyle,
    settings: HumanizeSettings,
    planner: LineDynamicsPlanner,
    margin_l: int,
    margin_r: int,
    margin_t: int,
    first_baseline_y: float,
    base_xh: float,
    base_slant: float,
    force_page_override: bool = False,
) -> HeaderRenderPlan:
    """Plan and render the appropriate handwritten header for page_num (1-based)."""
    if header_cfg is None or not header_cfg.enabled:
        return HeaderRenderPlan()

    is_minimal = page_num > 1 and header_cfg.scope == "running_minimal"
    is_full = page_num == 1 or header_cfg.scope == "all_pages" or (force_page_override and not is_minimal)

    if is_minimal:
        return _render_running_minimal_header(
            header_cfg,
            template,
            engine,
            prepared,
            settings,
            planner,
            margin_l,
            margin_r,
            base_xh,
            page_num,
            total_pages,
        )

    if not is_full:
        return HeaderRenderPlan()

    if header_cfg.layout == "academic_top_margin":
        return _render_academic_top_margin(
            header_cfg,
            template,
            engine,
            prepared,
            settings,
            planner,
            margin_l,
            margin_r,
            base_xh,
            page_num,
            total_pages,
        )

    if header_cfg.layout == "top_right_block":
        return _render_top_right_block(
            header_cfg,
            template,
            engine,
            prepared,
            settings,
            planner,
            margin_l,
            margin_r,
            margin_t,
            first_baseline_y,
            base_xh,
            base_slant,
            page_num,
            total_pages,
        )

    if header_cfg.layout == "ruled_margin_header":
        return _render_ruled_margin_header(
            header_cfg,
            template,
            engine,
            prepared,
            settings,
            planner,
            margin_l,
            margin_r,
            margin_t,
            first_baseline_y,
            base_xh,
            base_slant,
            page_num,
            total_pages,
        )

    return _render_classic_assignment(
        header_cfg,
        template,
        engine,
        prepared,
        settings,
        planner,
        margin_l,
        margin_r,
        margin_t,
        first_baseline_y,
        base_xh,
        base_slant,
        page_num,
        total_pages,
    )


def compute_body_start_y(
    header_bottom_ink_y: Optional[float],
    first_body_xh: float,
    default_first_baseline_y: float,
    line_pitch: float,
    template: PaperTemplate,
) -> float:
    """Compute non-overlapping first body baseline Y, snapped cleanly onto ruled/grid lines."""
    if header_bottom_ink_y is None:
        return float(default_first_baseline_y)

    # Reserve generous ascender height + organic line-drift clearance above the first body baseline
    body_ascender = first_body_xh * 1.65
    gap = max(26.0, line_pitch * 0.28)
    min_needed = header_bottom_ink_y + body_ascender + gap

    if template.ruled:
        step = float(template.grid_pitch_px) if template.grid_pitch_px else float(template.line_height_px)
        return _snap_to_rule(template, min_needed, default_first_baseline_y, step)
    return max(float(default_first_baseline_y), min_needed)
