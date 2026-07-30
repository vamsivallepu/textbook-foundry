from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="PIPELINE_",
        extra="ignore",
    )

    database_url: str = "sqlite+pysqlite:///./data/pipeline.db"
    database_secret_arn: str | None = None
    database_secret_region: str | None = None
    database_host: str | None = None
    database_port: int = 5432
    database_name: str = "textbook"
    auto_create_schema: bool = True
    object_store_backend: Literal["file", "s3"] = "file"
    object_store_root: Path = Path("./data/objects")
    s3_endpoint_url: str | None = None
    s3_bucket: str = "textbooks"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"
    default_engine: Literal["pymupdf", "marker"] = "pymupdf"
    temporal_address: str = "localhost:7233"
    temporal_task_queue: str = "textbook-processing"
    use_temporal: bool = False
    max_upload_bytes: int = 500 * 1024 * 1024
    marker_force_ocr: bool = False
    marker_strip_existing_ocr: bool = False
    marker_use_llm: bool = False
    marker_device: Literal["cpu", "cuda", "mps"] | None = None
    marker_model_cache_dir: Path = Path("~/.cache/datalab/models")


@lru_cache
def get_settings() -> Settings:
    return Settings()
