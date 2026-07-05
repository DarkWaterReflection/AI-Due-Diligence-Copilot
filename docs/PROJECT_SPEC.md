# AI Due Diligence Copilot — Project Specification

> Canonical project specification. Stored in AgentDB (namespace `project`, key `ai-dd-copilot/spec`).
> Swarm: `swarm-1783233887368-80wl39` (hierarchical, max 15 agents).

## Objective

Production-grade AI Due Diligence Copilot that automates investment due diligence:
ingest an entire virtual data room and produce a structured investment recommendation
with complete source attribution. Target users: VC, PE, IB, CorpDev, Strategy Consulting.
Not a chatbot — an evidence-based investment analysis platform ("ChatGPT for Investment
Due Diligence" UX).

## Supported Documents

Pitch decks (PDF/PPTX), financial statements (income, balance sheet, cash flow),
customer interviews, board decks, data room docs, product docs, market research,
cap tables, legal documents, commercial agreements, technical documentation,
CSV, Excel, DOCX, Markdown.

## Document Processing

OCR (when required), parsing, metadata extraction, entity extraction, table extraction,
financial metric extraction, image extraction, duplicate detection, version tracking,
cross-document linking.

## RAG Pipeline

Production-grade RAG: hybrid retrieval (BM25 + dense), metadata filtering, semantic
search, citation generation, source attribution, retrieval quality evaluation.
Document engineering decisions for chunking strategy, embedding model, vector DB,
retrieval optimization (see ADR).

## Financial Analysis

Auto-extract: Revenue, Growth, Gross Margin, EBITDA, Burn Rate, Cash Runway, CAC, LTV,
ARR, MRR, Revenue Concentration, Customer Churn, Headcount Growth, Capital Raised,
Valuation History, Funding Rounds. Produce financial trend analysis.

## Risk Analysis

Identify: Market, Financial, Competitive, Operational, Execution, Regulatory,
Technology, Cybersecurity, Customer Concentration, Supplier Concentration, Founder,
Talent, Liquidity risks. Severity: Low / Moderate / High / Critical. Every assessment
must carry supporting evidence (citations).

## Missing Information Detection

Missing KPIs, financial statements, customer metrics, legal docs, product info,
market validation, governance info. Output: prioritized diligence request list.

## LLM Analysis

Executive Summary, Business Overview, Investment Highlights, SWOT, Business Model
Assessment, Market Opportunity, Competitive Landscape, Customer Analysis, Technology
Assessment, Financial Analysis, Risk Assessment, Open Questions, Investment
Recommendation, Confidence Score. Every conclusion cites evidence. Distinguish:
Verified facts / Reasonable inferences / Open assumptions.

## Interactive Chat

Conversational interface over the data room. Example queries: biggest investment
risks; summarize customer feedback; revenue growth vs hiring consistency; unsupported
assumptions; additional diligence recommendations. All responses cite source documents.

## Report Generation

Investment Committee report with 13 sections: Executive Summary, Company Overview,
Financial Overview, Market Analysis, Customer Analysis, Technology Assessment, SWOT,
Key Risks, Missing Information, Recommended Follow-up Questions, Investment
Recommendation, Confidence Assessment, Appendix. Export: PDF, Markdown, HTML.

## Backend (FastAPI)

Endpoints: POST /upload, POST /chat, POST /analyze, GET /report/{id},
POST /export/pdf, GET /health, GET /metrics.

## Frontend (React)

Multi-document upload, document explorer, chat interface, evidence viewer, risk
dashboard, financial dashboard, due diligence checklist, generated questions,
investment report preview, PDF export.

## Observability

Track: processing time, retrieval latency, LLM latency, token usage, estimated cost,
risk distribution, evidence coverage, confidence scores.

## Deployment

Docker containers. Frontend → Vercel. Backend → Google Cloud Run or Azure Container
Apps. Vector DB → Qdrant Cloud or PostgreSQL + pgvector. Deliver: Dockerfile,
docker-compose.yml, GitHub Actions CI/CD, deployment documentation.

## Architecture Decision Record

Document: vector DB choice, embedding model, chunking strategy, FastAPI, React, LLM
provider, trade-offs, cost analysis, scalability, security, future improvements.

## Testing

Unit, integration, API, RAG evaluation, document processing tests, financial
extraction validation, end-to-end tests.

## Deliverables

System architecture, folder structure, multi-agent implementation plan, FastAPI
backend, React frontend, RAG implementation, financial analysis engine, risk analysis
engine, report generation module, CI/CD pipeline, deployment guide, testing strategy,
ADR, production-ready source code.

## Quality Bar

Production readiness, explainability, evidence-based reasoning, auditability,
modular architecture (files < 500 lines), input validation at system boundaries,
enterprise engineering standards.

## Agent Roster (13)

| # | Agent name | Responsibility | Owned paths |
|---|-----------|----------------|-------------|
| 1 | architect | System architecture, folder scaffold, shared Pydantic models, service interfaces, ADR skeleton | `docs/ARCHITECTURE.md`, `backend/app/models/`, `backend/app/services/interfaces.py`, scaffold |
| 2 | backend-api | FastAPI app, routes, config, persistence, observability middleware | `backend/app/main.py`, `backend/app/api/`, `backend/app/core/`, `backend/app/db/` |
| 3 | frontend | React app (all UI features) | `frontend/` |
| 4 | doc-processing | Ingestion pipeline orchestration, metadata, entities, dedup, versioning, cross-linking | `backend/app/services/ingestion/` (except `parsers/`) |
| 5 | ocr-parsing | Format parsers (PDF, PPTX, DOCX, XLSX, CSV, MD), OCR, table/image extraction | `backend/app/services/ingestion/parsers/` |
| 6 | financial-analysis | Financial metric extraction + trend analysis | `backend/app/services/financial/` |
| 7 | llm-reasoning | LLM provider client, prompt library, analysis section generation, fact/inference/assumption labeling, confidence scoring | `backend/app/services/llm/` |
| 8 | risk-analysis | Risk engine + missing-information detection + diligence question generation | `backend/app/services/risk/`, `backend/app/services/missing_info/` |
| 9 | rag-search | Chunking, embeddings, vector store, hybrid retrieval, citations, retrieval eval | `backend/app/services/rag/` |
| 10 | report-generation | IC report assembly + PDF/MD/HTML export | `backend/app/services/report/` |
| 11 | testing-qa | Unit/integration/API/E2E tests, RAG eval harness, financial extraction validation | `backend/tests/`, `frontend/src/__tests__/` |
| 12 | devops | Dockerfiles, docker-compose, GitHub Actions, deployment guide | `Dockerfile*`, `docker-compose.yml`, `.github/`, `docs/DEPLOYMENT.md` |
| 13 | documentation | ADR completion, README, testing strategy doc | `docs/`, `README.md` |

## Coordination Rules

- Agents own disjoint paths (table above); never edit outside owned paths.
- `backend/requirements.txt` is owned by architect; other agents report missing deps
  in their final message instead of editing it.
- Store outputs/decisions in AgentDB:
  `npx ruflo@latest memory store --namespace patterns --key "<agent>/<topic>" --value "<summary>"`.
- Phases: Phase 0 (swarm + memory init) and Phase 1 (architecture) run first;
  Phase 2 (parallel implementation) starts from architect's contracts;
  Phase 3 (testing + integration) closes.
