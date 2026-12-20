import gc
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Deque, Dict, Iterator, Optional, Tuple

from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import settings


class StorageQuotaError(RuntimeError):
    """Raised when an upload or report would exceed configured storage quota."""


class UserAIRateLimiter:
    """Thread-safe in-memory per-user sliding-window limiter for AI requests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._minute_hits: Dict[str, Deque[float]] = {}
        self._day_hits: Dict[str, Deque[float]] = {}

    def reset(self) -> None:
        with self._lock:
            self._minute_hits.clear()
            self._day_hits.clear()

    def check_and_record(
        self,
        user_id: str,
        *,
        per_minute: Optional[int] = None,
        per_day: Optional[int] = None,
        now_ts: Optional[float] = None,
    ) -> Tuple[bool, int, str]:
        now = now_ts if now_ts is not None else time.time()
        min_limit = max(1, int(per_minute if per_minute is not None else settings.AI_RATE_LIMIT_PER_MINUTE))
        day_limit = max(1, int(per_day if per_day is not None else settings.AI_RATE_LIMIT_PER_DAY))

        with self._lock:
            min_q = self._minute_hits.setdefault(user_id, deque())
            day_q = self._day_hits.setdefault(user_id, deque())

            while min_q and now - min_q[0] >= 60.0:
                min_q.popleft()
            while day_q and now - day_q[0] >= 86400.0:
                day_q.popleft()

            if len(min_q) >= min_limit:
                retry_after = max(1, int(round(60.0 - (now - min_q[0]))))
                return (
                    False,
                    retry_after,
                    f"AI request rate limit reached ({min_limit}/minute). Please retry in {retry_after}s.",
                )
            if len(day_q) >= day_limit:
                retry_after = max(1, int(round(86400.0 - (now - day_q[0]))))
                return (
                    False,
                    retry_after,
                    f"Daily AI demonstration limit reached ({day_limit}/day). Please retry later.",
                )

            min_q.append(now)
            day_q.append(now)
            return True, 0, ""


ai_rate_limiter = UserAIRateLimiter()


def enforce_ai_rate_limit(user_id: str) -> None:
    allowed, retry_after, message = ai_rate_limiter.check_and_record(user_id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message,
            headers={"Retry-After": str(retry_after)},
        )


class _ConcurrencyGuard:
    """Limits concurrent memory-heavy document ops (PDF parse, indexing, report export)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._max_ops = max(1, int(settings.MAX_CONCURRENT_DOCUMENT_OPS or 1))
        self._sem = threading.BoundedSemaphore(self._max_ops)

    def _refresh_if_changed(self) -> None:
        desired = max(1, int(settings.MAX_CONCURRENT_DOCUMENT_OPS or 1))
        with self._lock:
            if desired != self._max_ops:
                self._max_ops = desired
                self._sem = threading.BoundedSemaphore(desired)

    @contextmanager
    def acquire(self, timeout_seconds: float = 30.0) -> Iterator[None]:
        self._refresh_if_changed()
        sem = self._sem
        acquired = sem.acquire(timeout=timeout_seconds)
        if not acquired:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Server is busy processing another document. Please retry in a few seconds.",
                headers={"Retry-After": "5"},
            )
        try:
            yield
        finally:
            sem.release()
            gc.collect()


document_concurrency_guard = _ConcurrencyGuard()


def get_tracked_storage_bytes(db: Database) -> int:
    total = 0
    for doc in db["papers"].find({}, {"file_size_bytes": 1, "extracted_text_size_bytes": 1}):
        total += int(doc.get("file_size_bytes") or 0)
        total += int(doc.get("extracted_text_size_bytes") or 0)
    for rep in db["reports"].find({}, {"size_bytes": 1}):
        total += int(rep.get("size_bytes") or 0)
    return total


def check_storage_quota(db: Database, incoming_bytes: int, replace_bytes: int = 0) -> None:
    if settings.STORAGE_BACKEND.strip().lower() != "supabase":
        return
    quota_bytes = max(1, int(settings.SUPABASE_STORAGE_QUOTA_MB or 950)) * 1024 * 1024
    used_bytes = max(0, get_tracked_storage_bytes(db) - max(0, replace_bytes))
    if used_bytes + incoming_bytes > quota_bytes:
        used_mb = round(used_bytes / (1024 * 1024), 2)
        quota_mb = settings.SUPABASE_STORAGE_QUOTA_MB
        raise StorageQuotaError(
            f"Storage quota limit reached ({used_mb} MB used of {quota_mb} MB free-tier allocation). "
            "Delete unused papers or reports before uploading more files."
        )
