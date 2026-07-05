"""Dense embedding wrapper for the RAG pipeline.

Wraps ``fastembed`` (ONNX BGE-small-en-v1.5 by default) with lazy model
initialisation and batched inference. If ``fastembed`` cannot be imported or
its model files cannot be downloaded (e.g. offline CI), the embedder falls back
to a deterministic hashing-vector encoder so the rest of the system — and the
test suite — keeps working. The fallback preserves a lexical signal (a hashed
bag-of-words) so retrieval is still meaningful, just lower quality.

Config via environment (read by :func:`create_embedder`):
- ``RAG_EMBED_MODEL``   default ``BAAI/bge-small-en-v1.5``
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"

# Known embedding dimensions so ``dim`` can be reported before lazy init and so
# the hashing fallback matches the real model's width.
_MODEL_DIMS: dict[str, int] = {
    "BAAI/bge-small-en-v1.5": 384,
    "BAAI/bge-base-en-v1.5": 768,
    "sentence-transformers/all-MiniLM-L6-v2": 384,
}
_FALLBACK_DIM = 384

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class Embedder:
    """Lazy, batched dense encoder with an offline hashing fallback.

    The real model is only constructed on first use so importing this module
    (and constructing the RAG service) never blocks on a model download.
    """

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        self._model_name = model_name
        self._model = None  # fastembed.TextEmbedding | None
        self._fallback = False
        self._initialized = False
        self._dim = _MODEL_DIMS.get(model_name, _FALLBACK_DIM)

    # -- properties ---------------------------------------------------------

    @property
    def dim(self) -> int:
        """Embedding width. Stable across real model and fallback."""
        return self._dim

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def is_fallback(self) -> bool:
        """True once we have committed to the hashing fallback."""
        self._ensure_init()
        return self._fallback

    # -- init ---------------------------------------------------------------

    def _ensure_init(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        try:
            from fastembed import TextEmbedding  # type: ignore

            self._model = TextEmbedding(model_name=self._model_name)
            # Probe dimension from a trivial embed so ``dim`` is exact.
            probe = list(self._model.embed(["dimension probe"]))
            self._dim = len(probe[0])
            logger.info(
                "Embedder using fastembed model '%s' (dim=%d)",
                self._model_name,
                self._dim,
            )
        except Exception as exc:  # noqa: BLE001 - any failure -> fallback
            self._fallback = True
            self._model = None
            self._dim = _MODEL_DIMS.get(self._model_name, _FALLBACK_DIM)
            logger.warning(
                "fastembed unavailable (%s: %s); using deterministic hashing "
                "fallback embeddings (dim=%d). Retrieval quality is reduced; "
                "install fastembed and allow model download for production.",
                type(exc).__name__,
                exc,
                self._dim,
            )

    # -- encoding -----------------------------------------------------------

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents. Returns L2-normalised vectors."""
        if not texts:
            return []
        self._ensure_init()
        if self._fallback or self._model is None:
            return [self._hash_embed(t) for t in texts]
        try:
            vectors = [list(map(float, v)) for v in self._model.embed(texts)]
            return [_normalize(v) for v in vectors]
        except Exception as exc:  # noqa: BLE001 - degrade mid-run rather than crash
            logger.warning(
                "fastembed embed failed mid-run (%s); switching to hashing "
                "fallback for this and subsequent calls.",
                exc,
            )
            self._fallback = True
            self._model = None
            self._dim = _MODEL_DIMS.get(self._model_name, _FALLBACK_DIM)
            return [self._hash_embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string."""
        out = self.embed([text])
        return out[0] if out else [0.0] * self._dim

    # -- fallback -----------------------------------------------------------

    def _hash_embed(self, text: str) -> list[float]:
        """Deterministic hashing-trick embedding of a bag of words.

        Each token is hashed to a bucket with a signed contribution; the vector
        is L2-normalised. Term repetition and shared vocabulary produce cosine
        similarity, so semantically-overlapping texts still score higher than
        unrelated ones — enough for offline tests and graceful degradation.
        """
        vec = [0.0] * self._dim
        tokens = _tokenize(text)
        for tok in tokens:
            h = hashlib.md5(tok.encode("utf-8")).digest()
            idx = int.from_bytes(h[:4], "little") % self._dim
            sign = 1.0 if h[4] & 1 else -1.0
            vec[idx] += sign
        return _normalize(vec)


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return vec
    return [x / norm for x in vec]


def create_embedder() -> Embedder:
    """Build an :class:`Embedder` from environment configuration."""
    model = os.getenv("RAG_EMBED_MODEL", "").strip() or DEFAULT_MODEL
    return Embedder(model_name=model)
