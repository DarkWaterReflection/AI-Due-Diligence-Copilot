# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# AI Due Diligence Copilot — backend image (FastAPI + uvicorn)
#
# Multi-stage build:
#   * builder  — compiles/collects wheels into an isolated virtualenv.
#   * runtime  — slim image with only the venv + Tesseract runtime, non-root.
#
# Entry point assumption: the backend-api agent exposes the ASGI app as
# `app.main:app` (per docs/ARCHITECTURE.md §5). WORKDIR is /app and the `app`
# package is copied to /app/app so `app.main:app` resolves.
# ---------------------------------------------------------------------------

# --- Stage 1: builder -------------------------------------------------------
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# Build toolchain only needed to compile any wheels without manylinux builds.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

# Isolated virtualenv we copy wholesale into the runtime stage.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# --- Stage 2: runtime -------------------------------------------------------
FROM python:3.11-slim AS runtime

# PORT follows the Cloud Run convention (platform injects it; default 8000).
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8000 \
    # Cache fastembed's ONNX model inside the app dir (writable by appuser).
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    HF_HOME=/app/.cache/huggingface

# Runtime OS deps:
#   * tesseract-ocr — required by pytesseract (OCR path in parsers/ocr.py).
#   * libgl1/libglib2.0-0 — pillow/pdfplumber image handling.
# curl is used by the HEALTHCHECK below.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        libgl1 \
        libglib2.0-0 \
        curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

# Non-root runtime user.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/.cache/fastembed /app/.cache/huggingface \
    && chown -R appuser:appuser /app

# Application code (the `app` package: app/main.py -> app.main:app).
COPY --chown=appuser:appuser app ./app

# ---------------------------------------------------------------------------
# fastembed model pre-warming (OPTIONAL — disabled by default).
#
# Tradeoff: the dense embedding model (BAAI/bge-small-en-v1.5, ~130MB ONNX) is
# downloaded on first embed() call. Leaving it out keeps the image small and
# the build hermetic, at the cost of a one-time cold-start download (and a
# network dependency on first request). To bake it in, uncomment below; this
# adds ~130MB to the image but removes the runtime download.
#
# RUN python -c "from fastembed import TextEmbedding; \
#     TextEmbedding(model_name='BAAI/bge-small-en-v1.5')" \
#     && chown -R appuser:appuser /app/.cache
# ---------------------------------------------------------------------------

USER appuser

EXPOSE 8000

# Liveness/readiness probe against the FastAPI /health endpoint.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS "http://localhost:${PORT}/health" || exit 1

# Shell form so ${PORT} (Cloud Run) is expanded at container start.
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
