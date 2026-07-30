from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select

from textbook_pipeline.database import (
    AssetRecord,
    Database,
    DocumentVersionRecord,
    ElementEdgeRecord,
    ElementRecord,
    PageRecord,
    ProcessingRunRecord,
    QualityIssueRecord,
    TextbookRecord,
)
from textbook_pipeline.domain import DocumentBundle, RunStatus


def new_id() -> str:
    return str(uuid4())


class Repository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create_textbook(self, title: str, metadata: dict[str, Any]) -> TextbookRecord:
        record = TextbookRecord(id=new_id(), title=title, metadata_json=metadata)
        with self.database.session() as session:
            session.add(record)
        return record

    def textbook_exists(self, textbook_id: str) -> bool:
        with self.database.session() as session:
            return session.get(TextbookRecord, textbook_id) is not None

    def create_version_and_run(
        self,
        *,
        textbook_id: str,
        source_sha256: str,
        source_uri: str,
        filename: str,
        media_type: str,
        engine: str,
    ) -> tuple[DocumentVersionRecord, ProcessingRunRecord]:
        with self.database.session() as session:
            version = session.scalar(
                select(DocumentVersionRecord).where(
                    DocumentVersionRecord.textbook_id == textbook_id,
                    DocumentVersionRecord.source_sha256 == source_sha256,
                )
            )
            if version is None:
                version = DocumentVersionRecord(
                    id=new_id(),
                    textbook_id=textbook_id,
                    source_sha256=source_sha256,
                    source_uri=source_uri,
                    filename=filename,
                    media_type=media_type,
                    status=RunStatus.RECEIVED,
                )
                session.add(version)
                session.flush()
            run = ProcessingRunRecord(
                id=new_id(),
                document_version_id=version.id,
                engine=engine,
                status=RunStatus.RECEIVED,
            )
            version.active_run_id = run.id
            version.status = RunStatus.RECEIVED
            session.add(run)
        return version, run

    def update_run(
        self,
        run_id: str,
        status: RunStatus,
        *,
        error: str | None = None,
        engine_version: str | None = None,
        manifest_uri: str | None = None,
    ) -> None:
        terminal = {RunStatus.ACCEPTED, RunStatus.NEEDS_REVIEW, RunStatus.FAILED}
        with self.database.session() as session:
            run = session.get(ProcessingRunRecord, run_id)
            if run is None:
                raise KeyError(f"processing run not found: {run_id}")
            run.status = status
            run.error = error
            run.engine_version = engine_version or run.engine_version
            run.manifest_uri = manifest_uri or run.manifest_uri
            if status in terminal:
                run.completed_at = datetime.now(UTC)
            version = session.get(DocumentVersionRecord, run.document_version_id)
            if version is not None:
                version.status = status

    def persist_bundle(self, bundle: DocumentBundle, manifest_uri: str) -> None:
        with self.database.session() as session:
            session.execute(
                delete(QualityIssueRecord).where(
                    QualityIssueRecord.document_version_id == bundle.document_version_id
                )
            )
            session.execute(
                delete(ElementEdgeRecord).where(
                    ElementEdgeRecord.document_version_id == bundle.document_version_id
                )
            )
            session.execute(
                delete(ElementRecord).where(
                    ElementRecord.document_version_id == bundle.document_version_id
                )
            )
            session.execute(
                delete(AssetRecord).where(
                    AssetRecord.document_version_id == bundle.document_version_id
                )
            )
            session.execute(
                delete(PageRecord).where(
                    PageRecord.document_version_id == bundle.document_version_id
                )
            )
            session.add_all(
                [
                    PageRecord(
                        id=page.id,
                        document_version_id=bundle.document_version_id,
                        page_index=page.index,
                        width=page.width,
                        height=page.height,
                        kind=page.kind,
                        payload=page.model_dump(mode="json"),
                    )
                    for page in bundle.pages
                ]
            )
            session.flush()
            session.add_all(
                [
                    AssetRecord(
                        id=asset.id,
                        document_version_id=bundle.document_version_id,
                        page_id=asset.page_id,
                        page_index=asset.page_index,
                        role=asset.role,
                        media_type=asset.media_type,
                        uri=asset.uri,
                        sha256=asset.sha256,
                        byte_size=asset.byte_size,
                        payload=asset.model_dump(mode="json"),
                    )
                    for asset in bundle.assets
                ]
            )
            session.add_all(
                [
                    ElementRecord(
                        id=element.id,
                        document_version_id=bundle.document_version_id,
                        page_id=element.page_id,
                        page_index=element.page_index,
                        element_type=element.element_type,
                        reading_order=element.reading_order,
                        text_normalized=element.text_normalized,
                        payload=element.model_dump(mode="json"),
                    )
                    for element in bundle.elements
                ]
            )
            session.add_all(
                [
                    ElementEdgeRecord(
                        id=edge.id,
                        document_version_id=bundle.document_version_id,
                        edge_type=edge.edge_type,
                        source_id=edge.source_id,
                        target_id=edge.target_id,
                        payload=edge.model_dump(mode="json"),
                    )
                    for edge in bundle.edges
                ]
            )
            session.add_all(
                [
                    QualityIssueRecord(
                        id=issue.id,
                        document_version_id=bundle.document_version_id,
                        severity=issue.severity,
                        rule=issue.rule,
                        page_index=issue.page_index,
                        element_id=issue.element_id,
                        payload=issue.model_dump(mode="json"),
                    )
                    for issue in bundle.quality_issues
                ]
            )
            run = session.get(ProcessingRunRecord, bundle.run_id)
            version = session.get(DocumentVersionRecord, bundle.document_version_id)
            if run is None or version is None:
                raise KeyError("bundle references an unknown run or document version")
            run.status = bundle.status
            run.manifest_uri = manifest_uri
            run.completed_at = datetime.now(UTC)
            version.status = bundle.status
            version.page_count = len(bundle.pages)

    def get_run(self, run_id: str) -> ProcessingRunRecord | None:
        with self.database.session() as session:
            return session.get(ProcessingRunRecord, run_id)

    def get_version(self, version_id: str) -> DocumentVersionRecord | None:
        with self.database.session() as session:
            return session.get(DocumentVersionRecord, version_id)

    def list_elements(
        self, version_id: str, *, limit: int = 100, offset: int = 0
    ) -> list[dict[str, Any]]:
        with self.database.session() as session:
            statement = (
                select(ElementRecord)
                .where(ElementRecord.document_version_id == version_id)
                .order_by(ElementRecord.page_index, ElementRecord.reading_order)
                .limit(limit)
                .offset(offset)
            )
            return [record.payload for record in session.scalars(statement)]

    def list_assets(self, version_id: str) -> list[dict[str, Any]]:
        with self.database.session() as session:
            statement = (
                select(AssetRecord)
                .where(AssetRecord.document_version_id == version_id)
                .order_by(AssetRecord.page_index, AssetRecord.id)
            )
            return [record.payload for record in session.scalars(statement)]
