from __future__ import annotations

import fitz

from textbook_pipeline.domain import PageKind, PreflightPage, PreflightReport


def inspect_pdf(data: bytes) -> PreflightReport:
    document = fitz.open(stream=data, filetype="pdf")
    pages: list[PreflightPage] = []
    for index, page in enumerate(document):
        text = page.get_text("text").strip()
        image_count = len(page.get_images(full=True))
        if len(text) >= 40 and image_count:
            kind = PageKind.MIXED
        elif len(text) >= 40:
            kind = PageKind.DIGITAL
        elif image_count:
            kind = PageKind.SCANNED
        else:
            kind = PageKind.UNKNOWN
        pages.append(
            PreflightPage(
                index=index,
                width=page.rect.width,
                height=page.rect.height,
                kind=kind,
                native_character_count=len(text),
                image_count=image_count,
                rotation=page.rotation,
            )
        )
    metadata = {key: value for key, value in document.metadata.items() if value}
    document.close()
    return PreflightReport(page_count=len(pages), pages=pages, pdf_metadata=metadata)
