# ScholarForge AI — Zero-Cost Cloud Deployment Guide

This guide prepares ScholarForge AI for a **zero-cost academic demonstration deployment** with **no credit card**, **no Cloudflare R2**, **no Render Persistent Disk**, and **no custom domain** required.

> **Repository:** `https://github.com/Aarunkumararunachalam/AI-Literature-Review.git` (branch: `main`)  
> **Note:** Nothing in this guide deploys automatically. Follow each step manually in the respective free-tier dashboards.

---

## 1. Architecture Overview

| Layer | Provider (Free Tier) | Role |
|---|---|---|
| Frontend | **Vercel Hobby** (already deployed) | React + Vite SPA with browser history routing |
| Backend | **Render Free Web Service** (512 MB RAM) | FastAPI + Uvicorn API (stateless; `/tmp` only for transient work) |
| Application DB | **MongoDB Atlas M0** | Users, projects, papers metadata, summaries, comparisons, gaps, surveys, citations, peer reviews, chat history, activity logs |
| File Storage | **Supabase Free Storage** (`scholarforge-files`, private) | Original PDFs, extracted text JSON, generated PDF/DOCX reports |
| Vector Search | **Supabase Free PostgreSQL + pgvector** | `public.document_chunks` with `vector(768)` embeddings and HNSW index |
| AI Generation & Embeddings | **Google Gemini API Free Tier** | Text generation with multi-model fallback + `gemini-embedding-001` (768 dims) |

### Local vs. Cloud Mode Selection

ScholarForge AI preserves full local development without breaking ChromaDB or SentenceTransformers:

| Setting | `LOCAL` Mode (Default) | `CLOUD` Mode (Render Production) |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` |
| `RAG_VECTOR_BACKEND` | `chroma` | `pgvector` |
| `STORAGE_BACKEND` | `local` | `supabase` |
| Embedding Model | `sentence-transformers/all-MiniLM-L6-v2` (384 dims) | `gemini-embedding-001` (768 dims) |
| Python Requirements | `backend/requirements.txt` | `backend/requirements-prod.txt` (excludes `torch`, `sentence-transformers`, `chromadb`, `mongomock`, `pytest`, `pytesseract`, `pillow`, `boto3`) |

---

## 2. Step-by-Step Manual Deployment Setup

### Step A — Supabase Free Project Setup (Database + pgvector + Storage)

1. Sign in at [Supabase](https://supabase.com/) and create a **Free** project (no credit card required).
2. Choose a region geographically close to your Render region.
3. Save the generated **Database Password** securely.

#### A1. Enable `pgvector` and Create Table & Indexes
1. Open **Supabase Dashboard → SQL Editor → New query**.
2. Paste the entire contents of [`backend/sql/001_supabase_pgvector.sql`](../backend/sql/001_supabase_pgvector.sql) and click **Run**.
3. Verify the table and extension exist:
   ```sql
   SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
   SELECT COUNT(*) FROM public.document_chunks;
   ```
   This enables `vector`, creates `public.document_chunks` (`chunk_id`, `user_id`, `project_id`, `paper_id`, `paper_title`, `page_number`, `chunk_index`, `chunk_text`, `embedding vector(768)`, `embedding_model`, `embedding_dimensions`, `created_at`), adds metadata + HNSW cosine indexes, and enables **Row Level Security (RLS)** with no public policies.

#### A2. Create Private Storage Bucket
1. Open **Storage → New bucket**.
2. Set **Bucket name**: `scholarforge-files`.
3. Keep **Public bucket**: **OFF (Private)**.
4. Set optional per-file upload limit: `50 MB` (matches Supabase Free plan hard limit).
5. Isolated object paths created automatically by the backend:
   - PDFs: `{user_id}/{project_id}/{paper_id}/{filename}.pdf`
   - Extracted text JSON: `{user_id}/{project_id}/{paper_id}/extracted_text.json`
   - Reports: `{user_id}/{project_id}/reports/{filename}`

#### A3. Copy Supabase Credentials (Backend ONLY)
1. **Project Settings → API**:
   - Copy **Project URL** → `SUPABASE_URL`
   - Copy your **secret** API key (`sb_secret_...`) or legacy `service_role` JWT → `SUPABASE_SERVICE_ROLE_KEY` (**never** use an `sb_publishable_...` / `anon` key, and **never** put this in Vercel/React!)
   - **Authentication header behavior (important):**
     - New `sb_secret_...` keys are **not** JWTs — `SupabaseStorageAdapter` sends them via the **`apikey` header only** (no `Authorization: Bearer`).
     - Legacy `service_role` JWTs (`eyJ...`) are sent via both `apikey` and `Authorization: Bearer`.
     - Publishable keys (`sb_publishable_...`) are rejected upfront because they cannot bypass private bucket RLS.
     - Uploads default to **`x-upsert: false`** so Supabase Storage performs a strict `INSERT` without unnecessary overwrite/`SELECT`/`UPDATE` policy requirements.
2. **Project Settings → Database → Connection string (URI)**:
   - Choose **Transaction pooler** (recommended for IPv4 compatibility on Render Free, port `6543`) or **Session pooler** (`5432`) and append `?sslmode=require`:
     ```text
     postgresql://postgres.<project-ref>:<DB_PASSWORD>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
     ```
   - Set this as `SUPABASE_DB_URL`.
   - Note: `PgVectorStore` sets `prepare_threshold=None`, making it safe with Supabase PgBouncer Transaction Pooler.

---

### Step B — MongoDB Atlas M0 Verification

1. Open [MongoDB Atlas](https://cloud.mongodb.com/).
2. Confirm your M0 cluster is **active** (not paused).
3. Under **Network Access**, ensure Render outbound IPs are allowed (for a free academic demo without static egress IPs, add `0.0.0.0/0` with strong database user credentials).
4. Copy the SRV URI (`mongodb+srv://...`) → `MONGODB_URI`.
5. Keep `DATABASE_NAME=ai_literature_review` and set `ALLOW_LOCAL_DB_FALLBACK=false` in production.

---

### Step C — Google Gemini API Free Tier

1. Open [Google AI Studio](https://aistudio.google.com/) and use your existing API key → `GEMINI_API_KEY`.
2. Text generation uses your existing multi-model fallback chain:
   - `GEMINI_MODEL=gemini-3.8-flash`
   - `GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-3.7-flash,gemini-4-hydrogen`
3. Embeddings are strictly separated from the text-generation fallback list:
   - `GEMINI_EMBEDDING_MODEL=gemini-embedding-001`
   - `GEMINI_EMBEDDING_DIMENSIONS=768`
   - `GEMINI_EMBEDDING_BATCH_SIZE=64`
   - `GEMINI_EMBEDDING_CACHE_MAX=512`
4. When the embedding model or dimension changes for a project, `RAGService` detects the mismatch (via MongoDB `rag_index_meta` and `document_chunks`), clears stale chunks for that project, and re-indexes all papers cleanly.

---

### Step D — Render Free Backend Deployment (Manual)

You can deploy either via **Blueprint (`render.yaml`)** or manually as a **Web Service**:

1. Sign in at [Render](https://render.com/) and connect GitHub repo `Aarunkumararunachalam/AI-Literature-Review` (`main` branch).
2. Configure the Web Service:
   - **Instance Type / Plan:** `Free` (512 MB RAM, 0.1 CPU)
   - **Root Directory:** `backend`
   - **Runtime:** `Python 3` (`PYTHON_VERSION=3.11.11`, also set in `backend/runtime.txt`)
   - **Build Command:** `pip install --no-cache-dir -r requirements-prod.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health`
   - **Persistent Disk:** **NONE**
3. Add the environment variables from [`backend/.env.production.example`](../backend/.env.production.example):

| Variable | Value / Source | Secret? |
|---|---|---|
| `ENVIRONMENT` | `production` | No |
| `PYTHON_VERSION` | `3.11.11` | No |
| `MONGODB_URI` | MongoDB Atlas SRV URI | **Yes** |
| `DATABASE_NAME` | `ai_literature_review` | No |
| `ALLOW_LOCAL_DB_FALLBACK` | `false` | No |
| `JWT_SECRET` | Random secret (`>= 32 chars`, e.g., `generateValue: true`) | **Yes** |
| `JWT_ALGORITHM` | `HS256` | No |
| `JWT_EXPIRE_MINUTES` | `1440` | No |
| `AI_PROVIDER` | `gemini` | No |
| `GEMINI_API_KEY` | Google AI Studio key | **Yes** |
| `GEMINI_MODEL` | `gemini-3.8-flash` | No |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3.7-flash,gemini-4-hydrogen` | No |
| `GEMINI_MAX_MODEL_ATTEMPTS` | `4` | No |
| `GEMINI_THINKING_LEVEL` | `low` | No |
| `GEMINI_USE_INTERACTIONS` | `true` | No |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | No |
| `GEMINI_EMBEDDING_DIMENSIONS` | `768` | No |
| `GEMINI_EMBEDDING_BATCH_SIZE` | `64` | No |
| `GEMINI_EMBEDDING_CACHE_MAX` | `512` | No |
| `RAG_VECTOR_BACKEND` | `pgvector` | No |
| `STORAGE_BACKEND` | `supabase` | No |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | No |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase `service_role` key | **Yes** |
| `SUPABASE_DB_URL` | Supabase Pooler PostgreSQL URI (`?sslmode=require`) | **Yes** |
| `SUPABASE_STORAGE_BUCKET` | `scholarforge-files` | No |
| `SUPABASE_STORAGE_QUOTA_MB` | `950` | No |
| `SUPABASE_SIGNED_URL_EXPIRE_SECONDS` | `300` | No |
| `CORS_ALLOWED_ORIGINS` | Exact deployed Vercel URL (no trailing slash, e.g., `https://scholarforge.vercel.app`) | No |
| `MAX_UPLOAD_SIZE_MB` | `20` (capped at `50` in `supabase` mode) | No |
| `MAX_UPLOAD_FILES_PER_REQUEST` | `5` | No |
| `MAX_PDF_PAGES` | `80` | No |
| `MAX_PAPERS_PER_PROJECT` | `10` | No |
| `MAX_CONCURRENT_DOCUMENT_OPS` | `1` | No |
| `AI_RATE_LIMIT_PER_MINUTE` | `15` | No |
| `AI_RATE_LIMIT_PER_DAY` | `120` | No |
| `RAG_CHUNK_SIZE` | `1000` | No |
| `RAG_CHUNK_OVERLAP` | `150` | No |
| `RAG_TOP_K` | `6` | No |
| `ENABLE_OCR_FALLBACK` | `false` | No |

4. Deploy and copy your Render URL: `https://<your-render-service>.onrender.com`.

> **Render Production CORS Note:** When `ENVIRONMENT=production`, `localhost:5173` and `127.0.0.1:5173` are **not** auto-added, and wildcard `*` entries are ignored. Set `CORS_ALLOWED_ORIGINS` to your exact Vercel origin(s), comma-separated.

---

### Step E — Vercel Frontend Configuration (Already Deployed)

1. Open your existing **Vercel Project → Settings → General**:
   - **Root Directory:** `frontend`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
2. Open **Settings → Environment Variables**:
   - Add `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com` (no trailing slash).
   - Remove/leave empty any secret variables — **never** add `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `MONGODB_URI`, or `JWT_SECRET` to Vercel.
3. [`frontend/vercel.json`](../frontend/vercel.json) already configures SPA browser-history rewrites (`/(.*) -> /index.html`) and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
4. Trigger a **Redeploy** in Vercel after updating `VITE_API_BASE_URL`.

---

## 3. Verification Checklist (After Manual Deployment)

Run these checks in order after Render and Vercel are live:

1. **Backend Health:** Open `https://<render-url>/api/health` and confirm:
   - `"status": "ok"`
   - `"environment": "production"`
   - `"database_mode": "mongodb"` and `"database_connected": true`
   - `"storage_backend": "supabase"`
   - `"vector_backend": "pgvector"`
   - `"embedding_model": "gemini-embedding-001"`
   - `"embedding_dimensions": 768`
2. **Auth & Project Persistence:** Register a user, create a project, and verify it persists in MongoDB Atlas.
3. **PDF Upload & Supabase Storage:** Upload a small research PDF. Verify the object appears in Supabase Storage bucket `scholarforge-files` at `<user_id>/<project_id>/<paper_id>/<filename>.pdf` and `extracted_text.json` alongside it.
4. **Private Download & Signed URL:** Download the PDF via the app (`/api/papers/{id}/download`) and test `/api/papers/{id}/signed-url`. Confirm a second user receives `403 Forbidden`.
5. **RAG Indexing & pgvector:** Click **Index Papers for RAG**. Confirm rows appear in Supabase `public.document_chunks` with `embedding_model = 'gemini-embedding-001'` and `embedding_dimensions = 768`.
6. **RAG Isolation & Answer:** Ask a question in RAG Chat and verify inline citations + page numbers. Confirm a second user gets `403` on the first user's project/history and cannot retrieve chunks.
7. **Report Export:** Generate a PDF and DOCX report, confirm download works, and verify files exist in `scholarforge-files` under `<user_id>/<project_id>/reports/`.
8. **Restart Persistence:** Click **Manual Deploy → Restart** on Render. After wake-up, confirm the project, PDF download, report download, and RAG chat still work with zero data loss.

---

## 4. Free-Tier Limitations & Operational Notes

- **Render Free cold starts:** Services spin down after ~15 minutes of inactivity; the first request can take 30–60 seconds to wake up.
- **Render Free 512 MB RAM:** Production excludes `torch`, `sentence-transformers`, `chromadb`, and lazy-loads `fitz`, `reportlab`, `docx`, and `google.genai`. Uploads are read in bounded 1 MB chunks and document ops are serialized via `MAX_CONCURRENT_DOCUMENT_OPS=1`. Large/scanned PDFs or heavy concurrent traffic may still approach memory limits.
- **Render ephemeral disk:** `/tmp` is wiped on restart/redeploy; permanent files live strictly in Supabase Storage.
- **In-memory rate limiter & task tracker:** `UserAIRateLimiter`, Gemini cooldown state, and background batch task status live in process memory and reset on service restart (acceptable for a single-instance free demo).
- **Supabase Free limits:** 500 MB PostgreSQL database, 1 GB Storage total, **50 MB per-file maximum** (hard-enforced in code), and projects pause after 7 days of inactivity. `SUPABASE_STORAGE_QUOTA_MB=950` provides a safety buffer before hitting 1 GB.
- **Gemini API Free Tier quotas:** Subject to RPM/TPM/RPD limits. Embedding generation uses bounded retries, caching, and clear `429` error messages; it never falls back to text-generation models.
- **No OCR in production:** `ENABLE_OCR_FALLBACK=false` and `pytesseract`/`pillow` are excluded from `requirements-prod.txt` to stay within Render Free memory.

---

## 5. Troubleshooting: Supabase Storage `403 new row violates row-level security policy`

### Root Cause
When uploading to the private bucket `scholarforge-files` using Supabase's newer secret API key format (`sb_secret_...`), the previous `SupabaseStorageAdapter` had two issues:
1. It unconditionally sent **`Authorization: Bearer <sb_secret_...>`** even though `sb_secret_...` keys are **not JWTs**.
2. It unconditionally sent **`x-upsert: true`**, which forces Supabase Storage to execute an `INSERT ... ON CONFLICT DO UPDATE RETURNING *` requiring overwrite/`SELECT`/`UPDATE` permissions instead of a simple `INSERT`.

### Fixes Applied
- Added `classify_supabase_key_format()` (returns `empty`, `sb_secret`, `sb_publishable`, `legacy_jwt`, or `other` — never logs the key).
- Updated `SupabaseStorageAdapter._headers()` in `backend/app/services/storage_service.py` to send **`apikey` only** for `sb_secret_...` keys (and preserve `apikey` + `Authorization: Bearer` for legacy `service_role` JWTs).
- Rejected `sb_publishable_...` keys upfront with an actionable `StorageError`.
- Changed `upload_bytes()` default to **`x-upsert: false`**.
- Added `object_exists()` (`HEAD`) check and orphan PDF cleanup when extracted-text upload fails in `papers.py`; `attach-pdf` deletes previous objects before saving replacements with `upsert=False`.
- Expanded `_redact_supabase_error()` to redact `sb_secret_...`, `sb_publishable_...`, and JWT strings.
- Added safe live diagnostic script: `backend/scripts/check_supabase_storage.py` (never prints credentials).

To run the diagnostic directly on Render Shell (or locally with Supabase env vars exported):
```bash
cd backend
python scripts/check_supabase_storage.py
```

---

## 5A. Troubleshooting: Intermittent Gemini `400` (`response_mime_type` is only available in `v1beta`)

### Root Cause
1. **SDK API version drift:** Local dev (`backend/.venv`) ran `google-genai==1.47.0` (defaults to `v1beta`), while production (`backend/requirements-prod.txt`) specifies `google-genai>=1.0.0` (newer releases default the Gemini Developer API client to `v1`). `_call_gemini_sdk_generate()` created `genai.Client(api_key=..., http_options=types.HttpOptions(timeout=timeout_ms))` **without** `api_version="v1beta"`, so structured JSON requests using `response_mime_type="application/json"` were sent to `v1` and rejected with HTTP `400 INVALID_ARGUMENT`.
2. **Interactions payload mismatch:** Both `_call_gemini_interactions_rest()` and the misplaced `client.interactions.create(...)` branch inside `_call_gemini_sdk_generate()` passed GenerateContent-only `response_mime_type="application/json"` alongside raw JSON schema in `response_format`, instead of the Interactions API `response_format={"type": "text", "mime_type": "application/json", "schema": ...}`.
3. **Why it was intermittent:** Plain-text requests (e.g., RAG chat) did not send `response_mime_type`, and structured requests succeeded whenever `rest_interactions` succeeded directly — failing with `400` when falling back to `sdk_generate_content` on `v1`.
4. **Error classification gap:** HTTP `400` API-version/payload mismatches were grouped under `bad_request` and could trigger unnecessary fallback on the `interactions` path instead of failing fast with safe diagnostics.

### Fixes Applied (Commit `5acaedb`)
- **Explicit `v1beta` pinning for GenerateContent:** Added `GEMINI_GENERATE_CONTENT_API_VERSION = "v1beta"` and `_create_generate_content_client()` using `types.HttpOptions(api_version="v1beta", timeout=timeout_ms)` in `backend/app/services/ai_service.py` (and aligned `backend/scripts/check_gemini.py`). This overrides both newer SDK defaults and any `GOOGLE_GENAI_API_VERSION` environment override.
- **Compliant Interactions API payloads:** Added `_build_interactions_payload()` targeting `https://generativelanguage.googleapis.com/v1beta/interactions` using `response_format={"type": "text", "mime_type": "application/json", "schema": ...}` (never passing `response_mime_type`, `response_schema`, or `response_json_schema`).
- **Clean SDK fallback separation:** Removed the misplaced `client.interactions.create(...)` branch from `_call_gemini_sdk_generate()` so the `generate_content` fallback always executes `client.models.generate_content(...)` on `v1beta`.
- **Standardized structured output handling:** Enhanced `generate_structured()`, `_extract_text_from_sdk_response()` (handles `response.parsed` Pydantic/dict outputs and candidate text parts), and `_extract_json()` (clear sanitized errors for empty, truncated, malformed, or non-object JSON without fabricating data).
- **Diagnostic feature tagging & error classification:** Added `feature_context()` labels (`summarize_paper`, `compare_papers`, `research_gaps`, `literature_survey`, `peer_review`, `rag_chat`). HTTP `400` / `INVALID_ARGUMENT` version or payload mismatches are classified as `request_config_error`, do **not** trigger model fallback or cooldowns, and log only safe metadata (`method`, `api_version`, `feature`, `model`, redacted message).
- **Preserved separation:** `GeminiEmbeddingProvider` (`backend/app/services/embedding_service.py`) was kept on its own embedding endpoint configuration; it only gained `request_config_error` in its non-retryable check. The four-model fallback list (`gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3.7-flash`, `gemini-4-hydrogen`) and 429/404/503/504/timeout fallback behavior are unchanged.

---

## 5B. Gemini Free-Tier Quota & Model Failover Stabilization

### Root Cause of Misleading HTTP `429` Showing `"HTTP 503"`
In `backend/app/services/ai_service.py`, `_call_gemini()` set `saw_quota = True` when earlier models (`gemini-3.8-flash` / `gemini-4-hydrogen`) returned `429 quota_rpd`, then fell back to remaining candidates which returned `503 UNAVAILABLE`. At the end, because `saw_quota` was `True`, it raised `AIQuotaError` (mapped to HTTP `429`) with the misleading message:
`"All available Gemini model candidates hit quota/rate limits. Last error: Gemini model is temporarily overloaded or unavailable (HTTP 503)."`

### Model Catalog & Probe Findings (`models.list()` + minimal generation probes)
| Model ID | In `models.list()` (`generateContent`) | Live Probe Result | Active Default Status |
|---|---|---|---|
| `gemini-3.5-flash-lite` | Yes (1M in / 65K out) | **VERIFIED (`200 OK`)** locally & live on Render | **Primary** (`GEMINI_MODEL`) |
| `gemini-helium` | Yes (1M in / 65K out) | Transient **HTTP `503 UNAVAILABLE`** (`sdk_generate_content` & `rest_interactions`) | Excluded pending `200 OK` probe |
| `gemini-3.1-flash-lite` | Yes (1M in / 65K out) | Transient **HTTP `503 UNAVAILABLE`** (`sdk_generate_content` & `rest_interactions`) | Excluded pending `200 OK` probe |
| `gemini-3.8-flash` | Yes (1M in / 65K out) | Live **`429 quota_rpd`** (23/20 peak RPD in AI Studio) | Fallback 1 (cooled down when exhausted) |
| `gemini-4-hydrogen` | Yes (1M in / 65K out) | Not re-probed (22/20 peak RPD in AI Studio) | Fallback 2 (cooled down when exhausted) |
| `gemini-3.7-flash` | Yes | Removed from active candidates | Filtered via `PAUSED_GEMINI_MODELS` |
| `gemini-embedding-001` | Yes (`embedContent`) | Preserved at 768 dims | Embedding only (never text fallback) |

> **Manual Render Dashboard Action:** Update `GEMINI_MODEL=gemini-3.5-flash-lite` and `GEMINI_FALLBACK_MODELS=gemini-3.8-flash,gemini-4-hydrogen` in Render Dashboard → Environment if manually overridden. Also confirm in Render Dashboard which Google AI Studio project owns the deployed `GEMINI_API_KEY` (agent has no access to Render private logs or secret values).

### Fixes Applied
- **Accurate HTTP status mapping (`ai_service.py`, `analysis.py`, `rag.py`):** Added `AIUnavailableError` → HTTP **`503`**; preserved `AIQuotaError` → HTTP **`429`**, `AIConfigurationError` → HTTP **`503`**, and `AIProviderError` → HTTP **`502`**. Mixed `429 + 503` and all-`503` failures now return HTTP **`503`** instead of a misleading `429`.
- **Richer safe error classification & telemetry:** `classify_gemini_error()` now extracts `google_status` (`RESOURCE_EXHAUSTED`, `UNAVAILABLE`, `INVALID_ARGUMENT`, etc.), `retry_delay`, and HTTP status across all failure branches; `ModelCooldownManager` records `last_http_status`, `last_google_status`, `last_retry_delay_seconds`, and `status_label` (`Verified Available`, `Unverified (Pending Call)`, `Quota Exhausted (RPD/RPM/TPM)`, `Temporarily Overloaded (503)`).
- **Concurrency & token bounds:** Added per-model semaphore (`GEMINI_MAX_CONCURRENCY_PER_MODEL=2`), bounded exponential backoff for `503`/`timeout`, `GEMINI_MAX_OUTPUT_TOKENS=6144`, and `thinking_level=low` where supported.
- **Embedding TPM/RPM protection (`embedding_service.py`, `rag_service.py`):** Preserved `gemini-embedding-001` (768 dims); added TPM-aware character batch cap (`GEMINI_EMBEDDING_MAX_CHARS_PER_BATCH=24000`), `GEMINI_EMBEDDING_BATCH_SIZE=32`, inter-batch pacing (`0.25s`), embedding API concurrency semaphore (`1`), duplicate chunk prevention across papers in an indexing pass, and partial indexing failure reporting (`failed_papers`, `partial_failure`).
- **Settings UI (`frontend/src/pages/SettingsPage.jsx`):** Clearly distinguishes `Verified Available` vs `Unverified (Pending Call)` vs `Quota Exhausted` vs `Temporarily Overloaded (503)` with last error category and HTTP status.

---

## 6. Honest Verification Matrix

| Check | Status | Method / Notes |
|---|---|---|
| Local backend test suite (`pytest`, excluding Playwright & live Gemini tests) | **Passed (46/46)** | Previous 37/37 + 9 new tests in `backend/tests/test_gemini_quota_stabilization.py` |
| Frontend production build (`npm run build`) | **Passed** | `vite build` exit 0 (`2,074` modules) |
| Minimal local real Gemini structured-output smoke test | **Passed (2/2)** | `gemini-3.5-flash-lite`: `rest_interactions` (`{'ok': True, 'label': 'interactions_ok'}`) and `sdk_generate_content` on `v1beta` (`{'ok': True, 'label': 'sdk_v1beta_ok'}`). A separate `ResearchGapsResult` REST probe returned transient HTTP `503` (not `400`) |
| `backend/app/services/rag_service.py` restoration & syntax | **Passed** | Passed `py_compile` and tests |
| Production lazy-import check (no `torch`, `sentence_transformers`, `chromadb`, `mongomock`, `fitz`, `reportlab`, `docx` at startup) | **Passed** | Verified via isolated subprocess in `test_cloud_adapters.py` |
| `GeminiEmbeddingProvider` (batching, L2 norm, 768 dims, caching, retries, RPD/auth/404 handling, no text fallback) | **Passed (mocked)** | Not called live to avoid wasting Gemini quota |
| `PgVectorStore` (parameterized SQL, `user_id`/`project_id` isolation, model/dim filters, delete scoping, redaction) | **Passed (mocked)** | Live pgvector insert/search pending end-to-end test |
| `SupabaseStorageAdapter` (isolated paths, `apikey`-only for `sb_secret_`, `x-upsert: false`, upload/exists/download/delete, signed URL, no local writes, 50 MB cap) | **Passed (mocked)** | Live probe pending `SUPABASE_*` env vars locally |
| Frontend production build (`npm run build`) & `dist/` secret/localhost audit | **Skipped (unchanged)** | No frontend files modified in commit `5acaedb` (previous build passed cleanly) |
| Deployed Render `/api/health` (`https://ai-literature-review.onrender.com/api/health`) | **Passed (live)** | Returned `status: "ok"`, `environment: "production"`, `database_mode: "mongodb"`, `database_connected: true`, `storage_backend: "supabase"`, `vector_backend: "pgvector"`, `embedding_model: "gemini-embedding-001"`, `embedding_dimensions: 768` |
| Live Render production structured-output verification (commit `5acaedb`) | **Passed (live)** | Controlled temp project (cleaned up, `DELETE 200`): `POST /api/analysis/research-gaps/{pid}` → `200 OK` (`10.75s`, 2 gaps, all 8 schema keys) and `POST /api/analysis/summarize/{paper_id}` → `200 OK` (`4.1s`, all 12 schema keys). Both returned `ai_meta.api_version="v1beta"`, `method="rest_interactions"`, `model_used="gemini-3.5-flash-lite"` (automatic fallback after `gemini-3.8-flash` hit `quota_rpd`). Live `sdk_generate_content` fallback was verified locally rather than forced on production. |
| Live MongoDB Atlas ping from current local machine | **Failed (`ServerSelectionTimeoutError`)** | Local network/IP allowlist issue only; MongoDB Atlas **is connected** live on Render |
| Live Supabase PDF upload → PyMuPDF → Gemini embeddings → pgvector → RAG answer → report download | **Not Yet Verified Live** | Outside scope of this Gemini structured-output fix; pending end-to-end cloud test |
