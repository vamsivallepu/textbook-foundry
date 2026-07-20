from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from pathlib import Path

from temporalio.client import Client

from textbook_pipeline.config import get_settings
from textbook_pipeline.factory import build_pipeline
from textbook_pipeline.workflow_models import WorkflowRequest
from textbook_pipeline.workflows import TextbookProcessingWorkflow


async def submit(source: Path, engine: str, title: str | None) -> dict[str, str]:
    settings = get_settings()
    pipeline = build_pipeline(settings)
    textbook_id = pipeline.create_textbook(title or source.stem)
    request = WorkflowRequest(
        textbook_id=textbook_id,
        source_path=str(source.resolve()),
        filename=source.name,
        engine=engine,
    )
    client = await Client.connect(settings.temporal_address)
    result = await client.execute_workflow(
        TextbookProcessingWorkflow.run,
        request,
        id=f"textbook-{textbook_id}-{uuid.uuid4()}",
        task_queue=settings.temporal_task_queue,
    )
    return {"textbook_id": textbook_id, **result}


def main() -> None:
    parser = argparse.ArgumentParser(description="Submit a textbook to the Temporal worker")
    parser.add_argument("source", type=Path)
    parser.add_argument("--engine", choices=["pymupdf", "marker"], default="pymupdf")
    parser.add_argument("--title", default=None)
    arguments = parser.parse_args()
    result = asyncio.run(submit(arguments.source, arguments.engine, arguments.title))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
