"""Regression tests for Gemini free-tier quota stabilization, 429 vs 503 mapping, and embedding protection."""

import threading
import time

import pytest

from app.core.config import settings
from app.services.ai_service import (
    AIProviderError,
    AIQuotaError,
    AIService,
    AIUnavailableError,
    classify_gemini_error,
)
from app.services.embedding_service import GeminiEmbeddingProvider
from app.services.rag_service import RAGService
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def _configure_stabilized_models(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaTestFakeSecretKey1234567890")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODELS", "gemini-3.8-flash,gemini-4-hydrogen")
    monkeypatch.setattr(settings, "GEMINI_MAX_MODEL_ATTEMPTS", 4)
    monkeypatch.setattr(settings, "GEMINI_USE_INTERACTIONS", False)


def test_paused_gemini_37_flash_filtered_out(monkeypatch):
    _configure_stabilized_models(monkeypatch)
    monkeypatch.setattr(
        settings,
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.7-flash,gemini-3.8-flash,gemini-4-hydrogen",
    )
    svc = AIService()
    assert "gemini-3.7-flash" not in svc.get_gemini_candidates()
    assert svc.get_gemini_candidates() == [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
    ]


def test_all_models_503_raises_unavailable_not_quota(monkeypatch):
    _configure_stabilized_models(monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    svc = AIService()
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        raise RuntimeError(
            "503 UNAVAILABLE: This model is currently experiencing high demand. "
            "Spikes in demand are usually temporary."
        )

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with pytest.raises(AIUnavailableError) as exc_info:
        svc.generate_text(system_prompt="test", user_prompt="hello")
    assert "503" in str(exc_info.value)
    assert "quota" not in str(exc_info.value).lower()
    # Each model retried once (2 attempts per model across 3 models)
    assert calls == [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-4-hydrogen",
    ]
    snap = {m["model_id"]: m for m in svc.get_status_summary()["models"]}
    assert snap["gemini-3.5-flash-lite"]["last_failure_category"] == "temporary"
    assert snap["gemini-3.5-flash-lite"]["last_http_status"] == 503
    assert snap["gemini-3.5-flash-lite"]["status_label"] == "Temporarily Overloaded (503)"
    assert snap["gemini-3.5-flash-lite"]["quota_exhaustion_type"] is None


def test_mixed_429_and_503_raises_unavailable_503_not_misleading_429(monkeypatch):
    _configure_stabilized_models(monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    svc = AIService()

    def fake_sdk(*, model, **_kwargs):
        if model == "gemini-3.5-flash-lite":
            raise RuntimeError("429 RESOURCE_EXHAUSTED: requests per day exhausted")
        raise RuntimeError("503 UNAVAILABLE: experiencing high demand")

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with pytest.raises(AIUnavailableError) as exc_info:
        svc.generate_text(system_prompt="test", user_prompt="hello")
    msg = str(exc_info.value)
    assert "503" in msg
    assert "All available Gemini model candidates hit quota" not in msg

    # Subsequent request while cooled down also returns AIUnavailableError (503), not 429
    with pytest.raises(AIUnavailableError):
        svc.generate_text(system_prompt="test", user_prompt="second")


def test_503_overload_falls_back_to_next_verified_model(monkeypatch):
    _configure_stabilized_models(monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    svc = AIService()
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        if model == "gemini-3.5-flash-lite":
            raise RuntimeError("503 UNAVAILABLE: high demand")
        return f"OK_FROM_{model}"

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    out = svc.generate_text(system_prompt="test", user_prompt="hello")
    assert out == "OK_FROM_gemini-3.8-flash"
    assert calls == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash"]


def test_project_wide_429_stops_without_fallback(monkeypatch):
    _configure_stabilized_models(monkeypatch)
    svc = AIService()
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        raise RuntimeError("429 RESOURCE_EXHAUSTED: Project-wide spending limit exceeded")

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with pytest.raises(AIQuotaError):
        svc.generate_text(system_prompt="test", user_prompt="hello")
    assert calls == ["gemini-3.5-flash-lite"]


def test_unverified_model_not_marked_verified_from_config(monkeypatch):
    _configure_stabilized_models(monkeypatch)
    monkeypatch.setattr(
        settings,
        "GEMINI_FALLBACK_MODELS",
        "gemini-helium,gemini-3.1-flash-lite,gemini-3.8-flash,gemini-4-hydrogen",
    )
    svc = AIService()
    status = svc.get_status_summary()
    assert status["verified_fallback_count"] == 0
    for m in status["models"]:
        assert m["verified"] is None
        assert m["status_label"] == "Unverified (Pending Call)"


def test_http_status_returned_to_frontend_for_429_503_and_502(test_env, monkeypatch):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Status Tester", "status@uni.edu")

    proj = client.post(
        "/api/projects",
        json={"title": "HTTP Status Mapping", "research_topic": "Testing"},
        headers=headers,
    ).json()
    pid = proj["id"]
    pdf_bytes = create_sample_pdf_bytes("Status Paper")
    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("status.pdf", pdf_bytes, "application/pdf"))],
        headers=headers,
    )
    paper_id = up.json()["uploaded"][0]["id"]

    from app.services.ai_service import ai_service

    # 1. Quota exhausted -> HTTP 429
    monkeypatch.setattr(
        ai_service,
        "generate_text",
        lambda **_kw: (_ for _ in ()).throw(AIQuotaError("Quota exhausted (HTTP 429)")),
    )
    r429 = client.post(f"/api/analysis/summarize/{paper_id}", headers=headers)
    assert r429.status_code == 429

    # 2. All models overloaded -> HTTP 503
    monkeypatch.setattr(
        ai_service,
        "generate_text",
        lambda **_kw: (_ for _ in ()).throw(AIUnavailableError("Models overloaded (HTTP 503)")),
    )
    r503 = client.post(f"/api/analysis/summarize/{paper_id}", headers=headers)
    assert r503.status_code == 503

    # 3. Configuration / gateway failure -> HTTP 502
    monkeypatch.setattr(
        ai_service,
        "generate_text",
        lambda **_kw: (_ for _ in ()).throw(AIProviderError("Request config mismatch")),
    )
    r502 = client.post(f"/api/analysis/summarize/{paper_id}", headers=headers)
    assert r502.status_code == 502


def test_embedding_tpm_batching_concurrency_and_partial_indexing(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    provider = GeminiEmbeddingProvider(
        model_name="gemini-embedding-001",
        dimensions=768,
        batch_size=10,
        max_chars_per_batch=120,
        batch_pacing_seconds=0.05,
        max_concurrency=1,
        max_retries=2,
    )

    active = {"count": 0, "max_seen": 0, "batches": []}

    def fake_api(texts, task_type):
        active["count"] += 1
        active["max_seen"] = max(active["max_seen"], active["count"])
        active["batches"].append(len(texts))
        time.sleep(0.01)
        active["count"] -= 1
        return [[1.0] + [0.0] * 767 for _ in texts]

    monkeypatch.setattr(provider, "_call_embed_api", fake_api)

    # 5 texts * 50 chars = 250 chars -> must split into 3 batches under 120 char cap
    texts = [f"chunk-{i}-" + ("x" * 42) for i in range(5)]
    vecs = provider.embed_documents(texts)
    assert len(vecs) == 5
    assert len(active["batches"]) == 3
    assert active["max_seen"] == 1

    # Duplicate texts within batch are embedded only once
    active["batches"].clear()
    vecs2 = provider.embed_documents([texts[0], texts[0], texts[1]])
    assert len(vecs2) == 3
    assert provider.last_call_stats["cache_hits"] == 3
    assert active["batches"] == []

    # Exhausted 503 retries raise AIUnavailableError (not AIProviderError)
    monkeypatch.setattr(
        provider,
        "_call_embed_api",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("503 UNAVAILABLE: overloaded")),
    )
    with pytest.raises(AIUnavailableError):
        provider.embed_documents(["brand new unique chunk text 1234567890"])

    # Verify partial indexing failure & duplicate chunk prevention in RAGService
    rag = RAGService()

    class FakeVectorStore:
        def __init__(self):
            self.upserted = []

        def get_project_embedding_info(self, **_kw):
            return None

        def delete_paper_chunks(self, **_kw):
            pass

        def delete_project_index(self, **_kw):
            pass

        def upsert_chunks(self, *, texts, **_kw):
            self.upserted.extend(texts)

    class PartialEmbedder:
        model_name = "gemini-embedding-001"
        dimensions = 768

        def __init__(self):
            self.calls = 0

        def embed_documents(self, chunk_texts):
            self.calls += 1
            if self.calls == 2:
                raise AIUnavailableError("Temporary 503 on paper 2")
            return [[1.0] + [0.0] * 767 for _ in chunk_texts]

    rag.vector_store = FakeVectorStore()
    rag.embedder = PartialEmbedder()

    from app.services import storage_service as storage_mod

    monkeypatch.setattr(
        storage_mod.storage_service,
        "load_extracted_text",
        lambda *_a, **_k: None,
    )

    papers = [
        {
            "_id": "p1",
            "title": "Paper One",
            "abstract": "Duplicate abstract content for embedding deduplication test.",
        },
        {
            "_id": "p2",
            "title": "Paper Two",
            "abstract": "Unique second paper abstract that triggers a temporary 503.",
        },
        {
            "_id": "p3",
            "title": "Paper Three Duplicate",
            "abstract": "Duplicate abstract content for embedding deduplication test.",
        },
    ]

    result = rag.index_project_papers(user_id="u1", project_id="proj1", papers=papers)
    assert result["indexed_papers"] == 1
    assert result["partial_failure"] is True
    assert len(result["failed_papers"]) == 1
    assert result["failed_papers"][0]["paper_id"] == "p2"
    assert result["duplicate_chunks_skipped"] == 1
    assert len(rag.vector_store.upserted) == 1


def test_classify_gemini_google_status_and_retry_delay():
    info_503 = classify_gemini_error(
        503,
        "503 UNAVAILABLE: This model is currently experiencing high demand.",
    )
    assert info_503["category"] == "temporary"
    assert info_503["google_status"] == "UNAVAILABLE"

    info_tpm = classify_gemini_error(
        429,
        "429 RESOURCE_EXHAUSTED: tokens per minute (TPM) limit exceeded, retryDelay: 45s",
    )
    assert info_tpm["category"] == "rate_limit_rpm"
    assert info_tpm["quota_type"] == "TPM"
    assert info_tpm["google_status"] == "RESOURCE_EXHAUSTED"
    assert info_tpm["retry_delay"] == 45.0
