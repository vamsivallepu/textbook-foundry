from pathlib import Path

import fitz
import pytest

from textbook_pipeline.config import Settings
from textbook_pipeline.factory import build_pipeline


@pytest.fixture
def sample_pdf() -> bytes:
    document = fitz.open()
    first = document.new_page(width=612, height=792)
    first.insert_text((72, 80), "Linear Equations", fontsize=22)
    first.insert_text(
        (72, 125),
        "A linear equation relates variables using expressions of degree one.",
        fontsize=12,
    )
    first.insert_text((100, 180), "2x + 5 = 17", fontsize=18)
    second = document.new_page(width=612, height=792)
    second.insert_text((72, 80), "Worked Example", fontsize=20)
    second.insert_text((72, 125), "Solve 3y - 4 = 11 and explain every step.", fontsize=12)
    data = document.tobytes()
    document.close()
    return data


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'pipeline.db'}",
        database_secret_arn=None,
        auto_create_schema=True,
        object_store_backend="file",
        object_store_root=tmp_path / "objects",
        default_engine="pymupdf",
    )


@pytest.fixture
def pipeline(settings: Settings):
    return build_pipeline(settings)
