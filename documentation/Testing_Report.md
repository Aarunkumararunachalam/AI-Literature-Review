# Testing Report — AI-Powered Literature Review Tool

## 1. Frontend Production Build Verification
- **Command**: `cd frontend; npm run build`
- **Result**: Passed (`vite v7.3.8` built 2,074 modules into `frontend/dist/` in `12.17s` with exit code `0`).

## 2. Backend Unit & API Integration Tests (Pytest)
- **Command**: `cd backend; .\.venv\Scripts\python.exe -m pytest -v tests/ --ignore=tests/test_e2e_playwright.py`
- **Result**: **8 passed in 5.13s** (exit code `0`).

| Test File | Scope & Assertions | External Mocking Used | Status |
|---|---|---|---|
| `tests/test_auth.py` | Registration, password validation, duplicate email 409, login, invalid credentials 401, JWT `/api/auth/me` protection | `mongomock` database | PASSED |
| `tests/test_projects.py` | Project CRUD, cross-user isolation (403 Forbidden), cascade deletion | `mongomock` database | PASSED |
| `tests/test_search.py` | Concurrent Semantic Scholar + arXiv + Crossref search, deduplication, graceful handling of Crossref failure, adding metadata-only paper, duplicate DOI prevention | Mocked HTTP search provider methods | PASSED |
| `tests/test_papers_pdf.py` | Valid multi-page PyMuPDF extraction, non-PDF rejection, corrupted PDF rejection, encrypted PDF rejection, scanned PDF `ocr_required` flagging, duplicate SHA-256 rejection, owner-only PDF download & delete | Real PyMuPDF (`fitz`) + temp filesystem | PASSED |
| `tests/test_analysis.py` | Missing API key HTTP 503 check, structured 12-point summary + edit/save, multi-paper comparison, categorized research gaps, literature survey + IEEE references, educational peer review simulation | Mocked `ai_service.generate_text` | PASSED |
| `tests/test_rag.py` | LangChain `RecursiveCharacterTextSplitter`, persistent ChromaDB indexing with `user_id`/`project_id`/`paper_id`/`page_number`/`chunk_index`, cross-user retrieval isolation, RAG chat & MongoDB history persistence | Deterministic 16-d test embedder + mocked `ai_service.generate_text`; real ChromaDB `PersistentClient` | PASSED |
| `tests/test_citations.py` | IEEE, APA 7th, and MLA 9th citation formatting from real paper metadata | `mongomock` database | PASSED |
| `tests/test_reports.py` | ReportLab PDF generation (verified via PyMuPDF parse) & `python-docx` DOCX generation (verified via `docx.Document`), download authorization (403 for non-owner) | Real ReportLab + `python-docx`; mocked summary LLM call | PASSED |

## 3. Full-Stack Browser End-to-End Test (Playwright)
- **Command**: `cd backend; .\.venv\Scripts\python.exe -m pytest -v tests/test_e2e_playwright.py`
- **Result**: **1 passed in 13.57s** (exit code `0`).
- **Scope Verified in Headless Microsoft Edge**:
  - Live FastAPI Uvicorn server (`127.0.0.1:8001`) + Vite production preview (`127.0.0.1:5174`).
  - User registration on `/register` -> redirect to `/dashboard`.
  - Project creation on `/projects`.
  - Real PDF upload and PyMuPDF text extraction on `/upload` (`Text Extracted` badge verified).
  - IEEE & APA 7th citation generation on `/citations`.
  - Navigation across all remaining modules (`/search`, `/compare`, `/research-gaps`, `/literature-survey`, `/rag-chat`, `/peer-review`, `/reports`, `/settings`).
  - Logout confirmation flow and re-login on `/login` with zero uncaught browser JS errors.

## 4. External Integrations Scope Note
- External LLM calls (`GEMINI_API_KEY` / `OPENAI_API_KEY`), MongoDB Atlas remote cluster (`MONGODB_URI`), and live SentenceTransformer HuggingFace model download were not executed against live cloud credentials during automated tests because no `.env` cloud credentials were configured in this local workspace. All integration code, Pydantic validation, error handling, and configuration templates are implemented and ready for live credentials.
