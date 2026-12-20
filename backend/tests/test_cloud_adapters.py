import math
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import Settings, settings
from app.core.limits import (
    StorageQuotaError,
    UserAIRateLimiter,
    ai_rate_limiter,
    check_storage_quota,
)
from app.core.security import validate_storage_key
from app.services.ai_service import AIConfigurationError, AIProviderError, AIQuotaError
from app.services.embedding_service import GeminiEmbeddingProvider, l2_normalize
from app.services.rag_service import RAGService
from app.services.storage_service import (
    StorageError,
    StorageService,
    SupabaseStorageAdapter,
    _redact_supabase_error,
    classify_supabase_key_format,
    storage_service,
)
from app.services.vector_store import PgVectorStore, VectorStoreError, _redact_db_url
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def _unit_vec(seed: float, dims: int = 768):
    raw = [math.sin(seed + i * 0.1) for i in range(dims)]
    return l2_normalize(raw)


def _mock_genai_client(monkeypatch, provider: GeminiEmbeddingProvider, handler):
    class FakeModels:
        def embed_content(self, *, model, contents, config):
            return handler(model=model, contents=contents, config=config)

    fake_client = SimpleNamespace(models=FakeModels())
    monkeypatch.setattr(provider, "_get_client", lambda: fake_client)


def test_gemini_embedding_batching_normalization_and_caching(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaFakeEmbedKey1234567890")
    provider = GeminiEmbeddingProvider(model_name="gemini-embedding-001", dimensions=768, batch_size=2, cache_max=16)

    api_calls = []

    def handler(*, model, contents, config):
        api_calls.append((model, list(contents), config.output_dimensionality, config.task_type))
        embs = [SimpleNamespace(values=[3.0 if i == 0 else 0.0 for i in range(768)]) for _ in contents]
        return SimpleNamespace(embeddings=embs)

    _mock_genai_client(monkeypatch, provider, handler)

    # Duplicate text should be deduplicated within the call & hit cache on repeat
    vecs = provider.embed_documents(["alpha", "beta", "gamma", "alpha"])
    assert len(vecs) == 4
    assert len(vecs[0]) == 768
    # L2 normalized: [3, 0, ...] -> [1, 0, ...]
    assert abs(vecs[0][0] - 1.0) < 1e-6
    assert math.isclose(sum(x * x for x in vecs[0]), 1.0, rel_tol=1e-6)
    # 3 unique texts with batch_size=2 -> 2 batches
    assert len(api_calls) == 2
    assert all(c[0] == "gemini-embedding-001" and c[2] == 768 and c[3] == "RETRIEVAL_DOCUMENT" for c in api_calls)

    # Repeat call hits cache completely (0 additional API calls)
    vecs2 = provider.embed_documents(["alpha", "beta"])
    assert len(vecs2) == 2
    assert len(api_calls) == 2
    assert provider.last_call_stats["cache_hits"] == 2

    # Query call uses RETRIEVAL_QUERY
    qvec = provider.embed_query("alpha")
    assert len(qvec) == 768
    assert len(api_calls) == 3
    assert api_calls[-1][3] == "RETRIEVAL_QUERY"


def test_gemini_embedding_retries_errors_and_never_uses_text_fallbacks(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaFakeSecretKey999999")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-3.7-flash")
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    provider = GeminiEmbeddingProvider(model_name="gemini-embedding-001", dimensions=768, max_retries=3)

    # 1) Transient 503 then success
    attempts = {"count": 0}
    models_seen = []

    def flaky_handler(*, model, contents, config):
        models_seen.append(model)
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("503 UNAVAILABLE: temporary overload")
        return SimpleNamespace(embeddings=[SimpleNamespace(values=_unit_vec(1.0)) for _ in contents])

    _mock_genai_client(monkeypatch, provider, flaky_handler)
    assert len(provider.embed_query("test transient")) == 768
    assert attempts["count"] == 2
    assert set(models_seen) == {"gemini-embedding-001"}

    # 2) RPD quota exhausted -> AIQuotaError, NEVER falls back to text-generation models
    models_seen.clear()
    _mock_genai_client(
        monkeypatch,
        provider,
        lambda *, model, contents, config: (
            models_seen.append(model),
            (_ for _ in ()).throw(RuntimeError("429 RESOURCE_EXHAUSTED: requests per day")),
        ),
    )
    with pytest.raises(AIQuotaError):
        provider.embed_query("test rpd quota")
    assert models_seen == ["gemini-embedding-001"]

    # 3) Auth error -> AIConfigurationError with redacted secret
    _mock_genai_client(
        monkeypatch,
        provider,
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("401 API_KEY_INVALID AIzaFakeSecretKey999999")),
    )
    with pytest.raises(AIConfigurationError) as exc_info:
        provider.embed_query("test auth")
    assert "AIzaFakeSecretKey999999" not in str(exc_info.value)

    # 4) 404 unavailable model -> explicit guidance not to use text fallbacks
    _mock_genai_client(
        monkeypatch,
        provider,
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("404 NOT_FOUND: model not found")),
    )
    with pytest.raises(AIProviderError) as exc_info:
        provider.embed_query("test 404")
    assert "text-generation" in str(exc_info.value).lower()

    # 5) Dimension mismatch -> AIProviderError
    _mock_genai_client(
        monkeypatch,
        provider,
        lambda *, contents, **_kw: SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1] * 384) for _ in contents]),
    )
    with pytest.raises(AIProviderError, match="dimension mismatch"):
        provider.embed_query("test dim mismatch")


def test_pgvector_parameterized_queries_and_user_project_isolation(monkeypatch):
    store = PgVectorStore(db_url="postgresql://postgres:supersecret@db.example.supabase.co:5432/postgres")
    executed = []

    class FakeCursor:
        def __init__(self):
            self._rows = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, params=None):
            executed.append(("execute", sql, params))
            if "SELECT extversion" in sql:
                self._rows = [("0.8.0",)]
            elif "SELECT embedding_model" in sql:
                self._rows = [("gemini-embedding-001", 768)]
            else:
                self._rows = [("chunk body", "paper_1", "Paper 1", 2, 0, 0.12)]

        def executemany(self, sql, seq_params):
            executed.append(("executemany", sql, list(seq_params)))

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return list(self._rows)

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return FakeCursor()

        def commit(self):
            executed.append(("commit", "", None))

    monkeypatch.setattr(store, "_connect", lambda: FakeConn())

    vec = _unit_vec(2.0, 768)
    store.upsert_chunks(
        user_id="user_a",
        project_id="proj_1",
        ids=["c1"],
        texts=["Evidence text about transformers"],
        embeddings=[vec],
        metadatas=[
            {
                "paper_id": "paper_1",
                "paper_title": "Paper 1",
                "page_number": 2,
                "chunk_index": 0,
                "embedding_model": "gemini-embedding-001",
                "embedding_dimensions": 768,
            }
        ],
    )
    upsert_op = next(op for op in executed if op[0] == "executemany")
    assert "INSERT INTO public.document_chunks" in upsert_op[1]
    assert "%s::vector" in upsert_op[1]
    assert upsert_op[2][0][1] == "user_a"
    assert upsert_op[2][0][2] == "proj_1"
    assert upsert_op[2][0][9] == "gemini-embedding-001"
    assert upsert_op[2][0][10] == 768

    hits = store.query_chunks(
        user_id="user_a",
        project_id="proj_1",
        query_embedding=vec,
        paper_id="paper_1",
        top_k=5,
        embedding_model="gemini-embedding-001",
    )
    assert len(hits) == 1
    assert hits[0]["score"] == 0.88
    query_op = next(op for op in executed if op[0] == "execute" and "cosine_distance" in op[1])
    assert "user_id = %s" in query_op[1]
    assert "project_id = %s" in query_op[1]
    assert "embedding_dimensions = %s" in query_op[1]
    assert "embedding_model = %s" in query_op[1]
    assert "paper_id = %s" in query_op[1]
    # Verify parameters are passed separately (not interpolated into SQL)
    assert "user_a" not in query_op[1]
    assert "user_a" in query_op[2]
    assert "proj_1" in query_op[2]

    store.delete_paper_chunks(project_id="proj_1", paper_id="paper_1", user_id="user_a")
    del_op = executed[-2]
    assert "DELETE FROM public.document_chunks WHERE user_id = %s AND project_id = %s AND paper_id = %s" in del_op[1]
    assert del_op[2] == ("user_a", "proj_1", "paper_1")

    ok, msg = store.health_ping()
    assert ok is True
    assert "0.8.0" in msg

    # Missing URL raises VectorStoreError
    empty_store = PgVectorStore(db_url="")
    with pytest.raises(VectorStoreError, match="SUPABASE_DB_URL"):
        empty_store._connect()

    # Password redaction
    assert "supersecret" not in _redact_db_url("postgresql://postgres:supersecret@host:5432/db")


def test_supabase_storage_adapter_isolation_no_local_writes_and_security(tmp_path, monkeypatch):
    stored = {}
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        path = request.url.path
        if request.method == "POST" and "/object/sign/" in path:
            return httpx.Response(200, json={"signedURL": "/object/sign/scholarforge-files/u1/p1/doc/test.pdf?token=abc"})
        if request.method == "POST" and "/object/" in path:
            key = path.split("/object/scholarforge-files/", 1)[1]
            stored[key] = request.content
            return httpx.Response(200, json={"Key": key})
        if request.method == "GET" and "/object/" in path:
            key = path.split("/object/scholarforge-files/", 1)[1]
            if key not in stored:
                return httpx.Response(404, json={"message": "Object not found"})
            return httpx.Response(200, content=stored[key])
        if request.method == "DELETE":
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            for prefix in payload.get("prefixes", []):
                stored.pop(prefix, None)
            return httpx.Response(200, json=[])
        return httpx.Response(500, text="unexpected")

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs))
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://demo.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "sb_secret_service_role_key_12345")
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", "scholarforge-files")
    monkeypatch.setattr(settings, "UPLOAD_DIRECTORY", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "EXTRACTED_TEXT_DIRECTORY", str(tmp_path / "text"))
    monkeypatch.setattr(settings, "REPORTS_DIRECTORY", str(tmp_path / "reports"))

    svc = StorageService()
    pdf_key = svc.save_pdf("u1", "p1", "paper9", "My Paper.pdf", b"%PDF-1.4 demo")
    assert pdf_key == "u1/p1/paper9/My_Paper.pdf"
    assert svc.read_pdf_bytes(pdf_key) == b"%PDF-1.4 demo"
    assert svc.read_pdf_bytes("u1/p1/paper9/missing.pdf") is None

    # Extracted text uses user/project/paper isolated path
    txt_key = svc.save_extracted_text("paper9", {"pages": [{"page_number": 1, "text": "hello"}]}, user_id="u1", project_id="p1")
    assert txt_key == "u1/p1/paper9/extracted_text.json"
    assert svc.load_extracted_text("paper9", user_id="u1", project_id="p1")["pages"][0]["text"] == "hello"
    # Without user/project scope in supabase mode, returns None (never leaks)
    assert svc.load_extracted_text("paper9") is None

    # Report uses isolated path
    rep_key = svc.save_report("u1", "p1", "complete_1.pdf", b"%PDF-1.4 report")
    assert rep_key == "u1/p1/reports/complete_1.pdf"
    assert svc.read_report_bytes(rep_key) == b"%PDF-1.4 report"

    # Signed URL is resolved to absolute URL
    signed = svc.create_signed_download_url(pdf_key, expires_in=120)
    assert signed.startswith("https://demo.supabase.co/storage/v1/object/sign/")

    # Zero persistent files written to local filesystem in supabase mode
    assert not (tmp_path / "uploads").exists()
    assert not (tmp_path / "text").exists()
    assert not (tmp_path / "reports").exists()

    # Deletion cleans up remote object
    svc.delete_pdf(pdf_key)
    assert svc.read_pdf_bytes(pdf_key) is None

    # Path traversal rejected
    for bad in ("../secret.pdf", "/etc/passwd", "a\\b.pdf", "a\x00b.pdf", ""):
        with pytest.raises(ValueError):
            validate_storage_key(bad)

    # Error responses redact service role key
    err_transport = httpx.MockTransport(
        lambda _req: httpx.Response(500, text="boom sb_secret_service_role_key_12345")
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=err_transport, **kwargs))
    adapter = SupabaseStorageAdapter()
    with pytest.raises(StorageError) as exc_info:
        adapter.upload_bytes("u1/p1/paper/a.pdf", b"%PDF", "application/pdf")
    assert "sb_secret_service_role_key_12345" not in str(exc_info.value)


def test_rag_reindexes_when_embedding_model_changes(monkeypatch):
    svc = RAGService()
    deleted_projects = []
    upserted = []

    class FakeVectorStore:
        def get_project_embedding_info(self, *, user_id, project_id):
            return ("sentence-transformers/all-MiniLM-L6-v2", 384)

        def delete_project_index(self, *, project_id, user_id=None):
            deleted_projects.append((user_id, project_id))

        def delete_paper_chunks(self, *, project_id, paper_id, user_id=None):
            pass

        def upsert_chunks(self, *, user_id, project_id, ids, texts, embeddings, metadatas):
            upserted.append((user_id, project_id, len(ids), metadatas[0]["embedding_model"], metadatas[0]["embedding_dimensions"]))

    class FakeEmbedder:
        model_name = "gemini-embedding-001"
        dimensions = 768

        def embed_documents(self, texts):
            return [_unit_vec(float(i), 768) for i in range(len(texts))]

        def embed_query(self, text):
            return _unit_vec(0.5, 768)

    svc.backend = "pgvector"
    svc.vector_store = FakeVectorStore()
    svc.embedder = FakeEmbedder()

    res = svc.index_project_papers(
        user_id="user_x",
        project_id="proj_x",
        papers=[{"_id": "p1", "title": "Model Switch Paper", "abstract": "Transformer retrieval augmented generation study with sufficient abstract text."}],
    )
    assert res["reindexed_due_to_model_change"] is True
    assert res["embedding_model"] == "gemini-embedding-001"
    assert res["embedding_dimensions"] == 768
    assert deleted_projects == [("user_x", "proj_x")]
    assert upserted == [("user_x", "proj_x", 1, "gemini-embedding-001", 768)]


def test_limits_production_cors_and_supabase_file_cap(test_env, monkeypatch):
    _client, mock_db = test_env

    # Per-user rate limiter
    limiter = UserAIRateLimiter()
    assert limiter.check_and_record("u1", per_minute=2, per_day=5, now_ts=100.0)[0] is True
    assert limiter.check_and_record("u1", per_minute=2, per_day=5, now_ts=101.0)[0] is True
    allowed, retry, msg = limiter.check_and_record("u1", per_minute=2, per_day=5, now_ts=102.0)
    assert allowed is False and retry > 0 and "rate limit" in msg.lower()
    # Different user is unaffected
    assert limiter.check_and_record("u2", per_minute=2, per_day=5, now_ts=102.0)[0] is True

    # Storage quota enforcement in supabase mode
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_QUOTA_MB", 1)
    mock_db["papers"].insert_one({"file_size_bytes": 900 * 1024, "extracted_text_size_bytes": 50 * 1024})
    with pytest.raises(StorageQuotaError):
        check_storage_quota(mock_db, 200 * 1024)

    # Hard 50 MB Supabase per-file limit
    prod_cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        STORAGE_BACKEND="supabase",
        MAX_UPLOAD_SIZE_MB=80,
        CORS_ALLOWED_ORIGINS="https://scholarforge-demo.vercel.app, *",
    )
    assert prod_cfg.effective_max_upload_mb == 50
    assert prod_cfg.cors_origins == ["https://scholarforge-demo.vercel.app"]
    assert "http://localhost:5173" not in prod_cfg.cors_origins


def test_signed_url_ownership_and_health_metadata(test_env, monkeypatch):
    client, _ = test_env
    ai_rate_limiter.reset()
    headers_a, _ = register_and_auth_header(client, "Owner A", "ownera@uni.edu")
    headers_b, _ = register_and_auth_header(client, "Other B", "otherb@uni.edu")

    health = client.get("/api/health")
    assert health.status_code == 200
    hb = health.json()
    for field in ("storage_backend", "vector_backend", "embedding_model", "embedding_dimensions", "environment"):
        assert field in hb

    proj = client.post(
        "/api/projects",
        json={"title": "Signed URL Proj", "research_topic": "Cloud RAG"},
        headers=headers_a,
    ).json()
    pid = proj["id"]

    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("demo.pdf", create_sample_pdf_bytes("Signed URL Demo"), "application/pdf"))],
        headers=headers_a,
    )
    assert up.status_code == 201
    paper_id = up.json()["uploaded"][0]["id"]

    monkeypatch.setattr(
        storage_service,
        "create_signed_download_url",
        lambda key, expires_in=None: f"https://demo.supabase.co/storage/v1/object/sign/scholarforge-files/{key}?token=xyz",
    )
    res_a = client.get(f"/api/papers/{paper_id}/signed-url", headers=headers_a)
    assert res_a.status_code == 200
    assert "token=xyz" in res_a.json()["signed_url"]

    # User B must be blocked
    res_b = client.get(f"/api/papers/{paper_id}/signed-url", headers=headers_b)
    assert res_b.status_code == 403


def test_production_startup_does_not_import_heavy_local_packages():
    backend_dir = str(Path(__file__).resolve().parents[1])
    code = """
import os, sys
os.environ['ENVIRONMENT'] = 'production'
os.environ['RAG_VECTOR_BACKEND'] = 'pgvector'
os.environ['STORAGE_BACKEND'] = 'supabase'
os.environ['ALLOW_LOCAL_DB_FALLBACK'] = 'false'
os.environ['MONGODB_URI'] = ''
sys.path.insert(0, r'%s')
import app.main
heavy = ['torch', 'sentence_transformers', 'chromadb', 'mongomock', 'fitz', 'reportlab', 'docx']
loaded = [m for m in heavy if m in sys.modules]
assert not loaded, f'Unexpected heavy modules loaded at startup: {loaded}'
print('CLEAN_STARTUP_OK')
""" % backend_dir
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "CLEAN_STARTUP_OK" in proc.stdout


def test_supabase_key_format_headers_and_upsert_false(monkeypatch):
    # Classification checks (never returns key values)
    assert classify_supabase_key_format("") == "empty"
    assert classify_supabase_key_format("sb_secret_fake_abc123") == "sb_secret"
    assert classify_supabase_key_format("sb_publishable_fake_xyz789") == "sb_publishable"
    fake_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.sig123456"
    assert classify_supabase_key_format(fake_jwt) == "legacy_jwt"
    assert classify_supabase_key_format("some-other-token") == "other"

    # Error redaction covers sb_secret, sb_publishable, and JWTs
    leaked = f"err sb_secret_realvalue999 sb_publishable_pubvalue888 {fake_jwt}"
    redacted = _redact_supabase_error(leaked)
    assert "realvalue999" not in redacted
    assert "pubvalue888" not in redacted
    assert "sig123456" not in redacted

    captured = []
    objects = {}
    real_client = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((request.method, request.url.path, dict(request.headers)))
        if request.method == "POST" and "/object/sign/" in request.url.path:
            return httpx.Response(200, json={"signedURL": "/object/sign/scholarforge-files/u1/p1/paper/a.pdf?token=ok"})
        if request.method == "POST" and "/object/" in request.url.path:
            key = request.url.path.split("/object/scholarforge-files/", 1)[1]
            objects[key] = request.content
            return httpx.Response(200, json={"Key": key})
        if request.method == "HEAD" and "/object/" in request.url.path:
            key = request.url.path.split("/object/scholarforge-files/", 1)[1]
            return httpx.Response(200 if key in objects else 404)
        if request.method == "GET" and "/object/" in request.url.path:
            key = request.url.path.split("/object/scholarforge-files/", 1)[1]
            return httpx.Response(200, content=objects[key]) if key in objects else httpx.Response(404)
        if request.method == "DELETE":
            return httpx.Response(200, json=[])
        return httpx.Response(500)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs))

    # 1) New sb_secret_ key: MUST send `apikey` ONLY (NO Authorization Bearer!) and x-upsert: false by default
    sb_adapter = SupabaseStorageAdapter(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_secret_testonly_1234567890",
        bucket="scholarforge-files",
    )
    assert sb_adapter.key_format == "sb_secret"
    sb_adapter.upload_bytes("u1/p1/paper/a.pdf", b"%PDF-1.4 hi", "application/pdf")
    assert sb_adapter.object_exists("u1/p1/paper/a.pdf") is True
    assert sb_adapter.object_exists("u1/p1/paper/missing.pdf") is False
    assert sb_adapter.download_bytes("u1/p1/paper/a.pdf") == b"%PDF-1.4 hi"
    sb_adapter.create_signed_url("u1/p1/paper/a.pdf")
    sb_adapter.delete_object("u1/p1/paper/a.pdf")

    for method, _path, hdrs in captured:
        lower_hdrs = {k.lower(): v for k, v in hdrs.items()}
        assert lower_hdrs.get("apikey") == "sb_secret_testonly_1234567890"
        assert "authorization" not in lower_hdrs, f"{method} must NOT send Authorization Bearer for sb_secret_ keys"
    upload_hdrs = {k.lower(): v for k, v in captured[0][2].items()}
    assert upload_hdrs.get("x-upsert") == "false"

    # Explicit upsert=True still works when intentionally requested
    captured.clear()
    sb_adapter.upload_bytes("u1/p1/paper/a.pdf", b"%PDF-1.4 v2", "application/pdf", upsert=True)
    assert {k.lower(): v for k, v in captured[0][2].items()}.get("x-upsert") == "true"

    # 2) Legacy JWT key: preserves Authorization: Bearer + apikey compatibility
    captured.clear()
    jwt_adapter = SupabaseStorageAdapter(
        supabase_url="https://demo.supabase.co",
        service_role_key=fake_jwt,
        bucket="scholarforge-files",
    )
    assert jwt_adapter.key_format == "legacy_jwt"
    jwt_adapter.upload_bytes("u1/p1/paper/b.pdf", b"%PDF-1.4 jwt", "application/pdf")
    jwt_hdrs = {k.lower(): v for k, v in captured[0][2].items()}
    assert jwt_hdrs.get("apikey") == fake_jwt
    assert jwt_hdrs.get("authorization") == f"Bearer {fake_jwt}"
    assert jwt_hdrs.get("x-upsert") == "false"

    # 3) Publishable key rejected upfront with actionable error
    pub_adapter = SupabaseStorageAdapter(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_publishable_wrong_key_123",
        bucket="scholarforge-files",
    )
    with pytest.raises(StorageError, match="publishable"):
        pub_adapter.upload_bytes("u1/p1/paper/c.pdf", b"%PDF", "application/pdf")

    # 4) 403 RLS error message provides safe diagnostic hint without leaking key
    rls_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            400,
            json={
                "statusCode": "403",
                "error": "Unauthorized",
                "message": "new row violates row-level security policy",
                "code": "AccessDenied",
            },
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=rls_transport, **kwargs))
    with pytest.raises(StorageError) as exc_info:
        sb_adapter.upload_bytes("u1/p1/paper/d.pdf", b"%PDF", "application/pdf")
    msg = str(exc_info.value)
    assert "row-level security" in msg.lower()
    assert "key_format=sb_secret" in msg
    assert "sb_secret_testonly_1234567890" not in msg


def test_upload_cleans_up_pdf_if_extracted_text_save_fails(test_env, monkeypatch):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Cleanup User", "cleanup@uni.edu")
    proj = client.post(
        "/api/projects",
        json={"title": "Cleanup Proj", "research_topic": "Storage"},
        headers=headers,
    ).json()
    pid = proj["id"]

    deleted_keys = []
    monkeypatch.setattr(storage_service, "delete_pdf", lambda key: deleted_keys.append(key))
    monkeypatch.setattr(
        storage_service,
        "save_extracted_text",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(StorageError("simulated extracted text upload failure")),
    )

    resp = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("orphan_check.pdf", create_sample_pdf_bytes("Orphan Check"), "application/pdf"))],
        headers=headers,
    )
    assert resp.status_code == 400
    assert "simulated extracted text upload failure" in resp.json()["detail"]
    assert len(deleted_keys) == 1

