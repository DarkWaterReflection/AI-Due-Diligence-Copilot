<p align="center">
  <img src="assets/banner.svg" alt="AI Due Diligence Copilot" width="100%" />
</p>

<h1 align="center">AI Due Diligence Copilot</h1>

<p align="center">
  <b>Feed it a data room. Get back an evidence-cited investment recommendation.</b><br/>
  An auditable due-diligence engine for VC, PE, IB, and corporate development teams — not a chatbot.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-25%20passing-2ea44f?logo=pytest&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="Runs offline" src="https://img.shields.io/badge/runs%20offline-yes-8a5cf6">
</p>

<p align="center">
  <a href="#-quick-start">Quick Start</a> &nbsp;·&nbsp;
  <a href="#-add-your-api-key">Add Your API Key</a> &nbsp;·&nbsp;
  <a href="#-how-it-works">How It Works</a> &nbsp;·&nbsp;
  <a href="#-api">API</a> &nbsp;·&nbsp;
  <a href="#-architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#-testing">Testing</a>
</p>

---

## ⚡ TL;DR

```bash
git clone https://github.com/DarkWaterReflection/AI-Due-Diligence-Copilot.git
cd AI-Due-Diligence-Copilot

# Terminal 1 — backend  (http://localhost:8000)
cd backend && python -m venv .venv && .venv/Scripts/activate   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt && uvicorn app.main:app --reload

# Terminal 2 — frontend (http://localhost:5173)
cd frontend && npm install && npm run dev
```

Open **http://localhost:5173**, drop in the included [`sample_data/`](sample_data) file, and click **Run analysis**. It works **with no API key** (offline mock) — [add your Anthropic key](#-add-your-api-key) for real Claude-quality analysis.

---

## 💡 Why it matters

Due diligence means reading hundreds of documents — pitch decks, financials, cap tables, contracts, customer calls — and forming a defensible view under time pressure. Analysts drown in PDFs; the reasoning is hard to audit; and generic AI tools hallucinate confident answers with no sources.

**AI Due Diligence Copilot fixes the trust problem.** Every number, risk, and conclusion is traced back to the exact source passage and labeled by how much you should trust it:

| 🟢 Verified Fact | 🔵 Reasonable Inference | 🟡 Open Assumption |
|---|---|---|
| Directly supported by cited source text | Defensibly derived from evidence | Asserted without direct support — flagged for diligence |

The result is analysis an investment committee can actually **audit**, not just read.

---

## ✨ What it does

| | Capability |
|---|---|
| 📥 **Ingest anything** | PDF, PPTX, DOCX, XLSX, CSV, Markdown, images — with OCR, table extraction, entity extraction, dedup, version tracking & cross-document linking |
| 🔎 **Hybrid RAG** | Dense embeddings **+** BM25 with reciprocal-rank fusion, metadata filtering, citation generation & retrieval-quality evaluation |
| 📊 **Financial analysis** | Auto-extracts revenue, growth, margins, EBITDA, burn, runway, CAC/LTV, ARR/MRR, concentration, churn, headcount, capital raised, valuation history & rounds — each with a provenance citation, plus trend analysis |
| ⚠️ **Risk engine** | 13 categories (market, financial, competitive, operational, execution, regulatory, technology, cybersecurity, customer & supplier concentration, founder, talent, liquidity) scored Low → Critical, every finding backed by evidence |
| 🧩 **Gap detection** | Flags missing KPIs, statements, legal docs & governance info → prioritized diligence request list |
| 🧠 **LLM analysis** | 12 narrative sections + a confidence-scored recommendation, every claim citing evidence and labeled by epistemic status |
| 📄 **IC report** | 13-section Investment Committee report, exportable to **PDF · Markdown · HTML** |
| 💬 **Grounded chat** | Ask questions over the data room; every answer cites its sources |
| 📈 **Observability** | Latency, token usage, estimated cost, risk distribution, evidence coverage & confidence — all at `GET /metrics` |

---

## 🖥️ The interface

A single-page workspace organized by workflow stage — **Data Room** → **Analysis** → **Report** — with a shared evidence drawer that opens from any citation, on any tab.

```
┌──────────────┬───────────────────────────────────────────────────────────┐
│  DD Copilot  │  Financials                              ● Backend online   │
│              ├───────────────────────────────────────────────────────────┤
│ DATA ROOM    │   Revenue ↑133%    Gross Margin 72%    Runway 20 mo         │
│  Upload      │   ┌───────────────┐  ┌───────────────┐  ┌───────────────┐   │
│  Documents   │   │ ▁▂▃▅▆█ ARR    │  │ Burn  $320k/mo│  │ NRR   118%    │   │
│  Chat        │   └───────────────┘  └───────────────┘  └───────────────┘   │
│ ANALYSIS     │                                                             │
│  Financials ◀│   Every figure → click the citation chip → source passage   │
│  Risks       │                                                             │
│  Checklist   │   [ Verified Fact ]  [ Reasonable Inference ]  [ Assumption]│
│  Questions   │                                                             │
│ REPORT       │                                                             │
│  Report      │                                                             │
│  Metrics     │                                                             │
└──────────────┴───────────────────────────────────────────────────────────┘
```

Dark and light themes included. Charts via Recharts; no heavy UI kit.

---

## 🔧 How it works

```mermaid
flowchart LR
    A[📁 Upload<br/>data room] --> B[🧾 Parse & OCR<br/>tables, entities]
    B --> C[✂️ Chunk &<br/>index]
    C --> D[(🔎 Hybrid RAG<br/>dense + BM25)]
    D --> E[📊 Financial<br/>extraction]
    D --> F[⚠️ Risk<br/>assessment]
    D --> G[🧩 Gap<br/>detection]
    D --> H[🧠 Section<br/>generation]
    E --> I[📄 13-section<br/>IC Report]
    F --> I
    G --> I
    H --> I
    I --> J[⬇️ Export<br/>PDF · MD · HTML]
    style A fill:#4f7cff,color:#fff
    style D fill:#171d2b,color:#e6eaf2,stroke:#4f7cff
    style I fill:#35c98a,color:#052e1b
    style J fill:#a880ff,color:#1a0e2e
```

Every arrow into the report carries **citations** forward, so the final document is fully traceable to source.

---

## 🚀 Quick Start

**Prerequisites:** Python **3.11+** and Node **18+**.

### 1️⃣ Backend → http://localhost:8000

<details open>
<summary><b>Windows (PowerShell)</b></summary>

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # optional — safe defaults included
uvicorn app.main:app --reload
```
</details>

<details>
<summary><b>macOS / Linux</b></summary>

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional — safe defaults included
uvicorn app.main:app --reload
```
</details>

Interactive API docs are then live at **http://localhost:8000/docs**.

### 2️⃣ Frontend → http://localhost:5173

```bash
cd frontend
npm install
npm run dev
```

The dev server proxies `/api` to the backend automatically — no CORS setup needed.

### 3️⃣ Try it

Open **http://localhost:5173** → **Upload** → drop in [`sample_data/acme_robotics_dataroom.md`](sample_data/acme_robotics_dataroom.md) → go to **Financials / Risks / Report** and click **Run analysis**.

> 💡 **No API key? It still runs.** Without a key the app uses a deterministic **offline MockLLM**, so every pipeline — parsing, extraction, retrieval, risk scoring, export — works end-to-end. Only the narrative *prose* is placeholder until you add a key below.

---

## 🔑 Add Your API Key

> [!IMPORTANT]
> The app runs **fully offline** with no key. To get **real Claude-powered analysis**, add your Anthropic API key. **Never commit your key** — it goes in `.env`, which is git-ignored.

**3 steps:**

1. Get a key → **https://console.anthropic.com/settings/keys**
2. In the `backend/` folder, copy the template and open your new `.env` file:
   ```bash
   cd backend
   cp .env.example .env      # Windows: copy .env.example .env
   ```
3. Paste your key on this line in **`backend/.env`**, then restart the backend:

   ```ini
   # 👇 PASTE YOUR KEY HERE
   ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   ANTHROPIC_MODEL=claude-sonnet-5
   ```

That's it. `GET /health` will flip from `degraded` to `ok`, and analysis will use Claude.

<sub>📍 The key is consumed in <a href="backend/app/core/config.py"><code>backend/app/core/config.py</code></a> (the <code>anthropic_api_key</code> setting) — but you should <b>never</b> hard-code it there. Always use <code>.env</code>.</sub>

---

## 🌐 API

Base URL `http://localhost:8000` · full OpenAPI at `/docs`.

| Method | Endpoint | Purpose |
|:---:|---|---|
| `POST` | `/upload` | Ingest one or more data-room documents |
| `POST` | `/chat` | Ask a question grounded in the data room |
| `POST` | `/analyze` | Run the full due-diligence analysis |
| `GET` | `/report/{id}` | Fetch a generated Investment Committee report |
| `POST` | `/export/pdf` | Export a report (`pdf` · `markdown` · `html`) |
| `GET` | `/health` | Liveness + per-service readiness |
| `GET` | `/metrics` | Observability snapshot (latency, tokens, cost…) |

---

## 🏛️ Architecture

```mermaid
flowchart TB
    subgraph FE["🖥️ Frontend — React + Vite + TS"]
        UI["Upload · Explorer · Chat · Dashboards · Report · Export"]
    end
    subgraph BE["⚙️ Backend — FastAPI"]
        API["api/ · 7 REST endpoints"]
        subgraph SVC["services/ (built against abstract contracts)"]
            ING["ingestion/<br/>parsers · dedup · linking"]
            RAG["rag/<br/>chunking · embeddings · hybrid search"]
            FIN["financial/<br/>metrics · trends"]
            LLM["llm/<br/>Anthropic + MockLLM · sections · chat"]
            RISK["risk/ + missing_info/<br/>13-cat engine · gaps"]
            REP["report/<br/>assembly · PDF/MD/HTML"]
        end
        CORE["core/ · config · DI container · observability"]
        DB[("db/ · async SQLAlchemy")]
    end
    UI -->|"/api (proxied)"| API
    API --> SVC
    SVC --> CORE
    API --> DB
    LLM -. "ANTHROPIC_API_KEY?" .-> KEY{{"Claude API<br/>or offline MockLLM"}}
    RAG -. "QDRANT_URL?" .-> VEC{{"Qdrant<br/>or in-memory"}}
    style FE fill:#121722,color:#e6eaf2,stroke:#4f7cff
    style BE fill:#0e131d,color:#e6eaf2,stroke:#33405a
    style SVC fill:#171d2b,color:#c9d3e6,stroke:#232c3d
```

Services are wired lazily through a dependency-injection container, so a partially available service tree still boots and reports its own health. Design decisions, trade-offs, and cost analysis live in **[`docs/ADR.md`](docs/ADR.md)** and **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)**.

### Graceful degradation by design

| If missing… | The app… |
|---|---|
| `ANTHROPIC_API_KEY` | uses a deterministic **MockLLM** (offline, no network) |
| `QDRANT_URL` | uses an **in-memory** vector store |
| `fastembed` package | falls back to a **hashing embedder** |
| Tesseract binary | skips OCR, continues on extractable text |

---

## 🧪 Testing

```bash
# Backend — unit + API + end-to-end (offline, deterministic)
cd backend && pytest                 # 19 tests

# Frontend — unit tests
cd frontend && npm test              # 6 tests

# Frontend — typecheck + production build
npm run build
```

---

## 🧰 Tech Stack

**Backend** — FastAPI · Pydantic v2 · SQLAlchemy (async) · Anthropic SDK · Qdrant · fastembed (BGE-small) · rank-bm25 · pdfplumber / python-pptx / python-docx / openpyxl · ReportLab · tiktoken
**Frontend** — React 18 · Vite · TypeScript (strict) · Recharts
**Tooling** — pytest · vitest · Docker · GitHub Actions

---

## 📁 Project structure

```
AI-Due-Diligence-Copilot/
├── backend/          FastAPI service, analysis engines, tests
│   ├── app/
│   │   ├── api/      7 REST endpoints
│   │   ├── services/ ingestion · rag · financial · llm · risk · report
│   │   ├── core/     config · DI container · observability
│   │   ├── models/   Pydantic domain models
│   │   └── main.py   ASGI entrypoint (app.main:app)
│   └── tests/
├── frontend/         React SPA
│   └── src/          components · store · api client
├── sample_data/      example data room to try instantly
├── docs/             ARCHITECTURE · ADR · DEPLOYMENT · PROJECT_SPEC
├── .github/          CI (lint/test/build) + deploy workflows
└── docker-compose.yml
```

---

## ☁️ Deployment

Containerized and CI-ready. Frontend → Vercel/static host · Backend → Google Cloud Run or Azure Container Apps · Vector DB → Qdrant Cloud (or in-memory / pgvector). See **[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)**, the root [`docker-compose.yml`](docker-compose.yml), and [`.github/workflows/`](.github/workflows).

---

## 📜 License & disclaimer

Released under the **MIT License**. This tool assists analysis; it does **not** provide investment advice. All outputs should be reviewed by a qualified professional before any investment decision.

<p align="center"><sub>Built as a production-grade, evidence-first alternative to "ChatGPT for due diligence."</sub></p>
