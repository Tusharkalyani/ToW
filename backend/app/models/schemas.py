"""Pydantic models for input parsing, style extraction, synthesis, and A4 composition."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.scan_filters import FilterPreset

NonNegativePageIndex = Annotated[int, Field(ge=0, le=499)]


BlockType = Literal[
    "heading",
    "paragraph",
    "bullet_item",
    "numbered_item",
    "quote",
    "code",
    "divider",
    "blank",
    "table",
    "equation_inline",
    "equation_block",
]

TableAlignment = Literal["left", "center", "right"]


class DocumentBlock(BaseModel):
    """Structured document unit produced from plain text, PDF, or OCR."""

    type: BlockType
    text: str = ""
    level: int = Field(default=1, ge=0, le=6)
    marker: str = ""
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    alignments: list[TableAlignment] = Field(default_factory=list)
    latex: str = ""
    spans: list[dict[str, Any]] = Field(default_factory=list)


class MathPreviewRequest(BaseModel):
    """Lightweight request for live handwritten equation preview in the writing editor."""

    latex: str = Field(..., min_length=1, max_length=2000)
    display_mode: bool = True
    style_id: Optional[str] = None
    preset_style: Literal["neat_print", "natural_cursive", "student_ballpoint", "architect_caps"] = "natural_cursive"
    ink_mode: Literal[
        "sampled",
        "ballpoint_blue",
        "gel_black",
        "fountain_indigo",
        "pencil_graphite",
        "custom",
    ] = "ballpoint_blue"
    ink_color: str = "#1a3a8a"
    font_size: float = Field(default=54.0, ge=28.0, le=96.0)
    stroke_thickness: float = Field(default=1.0, ge=0.55, le=1.8)
    slant_override: Optional[float] = Field(default=None, ge=-25.0, le=25.0)
    seed: int = Field(default=42, ge=0, le=999999)


class MathPreviewResponse(BaseModel):
    """Live handwritten equation preview returned by POST /api/math/preview."""

    image_b64: str
    width_px: int
    height_px: int
    render_time_ms: float
    fallback_used: bool = False


class ParseResponse(BaseModel):
    """Structured output returned by /api/parse."""

    markdown: str
    blocks: list[DocumentBlock]
    source_type: Literal["text", "pdf", "image"]
    ocr_engine_used: str
    page_count: int = 1
    warnings: list[str] = Field(default_factory=list)


class GlyphStats(BaseModel):
    """Metadata describing an extracted or calibrated character glyph."""

    char: str
    variants: int = 1
    aspect_ratio: float = 0.65
    baseline_offset_ratio: float = 0.0
    source: Literal["calibration", "freeform_aligned", "synthesized"] = "calibration"


class HandwritingStyleProfile(BaseModel):
    """Computer-vision extracted handwriting metrics and style fingerprint."""

    style_id: str
    name: str = "Uploaded Handwriting Sample"
    mode_detected: Literal["calibration", "freeform", "preset"] = "freeform"

    # Ink color & pressure characteristics
    ink_rgb: tuple[int, int, int] = (24, 52, 128)
    ink_hex: str = "#183480"
    ink_bleed_rgb: tuple[int, int, int] = (92, 114, 174)
    ink_bleed_hex: str = "#5c72ae"
    ink_saturation: float = 0.68
    pressure_contrast: float = 0.28

    # Geometric stroke characteristics
    stroke_width_px: float = 3.6
    stroke_width_ratio: float = 0.11  # relative to x_height
    slant_angle_deg: float = 4.5      # positive = rightward forward tilt (deg)
    x_height_px: float = 42.0
    line_height_px: float = 96.0
    ascender_ratio: float = 1.42
    descender_ratio: float = 0.36
    letter_aspect_ratio: float = 0.72
    char_spacing_ratio: float = 0.16
    word_spacing_ratio: float = 0.62
    baseline_waviness: float = 0.35
    cursive_index: float = 0.30       # 0=print, 1=connected cursive
    script_hint: Literal["latin", "hebrew", "multilingual"] = "latin"

    # Glyph inventory coverage
    extracted_glyph_count: int = 0
    total_target_glyphs: int = 94
    extracted_chars: list[str] = Field(default_factory=list)
    calibration_pages: list[int] = Field(default_factory=list)
    natural_strip_measured: bool = False
    preview_strip_b64: str = ""
    warnings: list[str] = Field(default_factory=list)


class DeskPhotoSettings(BaseModel):
    """Parameters configuring the 7-stage physical smartphone Desk Photo renderer."""

    surface: Literal[
        "study_desk_wood",
        "bedsheet_fabric",
        "hostel_table_matte",
        "dark_desk_mat",
    ] = "study_desk_wood"
    posture: Literal[
        "natural_wave",
        "bed_soft",
        "curled_edges",
        "notebook_curve",
        "folded_sheet",
    ] = "natural_wave"
    lighting: Literal[
        "study_lamp",
        "overhead_tube",
        "window_daylight",
        "dim_room",
    ] = "study_lamp"
    waviness: float = Field(default=0.55, ge=0.0, le=1.0)
    camera_angle: float = Field(default=0.45, ge=0.0, le=1.0)
    shadow_strength: float = Field(default=0.65, ge=0.0, le=1.0)
    phone_shadow: bool = False
    camera_realism: float = Field(default=0.60, ge=0.0, le=1.0)
    backside_ghosting: float = Field(default=0.35, ge=0.0, le=1.0)
    seed: int = Field(default=42, ge=0, le=999999)
    apply_to_all_pages: bool = True
    unique_shot_per_page: bool = True
    ambient_details: Literal["none", "subtle", "natural"] = "none"


PaperTemplateId = Literal[
    "plain_a4",
    "assignment_ruled",
    "assignment_bordered",
    "three_hole_ruled",
    "spiral_notebook",
    "lab_record_grid",
    "dotted_journal",
    "exam_ivory",
    # Legacy aliases preserved for backwards compatibility
    "ruled",
    "plain",
    "grid",
    "dotgrid",
    "vintage",
]


class PaperTemplateMargins(BaseModel):
    """Template default or safe minimum margins in millimeters."""

    top: float
    right: float
    bottom: float
    left: float


class PaperTemplatePreviewSpec(BaseModel):
    """Lightweight visual descriptor for rendering mini-preview cards."""

    paper_hex: str
    line_hex: Optional[str] = None
    margin_hex: Optional[str] = None
    border_hex: Optional[str] = None
    double_margin: bool = False
    header_zone: bool = False
    border: bool = False
    holes: Literal["none", "three_hole", "spiral"] = "none"
    pattern: Literal["plain", "ruled", "grid", "dots"] = "plain"


class PaperTemplateInfo(BaseModel):
    """Metadata describing a selectable A4 paper template."""

    id: str
    name: str
    category: str
    description: str
    margins: PaperTemplateMargins
    min_margins_mm: PaperTemplateMargins
    line_height_px: int
    first_line_y_px: int
    ruled: bool
    has_markings: bool
    preview_spec: PaperTemplatePreviewSpec


class PaperTemplatesResponse(BaseModel):
    """Response returned by GET /api/paper-templates."""

    default_template: str = "three_hole_ruled"
    templates: list[PaperTemplateInfo]


class HumanizeSettings(BaseModel):
    """Tunable parameters for rendering, humanization, and A4 pagination."""

    paper_type: PaperTemplateId = "three_hole_ruled"
    line_opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    show_paper_lines: bool = True
    ink_mode: Literal["sampled", "ballpoint_blue", "gel_black", "fountain_indigo", "pencil_graphite", "custom"] = "sampled"
    ink_color: str = "#1a3a8a"

    font_size: float = Field(default=54.0, ge=28.0, le=96.0)        # px at 300 DPI (~x-height * 1.45)
    line_spacing: float = Field(default=1.0, ge=0.75, le=1.8)       # multiplier on ruled/default line pitch
    slant_override: Optional[float] = Field(default=None, ge=-25.0, le=25.0)
    stroke_thickness: float = Field(default=1.0, ge=0.55, le=1.8)

    baseline_jitter: float = Field(default=0.45, ge=0.0, le=1.0)
    line_drift: float = Field(default=0.38, ge=0.0, le=1.0)
    kerning_jitter: float = Field(default=0.40, ge=0.0, le=1.0)
    pressure_variance: float = Field(default=0.45, ge=0.0, le=1.0)
    cursive_connect: float = Field(default=0.25, ge=0.0, le=1.0)
    margin_realism: float = Field(default=0.50, ge=0.0, le=1.0)

    margin_left_mm: float = Field(default=26.0, ge=10.0, le=45.0)
    margin_right_mm: float = Field(default=16.0, ge=8.0, le=40.0)
    margin_top_mm: float = Field(default=24.0, ge=10.0, le=45.0)
    margin_bottom_mm: float = Field(default=18.0, ge=10.0, le=40.0)

    realism_mode: Literal["clean", "scanned", "desk_photo"] = "scanned"
    desk_photo: DeskPhotoSettings = Field(default_factory=DeskPhotoSettings)
    show_page_numbers: bool = True
    seed: int = Field(default=42, ge=0, le=999999)
    engine: Literal["hybrid", "fewshot_torch", "external_api"] = "hybrid"
    use_dataset_variants: bool = True
    hebrew_rtl_auto: bool = True


class ScanFilterRequest(BaseModel):
    """Non-destructive photo scanner post-processing filter parameters."""

    preset: FilterPreset = "original"
    intensity: float = Field(default=1.0, ge=0.0, le=1.0)
    contrast: float = Field(default=0.0, ge=-0.5, le=0.5)
    brightness: float = Field(default=0.0, ge=-0.5, le=0.5)
    sharpness: float = Field(default=0.0, ge=0.0, le=1.0)
    shadow_cleanup: float = Field(default=0.0, ge=0.0, le=1.0)


class FilterPreviewRequest(BaseModel):
    """Fast non-destructive preview & batch thumbnail request for /api/filter/preview."""

    job_id: Optional[str] = None
    page_number: int = Field(default=1, ge=1, le=500)
    page_index: Optional[int] = Field(default=None, ge=0, le=499)
    image_b64: Optional[str] = None
    preset: FilterPreset = "original"
    presets: Optional[list[FilterPreset]] = Field(default=None, max_length=20)
    intensity: float = Field(default=1.0, ge=0.0, le=1.0)
    contrast: float = Field(default=0.0, ge=-0.5, le=0.5)
    brightness: float = Field(default=0.0, ge=-0.5, le=0.5)
    sharpness: float = Field(default=0.0, ge=0.0, le=1.0)
    shadow_cleanup: float = Field(default=0.0, ge=0.0, le=1.0)
    max_edge: int = Field(default=1240, ge=96, le=2400)
    realism_mode: Optional[Literal["clean", "scanned", "desk_photo"]] = None
    global_filter: Optional[ScanFilterRequest] = None
    page_overrides: Optional[dict[NonNegativePageIndex, "PageConfig"]] = None


class DeskPhotoRenderRequest(BaseModel):
    """Request body for non-destructive /api/desk-photo/render preview or high-res shot."""

    job_id: Optional[str] = None
    page_number: int = Field(default=1, ge=1, le=500)
    page_index: Optional[int] = Field(default=None, ge=0, le=499)
    image_b64: Optional[str] = None

    surface: Literal[
        "study_desk_wood",
        "bedsheet_fabric",
        "hostel_table_matte",
        "dark_desk_mat",
    ] = "study_desk_wood"
    posture: Literal[
        "natural_wave",
        "bed_soft",
        "curled_edges",
        "notebook_curve",
        "folded_sheet",
    ] = "natural_wave"
    lighting: Literal[
        "study_lamp",
        "overhead_tube",
        "window_daylight",
        "dim_room",
    ] = "study_lamp"
    waviness: float = Field(default=0.55, ge=0.0, le=1.0)
    camera_angle: float = Field(default=0.45, ge=0.0, le=1.0)
    shadow_strength: float = Field(default=0.65, ge=0.0, le=1.0)
    phone_shadow: bool = False
    camera_realism: float = Field(default=0.60, ge=0.0, le=1.0)
    backside_ghosting: float = Field(default=0.35, ge=0.0, le=1.0)
    seed: int = Field(default=42, ge=0, le=999999)
    apply_to_all_pages: bool = True
    unique_shot_per_page: bool = True
    ambient_details: Literal["none", "subtle", "natural"] = "none"
    preview: bool = True
    filter: Optional[ScanFilterRequest] = None
    page_overrides: Optional[dict[NonNegativePageIndex, "PageConfig"]] = None


class ExportJobRequest(BaseModel):
    """Unified export request integrating realism/Desk Photo and scan filters."""

    job_id: str
    format: Literal["pdf", "zip", "png"] = "pdf"
    page_number: int = Field(default=1, ge=1, le=500)
    page_index: Optional[int] = Field(default=None, ge=0, le=499)
    realism_mode: Optional[Literal["clean", "scanned", "desk_photo"]] = None
    desk_photo: Optional[DeskPhotoSettings] = None
    filter: Optional[ScanFilterRequest] = None
    settings: Optional[HumanizeSettings] = None
    header_config: Optional["HeaderConfig"] = None
    page_overrides: Optional[dict[NonNegativePageIndex, "PageConfig"]] = None


class HeaderCustomField(BaseModel):
    """Optional extra label/value pair rendered inside the handwritten assignment header."""

    label: str = Field(default="", max_length=60)
    value: str = Field(default="", max_length=160)

    @field_validator("label", "value", mode="before")
    @classmethod
    def _coerce_none_str(cls, val: Any) -> str:
        return "" if val is None else str(val)


class HeaderFields(BaseModel):
    """Metadata fields for the customizable handwritten assignment header."""

    title: str = Field(default="", max_length=200)
    student_name: str = Field(default="", max_length=120)
    registration_no: str = Field(default="", max_length=80)
    subject: str = Field(default="", max_length=140)
    date: str = Field(default="", max_length=60)
    custom_fields: list[HeaderCustomField] = Field(default_factory=list, max_length=12)

    @field_validator("title", "student_name", "registration_no", "subject", "date", mode="before")
    @classmethod
    def _coerce_none_str(cls, val: Any) -> str:
        return "" if val is None else str(val)

    @field_validator("custom_fields", mode="before")
    @classmethod
    def _coerce_none_list(cls, val: Any) -> Any:
        return [] if val is None else val


HeaderScope = Literal["first_page_only", "all_pages", "running_minimal"]
HeaderLayout = Literal[
    "academic_top_margin",
    "classic_assignment",
    "top_right_block",
    "ruled_margin_header",
]
PageNumberStyle = Literal["none", "bottom_right", "top_right"]
PageNumberFormat = Literal["page_n", "fraction", "dash"]


class HeaderConfig(BaseModel):
    """Configuration for the optional handwritten assignment header."""

    enabled: bool = False
    scope: HeaderScope = "first_page_only"
    layout: HeaderLayout = "academic_top_margin"
    fields: HeaderFields = Field(default_factory=HeaderFields)
    underline_title: bool = True
    page_number_style: PageNumberStyle = "bottom_right"
    page_number_format: PageNumberFormat = "page_n"

    @field_validator("fields", mode="before")
    @classmethod
    def _coerce_none_fields(cls, val: Any) -> Any:
        return {} if val is None else val


class DeskPhotoOverride(BaseModel):
    """Partial per-page override for 3D Desk Photo parameters."""

    surface: Optional[
        Literal[
            "study_desk_wood",
            "bedsheet_fabric",
            "hostel_table_matte",
            "dark_desk_mat",
        ]
    ] = None
    posture: Optional[
        Literal[
            "natural_wave",
            "bed_soft",
            "curled_edges",
            "notebook_curve",
            "folded_sheet",
        ]
    ] = None
    lighting: Optional[
        Literal[
            "study_lamp",
            "overhead_tube",
            "window_daylight",
            "dim_room",
        ]
    ] = None
    waviness: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    camera_angle: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    shadow_strength: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    phone_shadow: Optional[bool] = None
    camera_realism: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    backside_ghosting: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    seed: Optional[int] = Field(default=None, ge=0, le=999999)
    apply_to_all_pages: Optional[bool] = None
    unique_shot_per_page: Optional[bool] = None
    ambient_details: Optional[Literal["none", "subtle", "natural"]] = None


class ScanFilterOverride(BaseModel):
    """Partial per-page override for non-destructive photo scanner filters."""

    preset: Optional[FilterPreset] = None
    intensity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    contrast: Optional[float] = Field(default=None, ge=-0.5, le=0.5)
    brightness: Optional[float] = Field(default=None, ge=-0.5, le=0.5)
    sharpness: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    shadow_cleanup: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class HeaderFieldsOverride(BaseModel):
    """Partial per-page override for assignment header metadata fields."""

    title: Optional[str] = Field(default=None, max_length=200)
    student_name: Optional[str] = Field(default=None, max_length=120)
    registration_no: Optional[str] = Field(default=None, max_length=80)
    subject: Optional[str] = Field(default=None, max_length=140)
    date: Optional[str] = Field(default=None, max_length=60)
    custom_fields: Optional[list[HeaderCustomField]] = Field(default=None, max_length=12)


class HeaderConfigOverride(BaseModel):
    """Partial per-page override for assignment header layout and fields."""

    enabled: Optional[bool] = None
    scope: Optional[HeaderScope] = None
    layout: Optional[HeaderLayout] = None
    fields: Optional[HeaderFieldsOverride] = None
    underline_title: Optional[bool] = None
    page_number_style: Optional[PageNumberStyle] = None
    page_number_format: Optional[PageNumberFormat] = None


class PageConfig(BaseModel):
    """Selective per-page overrides merged atop global Paper, Header, Style, Filter, and Desk Photo defaults."""

    # Paper, margins, realism & pagination overrides
    paper_type: Optional[PaperTemplateId] = None
    line_opacity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    show_paper_lines: Optional[bool] = None
    line_spacing: Optional[float] = Field(default=None, ge=0.75, le=1.8)
    margin_left_mm: Optional[float] = Field(default=None, ge=10.0, le=45.0)
    margin_right_mm: Optional[float] = Field(default=None, ge=8.0, le=40.0)
    margin_top_mm: Optional[float] = Field(default=None, ge=10.0, le=45.0)
    margin_bottom_mm: Optional[float] = Field(default=None, ge=10.0, le=40.0)
    realism_mode: Optional[Literal["clean", "scanned", "desk_photo"]] = None
    show_page_numbers: Optional[bool] = None

    # Ink, typography & humanization overrides
    ink_mode: Optional[
        Literal["sampled", "ballpoint_blue", "gel_black", "fountain_indigo", "pencil_graphite", "custom"]
    ] = None
    ink_color: Optional[str] = None
    font_size: Optional[float] = Field(default=None, ge=28.0, le=96.0)
    slant_override: Optional[float] = Field(default=None, ge=-25.0, le=25.0)
    stroke_thickness: Optional[float] = Field(default=None, ge=0.55, le=1.8)
    baseline_jitter: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    line_drift: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    kerning_jitter: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    pressure_variance: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    cursive_connect: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    margin_realism: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    seed: Optional[int] = Field(default=None, ge=0, le=999999)
    engine: Optional[Literal["hybrid", "fewshot_torch", "external_api"]] = None
    use_dataset_variants: Optional[bool] = None
    hebrew_rtl_auto: Optional[bool] = None

    # Nested section overrides
    desk_photo: Optional[DeskPhotoOverride] = None
    header_config: Optional[HeaderConfigOverride] = None
    filter: Optional[ScanFilterOverride] = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_grouped_sections(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        flat = dict(data)
        for group_key in ("settings", "paper", "style"):
            sub = flat.pop(group_key, None)
            if isinstance(sub, dict):
                for k, v in sub.items():
                    flat.setdefault(k, v)
        if "header" in flat and "header_config" not in flat:
            flat["header_config"] = flat.pop("header")
        else:
            flat.pop("header", None)
        if "scan_filter" in flat and "filter" not in flat:
            flat["filter"] = flat.pop("scan_filter")
        else:
            flat.pop("scan_filter", None)
        return flat


class GenerateRequest(BaseModel):
    """JSON body for generating A4 handwritten pages from Markdown + style_id."""

    markdown: str = Field(..., min_length=1, max_length=150000)
    style_id: Optional[str] = None
    preset_style: Literal["neat_print", "natural_cursive", "student_ballpoint", "architect_caps"] = "natural_cursive"
    settings: HumanizeSettings = Field(default_factory=HumanizeSettings)
    header_config: Optional[HeaderConfig] = Field(default_factory=HeaderConfig)
    filter: Optional[ScanFilterRequest] = None
    job_id: Optional[str] = None
    page_index: Optional[int] = Field(default=None, ge=0, le=499)
    page_overrides: Optional[dict[NonNegativePageIndex, PageConfig]] = None


class PagePreviewInfo(BaseModel):
    """Metadata for a single rendered A4 page."""

    page_number: int
    width_px: int
    height_px: int
    preview_url: str
    download_png_url: str
    raw_preview_url: Optional[str] = None
    line_count: int
    has_overrides: bool = False


class GenerateResponse(BaseModel):
    """Response returned by /api/generate."""

    job_id: str
    page_count: int
    engine_used: str
    style_id: str
    script_detected: Literal["latin", "hebrew", "mixed"] = "latin"
    priors_applied: bool = True
    pages: list[PagePreviewInfo]
    pdf_download_url: str
    zip_download_url: str
    render_time_ms: float
    rendered_page_indices: list[int] = Field(default_factory=list)


FilterPreviewRequest.model_rebuild()
DeskPhotoRenderRequest.model_rebuild()
ExportJobRequest.model_rebuild()
