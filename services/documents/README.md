# `services/documents` — CV & Document Intelligence Engine

Handles immutable base CV ingestion, faithful A4 executive PDF rendering, automated Text & Visual QA gates, and collision-free private object storage for **Agentes de Vagas**.

## Core Invariants

1. **Immutable Base CVs**: Base PT/EN PDFs are ingested from bytes/streams, verified via SHA-256, and stored write-once (`if_generation_match=0`). Never overwritten or mutated.
2. **Non-Bypassable Fact QA Gate**: `CVPdfRenderer.render()` refuses to render any `ResumeDocument` whose `fact_qa_status != "approved"`.
3. **Automated Text & Visual QA Gate**: Every rendered PDF is inspected via PyMuPDF for selectable text, non-blank pages, required sections, A4 geometry, margin/bounding-box overflow, and page-count parity.
4. **Exact Official Download Filename**: Downloads always use `Content-Disposition: attachment; filename="<official_filename>"` (e.g., `CV_Alex_Rivera_2026_PT.pdf` / `CV_Alex_Rivera_2026_EN.pdf`) with zero company, job, UUID, or date suffixes, while each tailored version is stored in an isolated private object path (`tenants/{tenant_id}/jobs/{job_id}/resumes/{version_id}/{official_filename}`).
5. **Zero PII in Repository**: Real candidate PDFs and extracted evidence graphs are never committed to Git. All unit tests use synthetic fixtures (`Alex Rivera`).

## Linux / Cloud Run Font Parity

The base executive layout uses Calibri metrics. In Linux Docker images (Cloud Run), install `fonts-crosextra-carlito` (`Carlito` is metric-identical to `Calibri`):

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends fonts-crosextra-carlito && rm -rf /var/lib/apt/lists/*
```

`CVPdfRenderer` automatically detects `Calibri` (Windows) or `Carlito` (Linux) and falls back cleanly to standard `Helvetica` if neither is installed.

## Running Tests

```bash
uv run --extra dev pytest -v
```
