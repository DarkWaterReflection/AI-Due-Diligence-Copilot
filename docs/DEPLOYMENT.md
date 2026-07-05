# Deployment Guide — AI Due Diligence Copilot

This guide covers running the system locally and deploying it to production.

**Topology:** React frontend (Vercel) → FastAPI backend (Cloud Run or Azure
Container Apps) → Qdrant (Cloud) + SQLite/Postgres + Anthropic Claude API.

```
Browser ──HTTPS──▶ Vercel (static React)
                      │  fetch VITE_API_URL
                      ▼
                 Cloud Run (FastAPI container)
                   ├── Qdrant Cloud (vectors)
                   ├── SQLite / Cloud SQL Postgres (metadata)
                   └── Anthropic Claude API
```

Artifacts referenced here: `backend/Dockerfile`, `frontend/Dockerfile`,
`frontend/nginx.conf`, `docker-compose.yml`, `.env.example`,
`.github/workflows/ci.yml`, `.github/workflows/deploy.yml`.

---

## 1. Prerequisites

| Tool | Version | Needed for |
|------|---------|------------|
| Python | 3.11+ | Backend |
| Node.js | 20+ | Frontend |
| Docker + Compose v2 | recent | Container workflow |
| Tesseract OCR | any | OCR of scanned PDFs/images (local backend only) |
| An Anthropic API key | — | LLM analysis/chat |

The only hard external dependency is an **Anthropic API key**. Qdrant is
optional locally (the backend falls back to an in-memory vector store when
`QDRANT_URL` is empty), but recommended for realistic testing.

---

## 2. Local development

### 2a. Native (venv + Vite dev server)

Backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env           # then edit .env, set ANTHROPIC_API_KEY
uvicorn app.main:app --reload --port 8000
```

The first analysis call downloads the fastembed embedding model
(`BAAI/bge-small-en-v1.5`, ~130MB) into the local cache — expect a one-time
delay. Leave `QDRANT_URL` empty for the in-memory store, or run Qdrant via
Docker (`docker run -p 6333:6333 qdrant/qdrant`).

Frontend (separate terminal):

```bash
cd frontend
npm install
npm run dev                       # Vite dev server on http://localhost:5173
```

The Vite dev server proxies `/api` to `http://localhost:8000` (see
`vite.config.ts`), so no CORS setup is needed. Override the backend target with
`VITE_API_URL` if the backend runs elsewhere.

### 2b. Docker Compose (full stack)

```bash
cp .env.example .env              # set ANTHROPIC_API_KEY (required)
docker compose up --build
```

Services:

| Service | URL | Notes |
|---------|-----|-------|
| frontend | http://localhost:3000 | nginx serving the built SPA |
| backend | http://localhost:8000 | FastAPI; `/health`, `/metrics` |
| qdrant | http://localhost:6333 | dashboard at `/dashboard` |

`depends_on` uses healthchecks, so the backend waits for Qdrant to be ready and
the frontend waits for the backend. The SQLite DB and the fastembed model cache
persist in named volumes (`backend_data`, `fastembed_cache`) across restarts.

---

## 3. Production deployment

### 3a. Frontend → Vercel

The frontend deploys via **Vercel's Git integration** (no CI job in this repo).

1. Import the repo in Vercel; set **Root Directory** to `frontend`.
2. Framework preset: **Vite**. Build command `npm run build`, output `dist`
   (auto-detected).
3. Add an environment variable **`VITE_API_URL`** = your backend's public URL,
   e.g. `https://dd-copilot-backend-xxxx.a.run.app`. This is inlined at build
   time, so a redeploy is required whenever it changes.
4. Every push to `main` triggers a production deploy; PRs get preview URLs.

> Because `VITE_API_URL` is absolute in this setup, the browser calls Cloud Run
> directly (cross-origin). Ensure the backend's `CORS_ORIGINS` includes the
> Vercel domain (see §5).

### 3b. Backend → Google Cloud Run (default)

Automated via `.github/workflows/deploy.yml` on published GitHub releases. It
builds the image, pushes to Artifact Registry, and deploys to Cloud Run, wiring
secrets from Secret Manager. Configure first:

**One-time GCP setup (gcloud CLI):**

```bash
# Variables
PROJECT_ID=your-project; REGION=us-central1; REPO=dd-copilot; SERVICE=dd-copilot-backend

gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com

# Artifact Registry repo for images
gcloud artifacts repositories create "$REPO" \
  --repository-format=docker --location="$REGION"

# Secrets (paste values when prompted / pipe from a file)
printf '%s' "$ANTHROPIC_API_KEY" | gcloud secrets create anthropic-api-key --data-file=-
printf '%s' "$QDRANT_URL"        | gcloud secrets create qdrant-url --data-file=-
printf '%s' "$QDRANT_API_KEY"    | gcloud secrets create qdrant-api-key --data-file=-
```

**GitHub config** (referenced by `deploy.yml`): set repository **Variables**
`GCP_PROJECT_ID`, `GCP_REGION`, `GAR_REPOSITORY`, `CLOUD_RUN_SERVICE`, and
**Secrets** `GCP_WORKLOAD_IDENTITY_PROVIDER` + `GCP_SERVICE_ACCOUNT` (keyless
OIDC, preferred) or `GCP_SA_KEY` (JSON key, fallback). Grant the deployer
service account `roles/run.admin`, `roles/artifactregistry.writer`,
`roles/iam.serviceAccountUser`, and `roles/secretmanager.secretAccessor`.

**Manual deploy alternative (gcloud CLI, no GitHub Actions):**

```bash
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO/backend:$(git rev-parse --short HEAD)"
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker build -t "$IMAGE" ./backend
docker push "$IMAGE"

gcloud run deploy "$SERVICE" \
  --image "$IMAGE" --region "$REGION" \
  --allow-unauthenticated --port 8000 \
  --cpu 1 --memory 1Gi --concurrency 8 \
  --min-instances 0 --max-instances 10 --timeout 600 \
  --set-env-vars ENVIRONMENT=production,ANTHROPIC_MODEL=claude-sonnet-5 \
  --set-secrets ANTHROPIC_API_KEY=anthropic-api-key:latest,QDRANT_URL=qdrant-url:latest,QDRANT_API_KEY=qdrant-api-key:latest
```

Cloud Run injects `PORT`; the container's `CMD` binds to it. `/health` backs the
container healthcheck and Cloud Run's readiness.

### 3c. Backend → Azure Container Apps (alternative)

```bash
RG=dd-copilot-rg; LOC=eastus; ACR=ddcopilotacr; ENVNAME=dd-copilot-env; APP=dd-copilot-backend

az group create -n "$RG" -l "$LOC"
az acr create -g "$RG" -n "$ACR" --sku Basic --admin-enabled true
az acr build -r "$ACR" -t backend:latest ./backend        # build in ACR

az containerapp env create -g "$RG" -n "$ENVNAME" -l "$LOC"
az containerapp create -g "$RG" -n "$APP" --environment "$ENVNAME" \
  --image "$ACR.azurecr.io/backend:latest" \
  --target-port 8000 --ingress external \
  --registry-server "$ACR.azurecr.io" \
  --secrets anthropic-key="$ANTHROPIC_API_KEY" qdrant-url="$QDRANT_URL" qdrant-key="$QDRANT_API_KEY" \
  --env-vars ENVIRONMENT=production ANTHROPIC_MODEL=claude-sonnet-5 \
             ANTHROPIC_API_KEY=secretref:anthropic-key \
             QDRANT_URL=secretref:qdrant-url QDRANT_API_KEY=secretref:qdrant-key \
  --min-replicas 0 --max-replicas 10
```

Container Apps scales to zero like Cloud Run; the same image works unchanged.

### 3d. Vector DB → Qdrant Cloud (production)

1. Create a free/paid cluster at <https://cloud.qdrant.io>.
2. Copy the cluster URL (e.g. `https://xxxx.qdrant.io:6333`) and an API key.
3. Store them as `QDRANT_URL` and `QDRANT_API_KEY` secrets (see §3b/§3c). The
   backend reads both from `Settings` and uses the API key automatically.

**pgvector alternative:** the architecture also supports PostgreSQL + pgvector
in place of Qdrant for teams standardizing on Postgres (single datastore for
metadata + vectors, managed via Cloud SQL / Azure Database). This requires the
`rag-search` service to select a pgvector-backed vector store; when available,
point `DATABASE_URL` at the Postgres instance (with the `vector` extension
enabled) and leave `QDRANT_URL` empty. Trade-off: simpler ops and one fewer
service, versus Qdrant's purpose-built ANN performance and payload filtering at
scale. See `docs/ADR.md` (ADR-001) for the decision rationale.

---

## 4. Secrets management

- **Never commit secrets.** `.env` is git-ignored; only `.env.example` (with
  placeholders) is tracked.
- **Local:** `.env` file loaded by pydantic-settings / Docker Compose.
- **Cloud Run:** Google Secret Manager, mapped via `--set-secrets` (values are
  never written into the revision spec or logs).
- **Azure:** Container Apps secrets referenced with `secretref:`.
- **GitHub Actions:** repository Secrets/Variables; prefer Workload Identity
  Federation (OIDC, keyless) over long-lived JSON keys.
- Rotate the Anthropic and Qdrant keys periodically; update the secret and
  redeploy (a new Cloud Run revision) to pick up changes.

---

## 5. CORS

The backend allows origins from `CORS_ORIGINS` (`app/core/config.py`, comma-
separated). Locally it defaults to the dev/compose frontend ports. **In
production, set `CORS_ORIGINS` to your Vercel domain(s)**, e.g.:

```
CORS_ORIGINS=https://dd-copilot.vercel.app,https://www.yourdomain.com
```

Add it as a Cloud Run / Container Apps env var. (Not needed when the frontend
is served same-origin behind nginx, as in Compose.)

---

## 6. Scaling notes

- **Statelessness:** the backend keeps no in-process session state that must be
  shared, so it scales horizontally. Persist vectors in Qdrant Cloud and
  metadata in managed Postgres (not container-local SQLite) for multi-instance
  production.
- **Concurrency:** Cloud Run `--concurrency 8` — analysis/chat requests are
  LLM-bound and memory-heavy (embedding model in RAM), so keep concurrency
  modest and scale out with more instances rather than up.
- **Cold starts:** `--min-instances 0` scales to zero (cheapest) but the first
  request pays container start + fastembed model load. Set `--min-instances 1`
  to keep one warm instance for latency-sensitive use (see the Dockerfile's
  optional model pre-warm to also remove the first-request download).
- **Timeouts:** full `/analyze` runs are long; Cloud Run `--timeout 600` (10
  min) and the nginx proxy timeouts (300s) are sized accordingly.
- **Memory:** 1Gi is a reasonable floor (ONNX embedding model + parsing). Bump
  to 2Gi for large data rooms / concurrent analyses.

---

## 7. Cost expectations

Rough monthly estimates for a light production workload (low, bursty traffic).
Actuals depend heavily on document volume and analysis frequency.

| Component | Service | Est. cost (USD/mo) | Driver |
|-----------|---------|--------------------|--------|
| Frontend hosting | Vercel Hobby/Pro | $0–20 | static; Pro for teams/custom domains |
| Backend compute | Cloud Run (scale-to-zero) | $5–40 | request-seconds; free tier covers light use |
| Vector DB | Qdrant Cloud | $0–25 | free 1GB tier; paid for larger corpora |
| Metadata DB | Cloud SQL Postgres (smallest) | $10–30 | optional; SQLite is $0 for single-node |
| **LLM (dominant)** | Anthropic Claude API | **usage-based** | tokens per analysis — typically the largest line item |
| Object storage | GCS/Azure Blob | $1–5 | raw docs + exports |

The **Anthropic API is normally the dominant cost** — a full 13-section
analysis over a large data room consumes significant input/output tokens.
Control it via the model choice (`ANTHROPIC_MODEL`), `llm_max_tokens`, chunk/
retrieval sizing, and caching where possible. Infra (Cloud Run + Qdrant free
tiers) can be near-zero for evaluation/demo use.
```
```
