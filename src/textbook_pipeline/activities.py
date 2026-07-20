from __future__ import annotations

from temporalio import activity

from textbook_pipeline.factory import build_pipeline
from textbook_pipeline.workflow_models import WorkflowRequest


@activity.defn
def process_document_activity(request: WorkflowRequest) -> dict[str, str]:
    pipeline = build_pipeline()
    with open(request.source_path, "rb") as source:
        bundle = pipeline.process_upload(
            textbook_id=request.textbook_id,
            data=source.read(),
            filename=request.filename,
            media_type=request.media_type,
            engine_name=request.engine,
        )
    return {
        "document_version_id": bundle.document_version_id,
        "run_id": bundle.run_id,
        "status": str(bundle.status),
    }
