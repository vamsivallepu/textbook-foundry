from __future__ import annotations

from datetime import timedelta

from temporalio import workflow

from textbook_pipeline.workflow_models import WorkflowRequest


@workflow.defn
class TextbookProcessingWorkflow:
    @workflow.run
    async def run(self, request: WorkflowRequest) -> dict[str, str]:
        return await workflow.execute_activity(
            "process_document_activity",
            request,
            start_to_close_timeout=timedelta(hours=2),
        )
