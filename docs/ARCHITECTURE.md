# AI Due Diligence Copilot — System Architecture

> Companion to `docs/PROJECT_SPEC.md` and `docs/ADR.md`. Authored by the
> architect agent; the data contracts referenced here live in
> `backend/app/models/` and `backend/app/services/interfaces.py`.

## 1. Overview

An evidence-based investment analysis platform that ingests an entire virtual
data room and produces a structured, fully-cited investment recommendation.
The system is a modular FastAPI backend behind a React frontend, with a
production-grade RAG core and an LLM reasoning layer (Anthropic Claude). Every
factual output is traceable to a source document via a `Citation`.

Design principles: **explainability** (every claim labeled and cited),
**auditability** (provenance preserved end-to-end), **modularity** (services
behind abstract interfaces, files < 500 lines), and **input validation at
system boundaries** (Pydantic v2 at the API and parser edges).

## 2. Component Diagram

```mermaid
flowchart TB
    subgraph FE[Frontend — React / Vercel]
        UP[Upload & Doc Explorer]
        CH[Chat + Evidence Viewer]
        DASH[Risk / Financial Dashboards]
        REP[Report Preview & Export]
    end

    subgraph API[FastAPI Backend]
        R[API Routes\n/upload /chat /analyze\n/report /export /health /metrics]
        MW[Observability Middleware\ntiming · tokens · cost]
        CORE[Core: config · logging · errors]
    end

    subgraph SVC[Service Layer — behind interfaces.py]
        ING[Ingestion Pipeline]
        PAR[Format Parsers + OCR]
        RAG[RAG Service\nchunk · embed · hybrid retrieve]
        FIN[Financial Analyzer]
        LLM[LLM Reasoning\nsections · chat · labeling]
        RISK[Risk Analyzer]
        MISS[Missing-Info Detector]
        RPT[Report Generator + Exporters]
    end

    subgraph DATA[Stores]
        VDB[(Qdrant\nvector + payload)]
        BM[(BM25 index\nin-process)]
        DB[(SQLite/SQLAlchemy\nmetadata · sessions · versions)]
        FS[(Object/File store\nraw docs · exports)]
    end

    CLAUDE[[Anthropic Claude API]]

    FE <--> R
    R --> MW --> CORE
    R --> ING & RAG & FIN & LLM & RISK & MISS & RPT
    ING --> PAR
    ING --> RAG
    RAG --> VDB & BM
    ING --> DB & FS
    LLM --> CLAUDE
    FIN --> LLM
    RISK --> LLM
    MISS --> LLM
    RPT --> RAG
```

## 3. Data Flow

`upload → parse → ingest → index → analyze → report`

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant ING as Ingestion
    participant PAR as Parser
    participant RAG as RAG
    participant AN as Analysis (LLM/Fin/Risk/Miss)
    participant RPT as Report

    U->>API: POST /upload (files)
    API->>ING: ingest_batch(files, session)
    ING->>PAR: parse(bytes) -> ParsedDocument
    ING->>ING: metadata · entities · dedup · version · cross-link
    ING->>RAG: chunk() + index(chunks)
    RAG-->>ING: indexed count
    API-->>U: UploadResponse (document_ids)

    U->>API: POST /analyze (session)
    API->>RAG: hybrid_search per section/topic
    RAG-->>AN: RetrievalResult[] (+Citations)
    AN->>AN: metrics · risks · gaps · sections · recommendation
    AN-->>API: FullAnalysis
    API->>RPT: generate(FullAnalysis) -> InvestmentReport
    API-->>U: AnalyzeResponse (analysis + report_id + usage)

    U->>API: GET /report/{id} · POST /export/pdf
    API->>RPT: export(report, fmt)
    RPT-->>U: PDF / MD / HTML
```

Chat (`POST /chat`) is a shortcut over the same retrieval core: `hybrid_search`
→ `LLMService.answer_question` → grounded `ChatResponse` with citations.

## 4. Module Responsibilities

| Module | Path | Responsibility | Interface |
|--------|------|----------------|-----------|
| API layer | `app/api/`, `app/main.py` | Routing, request validation, DI wiring, error envelope | — |
| Core | `app/core/` | Settings (pydantic-settings), logging, cost tables, exceptions | — |
| Persistence | `app/db/` | SQLAlchemy models, session/metadata/version store | — |
| Parsers | `services/ingestion/parsers/` | Per-format parsing + OCR + table/image extraction | `DocumentParser` |
| Ingestion | `services/ingestion/` | Orchestration, metadata, entities, dedup, versioning, linking | `IngestionPipeline` |
| RAG | `services/rag/` | Chunking, embeddings, vector + BM25 stores, hybrid retrieval, eval | `RAGService` |
| Financial | `services/financial/` | Metric extraction + trend analysis | `FinancialAnalyzer` |
| LLM | `services/llm/` | Claude client, prompt library, section generation, evidence labeling, confidence | `LLMService` |
| Risk | `services/risk/` | 13-category risk assessment with evidence | `RiskAnalyzer` |
| Missing info | `services/missing_info/` | Gap detection + diligence question generation | `MissingInfoDetector` |
| Report | `services/report/` | 13-section IC report assembly + PDF/MD/HTML export | `ReportGenerator`, `ReportExporter` |

Models (`app/models/`) are the shared vocabulary all modules speak; interfaces
(`services/interfaces.py`) are the binding method contracts.

## 5. API Surface

| Method | Path | Request | Response |
|--------|------|---------|----------|
| POST | `/upload` | multipart files (+ session) | `UploadResponse` |
| POST | `/chat` | `ChatRequest` | `ChatResponse` |
| POST | `/analyze` | `AnalyzeRequest` | `AnalyzeResponse` |
| GET | `/report/{id}` | — | `ReportResponse` |
| POST | `/export/{format}` | `ExportRequest` | `ExportResponse` |
| GET | `/health` | — | `HealthResponse` |
| GET | `/metrics` | — | `MetricsResponse` |

All bodies are Pydantic v2 models from `app/models/api.py`. Validation failures
return an `ErrorResponse` envelope.

## 6. Observability Design

An ASGI middleware wraps every request to capture processing time; service
calls thread a `UsageStats` object so LLM token counts, estimated cost and
latency accumulate per analysis run. `GET /metrics` (`MetricsResponse`) exposes
rollups: documents processed, average processing / retrieval / LLM latency,
total tokens, estimated cost, risk severity distribution, evidence coverage
(fraction of claims carrying citations), and average confidence score. Cost is
computed from a per-model price table in `app/core/`. Structured JSON logging
carries a request/session correlation id.

## 7. Deployment Topology

- **Frontend** — static React build on Vercel.
- **Backend** — Docker container on Google Cloud Run (or Azure Container Apps);
  stateless, horizontally scalable; secrets (Anthropic key, Qdrant URL) via
  environment.
- **Vector DB** — Qdrant Cloud in production; embedded in-memory Qdrant for
  local/dev and CI (see ADR-001).
- **Metadata store** — SQLite (aiosqlite) for single-node/dev; swappable to
  managed Postgres via SQLAlchemy for scale.
- **Object store** — local filesystem in dev; cloud bucket for raw documents
  and generated exports in production.
- **CI/CD** — GitHub Actions: lint + tests + build + container publish + deploy.

```mermaid
flowchart LR
    User --> Vercel[Vercel: React]
    Vercel -->|HTTPS| CR[Cloud Run: FastAPI container]
    CR --> QC[(Qdrant Cloud)]
    CR --> PG[(SQLite / Postgres)]
    CR --> Bucket[(Object store)]
    CR -->|API| Claude[[Anthropic Claude]]
```

## 8. Cross-Cutting Concerns

- **Security** — API-key/session auth at the edge, no secrets in code, input
  validation on every boundary, PII-aware logging.
- **Failure isolation** — vector store falls back to in-memory; LLM calls use
  retry/backoff (`tenacity`); a failed parser degrades one document, not the batch.
- **Testability** — services depend on interfaces, enabling fakes/mocks; RAG
  ships an evaluation harness (`RAGService.evaluate`).
