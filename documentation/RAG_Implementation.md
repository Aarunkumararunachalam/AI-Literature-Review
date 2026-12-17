# RAG Implementation Architecture

The Retrieval-Augmented Generation (RAG) module (`backend/app/services/rag_service.py`) provides evidence-grounded Q&A across a project's uploaded research papers.

## Pipeline Stages

1. **Text Extraction (`pdf_service.py`)**:
   - PyMuPDF (`fitz`) extracts text page-by-page, preserving exact 1-indexed `page_number` values.
   - Papers with only metadata/abstracts fall back cleanly to indexing their abstract if no full-text PDF is attached yet.

2. **Chunking (`langchain_text_splitters`)**:
   - Uses `RecursiveCharacterTextSplitter` with configurable `chunk_size` (default `1000` characters) and `chunk_overlap` (default `150` characters).

3. **Embeddings (`sentence-transformers`)**:
   - Local `sentence-transformers/all-MiniLM-L6-v2` generates normalized embeddings for each chunk and user query via `EmbeddingProvider`.

4. **Persistent Vector Storage (`chromadb`)**:
   - Uses `chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)`.
   - Each research project uses an isolated collection (`proj_<project_id>`).
   - Every chunk stores metadata: `user_id`, `project_id`, `paper_id`, `paper_title`, `page_number`, `chunk_index`.

5. **Filtered Retrieval & Prompt-Injection Guard**:
   - Vector search enforces `where={"$and": [{"user_id": user_id}, {"project_id": project_id}]}` (and optionally `paper_id` for single-paper Q&A).
   - Retrieved chunks are wrapped inside `<untrusted_paper_content>` tags.
   - The LLM system prompt instructs the model to cite `[Paper Title, p. X]`, distinguish direct evidence from synthesis, and avoid fabricating unsupported claims.

6. **Chat History Persistence**:
   - Multi-turn sessions and retrieved source snippets are persisted in MongoDB `chat_sessions`.
