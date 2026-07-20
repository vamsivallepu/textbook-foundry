from textbook_pipeline.domain import PageKind
from textbook_pipeline.preflight import inspect_pdf


def test_preflight_accounts_for_every_page(sample_pdf: bytes) -> None:
    report = inspect_pdf(sample_pdf)

    assert report.page_count == 2
    assert [page.index for page in report.pages] == [0, 1]
    assert all(page.kind == PageKind.DIGITAL for page in report.pages)
    assert all(page.native_character_count > 40 for page in report.pages)
