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
   - Copy **service_role** secret key → `SUPABASE_SERVICE_ROLE_KEY` (**never** put this in Vercel/React!)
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

## 5. Honest Verification Matrix (Pre-Deployment Local Audit)

| Check | Status | Method / Notes |
|---|---|---|
| Local backend test suite (`pytest`, excluding Playwright & live Gemini tests) | **Passed (27/27)** | Includes auth, projects, papers/PDF, citations, analysis, reports, search, local ChromaDB RAG, Gemini failover, and new cloud adapter tests |
| `backend/app/services/rag_service.py` restoration & syntax | **Passed** | Restored from Git HEAD (`12,256 bytes`), refactored cleanly, passed `py_compile` and tests |
| Production lazy-import check (no `torch`, `sentence_transformers`, `chromadb`, `mongomock`, `fitz`, `reportlab`, `docx` at startup) | **Passed** | Verified via isolated subprocess in `test_cloud_adapters.py` |
| `GeminiEmbeddingProvider` (batching, L2 norm, 768 dims, caching, retries, RPD/auth/404 handling, no text fallback) | **Passed (mocked)** | Not called live to avoid wasting Gemini quota |
| `PgVectorStore` (parameterized SQL, `user_id`/`project_id` isolation, model/dim filters, delete scoping, redaction) | **Passed (mocked)** | Live test pending `SUPABASE_DB_URL` credentials |
| `SupabaseStorageAdapter` (isolated paths, upload/download/delete, signed URL, no local writes, 50 MB cap, path traversal rejection) | **Passed (mocked)** | Live test pending `SUPABASE_URL` & `SUPABASE_SERVICE_ROLE_KEY` |
| Frontend production build (`npm run build`) & `dist/` secret/localhost audit | **Passed** | Clean build (`vite build` exit 0); only `axios`'s internal non-browser fallback `"http://localhost"` and static UI help text mentioning `GEMINI_API_KEY` |
| Live MongoDB Atlas ping from current machine | **Failed (`ServerSelectionTimeoutError`)** | Check Atlas IP Access List / cluster paused state / local network firewall before Render launch |
| Live Supabase Storage & pgvector end-to-end | **Not Yet Tested** | Supabase credentials are not configured in local `.env` |
| Live Render Free deployment & restart persistence | **Not Yet Tested** | Manual deployment required |
| Live Vercel → Render CORS handshake | **Not Yet Tested** | Pending manual Render deployment and setting `VITE_API_BASE_URL` on Vercel |
