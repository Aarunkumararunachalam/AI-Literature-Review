from __future__ import annotations

import hashlib
import logging
import math
import random
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    AIQuotaError,
    AIUnavailableError,
    _extract_status_code,
    classify_gemini_error,
    redact_secrets,
)

logger = logging.getLogger(__name__)


def l2_normalize(vector: List[float]) -> List[float]:
    norm = math.sqrt(sum(float(x) * float(x) for x in vector))
    if norm <= 0.0:
        return [0.0 for _ in vector]
    return [float(x) / norm for x in vector]


class _BoundedEmbeddingCache:
    """Thread-safe bounded LRU cache for embeddings to save Gemini quota and RAM."""

    def __init__(self, max_entries: int = 512) -> None:
        self._lock = threading.Lock()
        self._max_entries = max(0, int(max_entries))
        self._data: "OrderedDict[str, List[float]]" = OrderedDict()

    @staticmethod
    def _key(model: str, dimensions: int, task_type: str, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{model}:{dimensions}:{task_type}:{digest}"

    def get(self, model: str, dimensions: int, task_type: str, text: str) -> Optional[List[float]]:
        if self._max_entries <= 0:
            return None
        key = self._key(model, dimensions, task_type, text)
        with self._lock:
            vec = self._data.get(key)
            if vec is not None:
                self._data.move_to_end(key)
                return list(vec)
        return None

    def put(self, model: str, dimensions: int, task_type: str, text: str, vec: List[float]) -> None:
        if self._max_entries <= 0:
            return
        key = self._key(model, dimensions, task_type, text)
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = list(vec)
            while len(self._data) > self._max_entries:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


class LocalSentenceTransformerProvider:
    """Lazy-loaded local SentenceTransformers embedding provider (LOCAL mode only)."""

    def __init__(self, model_name: Optional[str] = None) -> None:
        self._model = None
        self.model_name = (model_name or settings.EMBEDDING_MODEL).strip()
        self.dimensions = 384

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading SentenceTransformer embedding model: %s", self.model_name)
            self._model = SentenceTransformer(self.model_name)
            dim_getter = getattr(self._model, "get_sentence_embedding_dimension", None)
            if callable(dim_getter):
                try:
                    self.dimensions = int(dim_getter())
                except Exception:
                    pass
        return self._model

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, show_progress_bar=False, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> List[float]:
        model = self._get_model()
        vector = model.encode([text], show_progress_bar=False, normalize_embeddings=True)[0]
        return vector.tolist()


class GeminiEmbeddingProvider:
    """
    Google Gemini embedding provider using gemini-embedding-001 (default 768 dims).

    IMPORTANT: Never uses GEMINI_FALLBACK_MODELS (generative-text model list).
    """

    def __init__(
        self,
        *,
        model_name: Optional[str] = None,
        dimensions: Optional[int] = None,
        batch_size: Optional[int] = None,
        max_chars_per_batch: Optional[int] = None,
        batch_pacing_seconds: Optional[float] = None,
        max_concurrency: Optional[int] = None,
        cache_max: Optional[int] = None,
        max_retries: int = 3,
    ) -> None:
        self.model_name = (model_name or settings.GEMINI_EMBEDDING_MODEL or "gemini-embedding-001").strip()
        if self.model_name.startswith("models/"):
            self.model_name = self.model_name[len("models/") :]
        self.dimensions = int(dimensions if dimensions is not None else (settings.GEMINI_EMBEDDING_DIMENSIONS or 768))
        self.batch_size = max(1, min(100, int(batch_size if batch_size is not None else (settings.GEMINI_EMBEDDING_BATCH_SIZE or 32))))
        self.max_chars_per_batch = max(
            50,
            int(
                max_chars_per_batch
                if max_chars_per_batch is not None
                else getattr(settings, "GEMINI_EMBEDDING_MAX_CHARS_PER_BATCH", 24000)
            ),
        )
        self.batch_pacing_seconds = max(
            0.0,
            float(
                batch_pacing_seconds
                if batch_pacing_seconds is not None
                else getattr(settings, "GEMINI_EMBEDDING_BATCH_PACING_SECONDS", 0.25)
            ),
        )
        self._api_semaphore = threading.Semaphore(
            max(
                1,
                int(
                    max_concurrency
                    if max_concurrency is not None
                    else getattr(settings, "GEMINI_EMBEDDING_MAX_CONCURRENCY", 1)
                ),
            )
        )
        self.max_retries = max(1, int(max_retries))
        self._cache = _BoundedEmbeddingCache(
            max_entries=int(cache_max if cache_max is not None else settings.GEMINI_EMBEDDING_CACHE_MAX)
        )
        self._client = None
        self._client_key: Optional[str] = None
        self._lock = threading.Lock()
        self.last_call_stats: Dict[str, Any] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    def _get_client(self):
        api_key = (settings.GEMINI_API_KEY or "").strip()
        if not api_key:
            raise AIConfigurationError(
                "GEMINI_API_KEY is required for Gemini embeddings (RAG_VECTOR_BACKEND=pgvector)."
            )
        with self._lock:
            if self._client is None or self._client_key != api_key:
                from google import genai
                from google.genai import types

                timeout_ms = max(10000, int(settings.GEMINI_TIMEOUT_SECONDS or 35) * 1000)
                self._client = genai.Client(
                    api_key=api_key,
                    http_options=types.HttpOptions(timeout=timeout_ms),
                )
                self._client_key = api_key
            return self._client

    def _call_embed_api(self, texts: List[str], task_type: str) -> List[List[float]]:
        from google.genai import types

        client = self._get_client()
        config = types.EmbedContentConfig(
            output_dimensionality=self.dimensions,
            task_type=task_type,
        )
        response = client.models.embed_content(
            model=self.model_name,
            contents=texts,
            config=config,
        )
        raw_embeddings = getattr(response, "embeddings", None) or []
        if len(raw_embeddings) != len(texts):
            raise AIProviderError(
                f"Gemini embedding API returned {len(raw_embeddings)} vectors for {len(texts)} input texts."
            )
        vectors: List[List[float]] = []
        for emb in raw_embeddings:
            vals = list(getattr(emb, "values", None) or [])
            if len(vals) != self.dimensions:
                raise AIProviderError(
                    f"Gemini embedding dimension mismatch: expected {self.dimensions}, got {len(vals)} "
                    f"for model '{self.model_name}'."
                )
            vectors.append(l2_normalize([float(x) for x in vals]))
        return vectors

    def _embed_batch_with_retry(self, texts: List[str], task_type: str) -> List[List[float]]:
        last_exc: Optional[Exception] = None
        last_message = "Gemini embedding request failed."

        for attempt in range(self.max_retries):
            try:
                with self._api_semaphore:
                    return self._call_embed_api(texts, task_type)
            except (AIConfigurationError, AIQuotaError, AIUnavailableError):
                raise
            except Exception as exc:
                last_exc = exc
                status_code = _extract_status_code(exc)
                info = classify_gemini_error(status_code, str(exc))
                cat = info["category"]
                retry_delay = info["retry_delay"]
                last_message = redact_secrets(info["message"])

                logger.warning(
                    "Gemini embedding failed [model=%s batch=%d attempt=%d/%d category=%s]: %s",
                    self.model_name,
                    len(texts),
                    attempt + 1,
                    self.max_retries,
                    cat,
                    redact_secrets(str(exc))[:240],
                )

                if cat == "auth":
                    raise AIConfigurationError(
                        "Gemini embedding authentication failed. Verify GEMINI_API_KEY."
                    ) from exc
                if cat == "permission":
                    raise AIProviderError(
                        "Gemini embedding permission denied. Verify API access in Google AI Studio."
                    ) from exc
                if cat == "model_unavailable":
                    raise AIProviderError(
                        f"Configured embedding model '{self.model_name}' is unavailable or invalid. "
                        "Use 'gemini-embedding-001' (do not use text-generation fallback models)."
                    ) from exc
                if cat == "quota_global":
                    raise AIQuotaError(
                        "Gemini project-wide quota or billing limit reached during embedding generation."
                    ) from exc
                if cat == "quota_rpd":
                    raise AIQuotaError(
                        f"Gemini embedding daily quota exhausted for '{self.model_name}'. "
                        "Wait for daily reset or reduce indexed document volume."
                    ) from exc
                if cat in ("bad_request", "request_config_error"):
                    raise AIProviderError(f"Gemini rejected embedding request: {last_message}") from exc

                # Retry rate_limit_rpm, temporary, timeout with bounded backoff
                if attempt + 1 < self.max_retries:
                    if cat == "rate_limit_rpm":
                        wait_s = min(max(float(retry_delay or (2.0 ** (attempt + 1))), 1.0), 30.0)
                    else:
                        wait_s = min(1.5 * (2.0 ** attempt) + random.uniform(0.0, 0.4), 15.0)
                    time.sleep(wait_s)
                    continue

                if cat == "rate_limit_rpm":
                    raise AIQuotaError(
                        f"Gemini embedding rate limit reached for '{self.model_name}'. Please retry shortly."
                    ) from exc
                if cat in ("temporary", "timeout"):
                    raise AIUnavailableError(
                        f"Gemini embedding service is temporarily overloaded or unavailable: {last_message}"
                    ) from exc
                raise AIProviderError(last_message) from exc

        raise AIProviderError(last_message) from last_exc

    def _split_batches(self, texts: List[str]) -> List[List[str]]:
        """Split embedding inputs respecting both max item count and TPM character budget."""
        batches: List[List[str]] = []
        current: List[str] = []
        current_chars = 0
        for text in texts:
            t_len = len(text)
            if current and (
                len(current) >= self.batch_size
                or (current_chars + t_len > self.max_chars_per_batch)
            ):
                batches.append(current)
                current = []
                current_chars = 0
            current.append(text)
            current_chars += t_len
        if current:
            batches.append(current)
        return batches

    def _embed_with_cache(self, texts: List[str], task_type: str) -> List[List[float]]:
        if not texts:
            return []
        results: List[Optional[List[float]]] = [None] * len(texts)
        missing_texts: List[str] = []
        unique_lookup: Dict[str, List[int]] = {}
        cache_hits = 0

        for idx, text in enumerate(texts):
            cached = self._cache.get(self.model_name, self.dimensions, task_type, text)
            if cached is not None:
                results[idx] = cached
                cache_hits += 1
                continue
            if text in unique_lookup:
                unique_lookup[text].append(idx)
            else:
                unique_lookup[text] = [idx]
                missing_texts.append(text)

        batches = self._split_batches(missing_texts)
        api_batches = 0
        for batch_idx, batch in enumerate(batches):
            if batch_idx > 0 and self.batch_pacing_seconds > 0:
                time.sleep(self.batch_pacing_seconds)
            vectors = self._embed_batch_with_retry(batch, task_type)
            api_batches += 1
            for text, vec in zip(batch, vectors):
                self._cache.put(self.model_name, self.dimensions, task_type, text, vec)
                for target_idx in unique_lookup[text]:
                    results[target_idx] = vec

        self.last_call_stats = {
            "model": self.model_name,
            "dimensions": self.dimensions,
            "task_type": task_type,
            "input_count": len(texts),
            "cache_hits": cache_hits,
            "api_embedded": len(missing_texts),
            "api_batches": api_batches,
        }
        return [r if r is not None else [0.0] * self.dimensions for r in results]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._embed_with_cache(texts, task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> List[float]:
        return self._embed_with_cache([text], task_type="RETRIEVAL_QUERY")[0]


def get_embedding_provider():
    backend = settings.RAG_VECTOR_BACKEND.strip().lower()
    if backend == "pgvector":
        return GeminiEmbeddingProvider()
    return LocalSentenceTransformerProvider()
