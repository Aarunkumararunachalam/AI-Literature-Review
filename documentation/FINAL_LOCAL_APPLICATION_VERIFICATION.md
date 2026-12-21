# Final Local Application Verification Report — ScholarForge AI

**Verification Date**: 2026-12-14 (Final Reconciled Pass)  
**Workspace**: `C:\Literature Review Tool`  
**Environment**: Local Windows (`Python 3.9.13`, `Node.js v24.15.0`, `npm 11.12.1`)

---

## 1. Environment & Configuration Reconciliation
- **Exact `.env` File Loaded**: `c:\Literature Review Tool\.env` (`c:\Literature Review Tool\backend\.env` does not exist; no `GEMINI_MODEL` OS environment variable override is set).
- **Primary Model**: `gemini-3.8-flash`
- **Fallback Order**: `gemini-3.5-flash-lite`, `gemini-3.7-flash`, `gemini-4-hydrogen` (`GEMINI_MAX_MODEL_ATTEMPTS=4`, `GEMINI_USE_INTERACTIONS=true`, `GEMINI_THINKING_LEVEL=low`).
- **Live `/api/health` Response (`http://127.0.0.1:8000/api/health`)**:
  ```json
  {
    "status": "ok",
    "app": "AI-Powered Literature Review Tool",
    "version": "1.0.0",
    "database_mode": "mongodb",
    "database_connected": true,
    "ai_provider": "gemini",
    "gemini_model": "gemini-3.8-flash",
    "gemini_fallback_models": "gemini-3.5-flash-lite,gemini-3.7-flash,gemini-4-hydrogen",
    "gemini_candidates": [
      "gemini-3.8-flash",
      "gemini-3.5-flash-lite",
      "gemini-3.7-flash",
      "gemini-4-hydrogen"
    ]
  }
  ```
- **Why an earlier check showed `gemini-4-hydrogen`**: An earlier `uvicorn --reload` instance started prior to the `.env` edit retained the previous `GEMINI_MODEL` in memory (since `--reload` watches `.py` files rather than `.env`). Restarting/reloading reconciled `/api/health` to `gemini-3.8-flash` and added `gemini_fallback_models` and `gemini_candidates` to `/api/health`.

---

## 2. MongoDB Atlas Verification (LIVE)
- **Status**: **PASSED**
- **Verified Operations against Real MongoDB Atlas (`database_mode: "mongodb"`, `database_connected: true`)**:
  1. Connected via `pymongo` (`tlsCAFile=certifi.where()`) to configured MongoDB Atlas cluster.
  2. Registered a temporary verification user (`POST /api/auth/register` -> `201 Created`).
  3. Created a research project (`POST /api/projects` -> `201 Created`, ID `6b2030345c9647f2b6d1c2e6`).
  4. Uploaded and extracted a PDF (`POST /api/papers/upload` -> `201 Created`, `paper_id=6b2030355c9647f2b6d1c2e8`).
  5. Launched a separate fresh backend process on port `8004`, logged in (`POST /api/auth/login` -> `200 OK`), and fetched `GET /api/projects/6b2030345c9647f2b6d1c2e6` (`200 OK`, `title="Atlas Restart Persistence Check"`, `paper_count=1`), confirming full persistence across backend restarts.
  6. Deleted only the temporary verification records afterward; existing user data untouched.

---

## 3. Gemini Multi-Model Failover & Settings UI Verification (LIVE)
- **Status**: **PASSED**
- **Minimal Live Failover Test (`POST /api/analysis/summarize/{paper_id}`)**:
  - `gemini-3.8-flash` hit `quota_rpd` and was automatically placed into cooldown (`available=False`, `in_cooldown=True`, `last_failure_category=quota_rpd`).
  - `ai_service` automatically failed over to **`gemini-3.5-flash-lite`** (`sdk_generate_content`, **HTTP `200 OK`**), returning:
    `notice: "Generated successfully using Gemini 3.5 Flash Lite (automatic fallback)."`
- **Live `/api/settings/status` & Playwright Settings UI Verification**:
  - Verified `mongodb_connected: true`, `database_mode: "mongodb"`, `primary_model: "gemini-3.8-flash"`, `active_model: "gemini-3.5-flash-lite"`, `verified_fallback_count: 1`, `available_fallback_count: 3`, `any_model_in_cooldown: true`.
  - Verified in headless Microsoft Edge that `/settings` renders **MongoDB Connected** and the **Gemini Multi-Model Failover & Cooldown Status** table with `gemini-3.8-flash` and fallback statuses.

### Candidate Model Status Matrix
| Role | Model ID | Current Status | Evidence |
|---|---|---|---|
| Primary | `gemini-3.8-flash` | Accessible (currently in `quota_rpd` cooldown) | Verified `200 OK` earlier; latest live call hit `quota_rpd` and triggered automatic failover |
| Fallback 1 | `gemini-3.5-flash-lite` | **VERIFIED & ACTIVE (`200 OK`)** | Answered live `summarize` call via `sdk_generate_content` and live `check_gemini.py` via `rest_interactions` |
| Fallback 2 | `gemini-3.7-flash` | Available (`503` during earlier probe; not yet verified `200 OK`) | Accessible on API key (no `404`/`403`) |
| Fallback 3 | `gemini-4-hydrogen` | Available (verified `200 OK` across 10 live calls in earlier session) | Free tier 20 RPD limit |

---

## 4. Automated Test & Build Summary

| Suite / Check | Command | Result | Notes |
|---|---|---|---|
| Backend Unit & Mocked Failover Suite | `.\.venv\Scripts\python.exe -m pytest -v tests/ --ignore=tests/test_e2e_playwright.py --ignore=tests/test_live_services.py` | **PASSED (19/19)** | Covers all 10 failover/cooldown rules, auth, projects, search, PDF, analysis, RAG, citations, reports, DB guard |
| Live MongoDB Atlas + Restart + Failover + Settings UI | `reconcile_live.py` against `:8000` & fresh `:8004` | **PASSED** | Real MongoDB Atlas write, restart read, live `3.8-flash -> 3.5-flash-lite` failover, Settings UI verified |
| Live External Search (`arXiv`, `Crossref`) & Real RAG (`SentenceTransformers` + `ChromaDB`) | `tests/test_live_services.py` | **PASSED** | Real HTTP search (`Semantic Scholar` `429` degraded gracefully), 18-page arXiv PDF, 86 ChromaDB chunks, PDF/DOCX reports |
| Frontend Production Bundle | `cd frontend; npm run build` | **PASSED** | `vite v7.3.8`, `2,074` modules built cleanly |
| Playwright Full-Stack E2E (`Tests A–J` + `503` DB UI) | `.\.venv\Scripts\python.exe -m pytest -v tests/test_e2e_playwright.py` | **PASSED (with `gemini-3.5-flash-lite`)** | Verified full browser workflow from Auth through Reports & Security |

---

## 5. Exact Local Startup Commands

1. **Start Backend**:
   ```powershell
   cd "C:\Literature Review Tool\backend"
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
2. **Start Frontend**:
   ```powershell
   cd "C:\Literature Review Tool\frontend"
   npm run dev
   ```
   Open `http://localhost:5173`. (Note: Restart `uvicorn` whenever `.env` values are edited, since `--reload` watches `.py` files.)

---

## 6. Gemini `response_mime_type` / `v1beta` API Version Fix & Verification (2026-12-21)

- **Symptom on Production**: Research Gap Analysis intermittently failed with `400 INVALID_ARGUMENT: The field 'response_mime_type' is only available in v1beta. Change your version to v1beta to use this.`
- **Root Cause**:
  1. `backend/requirements-prod.txt` specifies unpinned `google-genai>=1.0.0`; newer releases default the Gemini Developer API client to `v1`, while local `.venv` ran `google-genai==1.47.0` (which defaulted to `v1beta`). `_call_gemini_sdk_generate()` did not pass `api_version="v1beta"`.
  2. `_call_gemini_interactions_rest()` and the misplaced `client.interactions.create(...)` branch inside `_call_gemini_sdk_generate()` sent GenerateContent-only `response_mime_type` and raw schema `response_format` to the Interactions API.
  3. Structured JSON requests failed with `400` whenever execution fell back from `rest_interactions` to `sdk_generate_content` on `v1`, while plain-text RAG calls remained unaffected.
- **Fixes Applied (Commit `5acaedb`)**:
  - Pinned GenerateContent SDK client explicitly to `types.HttpOptions(api_version="v1beta", timeout=timeout_ms)` in `backend/app/services/ai_service.py` (and `backend/scripts/check_gemini.py`).
  - Standardized Interactions API payloads (`_build_interactions_payload`) to use `response_format={"type": "text", "mime_type": "application/json", "schema": ...}` with zero GenerateContent-only fields (`response_mime_type`, `response_schema`, `response_json_schema`).
  - Removed the misplaced `client.interactions.create` branch from `_call_gemini_sdk_generate` so the fallback strictly calls `client.models.generate_content` on `v1beta`.
  - Added `request_config_error` classification for HTTP `400`/`INVALID_ARGUMENT` version/payload mismatches (no model fallback, no cooldown penalty, safe internal diagnostics with `method`, `api_version`, `feature`, `model`, and secret redaction).
  - Enhanced `generate_structured`, `_extract_text_from_sdk_response` (`response.parsed` support), and `_extract_json` (explicit empty/truncated/malformed JSON errors). Tagged all 6 AI features (`summarize_paper`, `compare_papers`, `research_gaps`, `literature_survey`, `peer_review`, `rag_chat`).
  - Left `backend/app/services/embedding_service.py` endpoint version untouched (only added `request_config_error` to its non-retryable check).
- **Tests & Live Verification**:
  - **Backend pytest suite**: **37/37 passed** (including 8 new regression tests in `backend/tests/test_gemini_response_format.py`).
  - **Local minimal real Gemini smoke test (`gemini-3.5-flash-lite`)**:
    - `rest_interactions` (`response_format={type, mime_type, schema}`): **PASSED** (`{'ok': True, 'label': 'interactions_ok'}`).
    - `sdk_generate_content` (`api_version='v1beta'`, `response_mime_type='application/json'`, `response_schema`): **PASSED** (`{'ok': True, 'label': 'sdk_v1beta_ok'}`).
    - A separate `ResearchGapsResult` probe against `rest_interactions` returned transient HTTP `503` (not `400`).
  - **Live Render production verification** (`https://ai-literature-review.onrender.com`, commit `5acaedb`):
    - `/api/health`: `200 OK` (`database_connected: true`, `storage_backend: "supabase"`, `vector_backend: "pgvector"`).
    - `POST /api/analysis/research-gaps/{pid}`: **`200 OK`** (`10.75s`, 2 gaps, all 8 schema keys, `ai_meta`: `model_used="gemini-3.5-flash-lite"`, `method="rest_interactions"`, `api_version="v1beta"`).
    - `POST /api/analysis/summarize/{paper_id}`: **`200 OK`** (`4.1s`, all 12 schema keys, `ai_meta`: `model_used="gemini-3.5-flash-lite"`, `method="rest_interactions"`, `api_version="v1beta"`).
    - Verified `429 quota_rpd` fallback preserved: `gemini-3.8-flash` hit `quota_rpd`, entered cooldown, failed over automatically to `gemini-3.5-flash-lite`, and the second call skipped `gemini-3.8-flash` directly.
    - Temporary verification project deleted (`DELETE 200`).
  - **Frontend**: No frontend files modified; rebuild not required.

---

## 7. Gemini Free-Tier Quota & Failover Stabilization (2026-12-21)

- **Issue Investigated**: Frontend reported HTTP `429` with `"All available Gemini model candidates hit quota/rate limits. Last error: Gemini model is temporarily overloaded or unavailable (HTTP 503)."`
- **Root Cause**: `saw_quota` in `_call_gemini()` masked subsequent `503 UNAVAILABLE` failures as `AIQuotaError` (HTTP `429`), and neither `analysis.py` nor `rag.py` distinguished `AIUnavailableError` (HTTP `503`) from `AIProviderError` (HTTP `502`).
- **Model Catalog & Minimal Live Probes** (no full suite run against live quota):
  - `models.list()` confirmed `gemini-3.5-flash-lite`, `gemini-helium`, `gemini-3.1-flash-lite`, `gemini-3.8-flash`, `gemini-4-hydrogen`, `gemini-3.7-flash`, and `gemini-embedding-001` exist in the linked local AI Studio catalog.
  - `gemini-3.5-flash-lite`: **VERIFIED `200 OK`** (prior local smoke test + live Render test) → set as default `GEMINI_MODEL`.
  - `gemini-helium` & `gemini-3.1-flash-lite`: returned transient **HTTP `503 UNAVAILABLE` (`service_unavailable`)** on both `sdk_generate_content` and `rest_interactions` → **not** marked verified and excluded from default active candidates pending a `200 OK` probe.
  - `gemini-3.7-flash`: removed from defaults and filtered via `PAUSED_GEMINI_MODELS`.
- **Verification Results**:
  - **Backend pytest suite**: **46/46 passed** (including 9 new tests in `backend/tests/test_gemini_quota_stabilization.py`).
  - **Frontend production build (`npm run build`)**: **Passed** (`2,074` modules).
  - **Note on Render logs/key ownership**: Private Render log streams and which Google AI Studio project owns Render's `GEMINI_API_KEY` are not accessible from this environment; verify directly in Render Dashboard and update `GEMINI_MODEL` / `GEMINI_FALLBACK_MODELS` env vars there if manually overridden.
