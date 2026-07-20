from __future__ import annotations

import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from textbook_pipeline.domain import (
    BoundingBox,
    PreflightReport,
    RawBlock,
    RawDocument,
    RawPage,
)


class MarkerEngine:
    name = "marker"

    def __init__(
        self,
        *,
        force_ocr: bool = False,
        strip_existing_ocr: bool = False,
        use_llm: bool = False,
    ) -> None:
        self.force_ocr = force_ocr
        self.strip_existing_ocr = strip_existing_ocr
        self.use_llm = use_llm

    def is_available(self) -> bool:
        try:
            version("marker-pdf")
        except PackageNotFoundError:
            return False
        return True

    def extract(self, data: bytes, filename: str, preflight: PreflightReport) -> RawDocument:
        if not self.is_available():
            raise RuntimeError("Marker is not installed; run `uv sync --extra marker`")
        from marker.config.parser import ConfigParser
        from marker.converters.pdf import PdfConverter
        from marker.models import create_model_dict

        configuration = {
            "output_format": "json",
            "force_ocr": self.force_ocr,
            "strip_existing_ocr": self.strip_existing_ocr,
            "use_llm": self.use_llm,
            "disable_image_extraction": False,
        }
        parser = ConfigParser(configuration)
        converter = PdfConverter(
            config=parser.generate_config_dict(),
            artifact_dict=create_model_dict(),
            processor_list=parser.get_processors(),
            renderer=parser.get_renderer(),
            llm_service=parser.get_llm_service(),
        )
        with TemporaryDirectory(prefix="textbook-marker-") as directory:
            source = Path(directory, Path(filename).name or "document.pdf")
            source.write_bytes(data)
            rendered = converter(str(source))
        if hasattr(rendered, "model_dump"):
            payload = rendered.model_dump(mode="json")
        elif isinstance(rendered, dict):
            payload = rendered
        else:
            raise TypeError(f"unsupported Marker output: {type(rendered)!r}")
        pages = self._to_pages(payload, preflight)
        return RawDocument(
            engine=self.name,
            engine_version=version("marker-pdf"),
            pages=pages,
            raw_payload=payload,
            metadata=payload.get("metadata", {}),
        )

    def _to_pages(self, payload: dict[str, Any], preflight: PreflightReport) -> list[RawPage]:
        page_nodes = payload.get("children") or []
        if isinstance(page_nodes, dict):
            page_nodes = [page_nodes]
        pages: list[RawPage] = []
        for fallback_index, node in enumerate(page_nodes):
            node_id = str(node.get("id", ""))
            match = re.search(r"/page/(\d+)", node_id)
            index = int(match.group(1)) if match else fallback_index
            if index >= len(preflight.pages):
                continue
            page_info = preflight.pages[index]
            blocks: list[RawBlock] = []
            self._walk_blocks(node.get("children") or [], index, blocks)
            pages.append(
                RawPage(
                    index=index,
                    width=page_info.width,
                    height=page_info.height,
                    kind=page_info.kind,
                    blocks=blocks,
                    properties={"marker_page_id": node_id},
                )
            )
        found = {page.index for page in pages}
        for page_info in preflight.pages:
            if page_info.index not in found:
                pages.append(
                    RawPage(
                        index=page_info.index,
                        width=page_info.width,
                        height=page_info.height,
                        kind=page_info.kind,
                    )
                )
        return sorted(pages, key=lambda page: page.index)

    def _walk_blocks(
        self, nodes: list[dict[str, Any]], page_index: int, output: list[RawBlock]
    ) -> None:
        for offset, node in enumerate(nodes):
            block_id = str(node.get("id") or f"page-{page_index}-marker-{len(output)}-{offset}")
            polygon = node.get("polygon")
            bbox = None
            if polygon:
                xs = [point[0] for point in polygon]
                ys = [point[1] for point in polygon]
                bbox = BoundingBox(left=min(xs), top=min(ys), right=max(xs), bottom=max(ys))
            html = node.get("html") or ""
            text = re.sub(r"<[^>]+>", " ", html)
            text = re.sub(r"\s+", " ", text).strip()
            block_type = str(node.get("block_type") or "Unknown")
            if block_type not in {"Line", "Span", "Page", "Document"}:
                output.append(
                    RawBlock(
                        id=block_id,
                        block_type=block_type,
                        text=text,
                        html=html or None,
                        bbox=bbox,
                        properties={
                            "section_hierarchy": node.get("section_hierarchy"),
                            "image_keys": sorted((node.get("images") or {}).keys()),
                        },
                    )
                )
            children = node.get("children") or []
            if isinstance(children, list):
                self._walk_blocks(children, page_index, output)
