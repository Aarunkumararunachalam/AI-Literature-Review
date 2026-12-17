# Live Integration Verification & Quality Audit Report

**Project**: AI-Powered Literature Review Tool (ScholarForge AI)  
**Verification Date**: 2026-12-06  
**Workspace**: `c:\Literature Review Tool`

---

## 1. Environment & Credential Audit

Before running live checks, `.env` files and process environment variables were inspected:

| Variable | Status in Workspace | Impact on Live Verification |
|---|---|---|
| `MONGODB_URI` | Not configured (`NOT_SET`) | Remote MongoDB Atlas tests could not be executed; backend used `mongomock` local fallback (`ALLOW_LOCAL_DB_FALLBACK=true`). |
| `GEMINI_API_KEY` | Not configured (`NOT_SET`) | Live Google Gemini generation calls could not be executed; missing-key HTTP `503` guard was verified live. |
| `OPENAI_API_KEY` | Not configured (`NOT_SET`) | Live OpenAI generation calls could not be executed. |
| `SEMANTIC_SCHOLAR_API_KEY` | Not configured (`NOT_SET`) | Unauthenticated Semantic Scholar API returned HTTP `429` rate limit during live search; graceful degradation verified. |
| `JWT_SECRET` | Not set in env (uses dev default locally) | Production startup guard added in `app/main.py` to reject dev secret when `ENVIRONMENT=production`. |

---

## 2. Tests Performed & Actual Observed Results

### A. Live Academic Search (Real HTTP Requests)
- **Query tested**: `"retrieval augmented generation"` (`limit=10`, no mocks).
- **Results**:
  - **arXiv API**: **SUCCEEDED** — returned 10 real papers with titles, authors, abstracts, years (2023–2026), and open-access PDF URLs.
  - **Crossref API**: **SUCCEEDED** — returned 10 real scholarly records with DOIs and publisher links.
  - **Semantic Scholar API**: **RATE LIMITED (`429`)** — unauthenticated request returned HTTP `429`; search service logged the warning, retried once, and degraded gracefully without failing the request.
  - **Deduplication & Source Diversity**: 20 raw records deduplicated to 18 unique papers; round-robin source interleaving returned a balanced top-10 (`5 arXiv`, `5 Crossref`).

### B. Live Open-Access PDF Download & PyMuPDF Extraction
- **Source**: Real arXiv PDF downloaded via `pdf_service.fetch_open_access_pdf("https://arxiv.org/pdf/2506.06962v3")` (`8,870,231` bytes).
- **Extraction Result**:
  - Extracted **18 pages**, **68,757 characters**, status `extracted`.
  - Inferred title: `AR-RAG: Autoregressive Retrieval Augmentation for Image Generation`.
  - Page numbers preserved for chunk-level source attribution.

### C. Live ChromaDB + Real `sentence-transformers/all-MiniLM-L6-v2` Embeddings
- **Embedding Model**: Loaded real `sentence-transformers/all-MiniLM-L6-v2` weights from HuggingFace Hub cache.
- **Indexing**: Split the 18-page real PDF via LangChain `RecursiveCharacterTextSplitter` (`chunk_size=1000`, `chunk_overlap=150`) into **86 chunks** and stored them in persistent ChromaDB (`PersistentClient`).
- **Retrieval & Isolation**:
  - Query `"retrieval augmented generation methodology evaluation"` under `user_a`: returned **3 relevant hits** (`Page 1 | Chunk 1 | Score 0.6333`, `Page 3 | Chunk 9 | Score 0.616`, `Page 2 | Chunk 7 | Score 0.6066`).
  - Same query under `user_b`: returned **0 hits**, confirming strict `user_id` + `project_id` vector isolation.

### D. Real PDF & DOCX Report Generation
- Generated formatted reports via `report_service` from the live extracted arXiv paper payload:
  - **ReportLab PDF**: `3,065` bytes; parsed cleanly with PyMuPDF (`fitz`), confirming valid PDF structure and readable text.
  - **`python-docx` DOCX**: `38,174` bytes; parsed cleanly with `docx.Document` (`19` paragraphs).

### E. Live Full-Stack Browser Audit (Playwright + Headless Microsoft Edge)
- **Servers**: Live Uvicorn (`127.0.0.1:8001`) + Vite production preview (`127.0.0.1:5174`, `frontend/dist/`).
- **Verified Flows**:
  1. Registration (`/register`) -> automatic redirect to `/dashboard`.
  2. Project creation (`/projects`).
  3. Real multi-page PDF upload & PyMuPDF extraction (`/upload`, `Text Extracted` status verified).
  4. Citation generation in IEEE and APA 7th styles (`/citations`).
  5. Navigation and rendering across `/search`, `/compare`, `/research-gaps`, `/literature-survey`, `/rag-chat`, `/peer-review`, `/reports`, and `/settings` with **zero uncaught browser JS errors**.
  6. Live missing-credential error banner verified on `/peer-review` (`GEMINI_API_KEY is not configured...`, HTTP `503`).
  7. Top header notifications popover and search shortcut (`header input -> /search?q=transformer`).
  8. Logout confirmation modal, invalid login error banner (`Invalid email or password.`, HTTP `401`), and valid re-login.
- **Result**: `tests/test_e2e_playwright.py` **PASSED** (exit code `0`).

### F. Backend Unit & Integration Suite (Pytest)
- **Command**: `.\.venv\Scripts\python.exe -m pytest -v tests/ --ignore=tests/test_e2e_playwright.py`
- **Result**: **8 passed** (exit code `0`) covering `test_auth`, `test_projects`, `test_search`, `test_papers_pdf`, `test_analysis`, `test_rag`, `test_citations`, and `test_reports` (using `mongomock`, mocked LLM/search transport, and deterministic test embedder).

---

## 3. Defects Found & Fixed During Audit

1. **Missing `boto3` dependency for Render S3 storage**: `storage_service.py` imported `boto3` when `STORAGE_BACKEND=s3` (configured in `render.yaml`), but `boto3` was absent from `backend/requirements.txt`. Added `boto3>=1.35.0`.
2. **Incomplete S3 persistence across restarts**: `StorageService` previously backed only raw PDFs to S3, leaving extracted text JSON (`extracted_text/<paper_id>.json`) and generated reports on ephemeral local disk. Extended `StorageService` and `reports.py` so PDFs, extracted text JSON, and generated reports all read/write/delete from S3 when `STORAGE_BACKEND=s3`.
3. **Orphan RAG chat sessions on AI failure**: `POST /api/rag/chat` previously inserted a new `chat_sessions` document before calling `rag_service.answer_question`, leaving empty sessions in MongoDB on `503` missing-key errors. Moved new session insertion to occur only after a successful AI response.
4. **Search result source skew**: Sorting globally by `pdf_available` caused arXiv results to fill all 10 slots when `limit=10`, hiding peer-reviewed Crossref entries. Added source-diverse round-robin interleaving and a single `1.2s` retry on Semantic Scholar HTTP `429`.
5. **Production JWT secret safety**: Added a startup guard in `app/main.py` lifespan that blocks `ENVIRONMENT=production` startup if `JWT_SECRET` is unset, `< 16` chars, or left as the dev default.
6. **Filename header sanitization**: Applied `sanitize_filename()` to `Content-Disposition` headers in `papers.py` and `reports.py`.
7. **Frontend state hygiene**: Reset `addedKeys` on project switch in `SearchPapersPage.jsx`, reset `batchTask`/alerts on project switch in `UploadAnalyzePage.jsx`, and preserved the user's typed question if `RagChatPage.jsx` encounters an API error.

---

## 4. Services Successfully Connected vs. Unavailable

### Verified Live
- FastAPI + Uvicorn backend & Vite React frontend (`npm run build` + `vite preview`)
- arXiv API (real search + real PDF download)
- Crossref API (real search)
- PyMuPDF (`fitz`) real PDF extraction
- `sentence-transformers/all-MiniLM-L6-v2` + ChromaDB `PersistentClient`
- ReportLab PDF & `python-docx` DOCX generation

### Not Executed Live (Missing Credentials / Rate Limit)
- **MongoDB Atlas (`MONGODB_URI`)**: Not configured in workspace; verified via `pymongo`-compatible `mongomock` fallback instead.
- **Google Gemini API (`GEMINI_API_KEY`) / OpenAI API (`OPENAI_API_KEY`)**: Not configured in workspace; live LLM generation (summarization, comparison, gap analysis, literature survey, peer review, and RAG answer synthesis) could not be verified against live LLM endpoints.
- **Semantic Scholar API**: Returned HTTP `429` without `SEMANTIC_SCHOLAR_API_KEY`.

---

## 5. Remaining Manual Configuration & Deployment Limitations

### Required Manual Setup
1. Copy `.env.example` to `.env` in `c:\Literature Review Tool`.
2. Set `MONGODB_URI` to your MongoDB Atlas SRV connection string and set `ALLOW_LOCAL_DB_FALLBACK=false` in production.
3. Set `GEMINI_API_KEY` (and/or `OPENAI_API_KEY`) and a strong random `JWT_SECRET`.
4. Optionally set `SEMANTIC_SCHOLAR_API_KEY` to avoid unauthenticated `429` rate limits.

### Render Deployment Persistent Storage Limitations
- **Ephemeral Disk Warning**: Render free-tier web services do **not** persist local disk across container restarts, sleeps, or redeploys.
- **Uploaded PDFs, Extracted Text & Reports**: `render.yaml` configures `STORAGE_BACKEND=s3`; you **must** supply `S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY` (e.g., Cloudflare R2 or AWS S3) so files survive restarts.
- **ChromaDB Persistence**: Local `CHROMA_PERSIST_DIRECTORY` (`./data/chroma_db`) will be wiped on Render free-tier restarts. For production persistence, either upgrade to a Render Persistent Disk, migrate vector storage to a managed vector service (e.g., Chroma Cloud / Qdrant Cloud), or trigger re-indexing from S3-backed `extracted_text` JSON files after container startup.
