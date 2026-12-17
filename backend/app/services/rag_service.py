import logging
import re
from typing import Any, Dict, List, Optional

import chromadb
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings
from app.services.ai_service import ai_service
from app.services.storage_service import storage_service

logger = logging.getLogger(__name__)


class EmbeddingProvider:
    """Lazy-loaded local SentenceTransformers embedding provider."""

    def __init__(self) -> None:
        self._model = None
        self._model_name = settings.EMBEDDING_MODEL

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading SentenceTransformer embedding model: %s", self._model_name)
            self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, show_progress_bar=False, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> List[float]:
        model = self._get_model()
        vector = model.encode([text], show_progress_bar=False, normalize_embeddings=True)[0]
        return vector.tolist()


class RAGService:
    """LangChain + SentenceTransformers + ChromaDB Retrieval-Augmented Generation pipeline."""

    def __init__(self) -> None:
        self._client: Optional[chromadb.PersistentClient] = None
        self.embedder = EmbeddingProvider()

    def _get_client(self) -> chromadb.PersistentClient:
        if self._client is None:
            self._client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)
        return self._client

    def reset_client(self, persist_dir: Optional[str] = None) -> None:
        target = persist_dir or settings.CHROMA_PERSIST_DIRECTORY
        self._client = chromadb.PersistentClient(path=target)

    @staticmethod
    def _collection_name(project_id: str) -> str:
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", project_id)
        name = f"proj_{safe}"
        return name[:60] if len(name) >= 3 else f"proj_{name}_col"

    def _get_or_create_collection(self, project_id: str):
        client = self._get_client()
        return client.get_or_create_collection(
            name=self._collection_name(project_id),
            metadata={"hnsw:space": "cosine"},
        )

    def index_project_papers(
        self,
        *,
        user_id: str,
        project_id: str,
        papers: List[Dict[str, Any]],
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> Dict[str, Any]:
        c_size = chunk_size or settings.RAG_CHUNK_SIZE
        c_overlap = min(chunk_overlap if chunk_overlap is not None else settings.RAG_CHUNK_OVERLAP, c_size // 2)

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=c_size,
            chunk_overlap=c_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        collection = self._get_or_create_collection(project_id)

        all_ids: List[str] = []
        all_texts: List[str] = []
        all_metadatas: List[Dict[str, Any]] = []
        indexed_papers = 0
        skipped_papers: List[Dict[str, str]] = []

        for paper in papers:
            paper_id = str(paper["_id"])
            paper_title = paper.get("title") or "Untitled Paper"

            # Remove stale chunks for this paper before re-indexing
            try:
                collection.delete(where={"paper_id": paper_id})
            except Exception:
                pass

            extracted = storage_service.load_extracted_text(paper_id)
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
                    chunk_id = f"{paper_id}_p{page_num}_c{paper_chunks}"
                    all_ids.append(chunk_id)
                    all_texts.append(clean_chunk)
                    all_metadatas.append(
                        {
                            "user_id": user_id,
                            "project_id": project_id,
                            "paper_id": paper_id,
                            "paper_title": paper_title[:250],
                            "page_number": page_num,
                            "chunk_index": paper_chunks,
                        }
                    )
                    paper_chunks += 1

            if paper_chunks > 0:
                indexed_papers += 1

        if all_texts:
            embeddings = self.embedder.embed_documents(all_texts)
            batch_size = 100
            for start in range(0, len(all_texts), batch_size):
                end = start + batch_size
                collection.upsert(
                    ids=all_ids[start:end],
                    documents=all_texts[start:end],
                    embeddings=embeddings[start:end],
                    metadatas=all_metadatas[start:end],
                )

        return {
            "project_id": project_id,
            "indexed_papers": indexed_papers,
            "total_chunks": len(all_texts),
            "chunk_size": c_size,
            "chunk_overlap": c_overlap,
            "skipped_papers": skipped_papers,
        }

    def delete_paper_chunks(self, project_id: str, paper_id: str) -> None:
        try:
            collection = self._get_or_create_collection(project_id)
            collection.delete(where={"paper_id": paper_id})
        except Exception as exc:
            logger.warning("Failed deleting chunks for paper %s: %s", paper_id, exc)

    def delete_project_index(self, project_id: str) -> None:
        try:
            client = self._get_client()
            client.delete_collection(name=self._collection_name(project_id))
        except Exception:
            pass

    def retrieve(
        self,
        *,
        user_id: str,
        project_id: str,
        question: str,
        paper_id: Optional[str] = None,
        top_k: int = 6,
    ) -> List[Dict[str, Any]]:
        collection = self._get_or_create_collection(project_id)
        count = collection.count()
        if count == 0:
            return []

        conditions: List[Dict[str, Any]] = [
            {"user_id": user_id},
            {"project_id": project_id},
        ]
        if paper_id:
            conditions.append({"paper_id": paper_id})
        where_filter: Dict[str, Any] = {"$and": conditions}

        query_embedding = self.embedder.embed_query(question)
        n_results = min(top_k, count)
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        dists = (results.get("distances") or [[]])[0]

        retrieved: List[Dict[str, Any]] = []
        for doc, meta, dist in zip(docs, metas, dists):
            score = round(max(0.0, 1.0 - float(dist)), 4) if dist is not None else None
            retrieved.append(
                {
                    "text": doc,
                    "paper_id": meta.get("paper_id"),
                    "paper_title": meta.get("paper_title"),
                    "page_number": meta.get("page_number"),
                    "chunk_index": meta.get("chunk_index"),
                    "score": score,
                }
            )
        return retrieved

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
                    "No indexed research paper passages were found for this project yet. "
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
        wrapped_context = ai_service.wrap_untrusted("retrieved_chunks", "\n\n---\n\n".join(context_blocks), max_chars=28000)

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
