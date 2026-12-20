from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.api.deps import get_current_user, serialize_doc
from app.core.config import settings
from app.core.database import db_manager, get_database
from app.core.limits import get_tracked_storage_bytes
from app.core.tasks import task_tracker
from app.models.schemas import UserPreferencesUpdate
from app.services.ai_service import ai_service

router = APIRouter(tags=["Dashboard, Tasks & Settings"])


@router.get("/api/dashboard/overview")
def dashboard_overview(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    user_id = str(current_user["_id"])
    projects = list(db["research_projects"].find({"user_id": user_id}).sort("updated_at", -1))

    total_projects = len(projects)
    total_papers = db["papers"].count_documents({"user_id": user_id})
    papers_analyzed = db["summaries"].count_documents({"user_id": user_id})
    surveys_generated = db["literature_surveys"].count_documents({"user_id": user_id})
    comparisons_count = db["comparisons"].count_documents({"user_id": user_id})
    gaps_count = db["research_gaps"].count_documents({"user_id": user_id})
    peer_reviews_count = db["peer_reviews"].count_documents({"user_id": user_id})
    reports_count = db["reports"].count_documents({"user_id": user_id})

    recent_projects = []
    for p in projects[:5]:
        pid = str(p["_id"])
        item = serialize_doc(p)
        item["paper_count"] = db["papers"].count_documents({"project_id": pid})
        item["analyzed_count"] = db["summaries"].count_documents({"project_id": pid})
        recent_projects.append(item)

    recent_activity = [
        serialize_doc(a)
        for a in db["activity_logs"].find({"user_id": user_id}).sort("created_at", -1).limit(10)
    ]

    # Breakdown by paper source for dashboard chart
    source_counts: Dict[str, int] = {}
    for p in db["papers"].find({"user_id": user_id}, {"source": 1}):
        src = p.get("source") or "Other"
        source_counts[src] = source_counts.get(src, 0) + 1

    return {
        "stats": {
            "total_projects": total_projects,
            "total_papers": total_papers,
            "papers_analyzed": papers_analyzed,
            "surveys_generated": surveys_generated,
            "comparisons_count": comparisons_count,
            "gaps_count": gaps_count,
            "peer_reviews_count": peer_reviews_count,
            "reports_count": reports_count,
        },
        "recent_projects": recent_projects,
        "recent_activity": recent_activity,
        "papers_by_source": [{"name": k, "value": v} for k, v in source_counts.items()],
    }


@router.get("/api/tasks/{task_id}")
def get_task_status(
    task_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    task = task_tracker.get_task(task_id, str(current_user["_id"]))
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    return task


@router.get("/api/settings/status")
def get_system_and_user_settings(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    prefs = current_user.get("preferences") or {}
    used_mb = round(get_tracked_storage_bytes(db) / (1024 * 1024), 2)
    supabase_storage_configured = bool(settings.SUPABASE_URL.strip() and settings.SUPABASE_SERVICE_ROLE_KEY.strip())
    supabase_db_configured = bool(settings.SUPABASE_DB_URL.strip())
    return {
        "preferences": {
            "preferred_ai_provider": prefs.get("preferred_ai_provider", settings.AI_PROVIDER),
            "default_citation_style": prefs.get("default_citation_style", "APA"),
            "default_search_limit": prefs.get("default_search_limit", 10),
            "rag_chunk_size": prefs.get("rag_chunk_size", settings.RAG_CHUNK_SIZE),
            "rag_chunk_overlap": prefs.get("rag_chunk_overlap", settings.RAG_CHUNK_OVERLAP),
        },
        "environment_status": {
            "environment": settings.ENVIRONMENT,
            "ai_provider": settings.AI_PROVIDER,
            "gemini_model": settings.GEMINI_MODEL,
            "gemini_fallback_models": settings.GEMINI_FALLBACK_MODELS,
            "gemini_configured": bool(settings.GEMINI_API_KEY.strip()),
            "openai_configured": bool(settings.OPENAI_API_KEY.strip()),
            "ai_ready": ai_service.is_configured(prefs.get("preferred_ai_provider")),
            "mongodb_connected": db_manager.is_connected,
            "database_mode": (
                "mongomock_local_fallback"
                if db_manager.is_mock
                else ("mongodb" if db_manager.is_connected else "mongodb_unavailable")
            ),
            "vector_backend": settings.RAG_VECTOR_BACKEND,
            "embedding_model": settings.effective_embedding_model,
            "embedding_dimensions": settings.effective_embedding_dimensions,
            "max_upload_size_mb": settings.effective_max_upload_mb,
            "max_papers_per_project": settings.MAX_PAPERS_PER_PROJECT,
            "storage_backend": settings.STORAGE_BACKEND,
            "supabase_storage_configured": supabase_storage_configured,
            "supabase_db_configured": supabase_db_configured,
            "supabase_storage_bucket": settings.SUPABASE_STORAGE_BUCKET if settings.STORAGE_BACKEND.lower() == "supabase" else None,
            "storage_used_mb": used_mb,
            "storage_quota_mb": settings.SUPABASE_STORAGE_QUOTA_MB if settings.STORAGE_BACKEND.lower() == "supabase" else None,
            "ai_rate_limit_per_minute": settings.AI_RATE_LIMIT_PER_MINUTE,
        },
        "gemini_status": ai_service.get_status_summary(),
    }


@router.put("/api/settings/preferences")
def update_user_preferences(
    payload: UserPreferencesUpdate,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    current_prefs = dict(current_user.get("preferences") or {})
    updates = payload.model_dump(exclude_none=True)
    current_prefs.update(updates)
    db["users"].update_one({"_id": current_user["_id"]}, {"$set": {"preferences": current_prefs}})
    return {"message": "Preferences updated.", "preferences": current_prefs}
