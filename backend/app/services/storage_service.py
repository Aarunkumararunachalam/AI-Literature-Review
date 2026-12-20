from __future__ import annotations

import json
import logging
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
from urllib.parse import quote

import httpx

from app.core.config import settings
from app.core.security import sanitize_filename, validate_storage_key

logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    """Raised when cloud storage operations fail."""


def classify_supabase_key_format(key: str) -> str:
    """
    Classify a Supabase API key without ever returning or logging its value.
    Returns one of: 'empty', 'sb_secret', 'sb_publishable', 'legacy_jwt', 'other'.
    """
    clean = (key or "").strip()
    if not clean:
        return "empty"
    if clean.startswith("sb_secret_"):
        return "sb_secret"
    if clean.startswith("sb_publishable_"):
        return "sb_publishable"
    parts = clean.split(".")
    if len(parts) == 3 and clean.startswith("eyJ") and all(parts):
        return "legacy_jwt"
    return "other"


def _redact_supabase_error(msg: str) -> str:
    text = str(msg or "")
    secret = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    if secret and len(secret) > 8:
        text = text.replace(secret, "<REDACTED_SUPABASE_KEY>")
    text = re.sub(r"sb_secret_[A-Za-z0-9_\-]+", "<REDACTED_SB_SECRET>", text)
    text = re.sub(r"sb_publishable_[A-Za-z0-9_\-]+", "<REDACTED_SB_PUBLISHABLE>", text)
    text = re.sub(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", "<REDACTED_JWT>", text)
    return text


def _format_supabase_http_error(action: str, resp: httpx.Response, *, key_format: str = "unknown") -> str:
    raw = _redact_supabase_error(resp.text)[:300]
    hint = ""
    lower = raw.lower()
    if "row-level security" in lower or '"403"' in lower or resp.status_code == 403:
        hint = (
            f" [key_format={key_format}: verify SUPABASE_SERVICE_ROLE_KEY is the project's "
            "secret key (sb_secret_...) or legacy service_role JWT, not an anon/publishable key, "
            "and matches SUPABASE_URL.]"
        )
    return f"Supabase Storage {action} failed (HTTP {resp.status_code}): {raw}{hint}"


class SupabaseStorageAdapter:
    """
    Lightweight backend-only Supabase Storage REST client using httpx.
    Keeps Render Free memory footprint minimal (no bulky supabase meta-package).

    Authentication:
    - New Supabase secret keys (`sb_secret_...`): sent ONLY via the `apikey` header (NOT Authorization: Bearer).
    - Legacy `service_role` JWT keys (`eyJ...`): sent via both `apikey` and `Authorization: Bearer`.
    - Publishable keys (`sb_publishable_...`): rejected because they cannot bypass private bucket RLS.
    """

    def __init__(
        self,
        *,
        supabase_url: Optional[str] = None,
        service_role_key: Optional[str] = None,
        bucket: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        self._custom_url = supabase_url
        self._custom_key = service_role_key
        self._custom_bucket = bucket
        self._timeout = timeout_seconds

    @property
    def base_url(self) -> str:
        raw = self._custom_url if self._custom_url is not None else settings.SUPABASE_URL
        return raw.strip().rstrip("/")

    @property
    def service_key(self) -> str:
        raw = self._custom_key if self._custom_key is not None else settings.SUPABASE_SERVICE_ROLE_KEY
        return raw.strip()

    @property
    def key_format(self) -> str:
        return classify_supabase_key_format(self.service_key)

    @property
    def bucket(self) -> str:
        raw = self._custom_bucket if self._custom_bucket is not None else settings.SUPABASE_STORAGE_BUCKET
        return (raw or "scholarforge-files").strip()

    @property
    def timeout(self) -> float:
        return float(self._timeout if self._timeout is not None else (settings.SUPABASE_TIMEOUT_SECONDS or 30))

    def _require_configured(self) -> None:
        if not self.base_url or not self.service_key:
            raise StorageError(
                "Supabase Storage is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY "
                "on the backend (never expose the secret key to React)."
            )
        if self.key_format == "sb_publishable":
            raise StorageError(
                "SUPABASE_SERVICE_ROLE_KEY is set to a publishable key (sb_publishable_...), which cannot "
                "bypass private bucket RLS. Configure the backend secret key (sb_secret_...) or legacy service_role JWT."
            )

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        key = self.service_key
        fmt = classify_supabase_key_format(key)
        hdrs: Dict[str, str] = {"apikey": key}
        # Only legacy JWT keys are sent as Authorization: Bearer.
        # New Supabase `sb_secret_...` keys are NOT JWTs and must use `apikey` only.
        if fmt == "legacy_jwt":
            hdrs["Authorization"] = f"Bearer {key}"
        if extra:
            hdrs.update(extra)
        return hdrs

    @staticmethod
    def _encode_path(object_path: str) -> str:
        clean = validate_storage_key(object_path)
        return "/".join(quote(part, safe="") for part in clean.split("/"))

    def upload_bytes(
        self,
        object_path: str,
        content: bytes,
        content_type: str,
        *,
        upsert: bool = False,
    ) -> str:
        self._require_configured()
        clean = validate_storage_key(object_path)
        max_supabase_bytes = 50 * 1024 * 1024  # Supabase Free plan per-file limit
        if len(content) > max_supabase_bytes:
            raise StorageError(
                "File exceeds Supabase Free tier's 50 MB per-file maximum."
            )
        url = f"{self.base_url}/storage/v1/object/{quote(self.bucket, safe='')}/{self._encode_path(clean)}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    url,
                    headers=self._headers(
                        {
                            "Content-Type": content_type,
                            "x-upsert": "true" if upsert else "false",
                        }
                    ),
                    content=content,
                )
        except Exception as exc:
            raise StorageError(f"Supabase upload request failed: {_redact_supabase_error(str(exc))[:200]}") from exc

        if resp.status_code >= 400:
            raise StorageError(_format_supabase_http_error("upload", resp, key_format=self.key_format))
        return clean

    def object_exists(self, object_path: str) -> bool:
        self._require_configured()
        clean = validate_storage_key(object_path)
        url = f"{self.base_url}/storage/v1/object/{quote(self.bucket, safe='')}/{self._encode_path(clean)}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.head(url, headers=self._headers())
        except Exception as exc:
            raise StorageError(f"Supabase exists check failed: {_redact_supabase_error(str(exc))[:200]}") from exc

        if resp.status_code == 200:
            return True
        if resp.status_code in (400, 404):
            body_lower = (resp.text or "").lower()
            if resp.status_code == 404 or not body_lower or "not_found" in body_lower or "not found" in body_lower:
                return False
        raise StorageError(_format_supabase_http_error("exists check", resp, key_format=self.key_format))

    def download_bytes(self, object_path: str) -> Optional[bytes]:
        self._require_configured()
        clean = validate_storage_key(object_path)
        url = f"{self.base_url}/storage/v1/object/{quote(self.bucket, safe='')}/{self._encode_path(clean)}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(url, headers=self._headers())
        except Exception as exc:
            raise StorageError(f"Supabase download request failed: {_redact_supabase_error(str(exc))[:200]}") from exc

        if resp.status_code in (400, 404):
            # Supabase returns 400 or 404 when an object key does not exist
            body_lower = resp.text.lower()
            if resp.status_code == 404 or "not_found" in body_lower or "not found" in body_lower:
                return None
        if resp.status_code >= 400:
            raise StorageError(_format_supabase_http_error("download", resp, key_format=self.key_format))
        return resp.content

    def delete_object(self, object_path: str) -> bool:
        self._require_configured()
        clean = validate_storage_key(object_path)
        url = f"{self.base_url}/storage/v1/object/{quote(self.bucket, safe='')}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.request(
                    "DELETE",
                    url,
                    headers=self._headers({"Content-Type": "application/json"}),
                    json={"prefixes": [clean]},
                )
        except Exception as exc:
            logger.warning("Supabase Storage delete failed for '%s': %s", clean, _redact_supabase_error(str(exc)))
            return False

        if resp.status_code >= 400 and resp.status_code != 404:
            logger.warning(
                "%s",
                _format_supabase_http_error(f"delete '{clean}'", resp, key_format=self.key_format),
            )
            return False
        return True

    def create_signed_url(self, object_path: str, expires_in: Optional[int] = None) -> str:
        self._require_configured()
        clean = validate_storage_key(object_path)
        ttl = max(30, min(3600, int(expires_in or settings.SUPABASE_SIGNED_URL_EXPIRE_SECONDS or 300)))
        url = f"{self.base_url}/storage/v1/object/sign/{quote(self.bucket, safe='')}/{self._encode_path(clean)}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    url,
                    headers=self._headers({"Content-Type": "application/json"}),
                    json={"expiresIn": ttl},
                )
        except Exception as exc:
            raise StorageError(f"Failed creating signed URL: {_redact_supabase_error(str(exc))[:200]}") from exc

        if resp.status_code >= 400:
            raise StorageError(_format_supabase_http_error("signed URL creation", resp, key_format=self.key_format))
        data = resp.json()
        signed_path = data.get("signedURL") or data.get("signedUrl") or ""
        if not signed_path:
            raise StorageError("Supabase did not return a signed URL.")
        if signed_path.startswith("http"):
            return signed_path
        if signed_path.startswith("/storage/v1"):
            return f"{self.base_url}{signed_path}"
        return f"{self.base_url}/storage/v1{signed_path if signed_path.startswith('/') else '/' + signed_path}"


class StorageService:
    """
    Unified file storage abstraction:
    - LOCAL (`STORAGE_BACKEND=local`): local filesystem under data/
    - CLOUD (`STORAGE_BACKEND=supabase`): private Supabase Storage bucket (no permanent local disk writes)
    - LEGACY (`STORAGE_BACKEND=s3`): optional S3-compatible object storage (lazy-imports boto3)
    """

    def __init__(self) -> None:
        self.upload_dir = Path(settings.UPLOAD_DIRECTORY)
        self.text_dir = Path(settings.EXTRACTED_TEXT_DIRECTORY)
        self.reports_dir = Path(settings.REPORTS_DIRECTORY)
        self.backend = settings.STORAGE_BACKEND.strip().lower()
        self.supabase = SupabaseStorageAdapter()
        if self.backend == "local":
            self._ensure_local_dirs()

    def _ensure_local_dirs(self) -> None:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.text_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    @contextmanager
    def temporary_file(suffix: str = "") -> Iterator[Path]:
        """Short-lived /tmp processing file that is always removed after use."""
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            yield tmp_path
        finally:
            tmp_path.unlink(missing_ok=True)

    def _is_supabase(self) -> bool:
        return self.backend == "supabase"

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

    # ---------- PDFs ----------
    def build_pdf_key(self, user_id: str, project_id: str, paper_id: str, filename: str) -> str:
        safe_name = sanitize_filename(filename)
        if not safe_name.lower().endswith(".pdf"):
            safe_name += ".pdf"
        return validate_storage_key(f"{user_id}/{project_id}/{paper_id}/{safe_name}")

    def save_pdf(
        self,
        user_id: str,
        project_id: str,
        paper_id: str,
        filename: str,
        content: bytes,
        *,
        upsert: bool = False,
    ) -> str:
        rel_key = self.build_pdf_key(user_id, project_id, paper_id, filename)

        if self._is_supabase():
            return self.supabase.upload_bytes(rel_key, content, "application/pdf", upsert=upsert)

        if self._s3_enabled():
            self._put_s3(f"uploads/{rel_key}", content, "application/pdf")

        self._ensure_local_dirs()
        target = self.upload_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return rel_key

    def read_pdf_bytes(self, storage_key: str) -> Optional[bytes]:
        if not storage_key:
            return None
        clean = validate_storage_key(storage_key)

        if self._is_supabase():
            return self.supabase.download_bytes(clean)

        local_path = self.upload_dir / clean
        if local_path.exists():
            return local_path.read_bytes()

        data = self._get_s3(f"uploads/{clean}")
        if data is not None:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(data)
            return data
        return None

    def get_local_pdf_path(self, storage_key: str) -> Optional[Path]:
        if not storage_key or self._is_supabase():
            return None
        path = self.upload_dir / validate_storage_key(storage_key)
        return path if path.exists() else None

    def delete_pdf(self, storage_key: Optional[str]) -> None:
        if not storage_key:
            return
        try:
            clean = validate_storage_key(storage_key)
        except ValueError:
            return

        if self._is_supabase():
            self.supabase.delete_object(clean)
            return

        local_path = self.upload_dir / clean
        if local_path.exists():
            local_path.unlink(missing_ok=True)
        self._delete_s3(f"uploads/{clean}")

    # ---------- Extracted Text JSON ----------
    def build_extracted_text_key(
        self,
        paper_id: str,
        user_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> str:
        if user_id and project_id:
            return validate_storage_key(f"{user_id}/{project_id}/{paper_id}/extracted_text.json")
        return validate_storage_key(f"{paper_id}.json")

    def save_extracted_text(
        self,
        paper_id: str,
        payload: Dict[str, Any],
        *,
        user_id: Optional[str] = None,
        project_id: Optional[str] = None,
        upsert: bool = False,
    ) -> str:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        if self._is_supabase():
            if not user_id or not project_id:
                raise StorageError("user_id and project_id are required for isolated Supabase extracted text storage.")
            rel_key = self.build_extracted_text_key(paper_id, user_id=user_id, project_id=project_id)
            return self.supabase.upload_bytes(rel_key, raw, "application/json", upsert=upsert)

        rel_key = f"{paper_id}.json"
        if self._s3_enabled():
            self._put_s3(f"extracted_text/{rel_key}", raw, "application/json")

        self._ensure_local_dirs()
        target = self.text_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return rel_key

    def load_extracted_text(
        self,
        paper_id: str,
        *,
        user_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        if self._is_supabase():
            keys = []
            if user_id and project_id:
                keys.append(self.build_extracted_text_key(paper_id, user_id=user_id, project_id=project_id))
            else:
                logger.warning("load_extracted_text called without user_id/project_id in supabase mode for paper %s", paper_id)
                return None
            for k in keys:
                data = self.supabase.download_bytes(k)
                if data is not None:
                    try:
                        return json.loads(data.decode("utf-8"))
                    except Exception:
                        return None
            return None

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

    def delete_extracted_text(
        self,
        paper_id: str,
        *,
        user_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> None:
        if self._is_supabase():
            if user_id and project_id:
                rel_key = self.build_extracted_text_key(paper_id, user_id=user_id, project_id=project_id)
                self.supabase.delete_object(rel_key)
            return

        rel_key = f"{paper_id}.json"
        target = self.text_dir / rel_key
        if target.exists():
            target.unlink(missing_ok=True)
        self._delete_s3(f"extracted_text/{rel_key}")

    # ---------- Reports (PDF / DOCX) ----------
    def build_report_key(self, user_id: str, project_id: str, filename: str) -> str:
        safe_name = sanitize_filename(filename)
        return validate_storage_key(f"{user_id}/{project_id}/reports/{safe_name}")

    def save_report(
        self,
        user_id: str,
        project_id: str,
        filename: str,
        content: bytes,
        *,
        upsert: bool = False,
    ) -> str:
        safe_name = sanitize_filename(filename)
        content_type = (
            "application/pdf"
            if safe_name.lower().endswith(".pdf")
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

        if self._is_supabase():
            cloud_key = self.build_report_key(user_id, project_id, safe_name)
            return self.supabase.upload_bytes(cloud_key, content, content_type, upsert=upsert)

        rel_key = f"{user_id}/{project_id}/{safe_name}"
        if self._s3_enabled():
            self._put_s3(f"reports/{rel_key}", content, content_type)

        self._ensure_local_dirs()
        target = self.reports_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return rel_key

    def read_report_bytes(self, file_reference: str) -> Optional[bytes]:
        if not file_reference:
            return None
        clean = validate_storage_key(file_reference)

        if self._is_supabase():
            return self.supabase.download_bytes(clean)

        path = self.reports_dir / clean
        if path.exists():
            return path.read_bytes()
        data = self._get_s3(f"reports/{clean}")
        if data is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return data
        return None

    def get_report_path(self, file_reference: str) -> Optional[Path]:
        if not file_reference or self._is_supabase():
            return None
        path = self.reports_dir / validate_storage_key(file_reference)
        return path if path.exists() else None

    def delete_report(self, file_reference: Optional[str]) -> None:
        if not file_reference:
            return
        try:
            clean = validate_storage_key(file_reference)
        except ValueError:
            return

        if self._is_supabase():
            self.supabase.delete_object(clean)
            return

        path = self.reports_dir / clean
        if path.exists():
            path.unlink(missing_ok=True)
        self._delete_s3(f"reports/{clean}")

    # ---------- Signed URLs (Supabase Storage only) ----------
    def create_signed_download_url(self, object_key: str, expires_in: Optional[int] = None) -> Optional[str]:
        if not self._is_supabase() or not object_key:
            return None
        return self.supabase.create_signed_url(object_key, expires_in=expires_in)


storage_service = StorageService()
