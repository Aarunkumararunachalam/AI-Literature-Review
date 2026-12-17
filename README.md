# AI-Powered Literature Review Tool (ScholarForge AI)

A full-stack, production-structured web application that helps students and researchers discover academic papers, upload and extract research PDFs, generate structured summaries, compare papers side-by-side, identify evidence-based research gaps, draft 11-section literature surveys, format IEEE/APA/MLA citations, simulate educational peer reviews, export PDF/DOCX reports, and query uploaded papers using **LangChain + SentenceTransformers + ChromaDB** Retrieval-Augmented Generation (RAG).

---

## 1. Problem Statement
Conducting a rigorous academic literature review involves querying multiple paper repositories, reading dozens of dense PDFs, tracking datasets/metrics/limitations across studies, formatting bibliographies accurately, and synthesizing gaps and surveys. Manual workflows are error-prone and time-intensive.

## 2. Objectives
- **Workflow A (Topic-Based Research)**: Discover ~10 relevant academic papers concurrently across Semantic Scholar, arXiv, and Crossref with deduplication, open-access PDF detection/ingestion, and manual PDF upload fallback.
- **Workflow B (Multi-PDF Research Analysis)**: Upload up to 10 PDFs per project, extract page-level text via PyMuPDF, generate 12-point structured summaries, compare papers, detect research gaps, generate literature surveys, query via RAG, and export PDF/DOCX reports.

---

## 3. Features
- **Authentication & Data Isolation**: Bcrypt password hashing, HS256 JWT tokens, protected routes, strict user/project ownership enforcement.
- **Live Dashboard**: Real-time counts from MongoDB, recent projects, activity feed, and source breakdown chart (`Recharts`).
- **Academic Paper Search**: Semantic Scholar, arXiv, and Crossref integrations with TTL caching, graceful partial-failure handling, and duplicate detection (DOI, external ID, normalized title).
- **PDF Upload & Extraction (PyMuPDF)**: Drag-and-drop multi-file upload (up to 10/project), file validation (`.pdf`, size limit, `%PDF` magic header, encryption/corruption checks), scanned PDF (`ocr_required`) detection with optional `pytesseract` OCR fallback, and page-number preservation.
- **12-Point AI Paper Summarization**: Structured JSON summaries (editable & exportable) enforcing non-fabrication rules.
- **Multi-Paper Comparison**: Side-by-side 10-parameter matrix plus common/conflicting findings.
- **Research Gap Analysis**: Categorizes explicit author limitations, author-suggested future work, and AI-inferred opportunities scoped strictly to the analyzed corpus.
- **Literature Survey Generator**: 11-section academic survey with IEEE/APA/MLA in-text citations, inline editing, and PDF/DOCX export.
- **RAG Research Chat**: LangChain `RecursiveCharacterTextSplitter` + local `sentence-transformers/all-MiniLM-L6-v2` + persistent ChromaDB vector storage with page-cited answers and MongoDB chat history.
- **Citation Generator**: IEEE, APA 7th, and MLA 9th formatting with missing-field warnings and copy/export.
- **AI Peer Review Simulator**: Educational 9-criterion scorecard, strengths/weaknesses, and revision recommendation with clear simulation disclaimer.
- **Report Generator**: In-browser preview and formatted PDF (`ReportLab`) & DOCX (`python-docx`) exports.

---

## 4. Technology Stack
- **Frontend**: React 18, Vite, JavaScript, Tailwind CSS, React Router, Axios, Lucide React, Recharts
- **Backend**: Python 3.9+, FastAPI, Uvicorn, Pydantic, PyMongo, Passlib (`bcrypt`), `python-jose` (JWT), SlowAPI
- **Database**: MongoDB Atlas (`pymongo`) with optional `mongomock` local zero-credential fallback
- **Vector Store & RAG**: ChromaDB (persistent local storage), LangChain (`langchain-text-splitters`), Sentence Transformers (`sentence-transformers/all-MiniLM-L6-v2`)
- **AI Providers**: Google Gemini (`google-genai`, primary), OpenAI (`openai`, optional)
- **PDF & Reports**: PyMuPDF (`fitz`), ReportLab, `python-docx`

---

## 5. System & RAG Architecture
Detailed diagrams and specifications live in:
- [Project Overview](documentation/Project_Overview.md)
- [System Architecture](documentation/System_Architecture.md)
- [Database Design](documentation/Database_Design.md)
- [RAG Implementation](documentation/RAG_Implementation.md)
- [API Documentation](documentation/API_Documentation.md)

---

## 6. Folder Structure
```text
c:\Literature Review Tool\
├── .env.example
├── .gitignore
├── render.yaml
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── core/          # config, database, security, tasks
│   │   ├── models/        # Pydantic schemas
│   │   ├── services/      # search, pdf, ai, rag, analysis, citation, report, storage
│   │   └── api/
│   │       ├── deps.py
│   │       └── routes/    # auth, projects, search, papers, analysis, rag, citations, reports, dashboard
│   └── tests/             # Pytest unit/integration + Playwright E2E tests
├── frontend/
│   ├── package.json
│   ├── vercel.json
│   ├── vite.config.js
│   └── src/
│       ├── api/
│       ├── context/
│       ├── components/
│       └── pages/
└── documentation/
```

---

## 7. Prerequisites & Installation

### Prerequisites
- Python 3.9+
- Node.js 18+ and npm
- MongoDB Atlas cluster URI (or set `ALLOW_LOCAL_DB_FALLBACK=true` for local testing)
- Google Gemini API key (or OpenAI API key)

### Environment Setup
```powershell
Copy-Item .env.example .env
```
Edit `.env` to configure:
- `MONGODB_URI`: MongoDB Atlas SRV connection string (`mongodb+srv://...`)
- `JWT_SECRET`: Strong random string
- `GEMINI_API_KEY`: Google Gemini API key (`AI_PROVIDER=gemini`)
- `GEMINI_MODEL`: Primary Gemini model ID (`gemini-4-hydrogen`)
- `GEMINI_FALLBACK_MODELS`: Comma-separated fallback models (`gemini-3.8-flash,gemini-3.5-flash-lite`)
- `GEMINI_THINKING_LEVEL`: Separate generation thinking setting (`low`, `medium`, or `high`)
- `OPENAI_API_KEY`: Optional OpenAI key (`AI_PROVIDER=openai`)
- `CHROMA_PERSIST_DIRECTORY`: Local path for persistent ChromaDB storage (default `./data/chroma_db`)

Verify Gemini model availability with:
```powershell
cd backend
.\.venv\Scripts\python.exe scripts/check_gemini.py
```

### Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser. Backend API docs are available at `http://127.0.0.1:8000/docs`.

---

## 8. Testing Instructions
Run backend unit & API integration tests (mocking external LLM/academic HTTP APIs while testing real PyMuPDF, ChromaDB, LangChain splitter, ReportLab, python-docx, and JWT auth):
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v tests/ --ignore=tests/test_e2e_playwright.py
```

Run the Playwright end-to-end browser suite (spins up live Uvicorn + Vite and exercises registration, project creation, PDF upload, citation generation, navigation, and logout/login):
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v tests/test_e2e_playwright.py
```

Build the frontend production bundle:
```powershell
cd frontend
npm run build
```

---

## 9. Deployment Instructions (Free-Tier Ready)
- **Frontend (Vercel)**: Connect `frontend/` directory, build command `npm run build`, output directory `dist`, environment variable `VITE_API_URL=https://<your-render-backend>.onrender.com`. `frontend/vercel.json` handles React Router SPA rewrites.
- **Backend (Render)**: Use `render.yaml`. Configure `MONGODB_URI`, `JWT_SECRET`, `GEMINI_API_KEY`, `FRONTEND_URL`, and S3-compatible object storage credentials (`STORAGE_BACKEND=s3`, `S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`).
- **Important Ephemeral Storage Constraints**:
  - Render free-tier web services do **not** provide persistent local disks across restarts/redeploys.
  - Do **not** store the sole copy of PDFs on Render's local disk in production; use `STORAGE_BACKEND=s3` (e.g., Cloudflare R2 free tier or AWS S3).
  - Local ChromaDB persistence (`CHROMA_PERSIST_DIRECTORY`) is designed for local/persistent-disk environments; on ephemeral hosting, either attach a persistent disk, re-index from stored S3 extracted text on startup, or swap to a managed vector database (e.g., Chroma Cloud / Qdrant Cloud).

---

## 10. Known Limitations & Troubleshooting
- **Missing AI Keys**: Without `GEMINI_API_KEY` or `OPENAI_API_KEY`, non-AI features (auth, projects, search, PDF upload/extraction, citations, settings) work normally, while AI endpoints return HTTP `503` with configuration instructions rather than fabricating output.
- **Paywalled Papers**: Academic search displays metadata and abstracts when open-access PDFs are unavailable; users can upload purchased/institutional PDFs manually.
- **Scanned PDFs**: PDFs without selectable text are flagged as `ocr_required`. Set `ENABLE_OCR_FALLBACK=true` and install Tesseract OCR if scanned-document OCR is required.
- **First-Time Embedding Download**: On first real RAG indexing run, `sentence-transformers/all-MiniLM-L6-v2` downloads ~90 MB from HuggingFace Hub and caches it locally.
