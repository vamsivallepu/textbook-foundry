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
    bundle.quality_issues = issues
    if any(issue.severity == Severity.ERROR for issue in issues):
        bundle.status = RunStatus.FAILED
    elif any(issue.severity == Severity.WARNING for issue in issues):
        bundle.status = RunStatus.NEEDS_REVIEW
    else:
        bundle.status = RunStatus.ACCEPTED
    return bundle
