from textbook_pipeline.domain import (
    BoundingBox,
    CanonicalElement,
    CanonicalPage,
    DocumentBundle,
    ElementType,
    PageKind,
    RunStatus,
    SourceProvenance,
)
from textbook_pipeline.quality import evaluate_quality


def test_empty_equation_requires_review() -> None:
    page = CanonicalPage(
        id="page",
        index=0,
        width=100,
        height=100,
        kind=PageKind.DIGITAL,
        element_ids=["equation"],
    )
    equation = CanonicalElement(
        id="equation",
        document_version_id="version",
        page_id=page.id,
        page_index=0,
        element_type=ElementType.EQUATION,
        reading_order=0,
        bbox_norm=BoundingBox(left=0.1, top=0.1, right=0.9, bottom=0.2),
        source=SourceProvenance(
            engine="marker",
            engine_version="test",
            raw_block_id="raw-equation",
            run_id="run",
        ),
    )
    bundle = DocumentBundle(
        document_version_id="version",
        run_id="run",
        source_sha256="0" * 64,
        source_uri="file://source.pdf",
        pages=[page],
        elements=[equation],
        edges=[],
        status=RunStatus.QUALITY_CHECK,
    )

    result = evaluate_quality(bundle)

    assert result.status == RunStatus.NEEDS_REVIEW
    assert any(issue.rule == "empty_equation" for issue in result.quality_issues)
