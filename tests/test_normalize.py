from textbook_pipeline.domain import (
    PageKind,
    RawBlock,
    RawDocument,
    RawPage,
)
from textbook_pipeline.normalize import normalize_document


def test_normalize_preserves_structure_and_links_caption_before_figure() -> None:
    raw = RawDocument(
        engine="marker",
        engine_version="test",
        pages=[
            RawPage(
                index=0,
                width=100,
                height=100,
                kind=PageKind.DIGITAL,
                blocks=[
                    RawBlock(id="list", block_type="ListGroup"),
                    RawBlock(
                        id="item",
                        block_type="ListItem",
                        parent_id="list",
                        text="First item",
                    ),
                    RawBlock(id="table", block_type="Table", text="Value"),
                    RawBlock(
                        id="cell",
                        block_type="TableCell",
                        parent_id="table",
                        text="42",
                    ),
                    RawBlock(
                        id="caption",
                        block_type="Caption",
                        text="Figure 1: Increasing curve",
                    ),
                    RawBlock(id="figure", block_type="Figure"),
                    RawBlock(
                        id="example",
                        block_type="Caption",
                        text="Example 7 Find the derivative.",
                    ),
                ],
            )
        ],
    )

    bundle = normalize_document(
        raw=raw,
        document_version_id="version",
        run_id="run",
        source_sha256="0" * 64,
        source_uri="file://source.pdf",
    )

    by_source_id = {element.source.raw_block_id: element for element in bundle.elements}
    assert by_source_id["list"].element_type == "list"
    assert by_source_id["item"].parent_id == by_source_id["list"].id
    assert by_source_id["cell"].element_type == "table_cell"
    assert by_source_id["cell"].parent_id == by_source_id["table"].id
    assert by_source_id["example"].element_type == "example"
    assert any(
        edge.edge_type == "caption_of"
        and edge.source_id == by_source_id["caption"].id
        and edge.target_id == by_source_id["figure"].id
        for edge in bundle.edges
    )
