from datetime import datetime, timezone
from typing import Any, Dict

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_project, log_activity, parse_object_id, serialize_doc
from app.core.database import get_database
from app.core.limits import document_concurrency_guard, enforce_ai_rate_limit
from app.models.schemas import RagChatRequest, RagIndexRequest
from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    AIQuotaError,
    AIUnavailableError,
    ai_service,
)
from app.services.rag_service import rag_service
from app.services.storage_service import StorageError
from app.services.vector_store import VectorStoreError

router = APIRouter(prefix="/api/rag", tags=["RAG Research Chat"])


@router.post("/index/{project_id}")
def index_project_documents(
    project_id: str,
    payload: RagIndexRequest = RagIndexRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    pid = str(project["_id"])
    user_id = str(current_user["_id"])
    enforce_ai_rate_limit(user_id)
    papers = list(db["papers"].find({"project_id": pid, "user_id": user_id}))
    if not papers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No papers found in this project to index.",
        )

    prefs = current_user.get("preferences") or {}
    chunk_size = payload.chunk_size or prefs.get("rag_chunk_size")
    chunk_overlap = payload.chunk_overlap if payload.chunk_overlap is not None else prefs.get("rag_chunk_overlap")

    try:
        with document_concurrency_guard.acquire():
            result = rag_service.index_project_papers(
                user_id=user_id,
                project_id=pid,
                papers=papers,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                previous_index_meta=project.get("rag_index_meta"),
            )
    except (AIConfigurationError, AIUnavailableError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except AIQuotaError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))
    except (AIProviderError, VectorStoreError, StorageError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    db["research_projects"].update_one(
        {"_id": project["_id"]},
        {
            "$set": {
                "rag_index_meta": {
                    "vector_backend": result["vector_backend"],
                    "embedding_model": result["embedding_model"],
                    "embedding_dimensions": result["embedding_dimensions"],
                    "total_chunks": result["total_chunks"],
                    "indexed_papers": result["indexed_papers"],
                    "indexed_at": result["indexed_at"],
                },
                "updated_at": result["indexed_at"],
            }
        },
    )

    backend_label = "Supabase pgvector" if result["vector_backend"] == "pgvector" else "ChromaDB"
    log_activity(
        db,
        user_id=user_id,
        project_id=pid,
        action="rag_indexed",
        description=(
            f"Indexed {result['indexed_papers']} papers ({result['total_chunks']} chunks) "
            f"into {backend_label} ({result['embedding_model']})"
        ),
    )
    return result


@router.post("/chat")
def rag_chat(
    payload: RagChatRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(payload.project_id, current_user, db)
    pid = str(project["_id"])
    user_id = str(current_user["_id"])
    enforce_ai_rate_limit(user_id)

    if payload.paper_id:
        p_oid = parse_object_id(payload.paper_id, "paper")
        paper = db["papers"].find_one({"_id": p_oid, "project_id": pid, "user_id": user_id})
        if not paper:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target paper not found in project.")

    session = None
    if payload.session_id:
        s_oid = parse_object_id(payload.session_id, "chat session")
        session = db["chat_sessions"].find_one({"_id": s_oid, "project_id": pid, "user_id": user_id})
        if not session:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")

    now = datetime.now(timezone.utc).isoformat()
    is_new_session = session is None
    if is_new_session:
        session = {
            "_id": ObjectId(),
            "user_id": user_id,
            "project_id": pid,
            "title": payload.question.strip()[:80],
            "messages": [],
            "created_at": now,
            "updated_at": now,
        }

    history = session.get("messages") or []
    preferred_provider = (current_user.get("preferences") or {}).get("preferred_ai_provider") or "gemini"

    try:
        rag_result = rag_service.answer_question(
            user_id=user_id,
            project_id=pid,
            question=payload.question.strip(),
            chat_history=history,
            paper_id=payload.paper_id,
            top_k=payload.top_k,
            preferred_provider=preferred_provider,
        )
    except (AIConfigurationError, AIUnavailableError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except AIQuotaError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))
    except (AIProviderError, VectorStoreError, StorageError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    user_msg = {
        "role": "user",
        "content": payload.question.strip(),
        "paper_id": payload.paper_id,
        "timestamp": now,
    }
    assistant_msg = {
        "role": "assistant",
        "content": rag_result["answer"],
        "sources": rag_result["sources"],
        "retrieved_count": rag_result["retrieved_count"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    updated_messages = history + [user_msg, assistant_msg]
    if is_new_session:
        session["messages"] = updated_messages
        session["updated_at"] = assistant_msg["timestamp"]
        db["chat_sessions"].insert_one(session)
    else:
        db["chat_sessions"].update_one(
            {"_id": session["_id"]},
            {"$set": {"messages": updated_messages, "updated_at": assistant_msg["timestamp"]}},
        )

    return {
        "session_id": str(session["_id"]),
        "answer": rag_result["answer"],
        "sources": rag_result["sources"],
        "retrieved_count": rag_result["retrieved_count"],
        "messages": updated_messages,
        "ai_meta": ai_service.get_last_call_meta(),
    }


@router.get("/history/{project_id}")
def get_chat_history(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    pid = str(project["_id"])
    user_id = str(current_user["_id"])
    sessions = list(
        db["chat_sessions"].find({"project_id": pid, "user_id": user_id}).sort("updated_at", -1)
    )
    return [serialize_doc(s) for s in sessions]


@router.delete("/history/{project_id}/{session_id}")
def delete_chat_session(
    project_id: str,
    session_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    s_oid = parse_object_id(session_id, "chat session")
    res = db["chat_sessions"].delete_one(
        {"_id": s_oid, "project_id": str(project["_id"]), "user_id": str(current_user["_id"])}
    )
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
    return {"message": "Chat session deleted."}
