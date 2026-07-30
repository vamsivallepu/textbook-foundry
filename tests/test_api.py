from fastapi.testclient import TestClient

from textbook_pipeline.api import create_app


def test_upload_and_query_workflow(pipeline, sample_pdf: bytes) -> None:
    client = TestClient(create_app(pipeline=pipeline))
    textbook_response = client.post(
        "/v1/textbooks",
        json={"title": "Algebra", "metadata": {"grade": 8}},
    )
    assert textbook_response.status_code == 201
    textbook_id = textbook_response.json()["id"]

    upload_response = client.post(
        f"/v1/textbooks/{textbook_id}/versions:upload?engine=pymupdf",
        files={"file": ("algebra.pdf", sample_pdf, "application/pdf")},
    )
    assert upload_response.status_code == 201
    uploaded = upload_response.json()
    assert uploaded["status"] == "accepted"
    assert uploaded["asset_count"] == 0

    job_response = client.get(f"/v1/jobs/{uploaded['run_id']}")
    assert job_response.status_code == 200
    assert job_response.json()["manifest_uri"]

    elements_response = client.get(
        f"/v1/document-versions/{uploaded['document_version_id']}/elements"
    )
    assert elements_response.status_code == 200
    assert elements_response.json()["items"]

    assets_response = client.get(f"/v1/document-versions/{uploaded['document_version_id']}/assets")
    assert assets_response.status_code == 200
    assert assets_response.json()["items"] == []
