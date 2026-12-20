from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_project, log_activity, serialize_doc
from app.core.database import get_database
from app.models.schemas import ProjectCreateRequest, ProjectResponse, ProjectUpdateRequest
from app.services.rag_service import rag_service
from app.services.storage_service import storage_service

router = APIRouter(prefix="/api/projects", tags=["Research Projects"])


def _enrich_project(db: Database, proj: Dict[str, Any]) -> Dict[str, Any]:
    pid = str(proj["_id"])
    data = serialize_doc(proj)
    data["paper_count"] = db["papers"].count_documents({"project_id": pid})
    data["analyzed_count"] = db["summaries"].count_documents({"project_id": pid})
    data["survey_count"] = db["literature_surveys"].count_documents({"project_id": pid})
    return data


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    user_id = str(current_user["_id"])
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "user_id": user_id,
        "title": payload.title.strip(),
        "research_topic": payload.research_topic.strip(),
        "description": payload.description.strip(),
        "created_at": now,
        "updated_at": now,
    }
    res = db["research_projects"].insert_one(doc)
    doc["_id"] = res.inserted_id
    log_activity(
        db,
        user_id=user_id,
        project_id=str(res.inserted_id),
        action="project_created",
        description=f"Created project '{doc['title']}'",
    )
    return _enrich_project(db, doc)


@router.get("", response_model=List[ProjectResponse])
def list_projects(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    user_id = str(current_user["_id"])
    cursor = db["research_projects"].find({"user_id": user_id}).sort("updated_at", -1)
    return [_enrich_project(db, p) for p in cursor]


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    return _enrich_project(db, project)


@router.put("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    updates: Dict[str, Any] = {}
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.research_topic is not None:
        updates["research_topic"] = payload.research_topic.strip()
    if payload.description is not None:
        updates["description"] = payload.description.strip()

    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields provided for update.")

    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    db["research_projects"].update_one({"_id": project["_id"]}, {"$set": updates})
    updated = db["research_projects"].find_one({"_id": project["_id"]})
    return _enrich_project(db, updated)


@router.delete("/{project_id}", status_code=status.HTTP_200_OK)
def delete_project(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    pid = str(project["_id"])
    user_id = str(current_user["_id"])

    # Clean up stored files
    for paper in db["papers"].find({"project_id": pid}):
        storage_service.delete_pdf(paper.get("storage_key"))
        storage_service.delete_extracted_text(str(paper["_id"]), user_id=user_id, project_id=pid)
    for rep in db["reports"].find({"project_id": pid}):
        storage_service.delete_report(rep.get("file_reference"))

    rag_service.delete_project_index(pid, user_id=user_id)

    for col in (
        "papers",
        "summaries",
        "comparisons",
        "research_gaps",
        "literature_surveys",
        "chat_sessions",
        "peer_reviews",
        "reports",
    ):
        db[col].delete_many({"project_id": pid})

    db["research_projects"].delete_one({"_id": project["_id"]})
    log_activity(
        db,
        user_id=user_id,
        project_id=None,
        action="project_deleted",
        description=f"Deleted project '{project.get('title', pid)}'",
    )
    return {"message": "Research project and associated resources deleted successfully."}
