from __future__ import annotations

import json
from typing import Any

import boto3
from sqlalchemy import URL

from textbook_pipeline.config import Settings, get_settings
from textbook_pipeline.database import Database
from textbook_pipeline.pipeline import ProcessingPipeline
from textbook_pipeline.repository import Repository
from textbook_pipeline.storage import FileObjectStore, ObjectStore, S3ObjectStore


def _database_url_from_secret(
    secret: dict[str, Any],
    *,
    host: str | None = None,
    port: int = 5432,
    database: str = "textbook",
) -> URL:
    resolved = {
        **secret,
        "host": secret.get("host") or host,
        "port": secret.get("port") or port,
        "dbname": secret.get("dbname") or database,
    }
    required = {"username", "password", "host", "port", "dbname"}
    missing = sorted(key for key in required if not resolved.get(key))
    if missing:
        raise ValueError(f"database secret is missing fields: {', '.join(missing)}")
    return URL.create(
        "postgresql+psycopg",
        username=str(resolved["username"]),
        password=str(resolved["password"]),
        host=str(resolved["host"]),
        port=int(resolved["port"]),
        database=str(resolved["dbname"]),
        query={"sslmode": "require"},
    )


def resolve_database_url(settings: Settings) -> str | URL:
    if not settings.database_secret_arn:
        return settings.database_url
    client = boto3.client(
        "secretsmanager",
        region_name=settings.database_secret_region or settings.s3_region,
    )
    response = client.get_secret_value(SecretId=settings.database_secret_arn)
    secret_string = response.get("SecretString")
    if not secret_string:
        raise ValueError("database secret does not contain SecretString")
    secret = json.loads(secret_string)
    if not isinstance(secret, dict):
        raise ValueError("database secret must contain a JSON object")
    return _database_url_from_secret(
        secret,
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )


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
    database = Database(resolve_database_url(resolved))
    if resolved.auto_create_schema:
        database.create_schema()
    return ProcessingPipeline(
        settings=resolved,
        repository=Repository(database),
        object_store=build_object_store(resolved),
    )
