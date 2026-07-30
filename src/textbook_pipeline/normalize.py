from __future__ import annotations

import re
import unicodedata
from uuid import NAMESPACE_URL, uuid5

from textbook_pipeline.domain import (
    CanonicalAsset,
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
    "listgroup": ElementType.LIST,
    "textinlinemath": ElementType.INLINE_MATH,
    "listitem": ElementType.LIST_ITEM,
    "equation": ElementType.EQUATION,
    "table": ElementType.TABLE,
    "tablecell": ElementType.TABLE_CELL,
    "figure": ElementType.FIGURE,
    "figuregroup": ElementType.FIGURE_GROUP,
    "picture": ElementType.IMAGE,
    "caption": ElementType.CAPTION,
    "code": ElementType.CODE,
    "footnote": ElementType.FOOTNOTE,
    "pageheader": ElementType.PAGE_HEADER,
    "pagefooter": ElementType.PAGE_FOOTER,
}


def _stable_id(*parts: object) -> str:
    return str(uuid5(NAMESPACE_URL, "|".join(str(part) for part in parts)))


def asset_id_for(document_version_id: str, source_asset_id: str, sha256: str) -> str:
    return _stable_id(document_version_id, "asset", source_asset_id, sha256)


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip()


def _resolved_element_type(block_type: str, normalized_text: str) -> ElementType:
    element_type = TYPE_MAP.get(block_type.lower(), ElementType.UNKNOWN)
    if element_type == ElementType.CAPTION and re.match(
        r"^example\s+\d+\b",
        normalized_text,
        flags=re.IGNORECASE,
    ):
        return ElementType.EXAMPLE
    return element_type


def _is_figure_caption(text: str) -> bool:
    return bool(
        re.match(
            r"^(?:fig(?:ure)?s?\.?)\s*\d",
            text,
            flags=re.IGNORECASE,
        )
    )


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
    assets: list[CanonicalAsset] = []
    edges: list[CanonicalEdge] = []
    page_ids = {
        raw_page.index: _stable_id(document_version_id, "page", raw_page.index)
        for raw_page in raw.pages
    }
    asset_ids_by_source: dict[str, str] = {}
    for raw_asset in raw.assets:
        if not raw_asset.uri:
            raise ValueError(f"raw asset has not been externalized: {raw_asset.id}")
        raw_page = next(
            (page for page in raw.pages if page.index == raw_asset.page_index),
            None,
        )
        if raw_page is None:
            raise ValueError(f"raw asset references unknown page: {raw_asset.page_index}")
        asset_id = asset_id_for(document_version_id, raw_asset.id, raw_asset.sha256)
        asset_ids_by_source[raw_asset.id] = asset_id
        assets.append(
            CanonicalAsset(
                id=asset_id,
                document_version_id=document_version_id,
                page_id=page_ids[raw_asset.page_index],
                page_index=raw_asset.page_index,
                role=str(raw_asset.properties.get("source_block_type", "image")).lower(),
                media_type=raw_asset.media_type,
                uri=raw_asset.uri,
                sha256=raw_asset.sha256,
                byte_size=raw_asset.byte_size,
                bbox_norm=raw_asset.bbox.normalized(raw_page.width, raw_page.height)
                if raw_asset.bbox
                else None,
                source=SourceProvenance(
                    engine=raw.engine,
                    engine_version=raw.engine_version,
                    raw_block_id=raw_asset.block_id,
                    run_id=run_id,
                ),
                properties=raw_asset.properties,
            )
        )
    previous_element_id: str | None = None
    current_heading_id: str | None = None
    section_path: list[str] = []
    reading_order = 0
    for raw_page in sorted(raw.pages, key=lambda page: page.index):
        page_id = page_ids[raw_page.index]
        raw_element_ids = {
            block.id: _stable_id(
                document_version_id,
                raw_page.index,
                block.block_type,
                block.id,
                normalize_text(block.text),
            )
            for block in raw_page.blocks
        }
        page_elements: list[CanonicalElement] = []
        page = CanonicalPage(
            id=page_id,
            index=raw_page.index,
            width=raw_page.width,
            height=raw_page.height,
            kind=raw_page.kind,
        )
        for block in raw_page.blocks:
            normalized = normalize_text(block.text)
            element_type = _resolved_element_type(block.block_type, normalized)
            element_id = raw_element_ids[block.id]
            if element_type == ElementType.HEADING and normalized:
                section_path = [normalized]
                current_heading_id = element_id
            parent_id = raw_element_ids.get(block.parent_id or "")
            if parent_id is None and current_heading_id != element_id:
                parent_id = current_heading_id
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
                asset_ids=[
                    asset_ids_by_source[source_id]
                    for source_id in block.properties.get("image_keys", [])
                    if source_id in asset_ids_by_source
                ],
                source=SourceProvenance(
                    engine=raw.engine,
                    engine_version=raw.engine_version,
                    raw_block_id=block.id,
                    run_id=run_id,
                ),
                properties={"source_block_type": block.block_type, **block.properties},
            )
            elements.append(element)
            page_elements.append(element)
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
        visual_elements = [
            element
            for element in page_elements
            if element.element_type in {ElementType.FIGURE, ElementType.IMAGE}
        ]
        for caption in page_elements:
            if caption.element_type != ElementType.CAPTION or not _is_figure_caption(
                caption.text_normalized
            ):
                continue
            if visual_elements:
                target = min(
                    visual_elements,
                    key=lambda element: abs(element.reading_order - caption.reading_order),
                )
                edges.append(
                    CanonicalEdge(
                        id=_stable_id(
                            document_version_id,
                            EdgeType.CAPTION_OF,
                            caption.id,
                            target.id,
                        ),
                        edge_type=EdgeType.CAPTION_OF,
                        source_id=caption.id,
                        target_id=target.id,
                    )
                )
        pages.append(page)
    return DocumentBundle(
        document_version_id=document_version_id,
        run_id=run_id,
        source_sha256=source_sha256,
        source_uri=source_uri,
        pages=pages,
        elements=elements,
        assets=assets,
        edges=edges,
        status=RunStatus.RECONCILING,
        metadata={
            "engine": raw.engine,
            "engine_version": raw.engine_version,
            "raw_metadata": raw.metadata,
        },
    )
