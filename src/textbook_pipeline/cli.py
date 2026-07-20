from __future__ import annotations

import argparse
import json
from pathlib import Path

from textbook_pipeline.factory import build_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Process a textbook into the canonical schema")
    parser.add_argument("source", type=Path)
    parser.add_argument("--engine", choices=["pymupdf", "marker"], default=None)
    parser.add_argument("--title", default=None)
    arguments = parser.parse_args()

    pipeline = build_pipeline()
    textbook_id = pipeline.create_textbook(arguments.title or arguments.source.stem)
    bundle = pipeline.process_upload(
        textbook_id=textbook_id,
        data=arguments.source.read_bytes(),
        filename=arguments.source.name,
        media_type="application/pdf",
        engine_name=arguments.engine,
    )
    print(
        json.dumps(
            {
                "textbook_id": textbook_id,
                "document_version_id": bundle.document_version_id,
                "run_id": bundle.run_id,
                "status": bundle.status,
                "pages": len(bundle.pages),
                "elements": len(bundle.elements),
                "quality_issues": len(bundle.quality_issues),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
