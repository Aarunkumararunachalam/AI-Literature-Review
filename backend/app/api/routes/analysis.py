from datetime import datetime, timezone
from typing import Any, Dict, List

from bson import ObjectId
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pymongo.database import Database

from app.api.deps import (
    get_current_user,
    get_owned_paper,
    get_owned_project,
    log_activity,
    parse_object_id,
    serialize_doc,
)
from app.core.database import get_database
from app.core.limits import enforce_ai_rate_limit
from app.core.tasks import task_tracker
from app.models.schemas import (
    CompareRequest,
    LiteratureSurveyRequest,
    LiteratureSurveyUpdateRequest,
    PeerReviewRequest,
    ResearchGapsRequest,
    SummaryUpdateRequest,
)
from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    AIQuotaError,
    AIUnavailableError,
    ai_service,
)
from app.services.analysis_service import analysis_service

router = APIRouter(prefix="/api/analysis", tags=["AI Analysis"])


def _user_provider(user: Dict[str, Any]) -> str:
    return (user.get("preferences") or {}).get("preferred_ai_provider") or "gemini"


def _handle_ai_error(exc: Exception) -> HTTPException:
    if isinstance(exc, AIConfigurationError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, AIUnavailableError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, AIQuotaError):
        return HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))
    if isinstance(exc, AIProviderError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def _select_project_papers(db: Database, project_id: str, paper_ids: List[str]) -> List[Dict[str, Any]]:
    if paper_ids:
        oids = [parse_object_id(pid, "paper") for pid in paper_ids]
        papers = list(db["papers"].find({"_id": {"$in": oids}, "project_id": project_id}))
    else:
        papers = list(db["papers"].find({"project_id": project_id}))
    if not papers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No papers found in this project. Upload PDFs or add papers from search first.",
        )
    return papers


@router.post("/summarize/{paper_id}")
def summarize_paper(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    user_id = str(current_user["_id"])
    enforce_ai_rate_limit(user_id)
    pid = paper["project_id"]

    try:
        summary_data = analysis_service.summarize_paper(paper, preferred_provider=_user_provider(current_user))
    except (AIConfigurationError, AIUnavailableError, AIQuotaError, AIProviderError) as exc:
        raise _handle_ai_error(exc)

    now = datetime.now(timezone.utc).isoformat()
    existing = db["summaries"].find_one({"paper_id": paper_id, "project_id": pid})
    if existing:
        db["summaries"].update_one(
            {"_id": existing["_id"]},
            {"$set": {"summary_content": summary_data, "updated_at": now}},
        )
        doc = db["summaries"].find_one({"_id": existing["_id"]})
    else:
        doc = {
            "_id": ObjectId(),
            "user_id": user_id,
            "project_id": pid,
            "paper_id": paper_id,
            "summary_content": summary_data,
            "created_at": now,
            "updated_at": now,
        }
        db["summaries"].insert_one(doc)

    log_activity(
        db,
        user_id=user_id,
        project_id=pid,
        action="paper_summarized",
        description=f"Generated AI summary for '{paper.get('title', '')[:70]}'",
    )
    out = serialize_doc(doc)
    out["ai_meta"] = ai_service.get_last_call_meta()
    return out


@router.get("/summary/{paper_id}")
def get_paper_summary(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    doc = db["summaries"].find_one({"paper_id": str(paper["_id"])})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not generated yet for this paper.")
    return serialize_doc(doc)


@router.put("/summary/{paper_id}")
def update_paper_summary(
    paper_id: str,
    payload: SummaryUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    now = datetime.now(timezone.utc).isoformat()
    existing = db["summaries"].find_one({"paper_id": paper_id})
    if existing:
        db["summaries"].update_one(
            {"_id": existing["_id"]},
            {"$set": {"summary_content": payload.summary_content.model_dump(), "updated_at": now}},
        )
        doc = db["summaries"].find_one({"_id": existing["_id"]})
    else:
        doc = {
            "_id": ObjectId(),
            "user_id": str(current_user["_id"]),
            "project_id": paper["project_id"],
            "paper_id": paper_id,
            "summary_content": payload.summary_content.model_dump(),
            "created_at": now,
            "updated_at": now,
        }
        db["summaries"].insert_one(doc)
    return serialize_doc(doc)


@router.post("/summarize-project/{project_id}", status_code=status.HTTP_202_ACCEPTED)
def start_batch_summarization(
    project_id: str,
    background_tasks: BackgroundTasks,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    user_id = str(current_user["_id"])
    enforce_ai_rate_limit(user_id)
    papers = list(db["papers"].find({"project_id": str(project["_id"])}))
    if not papers:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No papers in project to summarize.")

    task_id = task_tracker.create_task(user_id, "batch_summarize", f"Summarizing {len(papers)} papers")
    provider = _user_provider(current_user)

    def _run():
        task_tracker.update_task(task_id, status="running", progress=5)
        completed = 0
        errors = []
        for idx, paper in enumerate(papers):
            pid = str(paper["_id"])
            try:
                summary_data = analysis_service.summarize_paper(paper, preferred_provider=provider)
                now = datetime.now(timezone.utc).isoformat()
                existing = db["summaries"].find_one({"paper_id": pid, "project_id": project_id})
                if existing:
                    db["summaries"].update_one(
                        {"_id": existing["_id"]},
                        {"$set": {"summary_content": summary_data, "updated_at": now}},
                    )
                else:
                    db["summaries"].insert_one(
                        {
                            "user_id": user_id,
                            "project_id": project_id,
                            "paper_id": pid,
                            "summary_content": summary_data,
                            "created_at": now,
                            "updated_at": now,
                        }
                    )
                completed += 1
            except Exception as exc:
                errors.append({"paper_id": pid, "error": str(exc)})
            pct = int(((idx + 1) / len(papers)) * 100)
            task_tracker.update_task(task_id, progress=pct)
        if completed == 0 and errors:
            task_tracker.update_task(task_id, status="failed", progress=100, error=errors[0]["error"], result={"errors": errors})
        else:
            task_tracker.update_task(
                task_id,
                status="completed",
                progress=100,
                result={"summarized_count": completed, "errors": errors},
            )

    background_tasks.add_task(_run)
    return {"task_id": task_id, "status": "pending", "total_papers": len(papers)}


@router.post("/compare/{project_id}")
def compare_project_papers(
    project_id: str,
    payload: CompareRequest = CompareRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    enforce_ai_rate_limit(str(current_user["_id"]))
    pid = str(project["_id"])
    papers = _select_project_papers(db, pid, payload.paper_ids)
    if len(papers) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select or upload at least 2 papers to perform multi-paper comparison.",
        )

    summaries_map = {
        s["paper_id"]: s["summary_content"]
        for s in db["summaries"].find({"project_id": pid})
    }
    try:
        comp_data = analysis_service.compare_papers(
            papers, summaries_map, preferred_provider=_user_provider(current_user)
        )
    except (AIConfigurationError, AIUnavailableError, AIQuotaError, AIProviderError) as exc:
        raise _handle_ai_error(exc)

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "_id": ObjectId(),
        "user_id": str(current_user["_id"]),
        "project_id": pid,
        "selected_papers": [str(p["_id"]) for p in papers],
        "comparison_content": comp_data,
        "created_at": now,
    }
    db["comparisons"].insert_one(doc)
    log_activity(
        db,
        user_id=str(current_user["_id"]),
        project_id=pid,
        action="papers_compared",
        description=f"Compared {len(papers)} papers",
    )
    out = serialize_doc(doc)
    out["ai_meta"] = ai_service.get_last_call_meta()
    return out


@router.get("/comparisons/{project_id}")
def list_comparisons(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    docs = list(db["comparisons"].find({"project_id": str(project["_id"])}).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]


@router.post("/research-gaps/{project_id}")
def generate_research_gaps(
    project_id: str,
    payload: ResearchGapsRequest = ResearchGapsRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    enforce_ai_rate_limit(str(current_user["_id"]))
    pid = str(project["_id"])
    papers = _select_project_papers(db, pid, payload.paper_ids)
    summaries_map = {
        s["paper_id"]: s["summary_content"]
        for s in db["summaries"].find({"project_id": pid})
    }

    try:
        gap_data = analysis_service.analyze_research_gaps(
            papers, summaries_map, preferred_provider=_user_provider(current_user)
        )
    except (AIConfigurationError, AIUnavailableError, AIQuotaError, AIProviderError) as exc:
        raise _handle_ai_error(exc)

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "_id": ObjectId(),
        "user_id": str(current_user["_id"]),
        "project_id": pid,
        "selected_papers": [str(p["_id"]) for p in papers],
        "gap_analysis": gap_data,
        "created_at": now,
    }
    db["research_gaps"].insert_one(doc)
    log_activity(
        db,
        user_id=str(current_user["_id"]),
        project_id=pid,
        action="research_gaps_analyzed",
        description=f"Identified {len(gap_data.get('gaps', []))} potential research gaps",
    )
    out = serialize_doc(doc)
    out["ai_meta"] = ai_service.get_last_call_meta()
    return out


@router.get("/research-gaps/{project_id}")
def list_research_gaps(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    docs = list(db["research_gaps"].find({"project_id": str(project["_id"])}).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]


@router.post("/literature-survey/{project_id}")
def generate_literature_survey(
    project_id: str,
    payload: LiteratureSurveyRequest = LiteratureSurveyRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    enforce_ai_rate_limit(str(current_user["_id"]))
    pid = str(project["_id"])
    papers = _select_project_papers(db, pid, payload.paper_ids)
    summaries_map = {
        s["paper_id"]: s["summary_content"]
        for s in db["summaries"].find({"project_id": pid})
    }
    survey_title = (payload.title or f"Literature Survey: {project.get('research_topic', project.get('title'))}").strip()

    try:
        survey_content = analysis_service.generate_literature_survey(
            project=project,
            papers=papers,
            summaries_by_paper_id=summaries_map,
            survey_title=survey_title,
            citation_style=payload.citation_style,
            preferred_provider=_user_provider(current_user),
        )
    except (AIConfigurationError, AIUnavailableError, AIQuotaError, AIProviderError) as exc:
        raise _handle_ai_error(exc)

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "_id": ObjectId(),
        "user_id": str(current_user["_id"]),
        "project_id": pid,
        "title": survey_title,
        "citation_style": payload.citation_style,
        "selected_papers": [str(p["_id"]) for p in papers],
        "content": survey_content,
        "created_at": now,
        "updated_at": now,
    }
    db["literature_surveys"].insert_one(doc)
    log_activity(
        db,
        user_id=str(current_user["_id"]),
        project_id=pid,
        action="literature_survey_generated",
        description=f"Generated literature survey '{survey_title[:70]}'",
    )
    out = serialize_doc(doc)
    out["ai_meta"] = ai_service.get_last_call_meta()
    return out


@router.get("/literature-surveys/{project_id}")
def list_literature_surveys(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    docs = list(db["literature_surveys"].find({"project_id": str(project["_id"])}).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]


@router.put("/literature-survey/{survey_id}")
def update_literature_survey(
    survey_id: str,
    payload: LiteratureSurveyUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    survey_oid = parse_object_id(survey_id, "literature survey")
    survey = db["literature_surveys"].find_one({"_id": survey_oid})
    if not survey:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Literature survey not found.")
    get_owned_project(survey["project_id"], current_user, db)

    updates: Dict[str, Any] = {
        "content": payload.content,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.citation_style is not None:
        updates["citation_style"] = payload.citation_style
    db["literature_surveys"].update_one({"_id": survey_oid}, {"$set": updates})
    return serialize_doc(db["literature_surveys"].find_one({"_id": survey_oid}))


@router.post("/peer-review/{paper_id}")
def simulate_peer_review(
    paper_id: str,
    payload: PeerReviewRequest = PeerReviewRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    enforce_ai_rate_limit(str(current_user["_id"]))
    try:
        review_data = analysis_service.simulate_peer_review(
            paper,
            focus_notes=payload.focus_notes or "",
            preferred_provider=_user_provider(current_user),
        )
    except (AIConfigurationError, AIUnavailableError, AIQuotaError, AIProviderError) as exc:
        raise _handle_ai_error(exc)

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "_id": ObjectId(),
        "user_id": str(current_user["_id"]),
        "project_id": paper["project_id"],
        "paper_id": paper_id,
        "paper_title": paper.get("title", ""),
        "scores": review_data.get("criterion_scores", {}),
        "overall_score": review_data.get("overall_score", 0),
        "recommendation": review_data.get("recommendation", "Major Revision"),
        "review_content": review_data,
        "created_at": now,
    }
    db["peer_reviews"].insert_one(doc)
    log_activity(
        db,
        user_id=str(current_user["_id"]),
        project_id=paper["project_id"],
        action="peer_review_simulated",
        description=f"Simulated peer review for '{paper.get('title', '')[:70]}'",
    )
    out = serialize_doc(doc)
    out["ai_meta"] = ai_service.get_last_call_meta()
    return out


@router.get("/peer-reviews/{paper_id}")
def list_peer_reviews(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    docs = list(db["peer_reviews"].find({"paper_id": str(paper["_id"])}).sort("created_at", -1))
    return [serialize_doc(d) for d in docs]
