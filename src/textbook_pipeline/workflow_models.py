from dataclasses import dataclass


@dataclass
class WorkflowRequest:
    textbook_id: str
    source_path: str
    filename: str
    media_type: str = "application/pdf"
    engine: str = "pymupdf"
