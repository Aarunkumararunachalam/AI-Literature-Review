from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_project, parse_object_id
from app.core.database import get_database
from app.models.schemas import CitationRequest
from app.services.citation_service import citation_service

router = APIRouter(prefix="/api/citations", tags=["Citations"])


@router.post("/generate")
def generate_citations(
    payload: CitationRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    user_id = str(current_user["_id"])
    papers: List[Dict[str, Any]] = []

    if payload.paper_ids:
        oids = [parse_object_id(pid, "paper") for pid in payload.paper_ids]
        papers = list(db["papers"].find({"_id": {"$in": oids}, "user_id": user_id}))
    elif payload.project_id:
        project = get_owned_project(payload.project_id, current_user, db)
        papers = list(db["papers"].find({"project_id": str(project["_id"]), "user_id": user_id}))
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either project_id or paper_ids to generate citations.",
        )

    if not papers:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No matching papers found.")

    citations = [
        citation_service.format_paper(paper, payload.style, index_num=idx)
        for idx, paper in enumerate(papers, start=1)
    ]
    return {
        "style": payload.style,
        "count": len(citations),
        "citations": citations,
        "bibliography_text": "\n\n".join(c["full_reference"] for c in citations),
    }
