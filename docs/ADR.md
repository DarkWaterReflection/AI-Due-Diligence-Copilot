# Architecture Decision Record — AI Due Diligence Copilot

> Skeleton authored by the architect agent with chosen positions. The
> documentation agent expands rationale, cost analysis and future work.
> Status legend: **Accepted** (binding for implementation) · Proposed · Superseded.

Format per entry: Context · Decision · Alternatives · Consequences.

---

## ADR-001 — Vector database: Qdrant with in-memory fallback

- **Status:** Accepted
- **Context:** Need production-grade vector search with metadata filtering and
  payload storage for citations; must also run in CI/local without external
  services.
- **Decision:** Use **Qdrant**. Production points at Qdrant Cloud; dev/CI uses
  the embedded in-memory Qdrant client (`:memory:`) behind the same
  `RAGService` interface. Chunk payloads carry document/page/section so any hit
  reconstructs a `Citation`.
- **Alternatives:** PostgreSQL + `pgvector` (fewer moving parts if Postgres is
  already the metadata store, but weaker hybrid/filtering ergonomics and slower
  to stand up in CI); FAISS (no payloads/filtering); Pinecone/Weaviate (SaaS
  lock-in).
- **Consequences:** One extra service in prod; identical code path across
  environments; easy horizontal scaling. pgvector remains a documented
  migration option since the metadata store is already SQLAlchemy.

## ADR-002 — Embedding model: fastembed BGE-small-en-v1.5

- **Status:** Accepted
- **Context:** Need dense embeddings without a heavy Torch/CUDA dependency on
  Windows and small cloud containers.
- **Decision:** Use **fastembed** (ONNX runtime) with `BAAI/bge-small-en-v1.5`
  (384-dim). CPU-friendly, no Torch, fast cold start, strong retrieval quality
  for its size.
- **Alternatives:** OpenAI/Voyage embedding APIs (per-call cost, network
  dependency, data-egress concerns); sentence-transformers + Torch (large image,
  slow install on Windows); bge-base/large (higher quality, larger footprint —
  documented upgrade path).
- **Consequences:** Zero-GPU deployment; deterministic local runs; 384-dim
  index. Model is swappable behind `RAGService`.

## ADR-003 — Chunking: structure-aware, ~512 tokens, 15% overlap

- **Status:** Accepted
- **Context:** Source documents are heterogeneous (slides, statements, tables,
  interviews); citations must map back to a precise page/slide/section.
- **Decision:** **Structure-aware chunking**: split per page/slide and by
  section boundaries; keep tables intact as single chunks (rendered to markdown);
  target ~512 tokens with ~15% overlap for prose. Each `Chunk` records
  `document_id`, page/slide, section and index so it converts directly to a
  `Citation`.
- **Alternatives:** Fixed-size character chunking (breaks tables, loses
  provenance); semantic/recursive splitting only (good for prose, poor for
  financial tables); whole-document (exceeds context, dilutes retrieval).
- **Consequences:** Higher-fidelity citations and table retrieval; slightly more
  chunks than naive splitting; chunker must understand parser output structure.

## ADR-004 — Retrieval: hybrid dense + BM25 fusion

- **Status:** Accepted
- **Context:** Financial/legal queries mix exact terms (metric names, entities)
  with semantic intent.
- **Decision:** **Hybrid retrieval** — dense (Qdrant) + lexical (`rank-bm25`),
  fused (rank/score normalization) via `RAGService.hybrid_search`. Metadata
  filtering by document type/session supported. Ship `evaluate()` for hit-rate/
  MRR measurement.
- **Alternatives:** Dense-only (misses exact identifiers); lexical-only (misses
  paraphrase); reranker cross-encoder (quality gain, latency/dependency cost —
  future work).
- **Consequences:** Better recall on mixed queries; BM25 index held in-process
  per session.

## ADR-005 — Backend framework: FastAPI

- **Status:** Accepted
- **Context:** Async I/O-bound workload (parsing, retrieval, LLM), need typed
  request/response and OpenAPI.
- **Decision:** **FastAPI** with async endpoints and Pydantic v2 models.
- **Alternatives:** Flask (sync, manual validation); Django (heavier than
  needed); Node/Express (splits the Python ML/parsing stack).
- **Consequences:** First-class async, auto docs, validation at the boundary;
  aligns with the async service interfaces.

## ADR-006 — Frontend: React

- **Status:** Accepted
- **Context:** Rich interactive UI: multi-upload, explorer, chat, evidence
  viewer, dashboards, report preview/export.
- **Decision:** **React** SPA deployed to Vercel; talks to the FastAPI JSON API.
- **Alternatives:** Next.js SSR (overkill for an authenticated app UI); Vue/
  Svelte (smaller ecosystem for this team).
- **Consequences:** Large component ecosystem; static hosting; clean API split.

## ADR-007 — LLM provider: Anthropic Claude

- **Status:** Accepted
- **Context:** Need strong long-context reasoning, structured output, and
  faithful, citation-grounded generation for high-stakes analysis.
- **Decision:** **Anthropic Claude** via the official SDK behind `LLMService`,
  which threads `UsageStats` (tokens/cost/latency) through every call. Prompts
  enforce the verified-fact / reasonable-inference / open-assumption labeling.
- **Alternatives:** OpenAI GPT; open-weights (Llama/Mistral) self-hosted (infra
  burden). Provider is isolated behind the interface for swappability.
- **Consequences:** Per-token cost tracked and exposed via `/metrics`; provider
  swap is a single-module change.

---

## ADR-008 — Persistence: SQLAlchemy + SQLite (dev) / Postgres (prod)

- **Status:** Accepted
- **Decision:** SQLAlchemy 2.x with `aiosqlite` for dev/single-node metadata,
  sessions and document versions; swappable to managed Postgres for scale.

## Trade-offs, Cost, Scalability, Security (stubs — documentation agent)

- **Trade-offs:** _TODO_ — latency vs. quality (reranking, larger embeddings),
  managed vs. self-hosted vector DB, inline vs. object-store exports.
- **Cost analysis:** _TODO_ — LLM token cost per analysis (from `/metrics`),
  embedding compute (amortized, local), Qdrant Cloud tier, Cloud Run egress.
- **Scalability:** _TODO_ — stateless backend horizontal scaling, per-session
  BM25 memory, vector index sharding, batch ingestion throughput.
- **Security:** _TODO_ — secret management, tenant/session isolation of data
  rooms, PII handling and redaction in logs, auth model.
- **Future improvements:** _TODO_ — cross-encoder reranking, larger embedding
  model, streaming responses, multi-tenant isolation, human-in-the-loop review.
