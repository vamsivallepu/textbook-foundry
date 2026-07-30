import hashlib
from pathlib import Path

from textbook_pipeline.domain import (
    BoundingBox,
    EdgeType,
    PageKind,
    PreflightReport,
    RawAsset,
    RawBlock,
    RawDocument,
    RawPage,
)


class AssetEngine:
    name = "asset-test"

    def extract(
        self,
        data: bytes,
        filename: str,
        preflight: PreflightReport,
    ) -> RawDocument:
        del data, filename
        image = b"\x89PNG\r\n\x1a\npipeline-test-image"
        figure_id = "/page/0/Figure/1"
        return RawDocument(
            engine=self.name,
            engine_version="test",
            pages=[
                RawPage(
                    index=0,
                    width=preflight.pages[0].width,
                    height=preflight.pages[0].height,
                    kind=PageKind.DIGITAL,
                    blocks=[
                        RawBlock(
                            id=figure_id,
                            block_type="Figure",
                            bbox=BoundingBox(left=10, top=20, right=110, bottom=60),
                            properties={"image_keys": [figure_id]},
                        ),
                        RawBlock(
                            id="/page/0/Caption/2",
                            block_type="Caption",
                            text="Figure 1: A balance",
                            bbox=BoundingBox(left=10, top=65, right=110, bottom=80),
                        ),
                    ],
                )
            ],
            assets=[
                RawAsset(
                    id=figure_id,
                    block_id=figure_id,
                    page_index=0,
                    media_type="image/png",
                    sha256=hashlib.sha256(image).hexdigest(),
                    byte_size=len(image),
                    data=image,
                    bbox=BoundingBox(left=10, top=20, right=110, bottom=60),
                    properties={"source_block_type": "Figure"},
                )
            ],
            raw_payload={
                "children": [
                    {
                        "id": figure_id,
                        "images": {figure_id: {"externalized": True}},
                    }
                ]
            },
        )


def test_pipeline_externalizes_and_links_assets(pipeline, sample_pdf: bytes) -> None:
    engine = AssetEngine()
    pipeline._engine = lambda name: engine  # type: ignore[method-assign]
    textbook_id = pipeline.create_textbook("Asset Test")

    bundle = pipeline.process_upload(
        textbook_id=textbook_id,
        data=sample_pdf,
        filename="asset-test.pdf",
        media_type="application/pdf",
        engine_name="pymupdf",
    )

    assert len(bundle.assets) == 1
    asset = bundle.assets[0]
    assert Path(asset.uri.removeprefix("file://")).read_bytes().endswith(b"pipeline-test-image")
    figure = next(element for element in bundle.elements if element.element_type == "figure")
    caption = next(element for element in bundle.elements if element.element_type == "caption")
    assert figure.asset_ids == [asset.id]
    assert any(
        edge.edge_type == EdgeType.CAPTION_OF
        and edge.source_id == caption.id
        and edge.target_id == figure.id
        for edge in bundle.edges
    )
    assert pipeline.repository.list_assets(bundle.document_version_id)[0]["id"] == asset.id
