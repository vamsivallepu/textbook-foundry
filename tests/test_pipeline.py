import json
from pathlib import Path

from textbook_pipeline.domain import EdgeType, ElementType, RunStatus


def test_pipeline_processes_pdf_end_to_end(pipeline, sample_pdf: bytes) -> None:
    textbook_id = pipeline.create_textbook("Algebra", {"grade": 8})

    bundle = pipeline.process_upload(
        textbook_id=textbook_id,
        data=sample_pdf,
        filename="algebra.pdf",
        media_type="application/pdf",
        engine_name="pymupdf",
    )

    assert bundle.status == RunStatus.ACCEPTED
    assert len(bundle.pages) == 2
    assert any(element.element_type == ElementType.HEADING for element in bundle.elements)
    assert any(edge.edge_type == EdgeType.NEXT for edge in bundle.edges)
    assert all(element.source.engine == "pymupdf" for element in bundle.elements)
    assert all(element.bbox_norm is not None for element in bundle.elements)

    run = pipeline.repository.get_run(bundle.run_id)
    assert run is not None
    assert run.status == RunStatus.ACCEPTED
    assert run.manifest_uri is not None
    manifest = json.loads(Path(run.manifest_uri.removeprefix("file://")).read_text())
    assert manifest["source_sha256"] == bundle.source_sha256
    assert manifest["element_count"] == len(bundle.elements)


def test_pipeline_rejects_non_pdf(pipeline) -> None:
    textbook_id = pipeline.create_textbook("Invalid")
    try:
        pipeline.process_upload(
            textbook_id=textbook_id,
            data=b"not a pdf",
            filename="fake.pdf",
            media_type="application/pdf",
        )
    except ValueError as error:
        assert "PDF" in str(error)
    else:
        raise AssertionError("non-PDF upload should be rejected")


def test_pipeline_reuses_version_for_identical_source(pipeline, sample_pdf: bytes) -> None:
    textbook_id = pipeline.create_textbook("Retryable")

    first = pipeline.process_upload(
        textbook_id=textbook_id,
        data=sample_pdf,
        filename="first-name.pdf",
        media_type="application/pdf",
        engine_name="pymupdf",
    )
    second = pipeline.process_upload(
        textbook_id=textbook_id,
        data=sample_pdf,
        filename="second-name.pdf",
        media_type="application/pdf",
        engine_name="pymupdf",
    )

    assert second.document_version_id == first.document_version_id
    assert second.run_id != first.run_id
