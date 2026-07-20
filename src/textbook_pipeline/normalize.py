from __future__ import annotations

import re
import unicodedata
from uuid import NAMESPACE_URL, uuid5

from textbook_pipeline.domain import (
    CanonicalEdge,
    CanonicalElement,
    CanonicalPage,
    DocumentBundle,
    EdgeType,
    ElementType,
    RawDocument,
    RunStatus,
    SourceProvenance,
)

TYPE_MAP = {
    "sectionheader": ElementType.HEADING,
    "text": ElementType.PARAGRAPH,
    "textinlinemath": ElementType.INLINE_MATH,
    "listitem": ElementType.LIST_ITEM,
    "equation": ElementType.EQUATION,
    "table": ElementType.TABLE,
    "figure": ElementType.FIGURE,
    "picture": ElementType.IMAGE,
    "caption": ElementType.CAPTION,
    "code": ElementType.CODE,
    "footnote": ElementType.FOOTNOTE,
    "pageheader": ElementType.PAGE_HEADER,
    "pagefooter": ElementType.PAGE_FOOTER,
}


def _stable_id(*parts: object) -> str:
    return str(uuid5(NAMESPACE_URL, "|".join(str(part) for part in parts)))


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip()


def normalize_document(
    *,
    raw: RawDocument,
    document_version_id: str,
    run_id: str,
    source_sha256: str,
    source_uri: str,
) -> DocumentBundle:
    pages: list[CanonicalPage] = []
    elements: list[CanonicalElement] = []
    edges: list[CanonicalEdge] = []
    previous_element_id: str | None = None
    current_heading_id: str | None = None
    section_path: list[str] = []
    reading_order = 0
    for raw_page in sorted(raw.pages, key=lambda page: page.index):
        page_id = _stable_id(document_version_id, "page", raw_page.index)
        page = CanonicalPage(
            id=page_id,
            index=raw_page.index,
            width=raw_page.width,
            height=raw_page.height,
            kind=raw_page.kind,
        )
        for block in raw_page.blocks:
            element_type = TYPE_MAP.get(block.block_type.lower(), ElementType.UNKNOWN)
            normalized = normalize_text(block.text)
            element_id = _stable_id(
                document_version_id,
                raw_page.index,
                block.block_type,
                block.id,
                normalized,
            )
            if element_type == ElementType.HEADING and normalized:
                section_path = [normalized]
                current_heading_id = element_id
            parent_id = current_heading_id if current_heading_id != element_id else None
            element = CanonicalElement(
                id=element_id,
                document_version_id=document_version_id,
                page_id=page_id,
                page_index=raw_page.index,
                element_type=element_type,
                parent_id=parent_id,
                reading_order=reading_order,
                section_path=list(section_path),
                text_raw=block.text,
                text_normalized=normalized,
                latex=block.latex,
                bbox_norm=block.bbox.normalized(raw_page.width, raw_page.height)
                if block.bbox
                else None,
                confidence=block.confidence,
                source=SourceProvenance(
                    engine=raw.engine,
                    engine_version=raw.engine_version,
                    raw_block_id=block.id,
                    run_id=run_id,
                ),
                properties={"source_block_type": block.block_type, **block.properties},
            )
            elements.append(element)
            page.element_ids.append(element_id)
            if previous_element_id:
                edges.append(
                    CanonicalEdge(
                        id=_stable_id(
                            document_version_id,
                            EdgeType.NEXT,
                            previous_element_id,
                            element_id,
                        ),
                        edge_type=EdgeType.NEXT,
                        source_id=previous_element_id,
                        target_id=element_id,
                    )
                )
            if parent_id:
                edges.append(
                    CanonicalEdge(
                        id=_stable_id(
                            document_version_id,
                            EdgeType.CONTAINS,
                            parent_id,
                            element_id,
                        ),
                        edge_type=EdgeType.CONTAINS,
                        source_id=parent_id,
                        target_id=element_id,
                    )
                )
            previous_element_id = element_id
            reading_order += 1
        pages.append(page)
    return DocumentBundle(
        document_version_id=document_version_id,
        run_id=run_id,
        source_sha256=source_sha256,
        source_uri=source_uri,
        pages=pages,
        elements=elements,
        edges=edges,
        status=RunStatus.RECONCILING,
        metadata={
            "engine": raw.engine,
            "engine_version": raw.engine_version,
            "raw_metadata": raw.metadata,
        },
    )
