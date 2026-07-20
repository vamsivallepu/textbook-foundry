from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class RunStatus(StrEnum):
    RECEIVED = "received"
    VALIDATED = "validated"
    PREFLIGHTED = "preflighted"
    EXTRACTING = "extracting"
    RECONCILING = "reconciling"
    QUALITY_CHECK = "quality_check"
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class PageKind(StrEnum):
    DIGITAL = "digital"
    SCANNED = "scanned"
    MIXED = "mixed"
    GARBLED = "garbled"
    UNKNOWN = "unknown"


class ElementType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    EQUATION = "equation"
    INLINE_MATH = "inline_math"
    TABLE = "table"
    FIGURE = "figure"
    IMAGE = "image"
    CAPTION = "caption"
    CODE = "code"
    FOOTNOTE = "footnote"
    PAGE_HEADER = "page_header"
    PAGE_FOOTER = "page_footer"
    PAGE_NUMBER = "page_number"
    UNKNOWN = "unknown"


class EdgeType(StrEnum):
    NEXT = "next"
    CONTAINS = "contains"
    CAPTION_OF = "caption_of"
    FOOTNOTE_OF = "footnote_of"
    CONTINUES = "continues"
    REFERS_TO = "refers_to"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class BoundingBox(BaseModel):
    model_config = ConfigDict(frozen=True)

    left: float
    top: float
    right: float
    bottom: float

    @model_validator(mode="after")
    def validate_order(self) -> BoundingBox:
        if self.right < self.left or self.bottom < self.top:
            raise ValueError("bounding box coordinates are reversed")
        return self

    def normalized(self, width: float, height: float) -> BoundingBox:
        if width <= 0 or height <= 0:
            raise ValueError("page dimensions must be positive")
        return BoundingBox(
            left=max(0.0, min(1.0, self.left / width)),
            top=max(0.0, min(1.0, self.top / height)),
            right=max(0.0, min(1.0, self.right / width)),
            bottom=max(0.0, min(1.0, self.bottom / height)),
        )


class RawBlock(BaseModel):
    id: str
    block_type: str
    text: str = ""
    bbox: BoundingBox | None = None
    html: str | None = None
    latex: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    properties: dict[str, Any] = Field(default_factory=dict)


class RawPage(BaseModel):
    index: int
    width: float
    height: float
    kind: PageKind = PageKind.UNKNOWN
    blocks: list[RawBlock] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)


class RawDocument(BaseModel):
    engine: str
    engine_version: str
    pages: list[RawPage]
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PreflightPage(BaseModel):
    index: int
    width: float
    height: float
    kind: PageKind
    native_character_count: int
    image_count: int
    rotation: int


class PreflightReport(BaseModel):
    page_count: int
    pages: list[PreflightPage]
    pdf_metadata: dict[str, Any] = Field(default_factory=dict)


class CanonicalPage(BaseModel):
    id: str
    index: int
    width: float
    height: float
    kind: PageKind
    element_ids: list[str] = Field(default_factory=list)


class SourceProvenance(BaseModel):
    engine: str
    engine_version: str
    raw_block_id: str
    run_id: str


class CanonicalElement(BaseModel):
    id: str
    document_version_id: str
    page_id: str
    page_index: int
    element_type: ElementType
    parent_id: str | None = None
    reading_order: int
    section_path: list[str] = Field(default_factory=list)
    text_raw: str = ""
    text_normalized: str = ""
    latex: str | None = None
    bbox_norm: BoundingBox | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    asset_ids: list[str] = Field(default_factory=list)
    source: SourceProvenance
    properties: dict[str, Any] = Field(default_factory=dict)


class CanonicalEdge(BaseModel):
    id: str
    edge_type: EdgeType
    source_id: str
    target_id: str
    properties: dict[str, Any] = Field(default_factory=dict)


class QualityIssue(BaseModel):
    id: str
    severity: Severity
    rule: str
    message: str
    page_index: int | None = None
    element_id: str | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)


class DocumentBundle(BaseModel):
    schema_version: str = "1.0.0"
    document_version_id: str
    run_id: str
    source_sha256: str
    source_uri: str
    created_at: datetime = Field(default_factory=utc_now)
    pages: list[CanonicalPage]
    elements: list[CanonicalElement]
    edges: list[CanonicalEdge]
    quality_issues: list[QualityIssue] = Field(default_factory=list)
    status: RunStatus
    metadata: dict[str, Any] = Field(default_factory=dict)
