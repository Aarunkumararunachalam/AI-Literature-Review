import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_paper, get_owned_project, log_activity, serialize_doc
from app.core.config import settings
from app.core.database import get_database
from app.core.security import sanitize_filename
from app.services.pdf_service import PDFValidationError, pdf_service
from app.services.rag_service import rag_service
from app.services.search_service import normalize_title
from app.services.storage_service import storage_service

router = APIRouter(prefix="/api/papers", tags=["Papers & PDF Processing"])


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_papers(
    project_id: str = Form(...),
    files: List[UploadFile] = File(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    user_id = str(current_user["_id"])
    project = get_owned_project(project_id, current_user, db)
    pid = str(project["_id"])

    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please select at least one PDF file.")

    existing_papers = list(db["papers"].find({"project_id": pid}))
    current_count = len(existing_papers)
    remaining_slots = settings.MAX_PAPERS_PER_PROJECT - current_count
    if remaining_slots <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Project already has the maximum of {settings.MAX_PAPERS_PER_PROJECT} papers.",
        )
    if len(files) > remaining_slots:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can only upload {remaining_slots} more paper(s) to this project (limit {settings.MAX_PAPERS_PER_PROJECT}).",
        )

    existing_hashes = {p.get("file_hash") for p in existing_papers if p.get("file_hash")}
    existing_titles = {normalize_title(p.get("title", "")) for p in existing_papers if p.get("title")}

    uploaded_results: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    now = datetime.now(timezone.utc).isoformat()

    for up_file in files:
        filename = up_file.filename or "document.pdf"
        try:
            content = await up_file.read()
            file_hash = hashlib.sha256(content).hexdigest()
            if file_hash in existing_hashes:
                errors.append({"filename": filename, "error": "Duplicate PDF file already exists in this project."})
                continue

            extracted = pdf_service.extract_from_bytes(content, filename)
            norm_title = normalize_title(extracted["title"])
            if norm_title and norm_title in existing_titles:
                errors.append(
                    {"filename": filename, "error": f"Duplicate paper title '{extracted['title']}' already exists."}
                )
                continue

            paper_oid = ObjectId()
            paper_id = str(paper_oid)
            storage_key = storage_service.save_pdf(user_id, pid, paper_id, filename, content)
            storage_service.save_extracted_text(paper_id, extracted)

            paper_doc = {
                "_id": paper_oid,
                "user_id": user_id,
                "project_id": pid,
                "title": extracted["title"],
                "authors": extracted["authors"],
                "abstract": extracted["abstract"],
                "publication_year": None,
                "venue": "",
                "doi": None,
                "external_id": None,
                "source": "PDF Upload",
                "url": None,
                "pdf_url": None,
                "filename": filename,
                "file_hash": file_hash,
                "file_size_bytes": len(content),
                "keywords": extracted["keywords"],
                "storage_key": storage_key,
                "pdf_path": storage_key,
                "page_count": extracted["page_count"],
                "extracted_text_status": extracted["extracted_text_status"],
                "status_message": extracted["status_message"],
                "char_count": extracted["char_count"],
                "created_at": now,
            }
            db["papers"].insert_one(paper_doc)
            existing_hashes.add(file_hash)
            if norm_title:
                existing_titles.add(norm_title)
            uploaded_results.append(serialize_doc(paper_doc))
        except PDFValidationError as exc:
            errors.append({"filename": filename, "error": str(exc)})
        except Exception as exc:
            errors.append({"filename": filename, "error": f"Unexpected extraction error: {exc}"})

    if uploaded_results:
        db["research_projects"].update_one({"_id": project["_id"]}, {"$set": {"updated_at": now}})
        log_activity(
            db,
            user_id=user_id,
            project_id=pid,
            action="papers_uploaded",
            description=f"Uploaded and processed {len(uploaded_results)} PDF(s)",
        )

    if not uploaded_results and errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=errors[0]["error"],
        )

    return {"uploaded": uploaded_results, "errors": errors}


@router.get("/project/{project_id}")
def list_project_papers(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    pid = str(project["_id"])
    papers = list(db["papers"].find({"project_id": pid}).sort("created_at", -1))
    summary_paper_ids = {s["paper_id"] for s in db["summaries"].find({"project_id": pid}, {"paper_id": 1})}
    enriched = []
    for p in papers:
        item = serialize_doc(p)
        item["has_summary"] = item["id"] in summary_paper_ids
        enriched.append(item)
    return enriched


@router.get("/{paper_id}")
def get_paper_detail(
    paper_id: str,
    include_text: bool = False,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    data = serialize_doc(paper)
    summary = db["summaries"].find_one({"paper_id": str(paper["_id"])})
    data["summary"] = serialize_doc(summary) if summary else None
    if include_text:
        extracted = storage_service.load_extracted_text(str(paper["_id"]))
        data["extracted"] = extracted
    return data


@router.post("/{paper_id}/attach-pdf")
async def attach_manual_pdf_to_paper(
    paper_id: str,
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    """Attach a manually uploaded PDF to an existing metadata-only paper."""
    paper = get_owned_paper(paper_id, current_user, db)
    user_id = str(current_user["_id"])
    pid = paper["project_id"]
    filename = file.filename or "paper.pdf"

    content = await file.read()
    try:
        extracted = pdf_service.extract_from_bytes(content, filename)
    except PDFValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    storage_key = storage_service.save_pdf(user_id, pid, paper_id, filename, content)
    storage_service.save_extracted_text(paper_id, extracted)
    updates = {
        "storage_key": storage_key,
        "pdf_path": storage_key,
        "filename": filename,
        "file_size_bytes": len(content),
        "page_count": extracted["page_count"],
        "extracted_text_status": extracted["extracted_text_status"],
        "status_message": extracted["status_message"],
        "char_count": extracted["char_count"],
    }
    if not paper.get("abstract") and extracted.get("abstract"):
        updates["abstract"] = extracted["abstract"]
    db["papers"].update_one({"_id": paper["_id"]}, {"$set": updates})
    updated = db["papers"].find_one({"_id": paper["_id"]})
    return serialize_doc(updated)


@router.get("/{paper_id}/download")
def download_paper_pdf(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    storage_key = paper.get("storage_key")
    pdf_bytes = storage_service.read_pdf_bytes(storage_key) if storage_key else None
    if not pdf_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No PDF file stored for this paper.")
    fname = sanitize_filename(paper.get("filename") or "research_paper.pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.delete("/{paper_id}")
def delete_paper(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    pid = paper["project_id"]
    storage_service.delete_pdf(paper.get("storage_key"))
    storage_service.delete_extracted_text(paper_id)
    rag_service.delete_paper_chunks(pid, paper_id)

    db["summaries"].delete_many({"paper_id": paper_id})
    db["peer_reviews"].delete_many({"paper_id": paper_id})
    db["papers"].delete_one({"_id": paper["_id"]})
    return {"message": "Paper and associated index/analyses deleted."}
