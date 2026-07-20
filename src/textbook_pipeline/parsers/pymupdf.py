from __future__ import annotations

from importlib.metadata import version
from statistics import median

import fitz

from textbook_pipeline.domain import BoundingBox, PreflightReport, RawBlock, RawDocument, RawPage


class PyMuPDFEngine:
    name = "pymupdf"

    def is_available(self) -> bool:
        return True

    def extract(self, data: bytes, filename: str, preflight: PreflightReport) -> RawDocument:
        del filename
        document = fitz.open(stream=data, filetype="pdf")
        pages: list[RawPage] = []
        for index, page in enumerate(document):
            payload = page.get_text("dict", sort=True)
            text_sizes = [
                span.get("size", 0)
                for block in payload.get("blocks", [])
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if span.get("text", "").strip()
            ]
            median_size = median(text_sizes) if text_sizes else 0
            blocks: list[RawBlock] = []
            for block_index, block in enumerate(payload.get("blocks", [])):
                bbox_values = block.get("bbox")
                bbox = (
                    BoundingBox(
                        left=bbox_values[0],
                        top=bbox_values[1],
                        right=bbox_values[2],
                        bottom=bbox_values[3],
                    )
                    if bbox_values
                    else None
                )
                if block.get("type") == 1:
                    blocks.append(
                        RawBlock(
                            id=f"page-{index}-image-{block_index}",
                            block_type="Picture",
                            bbox=bbox,
                            properties={
                                "width": block.get("width"),
                                "height": block.get("height"),
                                "extension": block.get("ext"),
                            },
                        )
                    )
                    continue
                spans = [
                    span
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                    if span.get("text", "").strip()
                ]
                text = " ".join(span["text"].strip() for span in spans).strip()
                if not text:
                    continue
                max_size = max((span.get("size", 0) for span in spans), default=0)
                block_type = (
                    "SectionHeader"
                    if median_size and max_size >= max(14, median_size * 1.15)
                    else "Text"
                )
                blocks.append(
                    RawBlock(
                        id=f"page-{index}-text-{block_index}",
                        block_type=block_type,
                        text=text,
                        bbox=bbox,
                        properties={"max_font_size": max_size},
                    )
                )
            preflight_page = preflight.pages[index]
            pages.append(
                RawPage(
                    index=index,
                    width=page.rect.width,
                    height=page.rect.height,
                    kind=preflight_page.kind,
                    blocks=blocks,
                    properties={"rotation": page.rotation},
                )
            )
        document.close()
        return RawDocument(
            engine=self.name,
            engine_version=version("pymupdf"),
            pages=pages,
            metadata={"page_count": len(pages)},
        )
