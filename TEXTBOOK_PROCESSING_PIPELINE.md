# Production Textbook Processing Pipeline

Status: proposed architecture; Marker-primary licensing assumption  
Date: 2026-07-13  
Scope: ingestion, faithful extraction, normalization, quality control, and storage. Downstream LLM applications, embeddings, and prompt design are intentionally excluded.

Architecture diagram: [editable draw.io source](docs/diagrams/textbook-processing-pipeline.drawio) | [PNG preview](docs/diagrams/textbook-processing-pipeline.png)

## 1. Executive decision

This plan assumes the required commercial/legal permission for Marker code and model weights has been obtained. Under that assumption, use a parser-neutral pipeline with **Marker as the initial primary extraction engine**, not a pipeline whose data model is Marker Markdown.

- Marker is the leading primary candidate for STEM textbooks because it explicitly handles OCR, layout, reading order, equations, inline math, tables, images, captions, and section hierarchy. Its own benchmark reports stronger book-page extraction than Docling, but that result must be validated on the actual corpus.
- Use Marker's JSON output and extracted assets as raw evidence. Normalize them into the owned canonical model; do not make Marker block IDs, recursive HTML, Markdown, or base64 images into permanent product contracts.
- Keep Docling as the independent benchmark baseline and first fallback. Its lossless document representation is a useful reference for hierarchy, reading order, body/furniture separation, provenance, tables, formulas, and pictures.
- Benchmark MinerU as another STEM-oriented fallback if its accuracy gain justifies its license and operational cost.
- Record the executed Marker commercial agreement, permitted deployment model, model-weight terms, expiry/renewal conditions, and redistribution restrictions in the production license register.
- Do not deploy Marker's bundled API server as the production service. The project describes it as intended for small-scale use; production workers should invoke the pinned library within the durable workflow architecture in this plan.
- Do not use Markdown as the system of record. It cannot faithfully hold layout geometry, alternate OCR candidates, element relationships, confidence, or detailed provenance.

"No context loss" cannot be guaranteed by any PDF parser. The production requirement should instead be:

1. Never discard the original file, page render, raw parser response, or extracted asset.
2. Attach page and geometry provenance to every canonical element.
3. Detect incomplete or low-confidence extraction and route it to review or a fallback parser.
4. Make every output reproducible from a versioned pipeline and immutable source.

## 2. Architecture principles

- **Immutable source:** content-address every upload with SHA-256 and retain it unchanged.
- **Parser-neutral core:** normalize all engines into an owned canonical schema.
- **Page-aware and document-aware:** process pages in parallel, then reconcile hierarchy and cross-page elements at document level.
- **Evidence before cleanup:** retain raw text, normalized text, image crops, coordinates, and transformation history. Never silently "fix" content.
- **Selective OCR:** prefer a trustworthy native PDF text layer; OCR scanned or corrupt regions/pages rather than degrading good digital text.
- **Context is a graph:** preserve reading order, section membership, captions, footnotes, lists, examples, questions, figures, tables, and equation references as relationships.
- **Quality is a release gate:** a completed job means every page is accepted, explicitly flagged for review, or explicitly failed. It never means "the command exited successfully."
- **Reprocessing is normal:** source, parser, model, configuration, schema, and normalization versions are first-class fields.

## 3. Logical system

```text
Upload/API
   |
   v
Source validation + SHA-256 deduplication
   |
   v
Document preflight and per-page classification
   |
   +--> native/digital page ----+
   +--> scanned page -----------+--> CPU/GPU extraction workers
   +--> mixed/corrupt page -----+        |
                                         v
                              raw engine output + assets
                                         |
                                         v
                               canonical normalization
                                         |
                                         v
                         document-level context reconstruction
                                         |
                                         v
                              automated quality gates
                                 |               |
                              accepted       fallback/review
                                 |
                                 v
                 object storage + PostgreSQL (+ search later)
```

Use a durable workflow engine such as Temporal for orchestration. It provides persisted state, retries, timeouts, cancellation, and idempotent activity boundaries. Run CPU and GPU activities in separate worker pools. Kubernetes is appropriate once workload and GPU scheduling justify it; the same workers can initially run in containers on a smaller deployment.

Do not introduce Kafka for the first version. Temporal plus PostgreSQL and S3-compatible object storage is sufficient unless independent event consumers or very high event throughput become real requirements.

## 4. End-to-end stages

### 4.1 Ingest

1. Accept PDF, TIFF, PNG, and JPEG. Preserve the client filename only as metadata.
2. Stream the upload directly to object storage while calculating SHA-256; do not hold an entire textbook in API memory.
3. Validate MIME type from content, file signature, maximum bytes/pages/dimensions, encryption state, and PDF parseability.
4. ~~Malware-scan uploads and parse untrusted documents in isolated containers with no outbound network, resource limits, and read-only model mounts.~~
5. Deduplicate by tenant plus source hash. Create a new logical textbook version when metadata differs, but do not duplicate the bytes.
6. Record rights/ownership, tenant, curriculum, subject, grade, language hints, edition, ISBN, and source metadata when available. Do not make them required for extraction.

Job state machine:

```text
RECEIVED -> VALIDATED -> PREFLIGHTED -> EXTRACTING -> RECONCILING
         -> QUALITY_CHECK -> ACCEPTED | NEEDS_REVIEW | FAILED
```

Every transition is persisted and safe to retry. A job must expose page-level progress and error codes.

### 4.2 Preflight and page routing

Inspect the document and each page before choosing extraction settings. Store all findings.

- File/page count, PDF version, encryption, embedded fonts, bookmarks, annotations, attachments, and existing outline.
- Page dimensions, rotation, image coverage, native character count, valid Unicode ratio, replacement-character ratio, and font-map health.
- Scan indicators, skew, blur, contrast, bleed-through, orientation, two-page spreads, marginalia, handwriting, and mixed text/image regions.
- Candidate languages/scripts at document and page level.
- Layout class: single column, multi-column, dense STEM, workbook, table-heavy, illustrated, or unknown.

Suggested routing:

| Page type | First pass |
|---|---|
| Trustworthy digital text | Marker digital profile using native text plus layout, table, image, and equation processing |
| Scanned page | Marker scan profile on an empirically selected 300-400 DPI render with orientation/deskew/dewarp and forced OCR |
| Mixed page | Marker selective-OCR profile, followed by coverage checks for bitmap regions without usable text |
| Garbled text layer | Retain the broken layer as evidence, strip/ignore it for canonical output, and force Marker OCR |
| Dense inline mathematics | Marker STEM profile with forced OCR; evaluate `redo_inline_math` only in the controlled LLM fallback profile |
| Low-confidence or unsupported layout | Re-run the page through Docling or the selected secondary engine and compare candidates |

Never alter the source PDF. Store repaired PDFs and enhanced scan images as derived artifacts with transformation manifests.

### 4.3 Primary extraction

Start with a pinned Marker container, model-weight set, and extraction configuration. Invoke the Python converter directly from an isolated workflow worker and request JSON output. Define separate versioned profiles rather than one global configuration:

- `digital-default`: preserve trustworthy native PDF text while running layout, reading-order, table, image, and equation processing;
- `scan-ocr`: render at the selected DPI, correct orientation/skew outside the immutable source, and use `force_ocr`;
- `garbled-ocr`: retain the original broken text layer as evidence, then use `strip_existing_ocr`/forced OCR for the canonical candidate;
- `stem-math`: use forced OCR on pages where inline mathematical fidelity outweighs the risk of degrading good native text;
- `llm-repair`: disabled by default and allowed only for low-confidence pages after data-governance approval.

For every profile:

- keep image extraction enabled;
- save raw Marker JSON, metadata, page statistics, block polygons, section hierarchy, and all image payloads as objects;
- record the exact processor/converter classes and configuration, not only CLI flags;
- capture layout debug images for benchmark/review samples and failed pages;
- select OCR language settings from preflight and explicitly flag unsupported or uncertain scripts;
- enforce per-page time, memory, and output-size limits.

Extract and retain:

- section titles and hierarchy;
- paragraphs, lines, spans, lists, examples, exercises, answer choices, code, headers, footers, footnotes, and page numbers;
- inline and display equations, equation numbers, original expression text, and equation crops;
- tables as structured cells plus HTML, raw text, caption, footnotes, and page crop;
- raster images, native embedded image streams where recoverable, and rendered crops for vector figures/diagrams;
- labels and text detected inside diagrams as geometry-linked child elements, without replacing the original visual;
- captions and nearby labels;
- hyperlinks, annotations, and semantic span formatting such as emphasis, superscript, and subscript when recoverable;
- PDF outline/bookmarks and printed page labels;
- page and normalized coordinates, reading order, extractor provenance, and engine confidence when available for every element. Keep unavailable confidence as `null`; derive separate quality signals rather than inventing an engine score.

Do not enable Marker's `use_llm` or remote VLM/LLM correction in the baseline path. The LLM-enhanced Marker profile may be evaluated later for specific low-confidence pages, inline math, forms, and cross-page tables. Its output must be marked as model-derived, retain the non-LLM candidate, and pass the same quality gates.

### 4.4 Parser adapters and fallback

Define one adapter contract:

```text
extract(source_uri, page_range, extraction_profile) ->
  raw_result_uri, raw_assets[], engine_manifest, page_quality[]
```

Candidate engines:

| Engine | Role | Decision concern |
|---|---|---|
| Marker | Initial primary | Commercial permission is an explicit assumption; validate real-corpus accuracy and profile-specific failure modes |
| Docling | First fallback and independent baseline | Validate individual model licenses; map its richer native representation into the same canonical schema |
| MinerU | Benchmark/fallback | Strong formula/layout focus; custom Apache-derived license has attribution and scale conditions |
| Cloud document API | Optional exception path | Data residency, recurring cost, version drift, and vendor retention policies |

Fallback is triggered per page, not by reprocessing every textbook, for conditions such as:

- low layout/OCR/parse confidence;
- suspiciously empty page with visible content;
- invalid reading-order graph;
- formula crop without valid output;
- large uncovered visual regions;
- broken table structure;
- abnormal character distribution or repeated OCR lines.

Choose between candidates with deterministic checks first. If they disagree materially and neither meets the gate, mark the page `NEEDS_REVIEW`; never silently choose the longer output.

### 4.5 Canonical normalization

The canonical representation is owned by this product and versioned independently of parser schemas.

Core element types:

```text
document, front_matter, chapter, section, heading, paragraph, line, span,
list, list_item, example, exercise, question, option, answer, footnote,
equation, inline_math, table, table_row, table_cell, figure, diagram,
image, caption, code, callout, page_header, page_footer, page_number, unknown
```

Preserve unknown blocks as `unknown` with their raw payload and crop. Schema evolution is safer than dropping unfamiliar content.

Minimum canonical element:

```json
{
  "id": "uuidv7",
  "document_version_id": "uuid",
  "page_id": "uuid",
  "type": "equation",
  "parent_id": "uuid-or-null",
  "reading_order": 42,
  "section_path": ["Chapter 3", "3.2 Linear Equations"],
  "text_raw": "...",
  "text_normalized": "...",
  "latex": "x^2 + y^2 = r^2",
  "bbox_norm": [0.12, 0.31, 0.79, 0.41],
  "polygon_norm": null,
  "source": {
    "engine": "marker",
    "engine_version": "pinned-version",
    "model_manifest_id": "uuid",
    "raw_ref": "object-uri-and-json-pointer"
  },
  "confidence": {"overall": 0.94, "components": {}},
  "asset_ids": ["uuid"],
  "properties": {}
}
```

Rules:

- Coordinates are normalized to `[0,1]` with a fixed top-left origin, while original coordinates and page dimensions remain in raw output.
- Keep both `text_raw` and conservative `text_normalized`. Normalization may repair Unicode composition and whitespace but must not rewrite meaning.
- Store equation LaTeX, optional MathML/structured representation, original OCR/native expression, display/inline type, number/label, and a crop. Validate the machine-readable form and optionally compare a rendered result to the crop.
- Keep word or span geometry in compressed page JSON for source highlighting. Do not force every OCR token into a relational row.
- Use UUIDv7 identifiers for records and a deterministic element fingerprint for comparing outputs across reruns. Do not make parser block IDs permanent IDs.
- Record all transformations in an append-only manifest with input/output hashes.

### 4.6 Context reconstruction

After page extraction, run a deterministic document finalizer:

1. Merge continued paragraphs, lists, equations, and tables across page boundaries without erasing their page provenance.
2. Reconcile the PDF outline with detected headings and build the chapter/section tree.
3. Link figures/tables/equations to captions and textual references.
4. Link footnote markers to footnote bodies.
5. Separate repeated headers/footers from body content, but retain them in a furniture layer.
6. Record `NEXT`, `CONTAINS`, `CAPTION_OF`, `FOOTNOTE_OF`, `CONTINUES`, and `REFERS_TO` edges.
7. Retain alternate order candidates when reading order is ambiguous.

This graph is the context-preserving layer later quiz, explanation, mind-map, and retrieval systems should consume.

### 4.7 Quality control

#### Automated invariants

- Every physical page has a page record, render, extraction status, and quality report.
- Every canonical element resolves to a source page and valid geometry or has an explicit reason why geometry is unavailable.
- Reading-order and parent graphs are acyclic; references point to existing records.
- No extracted asset is an unresolved base64 blob or broken URI.
- Page content coverage, character count, image count, and equation count are checked against preflight signals.
- Equation LaTeX is syntactically checked; tables have consistent cell grids; crops are nonblank and within page bounds.
- Duplicate lines, hallucinated repetitions, Unicode corruption, and abrupt language changes raise flags.
- Output and manifests validate against versioned JSON Schemas.

#### Benchmark metrics

Create a manually verified gold set from the real corpus, stratified by subject, language, publisher, scan quality, and layout. Include at least:

- born-digital prose;
- clean and poor scans;
- dense inline math and display equations;
- geometry, chemistry, graphs, maps, and labeled diagrams;
- multi-column pages, tables, worked examples, exercises, footnotes, and handwritten annotations.

Measure:

- text character/word error rate;
- layout element precision/recall and type accuracy;
- reading-order accuracy;
- equation detection recall and normalized expression/render similarity;
- table structure similarity;
- image/diagram extraction recall and crop quality;
- caption/reference linking F1;
- hierarchy accuracy and page coverage;
- latency, GPU-seconds, peak memory, and cost per 1,000 pages.

Set production thresholds only after measuring the benchmark baseline. The hard initial gates are 100% source retention, 100% page accounting, no silent failed pages, schema validity, and explicit review status for uncertain results.

Human review should be risk-based: inspect all failed/low-confidence pages plus a random sample of accepted pages per publisher/profile. Store corrections as annotations, not destructive edits, so they can become future evaluation/training data.

## 5. Storage design

### 5.1 S3-compatible object storage

Use immutable/versioned buckets with encryption, lifecycle rules, and tenant-aware access controls.

```text
sources/{tenant}/{source_sha256}/original.pdf
runs/{run_id}/engine/raw.json
runs/{run_id}/engine/logs.jsonl
documents/{document_version_id}/pages/{page_no}/render.png
documents/{document_version_id}/pages/{page_no}/tokens.json.zst
documents/{document_version_id}/assets/{asset_id}/original.bin
documents/{document_version_id}/assets/{asset_id}/crop.png
documents/{document_version_id}/canonical/document.v{schema}.json.zst
documents/{document_version_id}/canonical/manifest.json
documents/{document_version_id}/exports/document.md
documents/{document_version_id}/exports/document.html
```

Do not store large images or parser base64 payloads in PostgreSQL. Convert them to objects and store hashes, MIME types, sizes, dimensions, and URIs.

### 5.2 PostgreSQL

Recommended tables:

- `textbooks`: logical title/edition and ownership metadata.
- `document_versions`: immutable source hash, source object, page count, schema version, active accepted run.
- `processing_runs`: status, profile, code image digest, engine/model/config manifests, timings, costs, errors.
- `pages`: physical index, printed label, dimensions, classification, render URI, quality state.
- `elements`: canonical block-level records, text fields, type, page, hierarchy, order, geometry, confidence, JSONB properties.
- `element_edges`: typed context relationships.
- `assets`: object URIs, hashes, MIME type, dimensions, source/crop geometry, role.
- `quality_reports` and `quality_issues`: metrics, severity, rule, evidence, resolution.
- `annotations`: append-only human corrections and review decisions.

Use ordinary columns for stable/filterable fields and JSONB for evolving type-specific properties. Partition high-volume `elements` and `processing_runs` only after measured need. Add PostgreSQL full-text indexes for operational search if useful.

Do not add a vector database in this project phase. Later retrieval should generate chunks/embeddings as a disposable, versioned projection from accepted canonical documents. OpenSearch is also optional later for cross-book lexical search; it is not the source of truth.

### 5.3 Integrity and retention

- Hash every source, page render, asset, raw output, and canonical bundle.
- Enable bucket object versioning and prohibit overwrite by application roles.
- Back up PostgreSQL with point-in-time recovery; regularly test object and database restore together.
- Store data lineage from canonical element back to raw parser JSON pointer and source coordinates.
- Support legal deletion with a tenant-scoped tombstone workflow that removes all derived objects and database records while retaining only permitted audit evidence.

## 6. Services and APIs

Initial components:

1. **Ingestion API:** authentication, upload session, metadata, deduplication, status, and signed artifact access.
2. **Workflow service:** starts and queries Temporal workflows.
3. **Preflight worker:** lightweight PDF/image inspection and routing profile.
4. **Extraction workers:** pinned CPU/GPU containers for each adapter.
5. **Normalizer/finalizer:** canonical conversion and cross-page graph construction.
6. **Quality worker:** invariants, scoring, candidate comparison, and review routing.
7. **Review API/UI:** page image with element overlays, alternative candidates, issue resolution, and correction annotations.

Minimum external API surface:

```text
POST /v1/textbooks
POST /v1/textbooks/{id}/versions:upload
GET  /v1/jobs/{job_id}
POST /v1/document-versions/{id}:reprocess
GET  /v1/document-versions/{id}/manifest
GET  /v1/document-versions/{id}/elements
GET  /v1/pages/{id}
GET  /v1/assets/{id}
```

Use cursor pagination and signed object URLs. Never make clients download one enormous canonical JSON document to inspect a page.

## 7. Reliability, security, and operations

- Pin container digests, Python packages, parser versions, model revisions, OCR language packs, fonts, CUDA runtime, and configuration.
- Record a software bill of materials and license manifest for every deployable image/model set.
- Make activities idempotent by input hash plus profile version; write outputs to a temporary key and publish a manifest atomically after validation.
- Retry transient object/database/GPU errors; do not retry deterministic corrupt-input errors without changing the profile.
- Apply per-stage timeouts, GPU memory limits, document/page size limits, dead-letter review, and cancellation.
- Use OpenTelemetry traces keyed by tenant/document/run/page, Prometheus metrics, structured logs, and alerting on failure rate, queue age, low-confidence rate, and cost drift.
- Encrypt in transit and at rest; isolate tenants in authorization policy; use short-lived signed URLs; keep secrets outside containers.
- Keep remote model services disabled by default. If enabled, require tenant consent, region/retention controls, redaction policy, and auditable request metadata.
- Track SLOs for ingestion availability, time-to-first-page, end-to-end processing time by size/profile, accepted-without-review rate, and reprocessing success.

## 8. Delivery phases

### Phase 0: corpus and contracts

- Collect a rights-cleared, stratified textbook benchmark and manually annotate representative pages.
- Finalize canonical JSON Schema, adapter interface, job states, error taxonomy, and license policy.
- Done when two independent implementers can represent the same gold page without parser-specific fields leaking into core fields.

### Phase 1: vertical slice

- Implement upload, immutable source storage, preflight, the Marker adapter and extraction profiles, canonical output, page/assets, and basic quality checks.
- Process a textbook end to end with reproducible manifests and page-level traceability.
- Done when every accepted element can be traced to a visible source region and rerunning the pinned pipeline is deterministic within documented tolerances.

### Phase 2: benchmark and validate the parser policy

- Run Marker, Docling, and MinerU on the same gold set under license-compatible configurations.
- Publish accuracy, failure mode, latency, infrastructure, and license comparison by document profile.
- Confirm Marker as primary only for the document profiles where it meets the agreed quality/cost gates. Promote Docling or another adapter for profiles where Marker loses materially.
- Done when fallback rules improve the selected weighted quality score without increasing silent failures.

### Phase 3: production hardening

- Add Temporal orchestration, isolated workers, retries, cancellation, quotas, observability, backups, restore test, security review, and load testing.
- Implement document finalization, quality issue workflow, and review UI/API.
- Done when fault-injection tests prove recovery from worker death, duplicate delivery, object-store timeout, GPU OOM, and partial document failure.

### Phase 4: controlled rollout

- Shadow-process real uploads, inspect sampled accepted pages, tune routing by publisher/profile, and monitor quality/cost drift.
- Roll out by subject/language/layout cohort with rollback to the prior pipeline manifest.
- Done when cohort-specific quality gates and operational SLOs hold for an agreed observation window.

## 9. First implementation backlog

1. Define `document-v1.json`, `element-v1.json`, and transformation manifest schemas.
2. Build the benchmark corpus and annotation guide before optimizing any engine.
3. Stand up local S3-compatible storage, PostgreSQL, and Temporal with containerized development profiles.
4. Implement streaming ingest, SHA-256 deduplication, preflight, and immutable manifests.
5. Implement the Marker adapter with pinned code, weights, extraction profiles, raw JSON, and asset retention.
6. Normalize pages/elements/assets and implement context edges plus cross-page finalization.
7. Add invariant checks, page quality reports, and explicit `NEEDS_REVIEW` routing.
8. Implement the Docling benchmark/fallback adapter, followed by MinerU only after its license review.
9. Run the evaluation matrix and freeze the first production extraction profiles.
10. Add the review experience and production reliability controls.

## 10. Decisions still requiring product input

- Languages/scripts and curricula that must work at launch.
- Expected pages per day, peak upload size, and processing-time target.
- Cloud/on-premise preference, GPU availability, and data residency.
- Exact scope, deployment rights, and operational constraints of the executed Marker commercial agreement.
- Required retention/deletion periods and textbook copyright controls.
- Human-review capacity and acceptable review rate.

These inputs affect deployment sizing and thresholds, but they do not block the canonical architecture or Phase 0/1.

## 11. Primary references

- Marker capabilities, deployment caveat, benchmarks, and commercial terms: https://github.com/datalab-to/marker
- Docling overview and license: https://github.com/docling-project/docling
- Docling document model and provenance: https://docling-project.github.io/docling/concepts/docling_document/
- Docling lossless JSON and supported formats: https://docling-project.github.io/docling/usage/supported_formats/
- Docling formula and picture enrichment: https://docling-project.github.io/docling/usage/enrichments/
- Docling confidence reports: https://docling-project.github.io/docling/concepts/confidence_scores/
- MinerU capabilities and license: https://github.com/opendatalab/MinerU
