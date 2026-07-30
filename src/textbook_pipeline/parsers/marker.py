from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
from html.parser import HTMLParser
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from textbook_pipeline.domain import (
    BoundingBox,
    PreflightReport,
    RawAsset,
    RawBlock,
    RawDocument,
    RawPage,
)


class _MarkerHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_chunks: list[str] = []
        self.math_expressions: list[str] = []
        self._math_depth = 0
        self._math_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() == "math":
            if self._math_depth == 0:
                self._math_chunks = []
            self._math_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() != "math" or self._math_depth == 0:
            return
        self._math_depth -= 1
        if self._math_depth == 0:
            expression = _normalize_whitespace("".join(self._math_chunks))
            if expression:
                self.math_expressions.append(expression)

    def handle_data(self, data: str) -> None:
        self.text_chunks.append(data)
        if self._math_depth:
            self._math_chunks.append(data)


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _parse_marker_html(value: str) -> tuple[str, list[str]]:
    parser = _MarkerHTMLParser()
    parser.feed(value)
    parser.close()
    return _normalize_whitespace(" ".join(parser.text_chunks)), parser.math_expressions


def _decode_image(value: str) -> tuple[bytes, str]:
    encoded = value
    declared_type = None
    if value.startswith("data:"):
        header, separator, encoded = value.partition(",")
        if not separator or ";base64" not in header:
            raise ValueError("unsupported Marker image data URI")
        declared_type = header[5:].split(";", maxsplit=1)[0]
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("Marker returned an invalid base64 image") from error
    signatures = (
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
        (b"RIFF", "image/webp"),
    )
    detected_type = next(
        (media_type for signature, media_type in signatures if data.startswith(signature)),
        None,
    )
    if detected_type == "image/webp" and data[8:12] != b"WEBP":
        detected_type = None
    if detected_type is None:
        raise ValueError("Marker returned an unsupported image type")
    if declared_type and declared_type != detected_type:
        raise ValueError("Marker image data URI type does not match its binary content")
    return data, detected_type


class MarkerEngine:
    name = "marker"

    def __init__(
        self,
        *,
        force_ocr: bool = False,
        strip_existing_ocr: bool = False,
        use_llm: bool = False,
        device: str | None = None,
        model_cache_dir: Path | None = None,
    ) -> None:
        self.force_ocr = force_ocr
        self.strip_existing_ocr = strip_existing_ocr
        self.use_llm = use_llm
        self.device = device
        self.model_cache_dir = model_cache_dir

    def is_available(self) -> bool:
        try:
            version("marker-pdf")
        except PackageNotFoundError:
            return False
        return True

    def extract(self, data: bytes, filename: str, preflight: PreflightReport) -> RawDocument:
        if not self.is_available():
            raise RuntimeError("Marker is not installed; run `uv sync --extra marker`")
        if self.device:
            os.environ.setdefault("TORCH_DEVICE", self.device)
        if self.model_cache_dir:
            cache_dir = self.model_cache_dir.expanduser().resolve()
            cache_dir.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault("MODEL_CACHE_DIR", str(cache_dir))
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
        assets: list[RawAsset] = []
        pages = self._to_pages(payload, preflight, assets)
        return RawDocument(
            engine=self.name,
            engine_version=version("marker-pdf"),
            pages=pages,
            assets=assets,
            raw_payload=payload,
            metadata=payload.get("metadata", {}),
        )

    def _to_pages(
        self,
        payload: dict[str, Any],
        preflight: PreflightReport,
        assets: list[RawAsset],
    ) -> list[RawPage]:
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
            self._walk_blocks(node.get("children") or [], index, blocks, assets)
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
        self,
        nodes: list[dict[str, Any]],
        page_index: int,
        output: list[RawBlock],
        assets: list[RawAsset] | None = None,
        parent_block_id: str | None = None,
    ) -> None:
        assets = assets if assets is not None else []
        for offset, node in enumerate(nodes):
            block_id = str(node.get("id") or f"page-{page_index}-marker-{len(output)}-{offset}")
            polygon = node.get("polygon")
            bbox = None
            if polygon:
                xs = [point[0] for point in polygon]
                ys = [point[1] for point in polygon]
                bbox = BoundingBox(left=min(xs), top=min(ys), right=max(xs), bottom=max(ys))
            html = node.get("html") or ""
            text, math_expressions = _parse_marker_html(html)
            node_latex = node.get("latex")
            latex = str(node_latex) if node_latex else "\n".join(math_expressions) or None
            block_type = str(node.get("block_type") or "Unknown")
            images = node.get("images") or {}
            if not isinstance(images, dict):
                raise ValueError(f"Marker images for block {block_id!r} must be an object")
            image_keys = sorted(images)
            for image_id, encoded in images.items():
                if not isinstance(encoded, str):
                    raise ValueError(f"Marker image {image_id!r} must be base64 text")
                image_data, media_type = _decode_image(encoded)
                assets.append(
                    RawAsset(
                        id=str(image_id),
                        block_id=block_id,
                        page_index=page_index,
                        media_type=media_type,
                        sha256=hashlib.sha256(image_data).hexdigest(),
                        byte_size=len(image_data),
                        data=image_data,
                        bbox=bbox,
                        properties={"source_block_type": block_type},
                    )
                )
                images[image_id] = {
                    "externalized": True,
                    "media_type": media_type,
                    "sha256": assets[-1].sha256,
                    "byte_size": len(image_data),
                }
            if block_type not in {"Line", "Span", "Page", "Document"}:
                output.append(
                    RawBlock(
                        id=block_id,
                        block_type=block_type,
                        parent_id=parent_block_id,
                        text=text,
                        html=html or None,
                        latex=latex,
                        bbox=bbox,
                        properties={
                            "section_hierarchy": node.get("section_hierarchy"),
                            "image_keys": image_keys,
                        },
                    )
                )
            children = node.get("children") or []
            if isinstance(children, list):
                child_parent_id = (
                    block_id
                    if block_type not in {"Line", "Span", "Page", "Document"}
                    else parent_block_id
                )
                self._walk_blocks(
                    children,
                    page_index,
                    output,
                    assets,
                    child_parent_id,
                )
