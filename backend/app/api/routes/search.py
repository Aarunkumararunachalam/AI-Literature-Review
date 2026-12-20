import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_project, log_activity, serialize_doc
from app.core.config import settings
from app.core.database import get_database
from app.core.limits import StorageQuotaError, check_storage_quota, document_concurrency_guard
from app.models.schemas import AddSearchedPaperRequest
from app.services.pdf_service import PDFValidationError, pdf_service
from app.services.search_service import academic_search_service, normalize_doi, normalize_title
from app.services.storage_service import StorageError, storage_service

router = APIRouter(prefix="/api/search", tags=["Academic Search"])


@router.get("/papers")
async def search_academic_papers(
    q: str = Query(..., min_length=2, max_length=300, description="Research topic or keywords"),
    limit: int = Query(default=10, ge=1, le=30),
    sources: Optional[str] = Query(default=None, description="Comma-separated: semantic_scholar,arxiv,crossref"),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    source_list: Optional[List[str]] = None
    if sources:
        allowed = {"semantic_scholar", "arxiv", "crossref"}
        source_list = [s.strip() for s in sources.split(",") if s.strip() in allowed]
        if not source_list:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid sources filter. Allowed: semantic_scholar, arxiv, crossref.",
            )

    result = await academic_search_service.search(query=q, limit=limit, sources=source_list)
    return result


@router.post("/add-paper", status_code=status.HTTP_201_CREATED)
async def add_searched_paper_to_project(
    payload: AddSearchedPaperRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    user_id = str(current_user["_id"])
    project = get_owned_project(payload.project_id, current_user, db)
    pid = str(project["_id"])

    existing_count = db["papers"].count_documents({"project_id": pid})
    if existing_count >= settings.MAX_PAPERS_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum of {settings.MAX_PAPERS_PER_PROJECT} papers per project reached.",
        )

    doi = normalize_doi(payload.doi)
    norm_title = normalize_title(payload.title)

    # Duplicate check by DOI, external_id, or normalized title
    for existing in db["papers"].find({"project_id": pid}):
        if doi and normalize_doi(existing.get("doi")) == doi:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Paper with this DOI already exists in the project.")
        if payload.external_id and existing.get("external_id") == payload.external_id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This paper is already in the project.")
        if norm_title and normalize_title(existing.get("title", "")) == norm_title:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A paper with this title already exists in the project.")

    paper_oid = ObjectId()
    paper_id = str(paper_oid)
    now = datetime.now(timezone.utc).isoformat()

    storage_key = None
    page_count = 0
    extracted_status = "metadata_only"
    status_message = "Added bibliographic metadata and abstract. Upload a PDF manually to analyze full text."
    abstract = (payload.abstract or "").strip()
    keywords: List[str] = []

    file_size_bytes = 0
    extracted_text_size_bytes = 0
    if payload.fetch_pdf and payload.pdf_url:
        try:
            pdf_bytes = await pdf_service.fetch_open_access_pdf(payload.pdf_url)
            with document_concurrency_guard.acquire():
                extracted = pdf_service.extract_from_bytes(pdf_bytes, f"{paper_id}.pdf")
            extracted_size = len(json.dumps(extracted, ensure_ascii=False).encode("utf-8"))
            check_storage_quota(db, len(pdf_bytes) + extracted_size)
            storage_key = storage_service.save_pdf(user_id, pid, paper_id, f"{payload.title[:60]}.pdf", pdf_bytes)
            storage_service.save_extracted_text(paper_id, extracted, user_id=user_id, project_id=pid)
            file_size_bytes = len(pdf_bytes)
            extracted_text_size_bytes = extracted_size
            page_count = extracted["page_count"]
            extracted_status = extracted["extracted_text_status"]
            status_message = extracted["status_message"]
            if not abstract and extracted.get("abstract"):
                abstract = extracted["abstract"]
            keywords = extracted.get("keywords") or []
        except (PDFValidationError, StorageQuotaError, StorageError, Exception) as exc:
            status_message = f"Added metadata/abstract; open-access PDF could not be fetched automatically ({exc})."

    paper_doc = {
        "_id": paper_oid,
        "user_id": user_id,
        "project_id": pid,
        "title": payload.title.strip(),
        "authors": payload.authors,
        "abstract": abstract,
        "publication_year": payload.publication_year,
        "venue": (payload.venue or "").strip(),
        "doi": doi,
        "external_id": payload.external_id,
        "source": payload.source,
        "url": payload.url,
        "pdf_url": payload.pdf_url,
        "volume": payload.volume,
        "issue": payload.issue,
        "pages": payload.pages,
        "keywords": keywords,
        "storage_key": storage_key,
        "pdf_path": storage_key,
        "file_size_bytes": file_size_bytes,
        "extracted_text_size_bytes": extracted_text_size_bytes,
        "page_count": page_count,
        "extracted_text_status": extracted_status,
        "status_message": status_message,
        "created_at": now,
    }
    db["papers"].insert_one(paper_doc)
    db["research_projects"].update_one({"_id": project["_id"]}, {"$set": {"updated_at": now}})

    log_activity(
        db,
        user_id=user_id,
        project_id=pid,
        action="paper_added_from_search",
        description=f"Added '{paper_doc['title'][:80]}' from {payload.source}",
    )
    return serialize_doc(paper_doc)
