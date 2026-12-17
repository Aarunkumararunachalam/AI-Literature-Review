# System Architecture

## High-Level Component Architecture

```
+-------------------------------------------------------------------------+
|                        React + Vite + Tailwind UI                       |
|  Auth | Dashboard | Search | Projects | Upload/Summary | Compare | Gaps |
|  Survey | RAG Chat | Citations | Peer Review | Reports | Settings       |
+------------------------------------+------------------------------------+
                                     | HTTPS / REST JSON + Bearer JWT
                                     v
+-------------------------------------------------------------------------+
|                           FastAPI Backend (app/)                        |
|  Routes: auth, projects, search, papers, analysis, rag, citations,      |
|          reports, dashboard, tasks, settings                            |
+------+--------------------+--------------------+------------------------+
       |                    |                    |
       v                    v                    v
+--------------+   +-----------------+   +--------------------------------+
|   MongoDB    |   |  ChromaDB +     |   |      External Integrations     |
|  Atlas /     |   | SentenceTransf. |   | - Semantic Scholar / arXiv /   |
|  mongomock   |   |  (Persistent    |   |   Crossref APIs                |
|              |   |  Vector Store)  |   | - Google Gemini / OpenAI APIs  |
+--------------+   +-----------------+   +--------------------------------+
       |
       v
+-------------------------------------------------------------------------+
|                   Storage Abstraction (storage_service.py)              |
|  Local Filesystem (dev) <---> S3-Compatible Object Storage (production) |
+-------------------------------------------------------------------------+
```

## Security & Data Isolation Architecture
- **Authentication**: Bcrypt password hashing (`passlib`) and HS256 JWT bearer tokens (`python-jose`).
- **Ownership Enforcement**: Every project, paper, summary, comparison, gap analysis, survey, peer review, report, and RAG query passes through `get_owned_project` or `get_owned_paper` checks verifying `resource["user_id"] == current_user["_id"]`.
- **Prompt Injection Defense**: All extracted PDF text, abstracts, and titles are wrapped inside `<untrusted_paper_content>` tags with explicit system instructions treating paper text strictly as data.
- **Upload Hardening**: Enforces `.pdf` extension, `%PDF` magic bytes, configurable max upload size (`MAX_UPLOAD_SIZE_MB`), SHA-256 duplicate file detection, and sanitized filenames.
