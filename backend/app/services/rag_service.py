from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.services.ai_service import ai_service
from app.services.embedding_service import (
    GeminiEmbeddingProvider,
    LocalSentenceTransformerProvider,
)
from app.services.storage_service import storage_service
from app.services.vector_store import ChromaVectorStore, PgVectorStore

logger = logging.getLogger(__name__)

# Backward-compatible alias for any callers importing EmbeddingProvider directly
EmbeddingProvider = LocalSentenceTransformerProvider


class RAGService:
    """
    Retrieval-Augmented Generation pipeline supporting two environment-selected backends:
    - LOCAL (`RAG_VECTOR_BACKEND=chroma`): ChromaDB + sentence-transformers/all-MiniLM-L6-v2
    - CLOUD (`RAG_VECTOR_BACKEND=pgvector`): Supabase pgvector + Gemini gemini-embedding-001 (768 dims)
    """

    def __init__(self) -> None:
        self.backend: str = settings.RAG_VECTOR_BACKEND.strip().lower()
        self.vector_store = self._build_vector_store(self.backend)
        self.embedder = self._build_embedder(self.backend)

    @staticmethod
    def _build_vector_store(backend: str):
        if backend == "pgvector":
            return PgVectorStore()
        return ChromaVectorStore()

    @staticmethod
    def _build_embedder(backend: str):
        if backend == "pgvector":
            return GeminiEmbeddingProvider()
        return LocalSentenceTransformerProvider()

    def configure_backend(self, backend: Optional[str] = None) -> None:
        selected = (backend or settings.RAG_VECTOR_BACKEND).strip().lower()
        self.backend = selected
        self.vector_store = self._build_vector_store(selected)
        self.embedder = self._build_embedder(selected)

    def reset_client(self, persist_dir: Optional[str] = None) -> None:
        """Backward-compatible helper used by local pytest fixtures."""
        self.backend = "chroma"
        self.vector_store = ChromaVectorStore(persist_dir=persist_dir)
        self.embedder = LocalSentenceTransformerProvider()

    def _current_embedding_identity(self) -> Dict[str, Any]:
        model_name = getattr(self.embedder, "model_name", None) or getattr(
            self.embedder, "_model_name", settings.effective_embedding_model
        )
        dims = getattr(self.embedder, "dimensions", None) or settings.effective_embedding_dimensions
        return {"model": str(model_name), "dimensions": int(dims)}

    def index_project_papers(
        self,
        *,
        user_id: str,
        project_id: str,
        papers: List[Dict[str, Any]],
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
        previous_index_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        c_size = chunk_size or settings.RAG_CHUNK_SIZE
        c_overlap = min(
            chunk_overlap if chunk_overlap is not None else settings.RAG_CHUNK_OVERLAP,
            c_size // 2,
        )

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=c_size,
            chunk_overlap=c_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        emb_info = self._current_embedding_identity()
        emb_model = emb_info["model"]
        emb_dims = emb_info["dimensions"]

        # Detect if configured embedding model or dimensionality changed since last index
        prev_model = None
        prev_dims = None
        if previous_index_meta:
            prev_model = previous_index_meta.get("embedding_model")
            prev_dims = previous_index_meta.get("embedding_dimensions")
        if not prev_model:
            existing_info = self.vector_store.get_project_embedding_info(
                user_id=user_id, project_id=project_id
            )
            if existing_info:
                prev_model, prev_dims = existing_info

        reindexed_due_to_model_change = False
        if prev_model and (
            prev_model != emb_model or (prev_dims and int(prev_dims) != emb_dims)
        ):
            logger.info(
                "Embedding model changed for project %s (%s/%s -> %s/%s); clearing stale vectors.",
                project_id,
                prev_model,
                prev_dims,
                emb_model,
                emb_dims,
            )
            self.vector_store.delete_project_index(project_id=project_id, user_id=user_id)
            reindexed_due_to_model_change = True

        all_ids: List[str] = []
        all_texts: List[str] = []
        all_metadatas: List[Dict[str, Any]] = []
        indexed_papers = 0
        skipped_papers: List[Dict[str, str]] = []
        failed_papers: List[Dict[str, str]] = []
        duplicate_chunks_skipped = 0
        seen_chunk_hashes = set()
        first_error: Optional[Exception] = None

        for paper in papers:
            paper_id = str(paper["_id"])
            paper_title = paper.get("title") or "Untitled Paper"

            if not reindexed_due_to_model_change:
                self.vector_store.delete_paper_chunks(
                    project_id=project_id, paper_id=paper_id, user_id=user_id
                )

            extracted = storage_service.load_extracted_text(
                paper_id, user_id=user_id, project_id=project_id
            )
            pages = (extracted or {}).get("pages") or []
            has_text = any((p.get("text") or "").strip() for p in pages)

            # Fallback to abstract if full text PDF hasn't been uploaded yet
            if not has_text and (paper.get("abstract") or "").strip():
                pages = [{"page_number": 1, "text": f"Abstract: {paper['abstract'].strip()}"}]
                has_text = True

            if not has_text:
                skipped_papers.append(
                    {
                        "paper_id": paper_id,
                        "title": paper_title,
                        "reason": paper.get("extracted_text_status") or "no_text_available",
                    }
                )
                continue

            paper_ids_list: List[str] = []
            paper_texts: List[str] = []
            paper_metadatas: List[Dict[str, Any]] = []
            paper_chunks = 0
            for page in pages:
                page_num = int(page.get("page_number") or 1)
                page_text = (page.get("text") or "").strip()
                if not page_text:
                    continue
                chunks = splitter.split_text(page_text)
                for chunk_text in chunks:
                    clean_chunk = chunk_text.strip()
                    if len(clean_chunk) < 20:
                        continue
                    norm_chunk = " ".join(clean_chunk.lower().split())
                    if norm_chunk in seen_chunk_hashes:
                        duplicate_chunks_skipped += 1
                        continue
                    seen_chunk_hashes.add(norm_chunk)
                    chunk_id = f"{paper_id}_p{page_num}_c{paper_chunks}"
                    paper_ids_list.append(chunk_id)
                    paper_texts.append(clean_chunk)
                    paper_metadatas.append(
                        {
                            "user_id": user_id,
                            "project_id": project_id,
                            "paper_id": paper_id,
                            "paper_title": paper_title[:250],
                            "page_number": page_num,
                            "chunk_index": paper_chunks,
                            "embedding_model": emb_model,
                            "embedding_dimensions": emb_dims,
                        }
                    )
                    paper_chunks += 1

            if not paper_texts:
                skipped_papers.append(
                    {
                        "paper_id": paper_id,
                        "title": paper_title,
                        "reason": "no_unique_chunks",
                    }
                )
                continue

            try:
                embeddings = self.embedder.embed_documents(paper_texts)
                actual_dims = len(embeddings[0]) if embeddings else emb_dims
                for meta in paper_metadatas:
                    meta["embedding_dimensions"] = actual_dims
                emb_dims = actual_dims
                self.vector_store.upsert_chunks(
                    user_id=user_id,
                    project_id=project_id,
                    ids=paper_ids_list,
                    texts=paper_texts,
                    embeddings=embeddings,
                    metadatas=paper_metadatas,
                )
                all_ids.extend(paper_ids_list)
                all_texts.extend(paper_texts)
                all_metadatas.extend(paper_metadatas)
                indexed_papers += 1
            except Exception as exc:
                if first_error is None:
                    first_error = exc
                logger.warning(
                    "RAG indexing failed for paper [project=%s paper=%s]: %s",
                    project_id,
                    paper_id,
                    str(exc)[:240],
                )
                failed_papers.append(
                    {
                        "paper_id": paper_id,
                        "title": paper_title,
                        "error": str(exc)[:240],
                    }
                )

        if indexed_papers == 0 and failed_papers and first_error is not None:
            raise first_error

        return {
            "project_id": project_id,
            "vector_backend": self.backend,
            "embedding_model": emb_model,
            "embedding_dimensions": emb_dims,
            "indexed_papers": indexed_papers,
            "total_chunks": len(all_texts),
            "duplicate_chunks_skipped": duplicate_chunks_skipped,
            "chunk_size": c_size,
            "chunk_overlap": c_overlap,
            "skipped_papers": skipped_papers,
            "failed_papers": failed_papers,
            "partial_failure": bool(failed_papers),
            "reindexed_due_to_model_change": reindexed_due_to_model_change,
            "indexed_at": datetime.now(timezone.utc).isoformat(),
        }

    def delete_paper_chunks(
        self, project_id: str, paper_id: str, user_id: Optional[str] = None
    ) -> None:
        self.vector_store.delete_paper_chunks(
            project_id=project_id, paper_id=paper_id, user_id=user_id
        )

    def delete_project_index(self, project_id: str, user_id: Optional[str] = None) -> None:
        self.vector_store.delete_project_index(project_id=project_id, user_id=user_id)

    def check_reindex_needed(
        self,
        *,
        user_id: str,
        project_id: str,
        previous_index_meta: Optional[Dict[str, Any]] = None,
    ) -> bool:
        emb_info = self._current_embedding_identity()
        prev_model = (previous_index_meta or {}).get("embedding_model")
        prev_dims = (previous_index_meta or {}).get("embedding_dimensions")
        if not prev_model:
            existing_info = self.vector_store.get_project_embedding_info(
                user_id=user_id, project_id=project_id
            )
            if not existing_info:
                return False
            prev_model, prev_dims = existing_info
        return bool(
            prev_model != emb_info["model"]
            or (prev_dims and int(prev_dims) != emb_info["dimensions"])
        )

    def retrieve(
        self,
        *,
        user_id: str,
        project_id: str,
        question: str,
        paper_id: Optional[str] = None,
        top_k: int = 6,
    ) -> List[Dict[str, Any]]:
        query_embedding = self.embedder.embed_query(question)
        emb_info = self._current_embedding_identity()
        emb_model = emb_info["model"] if self.backend == "pgvector" else None
        return self.vector_store.query_chunks(
            user_id=user_id,
            project_id=project_id,
            query_embedding=query_embedding,
            paper_id=paper_id,
            top_k=top_k,
            embedding_model=emb_model,
        )

    def answer_question(
        self,
        *,
        user_id: str,
        project_id: str,
        question: str,
        chat_history: List[Dict[str, Any]],
        paper_id: Optional[str] = None,
        top_k: int = 6,
        preferred_provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        chunks = self.retrieve(
            user_id=user_id,
            project_id=project_id,
            question=question,
            paper_id=paper_id,
            top_k=top_k,
        )

        if not chunks:
            return {
                "answer": (
                    "No indexed research paper passages were found for this project yet "
                    "(or the embedding model changed and requires re-indexing). "
                    "Please upload PDFs (or add papers with abstracts) and click 'Index Papers for RAG' first."
                ),
                "sources": [],
                "retrieved_count": 0,
            }

        context_blocks = []
        for idx, ch in enumerate(chunks, start=1):
            context_blocks.append(
                f"[Source {idx}] Paper: {ch['paper_title']} | Page: {ch['page_number']} | Chunk: {ch['chunk_index']}\n"
                f"{ch['text']}"
            )
        wrapped_context = ai_service.wrap_untrusted(
            "retrieved_chunks", "\n\n---\n\n".join(context_blocks), max_chars=28000
        )

        recent_turns = []
        for msg in chat_history[-6:]:
            role = msg.get("role", "user")
            content = (msg.get("content") or "")[:600]
            recent_turns.append(f"{role.upper()}: {content}")
        history_block = "\n".join(recent_turns)

        system_prompt = (
            "You are an academic research assistant performing Retrieval-Augmented Generation (RAG). "
            "Answer the user's question strictly using the retrieved paper excerpts provided. "
            "Rules:\n"
            "1. Cite paper titles and page numbers inline (e.g., [Paper Title, p. 4]).\n"
            "2. Distinguish clearly between direct evidence from the papers and your synthesis/interpretation.\n"
            "3. Never fabricate data, metrics, authors, or findings.\n"
            "4. If the retrieved passages do not contain enough evidence to answer part of the question, state that clearly."
        )

        user_prompt = (
            f"Recent Conversation:\n{history_block or 'None'}\n\n"
            f"Retrieved Evidence:\n{wrapped_context}\n\n"
            f"User Question: {question}"
        )

        with ai_service.feature_context("rag_chat"):
            answer = ai_service.generate_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                preferred_provider=preferred_provider,
                temperature=0.15,
            )

        sources = [
            {
                "paper_id": ch["paper_id"],
                "paper_title": ch["paper_title"],
                "page_number": ch["page_number"],
                "chunk_index": ch["chunk_index"],
                "score": ch["score"],
                "snippet": ch["text"][:280] + ("..." if len(ch["text"]) > 280 else ""),
            }
            for ch in chunks
        ]

        return {
            "answer": answer,
            "sources": sources,
            "retrieved_count": len(chunks),
        }


rag_service = RAGService()
