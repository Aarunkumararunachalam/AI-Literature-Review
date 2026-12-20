from datetime import datetime, timezone
from typing import Any, Dict, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pymongo.database import Database

from app.api.deps import get_current_user, get_owned_project, log_activity, parse_object_id, serialize_doc
from app.core.config import settings
from app.core.database import get_database
from app.core.limits import StorageQuotaError, check_storage_quota, document_concurrency_guard
from app.core.security import sanitize_filename
from app.models.schemas import ReportGenerateRequest
from app.services.report_service import report_service
from app.services.storage_service import StorageError, storage_service

router = APIRouter(prefix="/api/reports", tags=["Reports"])


def _assemble_report_payload(
    db: Database,
    project: Dict[str, Any],
    payload: ReportGenerateRequest,
) -> Dict[str, Any]:
    pid = str(project["_id"])
    papers = list(db["papers"].find({"project_id": pid}))
    if not papers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project has no papers. Add or upload papers before generating a report.",
        )

    summaries = []
    if payload.report_type == "individual_summary":
        if payload.paper_id:
            s = db["summaries"].find_one({"project_id": pid, "paper_id": payload.paper_id})
            if not s:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selected paper does not have a generated summary yet.",
                )
            summaries = [s]
        else:
            summaries = list(db["summaries"].find({"project_id": pid}))
    elif payload.report_type == "complete_report":
        summaries = list(db["summaries"].find({"project_id": pid}))

    comparison: Optional[Dict[str, Any]] = None
    if payload.report_type in ("multi_paper_comparison", "complete_report"):
        if payload.comparison_id:
            comparison = db["comparisons"].find_one({"_id": parse_object_id(payload.comparison_id, "comparison"), "project_id": pid})
        else:
            comparison = db["comparisons"].find_one({"project_id": pid}, sort=[("created_at", -1)])
        if payload.report_type == "multi_paper_comparison" and not comparison:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Run multi-paper comparison first.")

    gaps: Optional[Dict[str, Any]] = None
    if payload.report_type in ("research_gap_analysis", "complete_report"):
        if payload.gap_id:
            gaps = db["research_gaps"].find_one({"_id": parse_object_id(payload.gap_id, "gap analysis"), "project_id": pid})
        else:
            gaps = db["research_gaps"].find_one({"project_id": pid}, sort=[("created_at", -1)])
        if payload.report_type == "research_gap_analysis" and not gaps:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Run research gap analysis first.")

    survey: Optional[Dict[str, Any]] = None
    if payload.report_type in ("literature_survey", "complete_report"):
        if payload.survey_id:
            survey = db["literature_surveys"].find_one({"_id": parse_object_id(payload.survey_id, "literature survey"), "project_id": pid})
        else:
            survey = db["literature_surveys"].find_one({"project_id": pid}, sort=[("created_at", -1)])
        if payload.report_type == "literature_survey" and not survey:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Generate a literature survey first.")

    if payload.report_type == "individual_summary" and not summaries:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Generate at least one paper summary first.")

    return report_service.build_report_payload(
        report_type=payload.report_type,
        project=project,
        papers=papers,
        summaries=summaries,
        comparison=comparison,
        gaps=gaps,
        survey=survey,
        custom_title=payload.title,
    )


@router.post("/preview")
def preview_report(
    payload: ReportGenerateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(payload.project_id, current_user, db)
    return _assemble_report_payload(db, project, payload)


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_report(
    payload: ReportGenerateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(payload.project_id, current_user, db)
    user_id = str(current_user["_id"])
    pid = str(project["_id"])

    report_payload = _assemble_report_payload(db, project, payload)

    with document_concurrency_guard.acquire():
        if payload.format == "pdf":
            file_bytes = report_service.generate_pdf_bytes(report_payload)
            ext = "pdf"
        else:
            file_bytes = report_service.generate_docx_bytes(report_payload)
            ext = "docx"

    report_oid = ObjectId()
    report_id = str(report_oid)
    filename = f"{payload.report_type}_{report_id}.{ext}"
    try:
        check_storage_quota(db, len(file_bytes))
        file_ref = storage_service.save_report(user_id, pid, filename, file_bytes)
    except StorageQuotaError as exc:
        raise HTTPException(status_code=status.HTTP_507_INSUFFICIENT_STORAGE, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "_id": report_oid,
        "user_id": user_id,
        "project_id": pid,
        "report_type": payload.report_type,
        "title": report_payload["report_title"],
        "format": ext,
        "file_reference": file_ref,
        "filename": filename,
        "size_bytes": len(file_bytes),
        "preview_payload": report_payload,
        "created_at": now,
    }
    db["reports"].insert_one(doc)
    log_activity(
        db,
        user_id=user_id,
        project_id=pid,
        action="report_generated",
        description=f"Generated {ext.upper()} report: {report_payload['report_title']}",
    )
    return serialize_doc(doc)


@router.get("/project/{project_id}")
def list_project_reports(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    project = get_owned_project(project_id, current_user, db)
    docs = list(
        db["reports"]
        .find({"project_id": str(project["_id"])}, {"preview_payload": 0})
        .sort("created_at", -1)
    )
    return [serialize_doc(d) for d in docs]


@router.get("/{report_id}/preview")
def get_saved_report_preview(
    report_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    rep_oid = parse_object_id(report_id, "report")
    rep = db["reports"].find_one({"_id": rep_oid})
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if str(rep["user_id"]) != str(current_user["_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized access to report.")
    return rep.get("preview_payload") or {}


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    rep_oid = parse_object_id(report_id, "report")
    rep = db["reports"].find_one({"_id": rep_oid})
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if str(rep["user_id"]) != str(current_user["_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized access to report.")

    try:
        report_bytes = storage_service.read_report_bytes(rep.get("file_reference", ""))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    if not report_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated report file is missing from storage.")

    fmt = rep.get("format", "pdf")
    safe_fname = sanitize_filename(rep.get("filename", f"report.{fmt}"))
    media_type = (
        "application/pdf"
        if fmt == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=report_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_fname}"'},
    )


@router.get("/{report_id}/signed-url")
def get_report_signed_url(
    report_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    rep_oid = parse_object_id(report_id, "report")
    rep = db["reports"].find_one({"_id": rep_oid})
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if str(rep["user_id"]) != str(current_user["_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized access to report.")
    file_ref = rep.get("file_reference")
    if not file_ref:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated report file is missing from storage.")
    try:
        signed_url = storage_service.create_signed_download_url(file_ref)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    if not signed_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Signed URLs are only available when STORAGE_BACKEND=supabase. Use /download instead.",
        )
    return {
        "report_id": report_id,
        "signed_url": signed_url,
        "expires_in_seconds": settings.SUPABASE_SIGNED_URL_EXPIRE_SECONDS,
    }


@router.delete("/{report_id}")
def delete_report(
    report_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    rep_oid = parse_object_id(report_id, "report")
    rep = db["reports"].find_one({"_id": rep_oid})
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if str(rep["user_id"]) != str(current_user["_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized access to report.")
    storage_service.delete_report(rep.get("file_reference"))
    db["reports"].delete_one({"_id": rep_oid})
    return {"message": "Report deleted."}
