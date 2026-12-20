-- ScholarForge AI — Supabase Free PostgreSQL + pgvector Migration
-- Run this script once in the Supabase Dashboard -> SQL Editor.
-- Zero-cost deployment: uses built-in pgvector extension on Supabase Free tier.

-- 1. Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Create document_chunks table for isolated multi-user research embeddings
CREATE TABLE IF NOT EXISTS public.document_chunks (
    chunk_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    paper_id TEXT NOT NULL,
    paper_title TEXT NOT NULL DEFAULT 'Untitled Paper',
    page_number INTEGER NOT NULL DEFAULT 1,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    chunk_text TEXT NOT NULL,
    embedding vector(768) NOT NULL,
    embedding_model TEXT NOT NULL DEFAULT 'gemini-embedding-001',
    embedding_dimensions INTEGER NOT NULL DEFAULT 768,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Metadata indexes for strict user/project/paper isolation and cleanup
CREATE INDEX IF NOT EXISTS idx_document_chunks_user_project
    ON public.document_chunks (user_id, project_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_user_project_paper
    ON public.document_chunks (user_id, project_id, paper_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_model
    ON public.document_chunks (project_id, embedding_model);

-- 4. Approximate nearest-neighbor cosine similarity index (HNSW works well even on small/empty tables)
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw
    ON public.document_chunks
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 5. Lock down table with Row Level Security (backend connects with privileged service DB URL only)
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;

-- Note: Do NOT add permissive anon/authenticated policies unless you migrate auth to Supabase Auth.
-- ScholarForge AI validates JWT + MongoDB ownership in FastAPI before executing parameterized SQL.
