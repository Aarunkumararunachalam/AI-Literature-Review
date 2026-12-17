# API Documentation

Base URL (local development): `http://127.0.0.1:8000`  
Interactive OpenAPI / Swagger UI: `http://127.0.0.1:8000/docs`

All endpoints except `/api/health`, `/api/auth/register`, and `/api/auth/login` require `Authorization: Bearer <JWT_TOKEN>`.

## Health
- `GET /api/health` — Returns backend status, active AI provider, and database mode (`mongodb` or `mongomock_local_fallback`).

## Authentication
- `POST /api/auth/register` — Register user (`name`, `email`, `password`). Returns JWT + user profile.
- `POST /api/auth/login` — Authenticate user (`email`, `password`). Returns JWT + user profile.
- `GET /api/auth/me` — Get current authenticated user profile.

## Research Projects
- `POST /api/projects` — Create a project (`title`, `research_topic`, `description`).
- `GET /api/projects` — List projects owned by the authenticated user.
- `GET /api/projects/{project_id}` — Retrieve project details and counts.
- `PUT /api/projects/{project_id}` — Update project fields.
- `DELETE /api/projects/{project_id}` — Cascade delete project, papers, stored PDFs, ChromaDB collection, analyses, and reports.

## Academic Paper Search
- `GET /api/search/papers?q=<topic>&limit=10&sources=semantic_scholar,arxiv,crossref` — Concurrent deduplicated academic search with per-source status.
- `POST /api/search/add-paper` — Import paper metadata (and optional open-access PDF) into a project.

## PDF Upload & Management
- `POST /api/papers/upload` — Multipart upload of up to 10 PDFs per project; validates `.pdf`, size, header, encryption, duplicates, and extracts page-level text via PyMuPDF.
- `GET /api/papers/project/{project_id}` — List all papers in a project.
- `GET /api/papers/{paper_id}` — Get paper metadata, summary, and optional extracted pages (`?include_text=true`).
- `POST /api/papers/{paper_id}/attach-pdf` — Attach a manual PDF to a metadata-only paper.
- `GET /api/papers/{paper_id}/download` — Download stored PDF (ownership verified).
- `DELETE /api/papers/{paper_id}` — Remove paper, files, and ChromaDB chunks.

## AI Analysis
- `POST /api/analysis/summarize/{paper_id}` — Generate structured 12-point JSON summary.
- `GET /api/analysis/summary/{paper_id}` — Retrieve saved summary.
- `PUT /api/analysis/summary/{paper_id}` — Edit and save summary fields.
- `POST /api/analysis/summarize-project/{project_id}` — Async background batch summarization (`202 Accepted` + `task_id`).
- `POST /api/analysis/compare/{project_id}` — Multi-paper comparison across 10 parameters.
- `GET /api/analysis/comparisons/{project_id}` — List project comparisons.
- `POST /api/analysis/research-gaps/{project_id}` — Categorized research gap detection.
- `GET /api/analysis/research-gaps/{project_id}` — List project gap analyses.
- `POST /api/analysis/literature-survey/{project_id}` — Generate 11-section academic literature survey.
- `GET /api/analysis/literature-surveys/{project_id}` — List project surveys.
- `PUT /api/analysis/literature-survey/{survey_id}` — Edit and save literature survey.
- `POST /api/analysis/peer-review/{paper_id}` — Educational AI peer review simulation.
- `GET /api/analysis/peer-reviews/{paper_id}` — List peer reviews for paper.

## RAG Research Chat
- `POST /api/rag/index/{project_id}` — Chunk, embed, and store project papers in ChromaDB.
- `POST /api/rag/chat` — Retrieve top-k chunks and generate page-cited answers.
- `GET /api/rag/history/{project_id}` — List chat sessions for a project.
- `DELETE /api/rag/history/{project_id}/{session_id}` — Delete a chat session.

## Citations & Reports
- `POST /api/citations/generate` — Format `IEEE`, `APA`, or `MLA` in-text citations and bibliography.
- `POST /api/reports/preview` — Build structured report preview JSON.
- `POST /api/reports/generate` — Generate `pdf` or `docx` report file.
- `GET /api/reports/project/{project_id}` — List generated reports for project.
- `GET /api/reports/{report_id}/preview` — Retrieve saved preview payload.
- `GET /api/reports/{report_id}/download` — Download generated PDF or DOCX file.
- `DELETE /api/reports/{report_id}` — Delete saved report.

## Dashboard, Tasks & Settings
- `GET /api/dashboard/overview` — Workspace statistics, recent projects, source chart data, activity log.
- `GET /api/tasks/{task_id}` — Poll background task progress.
- `GET /api/settings/status` — User preferences and backend environment diagnostics.
- `PUT /api/settings/preferences` — Update user preferences.
