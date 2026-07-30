from __future__ import annotations

from collections import Counter
from uuid import uuid4

from textbook_pipeline.domain import (
    DocumentBundle,
    ElementType,
    QualityIssue,
    RunStatus,
    Severity,
)


def evaluate_quality(bundle: DocumentBundle) -> DocumentBundle:
    issues: list[QualityIssue] = []
    element_by_id = {element.id: element for element in bundle.elements}
    expected_pages = set(range(len(bundle.pages)))
    actual_pages = {page.index for page in bundle.pages}
    if actual_pages != expected_pages:
        issues.append(
            QualityIssue(
                id=str(uuid4()),
                severity=Severity.ERROR,
                rule="page_accounting",
                message="physical page indexes are incomplete or non-contiguous",
                evidence={"expected": sorted(expected_pages), "actual": sorted(actual_pages)},
            )
        )
    for page in bundle.pages:
        page_elements = [element_by_id[element_id] for element_id in page.element_ids]
        visible = [
            element
            for element in page_elements
            if element.text_normalized
            or element.element_type in {ElementType.IMAGE, ElementType.FIGURE, ElementType.TABLE}
        ]
        if not visible:
            issues.append(
                QualityIssue(
                    id=str(uuid4()),
                    severity=Severity.WARNING,
                    rule="empty_page",
                    message="page produced no visible canonical content",
                    page_index=page.index,
                )
            )
    for element in bundle.elements:
        bbox = element.bbox_norm
        if bbox and not all(
            0 <= value <= 1 for value in (bbox.left, bbox.top, bbox.right, bbox.bottom)
        ):
            issues.append(
                QualityIssue(
                    id=str(uuid4()),
                    severity=Severity.ERROR,
                    rule="invalid_geometry",
                    message="normalized geometry falls outside the page",
                    page_index=element.page_index,
                    element_id=element.id,
                )
            )
    text_counts = Counter(
        element.text_normalized for element in bundle.elements if len(element.text_normalized) >= 40
    )
    for text, count in text_counts.items():
        if count >= 4:
            issues.append(
                QualityIssue(
                    id=str(uuid4()),
                    severity=Severity.WARNING,
                    rule="repeated_text",
                    message="the same long text appears repeatedly",
                    evidence={"count": count, "sample": text[:200]},
                )
            )
    known_ids = set(element_by_id)
    for edge in bundle.edges:
        if edge.source_id not in known_ids or edge.target_id not in known_ids:
            issues.append(
                QualityIssue(
                    id=str(uuid4()),
                    severity=Severity.ERROR,
                    rule="dangling_edge",
                    message="context edge references an unknown element",
                    evidence=edge.model_dump(mode="json"),
                )
            )
    caption_edge_sources = {
        edge.source_id for edge in bundle.edges if edge.edge_type == "caption_of"
    }
    unknown_types = Counter(
        element.properties.get("source_block_type", "unknown")
        for element in bundle.elements
        if element.element_type == ElementType.UNKNOWN and element.text_normalized
    )
    if unknown_types:
        issues.append(
            QualityIssue(
                id=str(uuid4()),
                severity=Severity.WARNING,
                rule="unknown_content_blocks",
                message="non-empty parser blocks are not mapped to canonical element types",
                evidence={"block_types": dict(unknown_types)},
            )
        )
    for element in bundle.elements:
        if element.element_type == ElementType.EQUATION:
            if not element.text_normalized and not element.latex:
                issues.append(
                    QualityIssue(
                        id=str(uuid4()),
                        severity=Severity.WARNING,
                        rule="empty_equation",
                        message="equation block has neither readable text nor LaTeX",
                        page_index=element.page_index,
                        element_id=element.id,
                    )
                )
            elif not element.latex:
                issues.append(
                    QualityIssue(
                        id=str(uuid4()),
                        severity=Severity.WARNING,
                        rule="missing_equation_latex",
                        message="equation block has text but no LaTeX representation",
                        page_index=element.page_index,
                        element_id=element.id,
                    )
                )
        if (
            element.element_type in {ElementType.FIGURE, ElementType.IMAGE}
            and not element.asset_ids
        ):
            issues.append(
                QualityIssue(
                    id=str(uuid4()),
                    severity=Severity.WARNING,
                    rule="missing_visual_asset",
                    message="visual element is not linked to an extracted asset",
                    page_index=element.page_index,
                    element_id=element.id,
                )
            )
        if element.element_type == ElementType.CAPTION and element.id not in caption_edge_sources:
            issues.append(
                QualityIssue(
                    id=str(uuid4()),
                    severity=Severity.WARNING,
                    rule="unlinked_caption",
                    message="figure caption is not linked to a visual element",
                    page_index=element.page_index,
                    element_id=element.id,
                )
            )
    bundle.quality_issues = issues
    if any(issue.severity == Severity.ERROR for issue in issues):
        bundle.status = RunStatus.FAILED
    elif any(issue.severity == Severity.WARNING for issue in issues):
        bundle.status = RunStatus.NEEDS_REVIEW
    else:
        bundle.status = RunStatus.ACCEPTED
    return bundle
