import gc
import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_paper, get_owned_project, log_activity, serialize_doc
from app.core.config import settings
from app.core.database import get_database
from app.core.limits import StorageQuotaError, check_storage_quota, document_concurrency_guard
from app.core.security import sanitize_filename
from app.services.pdf_service import PDFValidationError, pdf_service
from app.services.rag_service import rag_service
from app.services.search_service import normalize_title
from app.services.storage_service import StorageError, storage_service

router = APIRouter(prefix="/api/papers", tags=["Papers & PDF Processing"])


async def _read_upload_bounded(up_file: UploadFile, max_bytes: int, filename: str) -> bytes:
    """Read upload in 1 MB chunks and abort early before blowing up 512 MB RAM."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await up_file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PDFValidationError(
                f"'{filename}' exceeds the maximum allowed size of {settings.effective_max_upload_mb} MB."
            )
        chunks.append(chunk)
    return b"".join(chunks)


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
    if len(files) > settings.MAX_UPLOAD_FILES_PER_REQUEST:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can upload at most {settings.MAX_UPLOAD_FILES_PER_REQUEST} PDF(s) per request.",
        )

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
        content = b""
        extracted = None
        try:
            content = await _read_upload_bounded(up_file, settings.max_upload_bytes, filename)
            file_hash = hashlib.sha256(content).hexdigest()
            if file_hash in existing_hashes:
                errors.append({"filename": filename, "error": "Duplicate PDF file already exists in this project."})
                continue

            with document_concurrency_guard.acquire():
                extracted = pdf_service.extract_from_bytes(content, filename)

            norm_title = normalize_title(extracted["title"])
            if norm_title and norm_title in existing_titles:
                errors.append(
                    {"filename": filename, "error": f"Duplicate paper title '{extracted['title']}' already exists."}
                )
                continue

            extracted_size = len(json.dumps(extracted, ensure_ascii=False).encode("utf-8"))
            check_storage_quota(db, len(content) + extracted_size)

            paper_oid = ObjectId()
            paper_id = str(paper_oid)
            storage_key = storage_service.save_pdf(user_id, pid, paper_id, filename, content)
            try:
                storage_service.save_extracted_text(paper_id, extracted, user_id=user_id, project_id=pid)
            except Exception:
                storage_service.delete_pdf(storage_key)
                raise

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
                "extracted_text_size_bytes": extracted_size,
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
        except (PDFValidationError, StorageQuotaError, StorageError) as exc:
            errors.append({"filename": filename, "error": str(exc)})
        except HTTPException as exc:
            errors.append({"filename": filename, "error": str(exc.detail)})
        except Exception as exc:
            errors.append({"filename": filename, "error": f"Unexpected extraction error: {exc}"})
        finally:
            content = b""
            extracted = None
            gc.collect()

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
        extracted = storage_service.load_extracted_text(
            str(paper["_id"]),
            user_id=str(current_user["_id"]),
            project_id=str(paper["project_id"]),
        )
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

    try:
        content = await _read_upload_bounded(file, settings.max_upload_bytes, filename)
        with document_concurrency_guard.acquire():
            extracted = pdf_service.extract_from_bytes(content, filename)
        extracted_size = len(json.dumps(extracted, ensure_ascii=False).encode("utf-8"))
        prev_bytes = int(paper.get("file_size_bytes") or 0) + int(paper.get("extracted_text_size_bytes") or 0)
        check_storage_quota(db, len(content) + extracted_size, replace_bytes=prev_bytes)
        prev_storage_key = paper.get("storage_key")
        new_storage_key = storage_service.build_pdf_key(user_id, pid, paper_id, filename)
        if prev_storage_key:
            storage_service.delete_pdf(prev_storage_key)
        storage_service.delete_extracted_text(paper_id, user_id=user_id, project_id=pid)
        storage_key = storage_service.save_pdf(user_id, pid, paper_id, filename, content, upsert=False)
        try:
            storage_service.save_extracted_text(paper_id, extracted, user_id=user_id, project_id=pid, upsert=False)
        except Exception:
            if new_storage_key:
                storage_service.delete_pdf(storage_key)
            raise
    except PDFValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except StorageQuotaError as exc:
        raise HTTPException(status_code=status.HTTP_507_INSUFFICIENT_STORAGE, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    updates = {
        "storage_key": storage_key,
        "pdf_path": storage_key,
        "filename": filename,
        "file_size_bytes": len(content),
        "extracted_text_size_bytes": extracted_size,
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
    try:
        pdf_bytes = storage_service.read_pdf_bytes(storage_key) if storage_key else None
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    if not pdf_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No PDF file stored for this paper.")
    fname = sanitize_filename(paper.get("filename") or "research_paper.pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/{paper_id}/signed-url")
def get_paper_signed_url(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    """Return a short-lived signed download URL when using private Supabase Storage."""
    paper = get_owned_paper(paper_id, current_user, db)
    storage_key = paper.get("storage_key")
    if not storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No PDF file stored for this paper.")
    try:
        signed_url = storage_service.create_signed_download_url(storage_key)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    if not signed_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Signed URLs are only available when STORAGE_BACKEND=supabase. Use /download instead.",
        )
    return {
        "paper_id": paper_id,
        "signed_url": signed_url,
        "expires_in_seconds": settings.SUPABASE_SIGNED_URL_EXPIRE_SECONDS,
    }


@router.delete("/{paper_id}")
def delete_paper(
    paper_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    paper = get_owned_paper(paper_id, current_user, db)
    user_id = str(current_user["_id"])
    pid = paper["project_id"]
    storage_service.delete_pdf(paper.get("storage_key"))
    storage_service.delete_extracted_text(paper_id, user_id=user_id, project_id=pid)
    rag_service.delete_paper_chunks(pid, paper_id, user_id=user_id)

    db["summaries"].delete_many({"paper_id": paper_id})
    db["peer_reviews"].delete_many({"paper_id": paper_id})
    db["papers"].delete_one({"_id": paper["_id"]})
    return {"message": "Paper and associated index/analyses deleted."}
