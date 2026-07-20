from __future__ import annotations

from textbook_pipeline.config import Settings, get_settings
from textbook_pipeline.database import Database
from textbook_pipeline.pipeline import ProcessingPipeline
from textbook_pipeline.repository import Repository
from textbook_pipeline.storage import FileObjectStore, ObjectStore, S3ObjectStore


def build_object_store(settings: Settings) -> ObjectStore:
    if settings.object_store_backend == "file":
        return FileObjectStore(settings.object_store_root)
    store = S3ObjectStore(
        bucket=settings.s3_bucket,
        endpoint_url=settings.s3_endpoint_url,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        region=settings.s3_region,
    )
    store.ensure_bucket()
    return store


def build_pipeline(settings: Settings | None = None) -> ProcessingPipeline:
    resolved = settings or get_settings()
    database = Database(resolved.database_url)
    database.create_schema()
    return ProcessingPipeline(
        settings=resolved,
        repository=Repository(database),
        object_store=build_object_store(resolved),
    )
