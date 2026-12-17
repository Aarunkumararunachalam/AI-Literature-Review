# Database Design (MongoDB Atlas)

The database layer (`backend/app/core/database.py`) uses `pymongo` targeting MongoDB Atlas (`MONGODB_URI`, database `ai_literature_review`). For local zero-credential development or automated testing when `ALLOW_LOCAL_DB_FALLBACK=true` and `MONGODB_URI` is unset, it falls back gracefully to `mongomock`.

## Collections & Indexes

### 1. `users`
- `_id`: ObjectId
- `name`: string
- `email`: string (unique index)
- `password_hash`: string (bcrypt hash, never plain text)
- `preferences`: object (`preferred_ai_provider`, `default_citation_style`, `default_search_limit`, `rag_chunk_size`, `rag_chunk_overlap`)
- `created_at`: ISO timestamp

### 2. `research_projects`
- `_id`: ObjectId
- `user_id`: string (indexed with `updated_at`)
- `title`: string
- `research_topic`: string
- `description`: string
- `created_at`, `updated_at`: ISO timestamps

### 3. `papers`
- `_id`: ObjectId
- `user_id`: string
- `project_id`: string (compound index `(user_id, project_id)`)
- `title`, `authors`, `abstract`, `publication_year`, `venue`, `doi`, `external_id`, `source`, `url`, `pdf_url`
- `storage_key`, `pdf_path`, `file_hash`, `file_size_bytes`
- `page_count`, `extracted_text_status` (`extracted`, `metadata_only`, `ocr_required`), `status_message`
- `created_at`: ISO timestamp
> Large extracted page text is persisted via `StorageService` in `EXTRACTED_TEXT_DIRECTORY/<paper_id>.json` and raw PDFs in `UPLOAD_DIRECTORY` (or S3 in production) rather than bloating MongoDB BSON documents.

### 4. `summaries`, `comparisons`, `research_gaps`, `literature_surveys`, `peer_reviews`, `reports`
- All linked by `user_id` and `project_id` (and `paper_id` where applicable), indexed on `project_id` and `created_at`.

### 5. `chat_sessions`
- `_id`, `user_id`, `project_id`, `title`, `messages` (array of user/assistant turns with `sources` citations), `created_at`, `updated_at`.

### 6. `activity_logs`
- `_id`, `user_id`, `project_id`, `action`, `description`, `created_at`.
