# Textbook Processing

Local vertical slice for traceable textbook ingestion, extraction, canonical normalization,
context reconstruction, quality gating, and storage. Marker is the intended primary parser;
PyMuPDF is the lightweight deterministic engine used for development and tests.

See [TEXTBOOK_PROCESSING_PIPELINE.md](TEXTBOOK_PROCESSING_PIPELINE.md) for the full architecture.

## Prerequisites

- Python 3.12
- `uv`
- Docker with Compose v2
- Marker commercial/legal permission before production deployment

## Setup

```bash
cp .env.example .env
uv sync
docker compose up -d
uv run python scripts/create_sample_pdf.py
```

The default `.env.example` connects the application to PostgreSQL on port `55432` and Temporal
on port `7233`. Object artifacts are written atomically beneath `data/objects`.

## Run Tests

```bash
uv run ruff check .
uv run pytest --cov=textbook_pipeline
```

Tests use isolated SQLite databases and filesystem object stores. They do not require Docker or
Marker model downloads.

## Process a PDF

The lightweight local engine:

```bash
uv run textbook-pipeline data/samples/linear-equations.pdf --engine pymupdf
```

Marker, after installing the optional dependency and model artifacts:

```bash
uv sync --extra marker
TORCH_DEVICE=cpu uv run textbook-pipeline data/samples/linear-equations.pdf --engine marker
```

CPU Marker execution is intended only for selected-page smoke tests on this machine.

## API

```bash
uv run uvicorn textbook_pipeline.api:app --reload --port 8000
```

Open `http://localhost:8000/docs`. The local upload endpoint processes synchronously so failures
remain easy to debug. Temporal workflow and worker definitions are included for asynchronous
execution as the next deployment step.

## Local Services

```bash
docker compose ps
docker compose logs -f temporal
docker compose down
```

This Compose file is for development only. Temporal's auto-setup image must not be copied into a
production deployment.
