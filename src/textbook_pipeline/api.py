from __future__ import annotations

from threading import Lock
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from textbook_pipeline.config import Settings
from textbook_pipeline.factory import build_pipeline
from textbook_pipeline.pipeline import ProcessingPipeline


class TextbookCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)


def create_app(
    *, settings: Settings | None = None, pipeline: ProcessingPipeline | None = None
) -> FastAPI:
    app = FastAPI(title="Textbook Processing API", version="0.1.0")
    service = pipeline
    service_lock = Lock()

    def get_service() -> ProcessingPipeline:
        nonlocal service
        if service is None:
            with service_lock:
                if service is None:
                    service = build_pipeline(settings)
                    app.state.pipeline = service
        return service

    if service is not None:
        app.state.pipeline = service

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/textbooks", status_code=201)
    def create_textbook(request: TextbookCreate) -> dict[str, str]:
        textbook_id = get_service().create_textbook(request.title, request.metadata)
        return {"id": textbook_id}

    @app.post("/v1/textbooks/{textbook_id}/versions:upload", status_code=201)
    async def upload_version(
        textbook_id: str,
        file: Annotated[UploadFile, File()],
        engine: Annotated[str | None, Query(pattern="^(pymupdf|marker)$")] = None,
    ) -> dict[str, Any]:
        data = await file.read()
        try:
            bundle = get_service().process_upload(
                textbook_id=textbook_id,
                data=data,
                filename=file.filename or "document.pdf",
                media_type=file.content_type or "application/pdf",
                engine_name=engine,
            )
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (ValueError, RuntimeError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {
            "document_version_id": bundle.document_version_id,
            "run_id": bundle.run_id,
            "status": bundle.status,
            "page_count": len(bundle.pages),
            "element_count": len(bundle.elements),
            "asset_count": len(bundle.assets),
            "quality_issue_count": len(bundle.quality_issues),
        }

    @app.get("/v1/jobs/{run_id}")
    def get_job(run_id: str) -> dict[str, Any]:
        run = get_service().repository.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="job not found")
        return {
            "id": run.id,
            "document_version_id": run.document_version_id,
            "engine": run.engine,
            "engine_version": run.engine_version,
            "status": run.status,
            "manifest_uri": run.manifest_uri,
            "error": run.error,
        }

    @app.get("/v1/document-versions/{version_id}/manifest")
    def get_manifest(version_id: str) -> dict[str, Any]:
        processor = get_service()
        version = processor.repository.get_version(version_id)
        if version is None or not version.active_run_id:
            raise HTTPException(status_code=404, detail="document version not found")
        run = processor.repository.get_run(version.active_run_id)
        return {
            "document_version_id": version.id,
            "source_sha256": version.source_sha256,
            "source_uri": version.source_uri,
            "status": version.status,
            "page_count": version.page_count,
            "manifest_uri": run.manifest_uri if run else None,
        }

    @app.get("/v1/document-versions/{version_id}/elements")
    def list_elements(
        version_id: str,
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        processor = get_service()
        if processor.repository.get_version(version_id) is None:
            raise HTTPException(status_code=404, detail="document version not found")
        return {
            "items": processor.repository.list_elements(version_id, limit=limit, offset=offset),
            "limit": limit,
            "offset": offset,
        }

    @app.get("/v1/document-versions/{version_id}/assets")
    def list_assets(version_id: str) -> dict[str, Any]:
        processor = get_service()
        if processor.repository.get_version(version_id) is None:
            raise HTTPException(status_code=404, detail="document version not found")
        return {"items": processor.repository.list_assets(version_id)}

    return app


app = create_app()
