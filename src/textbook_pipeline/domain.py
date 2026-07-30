from __future__ import annotations

import hashlib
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
    LIST = "list"
    LIST_ITEM = "list_item"
    EXAMPLE = "example"
    EQUATION = "equation"
    INLINE_MATH = "inline_math"
    TABLE = "table"
    TABLE_CELL = "table_cell"
    FIGURE = "figure"
    FIGURE_GROUP = "figure_group"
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
    parent_id: str | None = None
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


class RawAsset(BaseModel):
    id: str
    block_id: str
    page_index: int
    media_type: str
    sha256: str
    byte_size: int
    data: bytes | None = Field(default=None, exclude=True, repr=False)
    uri: str | None = None
    bbox: BoundingBox | None = None
    properties: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_binary_metadata(self) -> RawAsset:
        if self.data is None:
            if not self.uri:
                raise ValueError("raw asset requires data or an externalized uri")
            return self
        if self.byte_size != len(self.data):
            raise ValueError("raw asset byte_size does not match data")
        if self.sha256 != hashlib.sha256(self.data).hexdigest():
            raise ValueError("raw asset sha256 does not match data")
        return self


class RawDocument(BaseModel):
    engine: str
    engine_version: str
    pages: list[RawPage]
    assets: list[RawAsset] = Field(default_factory=list)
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


class CanonicalAsset(BaseModel):
    id: str
    document_version_id: str
    page_id: str
    page_index: int
    role: str
    media_type: str
    uri: str
    sha256: str
    byte_size: int
    bbox_norm: BoundingBox | None = None
    source: SourceProvenance
    properties: dict[str, Any] = Field(default_factory=dict)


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
    assets: list[CanonicalAsset] = Field(default_factory=list)
    edges: list[CanonicalEdge]
    quality_issues: list[QualityIssue] = Field(default_factory=list)
    status: RunStatus
    metadata: dict[str, Any] = Field(default_factory=dict)
