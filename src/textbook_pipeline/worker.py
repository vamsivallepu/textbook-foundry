from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from textbook_pipeline.activities import process_document_activity
from textbook_pipeline.config import get_settings
from textbook_pipeline.workflows import TextbookProcessingWorkflow


async def run_worker() -> None:
    settings = get_settings()
    client = await Client.connect(settings.temporal_address)
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="textbook-activity") as executor:
        worker = Worker(
            client,
            task_queue=settings.temporal_task_queue,
            workflows=[TextbookProcessingWorkflow],
            activities=[process_document_activity],
            activity_executor=executor,
        )
        await worker.run()


def main() -> None:
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
