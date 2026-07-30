from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from textbook_pipeline.config import Settings
from textbook_pipeline.domain import DocumentBundle, RunStatus
from textbook_pipeline.normalize import asset_id_for, normalize_document
from textbook_pipeline.parsers import MarkerEngine, PyMuPDFEngine
from textbook_pipeline.preflight import inspect_pdf
from textbook_pipeline.quality import evaluate_quality
from textbook_pipeline.repository import Repository
from textbook_pipeline.storage import ObjectStore


class ProcessingPipeline:
    def __init__(
        self,
        *,
        settings: Settings,
        repository: Repository,
        object_store: ObjectStore,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.object_store = object_store

    def create_textbook(self, title: str, metadata: dict[str, object] | None = None) -> str:
        return self.repository.create_textbook(title, metadata or {}).id

    def process_upload(
        self,
        *,
        textbook_id: str,
        data: bytes,
        filename: str,
        media_type: str,
        engine_name: str | None = None,
    ) -> DocumentBundle:
        if not self.repository.textbook_exists(textbook_id):
            raise KeyError(f"textbook not found: {textbook_id}")
        if not data:
            raise ValueError("uploaded document is empty")
        if len(data) > self.settings.max_upload_bytes:
            raise ValueError("uploaded document exceeds the configured size limit")
        if not data.startswith(b"%PDF"):
            raise ValueError("the current vertical slice accepts PDF input only")
        engine_key = engine_name or self.settings.default_engine
        source_sha256 = hashlib.sha256(data).hexdigest()
        safe_suffix = Path(filename).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", safe_suffix):
            safe_suffix = ".pdf"
        source_key = f"sources/{source_sha256}/original{safe_suffix}"
        source_uri = self.object_store.put_bytes(source_key, data, media_type)
        version, run = self.repository.create_version_and_run(
            textbook_id=textbook_id,
            source_sha256=source_sha256,
            source_uri=source_uri,
            filename=Path(filename).name,
            media_type=media_type,
            engine=engine_key,
        )
        try:
            self.repository.update_run(run.id, RunStatus.VALIDATED)
            preflight = inspect_pdf(data)
            preflight_key = f"runs/{run.id}/preflight.json"
            self.object_store.put_bytes(
                preflight_key,
                preflight.model_dump_json(indent=2).encode(),
                "application/json",
            )
            self.repository.update_run(run.id, RunStatus.PREFLIGHTED)
            extraction_engine = self._engine(engine_key)
            self.repository.update_run(run.id, RunStatus.EXTRACTING)
            raw = extraction_engine.extract(data, filename, preflight)
            for asset in raw.assets:
                if asset.data is None:
                    raise ValueError(f"raw asset has no binary data: {asset.id}")
                asset_id = asset_id_for(version.id, asset.id, asset.sha256)
                extension = {
                    "image/jpeg": ".jpg",
                    "image/png": ".png",
                    "image/gif": ".gif",
                    "image/webp": ".webp",
                }.get(asset.media_type, ".bin")
                asset_key = f"documents/{version.id}/assets/{asset_id}/original{extension}"
                asset.uri = self.object_store.put_bytes(
                    asset_key,
                    asset.data,
                    asset.media_type,
                )
            raw_key = f"runs/{run.id}/engine/raw.json"
            self.object_store.put_bytes(
                raw_key,
                raw.model_dump_json(indent=2).encode(),
                "application/json",
            )
            self.repository.update_run(
                run.id,
                RunStatus.RECONCILING,
                engine_version=raw.engine_version,
            )
            bundle = normalize_document(
                raw=raw,
                document_version_id=version.id,
                run_id=run.id,
                source_sha256=source_sha256,
                source_uri=source_uri,
            )
            self.repository.update_run(run.id, RunStatus.QUALITY_CHECK)
            bundle = evaluate_quality(bundle)
            bundle.metadata.update(
                {
                    "filename": Path(filename).name,
                    "media_type": media_type,
                    "preflight_uri": self._uri_for(preflight_key),
                    "raw_extraction_uri": self._uri_for(raw_key),
                }
            )
            canonical_key = f"documents/{version.id}/runs/{run.id}/canonical/document.v1.json"
            canonical_uri = self.object_store.put_bytes(
                canonical_key,
                bundle.model_dump_json(indent=2).encode(),
                "application/json",
            )
            manifest = {
                "schema_version": bundle.schema_version,
                "document_version_id": version.id,
                "run_id": run.id,
                "source_sha256": source_sha256,
                "source_uri": source_uri,
                "preflight_uri": bundle.metadata["preflight_uri"],
                "raw_extraction_uri": bundle.metadata["raw_extraction_uri"],
                "canonical_uri": canonical_uri,
                "engine": raw.engine,
                "engine_version": raw.engine_version,
                "status": bundle.status,
                "page_count": len(bundle.pages),
                "element_count": len(bundle.elements),
                "asset_count": len(bundle.assets),
                "quality_issue_count": len(bundle.quality_issues),
            }
            manifest_key = f"documents/{version.id}/runs/{run.id}/canonical/manifest.json"
            manifest_uri = self.object_store.put_bytes(
                manifest_key,
                json.dumps(manifest, indent=2, default=str).encode(),
                "application/json",
            )
            self.repository.persist_bundle(bundle, manifest_uri)
            return bundle
        except Exception as error:
            self.repository.update_run(run.id, RunStatus.FAILED, error=str(error))
            raise

    def _engine(self, name: str):
        if name == "pymupdf":
            return PyMuPDFEngine()
        if name == "marker":
            return MarkerEngine(
                force_ocr=self.settings.marker_force_ocr,
                strip_existing_ocr=self.settings.marker_strip_existing_ocr,
                use_llm=self.settings.marker_use_llm,
                device=self.settings.marker_device,
                model_cache_dir=self.settings.marker_model_cache_dir,
            )
        raise ValueError(f"unknown extraction engine: {name}")

    def _uri_for(self, key: str) -> str:
        if self.settings.object_store_backend == "file":
            return f"file://{self.settings.object_store_root.resolve() / key}"
        return f"s3://{self.settings.s3_bucket}/{key}"
