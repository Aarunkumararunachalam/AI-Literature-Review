import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.config import settings
from app.core.security import sanitize_filename

logger = logging.getLogger(__name__)


class StorageService:
    """Abstraction over local filesystem and S3-compatible object storage."""

    def __init__(self) -> None:
        self.upload_dir = Path(settings.UPLOAD_DIRECTORY)
        self.text_dir = Path(settings.EXTRACTED_TEXT_DIRECTORY)
        self.reports_dir = Path(settings.REPORTS_DIRECTORY)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.text_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.backend = settings.STORAGE_BACKEND.lower()

    def _s3_client(self):
        import boto3

        return boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL or None,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID or None,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY or None,
            region_name=settings.S3_REGION or "auto",
        )

    def _s3_enabled(self) -> bool:
        return self.backend == "s3" and bool(settings.S3_BUCKET_NAME)

    def _put_s3(self, key: str, body: bytes, content_type: str) -> None:
        if not self._s3_enabled():
            return
        try:
            self._s3_client().put_object(
                Bucket=settings.S3_BUCKET_NAME,
                Key=key,
                Body=body,
                ContentType=content_type,
            )
        except Exception as exc:
            logger.warning("S3 upload failed for '%s': %s", key, exc)

    def _get_s3(self, key: str) -> Optional[bytes]:
        if not self._s3_enabled():
            return None
        try:
            obj = self._s3_client().get_object(Bucket=settings.S3_BUCKET_NAME, Key=key)
            return obj["Body"].read()
        except Exception as exc:
            logger.warning("S3 read failed for '%s': %s", key, exc)
            return None

    def _delete_s3(self, key: str) -> None:
        if not self._s3_enabled():
            return
        try:
            self._s3_client().delete_object(Bucket=settings.S3_BUCKET_NAME, Key=key)
        except Exception as exc:
            logger.warning("S3 delete failed for '%s': %s", key, exc)

    def save_pdf(self, user_id: str, project_id: str, paper_id: str, filename: str, content: bytes) -> str:
        safe_name = sanitize_filename(filename)
        if not safe_name.lower().endswith(".pdf"):
            safe_name += ".pdf"
        rel_key = f"{user_id}/{project_id}/{paper_id}_{safe_name}"

        self._put_s3(f"uploads/{rel_key}", content, "application/pdf")

        target = self.upload_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return rel_key

    def read_pdf_bytes(self, storage_key: str) -> Optional[bytes]:
        if not storage_key:
            return None
        local_path = self.upload_dir / storage_key
        if local_path.exists():
            return local_path.read_bytes()

        data = self._get_s3(f"uploads/{storage_key}")
        if data is not None:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(data)
            return data
        return None

    def get_local_pdf_path(self, storage_key: str) -> Optional[Path]:
        if not storage_key:
            return None
        path = self.upload_dir / storage_key
        return path if path.exists() else None

    def delete_pdf(self, storage_key: Optional[str]) -> None:
        if not storage_key:
            return
        local_path = self.upload_dir / storage_key
        if local_path.exists():
            local_path.unlink(missing_ok=True)
        self._delete_s3(f"uploads/{storage_key}")

    def save_extracted_text(self, paper_id: str, payload: Dict[str, Any]) -> str:
        rel_key = f"{paper_id}.json"
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._put_s3(f"extracted_text/{rel_key}", raw, "application/json")
        target = self.text_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return rel_key

    def load_extracted_text(self, paper_id: str) -> Optional[Dict[str, Any]]:
        rel_key = f"{paper_id}.json"
        target = self.text_dir / rel_key
        if target.exists():
            try:
                return json.loads(target.read_text(encoding="utf-8"))
            except Exception:
                return None

        data = self._get_s3(f"extracted_text/{rel_key}")
        if data is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            try:
                return json.loads(data.decode("utf-8"))
            except Exception:
                return None
        return None

    def delete_extracted_text(self, paper_id: str) -> None:
        rel_key = f"{paper_id}.json"
        target = self.text_dir / rel_key
        if target.exists():
            target.unlink(missing_ok=True)
        self._delete_s3(f"extracted_text/{rel_key}")

    def save_report(self, user_id: str, project_id: str, filename: str, content: bytes) -> str:
        safe_name = sanitize_filename(filename)
        rel_key = f"{user_id}/{project_id}/{safe_name}"
        content_type = (
            "application/pdf"
            if safe_name.lower().endswith(".pdf")
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        self._put_s3(f"reports/{rel_key}", content, content_type)
        target = self.reports_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return rel_key

    def read_report_bytes(self, file_reference: str) -> Optional[bytes]:
        if not file_reference:
            return None
        path = self.reports_dir / file_reference
        if path.exists():
            return path.read_bytes()
        data = self._get_s3(f"reports/{file_reference}")
        if data is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return data
        return None

    def get_report_path(self, file_reference: str) -> Optional[Path]:
        if not file_reference:
            return None
        path = self.reports_dir / file_reference
        return path if path.exists() else None

    def delete_report(self, file_reference: Optional[str]) -> None:
        if not file_reference:
            return
        path = self.reports_dir / file_reference
        if path.exists():
            path.unlink(missing_ok=True)
        self._delete_s3(f"reports/{file_reference}")


storage_service = StorageService()
