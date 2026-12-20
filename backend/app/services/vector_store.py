from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings

logger = logging.getLogger(__name__)


class VectorStoreError(RuntimeError):
    """Raised when vector storage operations fail."""


def _redact_db_url(msg: str) -> str:
    return re.sub(r"(postgres(?:ql)?://)([^:@/\s]+):([^@/\s]+)@", r"\1<user>:<redacted>@", str(msg or ""))


def _format_vector_literal(vec: List[float]) -> str:
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"


class ChromaVectorStore:
    """Local ChromaDB persistent vector store adapter (LOCAL mode only; lazy-imports chromadb)."""

    def __init__(self, persist_dir: Optional[str] = None) -> None:
        self._client = None
        self._persist_dir = persist_dir or settings.CHROMA_PERSIST_DIRECTORY

    def _get_client(self):
        if self._client is None:
            import chromadb

            self._client = chromadb.PersistentClient(path=self._persist_dir)
        return self._client

    def reset_client(self, persist_dir: Optional[str] = None) -> None:
        import chromadb

        target = persist_dir or settings.CHROMA_PERSIST_DIRECTORY
        self._persist_dir = target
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

    def get_project_embedding_info(self, *, user_id: str, project_id: str) -> Optional[Tuple[str, int]]:
        collection = self._get_or_create_collection(project_id)
        if collection.count() == 0:
            return None
        try:
            sample = collection.get(
                where={"$and": [{"user_id": user_id}, {"project_id": project_id}]},
                limit=1,
                include=["metadatas"],
            )
            metas = sample.get("metadatas") or []
            if metas and metas[0].get("embedding_model"):
                return (
                    str(metas[0]["embedding_model"]),
                    int(metas[0].get("embedding_dimensions") or 0),
                )
        except Exception:
            pass
        return None

    def upsert_chunks(
        self,
        *,
        user_id: str,
        project_id: str,
        ids: List[str],
        texts: List[str],
        embeddings: List[List[float]],
        metadatas: List[Dict[str, Any]],
    ) -> None:
        if not texts:
            return
        collection = self._get_or_create_collection(project_id)
        batch_size = 100
        for start in range(0, len(texts), batch_size):
            end = start + batch_size
            collection.upsert(
                ids=ids[start:end],
                documents=texts[start:end],
                embeddings=embeddings[start:end],
                metadatas=metadatas[start:end],
            )

    def query_chunks(
        self,
        *,
        user_id: str,
        project_id: str,
        query_embedding: List[float],
        paper_id: Optional[str] = None,
        top_k: int = 6,
        embedding_model: Optional[str] = None,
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

    def delete_paper_chunks(self, *, project_id: str, paper_id: str, user_id: Optional[str] = None) -> None:
        try:
            collection = self._get_or_create_collection(project_id)
            where: Dict[str, Any] = (
                {"$and": [{"user_id": user_id}, {"project_id": project_id}, {"paper_id": paper_id}]}
                if user_id
                else {"paper_id": paper_id}
            )
            collection.delete(where=where)
        except Exception as exc:
            logger.warning("Failed deleting ChromaDB chunks for paper %s: %s", paper_id, exc)

    def delete_project_index(self, *, project_id: str, user_id: Optional[str] = None) -> None:
        try:
            if user_id:
                collection = self._get_or_create_collection(project_id)
                collection.delete(where={"$and": [{"user_id": user_id}, {"project_id": project_id}]})
            else:
                client = self._get_client()
                client.delete_collection(name=self._collection_name(project_id))
        except Exception:
            pass


class PgVectorStore:
    """
    Supabase PostgreSQL + pgvector adapter (CLOUD mode).

    All queries use parameterized SQL and strictly filter by user_id and project_id.
    Uses psycopg (v3) binary driver — lazy-imported so local dev works without it.
    """

    def __init__(self, db_url: Optional[str] = None) -> None:
        self._custom_db_url = db_url

    @property
    def db_url(self) -> str:
        return (self._custom_db_url if self._custom_db_url is not None else settings.SUPABASE_DB_URL).strip()

    def _connect(self):
        if not self.db_url:
            raise VectorStoreError(
                "SUPABASE_DB_URL is not configured. Set it to your Supabase PostgreSQL connection string "
                "(use the Session or Transaction Pooler URL with IPv4 support for Render Free)."
            )
        try:
            import psycopg
        except ImportError as exc:
            raise VectorStoreError(
                "psycopg is not installed. Install production dependencies with 'pip install -r requirements-prod.txt'."
            ) from exc

        try:
            return psycopg.connect(
                self.db_url,
                connect_timeout=max(5, int(settings.SUPABASE_TIMEOUT_SECONDS or 30)),
                prepare_threshold=None,  # Safe with Supabase PgBouncer Transaction Pooler
            )
        except Exception as exc:
            safe_err = _redact_db_url(str(exc))
            logger.error("Failed connecting to Supabase PostgreSQL: %s", safe_err)
            raise VectorStoreError(f"Could not connect to Supabase PostgreSQL database: {safe_err[:200]}") from exc

    def get_project_embedding_info(self, *, user_id: str, project_id: str) -> Optional[Tuple[str, int]]:
        if not user_id or not project_id:
            return None
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT embedding_model, embedding_dimensions
                        FROM public.document_chunks
                        WHERE user_id = %s AND project_id = %s
                        LIMIT 1
                        """,
                        (user_id, project_id),
                    )
                    row = cur.fetchone()
                    if row:
                        return (str(row[0]), int(row[1]))
            return None
        except VectorStoreError:
            raise
        except Exception as exc:
            safe_err = _redact_db_url(str(exc))
            logger.warning("Failed reading pgvector embedding metadata: %s", safe_err)
            raise VectorStoreError(f"Failed inspecting vector index metadata: {safe_err[:200]}") from exc

    def upsert_chunks(
        self,
        *,
        user_id: str,
        project_id: str,
        ids: List[str],
        texts: List[str],
        embeddings: List[List[float]],
        metadatas: List[Dict[str, Any]],
    ) -> None:
        if not texts:
            return
        if not user_id or not project_id:
            raise ValueError("user_id and project_id are required for pgvector upsert.")

        sql = """
            INSERT INTO public.document_chunks (
                chunk_id,
                user_id,
                project_id,
                paper_id,
                paper_title,
                page_number,
                chunk_index,
                chunk_text,
                embedding,
                embedding_model,
                embedding_dimensions
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s, %s
            )
            ON CONFLICT (chunk_id) DO UPDATE SET
                user_id = EXCLUDED.user_id,
                project_id = EXCLUDED.project_id,
                paper_id = EXCLUDED.paper_id,
                paper_title = EXCLUDED.paper_title,
                page_number = EXCLUDED.page_number,
                chunk_index = EXCLUDED.chunk_index,
                chunk_text = EXCLUDED.chunk_text,
                embedding = EXCLUDED.embedding,
                embedding_model = EXCLUDED.embedding_model,
                embedding_dimensions = EXCLUDED.embedding_dimensions,
                created_at = NOW()
            WHERE public.document_chunks.user_id = EXCLUDED.user_id
        """

        rows = []
        for chunk_id, text, emb, meta in zip(ids, texts, embeddings, metadatas):
            rows.append(
                (
                    chunk_id,
                    user_id,
                    project_id,
                    str(meta["paper_id"]),
                    str(meta.get("paper_title") or "Untitled Paper")[:250],
                    int(meta.get("page_number") or 1),
                    int(meta.get("chunk_index") or 0),
                    text,
                    _format_vector_literal(emb),
                    str(meta.get("embedding_model") or settings.GEMINI_EMBEDDING_MODEL),
                    int(meta.get("embedding_dimensions") or len(emb)),
                )
            )

        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    batch_size = 50
                    for start in range(0, len(rows), batch_size):
                        cur.executemany(sql, rows[start : start + batch_size])
                conn.commit()
        except VectorStoreError:
            raise
        except Exception as exc:
            safe_err = _redact_db_url(str(exc))
            logger.error("pgvector upsert failed: %s", safe_err)
            raise VectorStoreError(f"Failed storing embeddings in Supabase pgvector: {safe_err[:200]}") from exc

    def query_chunks(
        self,
        *,
        user_id: str,
        project_id: str,
        query_embedding: List[float],
        paper_id: Optional[str] = None,
        top_k: int = 6,
        embedding_model: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if not user_id or not project_id:
            raise ValueError("user_id and project_id are required for pgvector similarity search.")

        vec_literal = _format_vector_literal(query_embedding)
        dims = len(query_embedding)
        clauses = ["user_id = %s", "project_id = %s", "embedding_dimensions = %s"]
        filter_params: List[Any] = [user_id, project_id, dims]

        if embedding_model:
            clauses.append("embedding_model = %s")
            filter_params.append(embedding_model)
        if paper_id:
            clauses.append("paper_id = %s")
            filter_params.append(paper_id)

        where_sql = " AND ".join(clauses)
        safe_limit = max(1, min(20, int(top_k)))
        sql = f"""
            SELECT
                chunk_text,
                paper_id,
                paper_title,
                page_number,
                chunk_index,
                (embedding <=> %s::vector) AS cosine_distance
            FROM public.document_chunks
            WHERE {where_sql}
            ORDER BY embedding <=> %s::vector ASC
            LIMIT %s
        """
        params = [vec_literal] + filter_params + [vec_literal, safe_limit]

        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    rows = cur.fetchall()
        except VectorStoreError:
            raise
        except Exception as exc:
            safe_err = _redact_db_url(str(exc))
            logger.error("pgvector similarity query failed: %s", safe_err)
            raise VectorStoreError(f"Vector similarity search failed: {safe_err[:200]}") from exc

        retrieved: List[Dict[str, Any]] = []
        for row in rows:
            dist = row[5]
            score = round(max(0.0, 1.0 - float(dist)), 4) if dist is not None else None
            retrieved.append(
                {
                    "text": row[0],
                    "paper_id": row[1],
                    "paper_title": row[2],
                    "page_number": int(row[3]) if row[3] is not None else 1,
                    "chunk_index": int(row[4]) if row[4] is not None else 0,
                    "score": score,
                }
            )
        return retrieved

    def delete_paper_chunks(self, *, project_id: str, paper_id: str, user_id: Optional[str] = None) -> None:
        if not project_id or not paper_id:
            return
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    if user_id:
                        cur.execute(
                            "DELETE FROM public.document_chunks WHERE user_id = %s AND project_id = %s AND paper_id = %s",
                            (user_id, project_id, paper_id),
                        )
                    else:
                        cur.execute(
                            "DELETE FROM public.document_chunks WHERE project_id = %s AND paper_id = %s",
                            (project_id, paper_id),
                        )
                conn.commit()
        except Exception as exc:
            logger.warning("Failed deleting pgvector chunks for paper %s: %s", paper_id, _redact_db_url(str(exc)))

    def delete_project_index(self, *, project_id: str, user_id: Optional[str] = None) -> None:
        if not project_id:
            return
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    if user_id:
                        cur.execute(
                            "DELETE FROM public.document_chunks WHERE user_id = %s AND project_id = %s",
                            (user_id, project_id),
                        )
                    else:
                        cur.execute(
                            "DELETE FROM public.document_chunks WHERE project_id = %s",
                            (project_id,),
                        )
                conn.commit()
        except Exception as exc:
            logger.warning("Failed deleting pgvector index for project %s: %s", project_id, _redact_db_url(str(exc)))

    def health_ping(self) -> Tuple[bool, str]:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                    row = cur.fetchone()
                    if not row:
                        return False, "pgvector extension is not enabled. Run backend/sql/001_supabase_pgvector.sql."
                    return True, f"pgvector {row[0]} ready"
        except Exception as exc:
            return False, _redact_db_url(str(exc))[:200]
