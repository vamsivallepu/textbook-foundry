from __future__ import annotations

from typing import Protocol

from textbook_pipeline.domain import PreflightReport, RawDocument


class ExtractionEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def extract(self, data: bytes, filename: str, preflight: PreflightReport) -> RawDocument: ...
